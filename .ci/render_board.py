#!/usr/bin/env python3
"""Render every board view listed in docs/renders/renders.json from its KiCad board file.

    python3 .ci/render_board.py --repo . --out out/renders            # needs kicad-cli (KiCad 10)
    python3 .ci/render_board.py --repo . --out docs/renders --only iso.png
    python3 .ci/render_board.py --repo . --boards ../layout --out docs/renders    # board files from another checkout

A view can also have:
  "size": [w, h]            picture size in pixels
  "zoom": 1.2               camera zoom
  "rotate": "-58,0,28"      board angles for a view of your own; "view" then only says which side faces up
  "focus": "J3"             look straight at this part, for connector close-ups
  "transparent": true       no backdrop, for pictures that .ci/board_figures.py puts together
  "hide": ["J17", "J18"]    leave out the models of parts that no build fits
The last one works on a throwaway copy of the board file. The committed file is never changed.

Runs inside the pinned KiCad image in CI (.github/workflows/renders.yml) and on a PC with KiCad installed.
Only entries with "kind": "render" are drawn, except frozen ones and those whose board file is on another branch
(source_ref). The output folder also gets a renders.json with the SHA-256 of the board file each view was drawn from,
so .ci/readme_check.py can tell when a committed render is out of date.

Part of the Kokeb Labs board template. Change it there first, then copy it here.
"""
from __future__ import annotations
import argparse, base64, hashlib, json, re, shutil, subprocess, sys, tempfile
from pathlib import Path

SCHEMA = "kokeb.renders/1"
MANIFESTS = ("docs/renders/renders.json", "docs/assets/renders/renders.json")
VIEWS = {
    "top": ["--side", "top"],
    "bottom": ["--side", "bottom"],
    "edge": ["--side", "front"],
    "iso": ["--side", "top", "--perspective", "--rotate", "-45,0,-35"],
    "iso-bottom": ["--side", "bottom", "--perspective", "--rotate", "-45,0,35"],
}
DEFAULT_ZOOM = {"top": 1.3, "bottom": 1.3, "edge": 1.3, "iso": 0.9, "iso-bottom": 0.9}  # a board about twice as wide as high


def find_manifest(repo: Path) -> Path:
    for name in MANIFESTS:
        if (repo / name).is_file():
            return repo / name
    raise SystemExit(f"no render manifest: expected {MANIFESTS[0]}")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def footprints(text: str) -> list[tuple[int, int]]:
    """Start and end of every footprint block. Counts brackets outside strings."""
    out = []
    for m in re.finditer(r"^\t\(footprint ", text, re.M):
        depth, i, quoted = 0, m.start() + 1, False
        while True:
            c = text[i]
            if quoted:
                i += c == "\\"
                quoted = c != '"'
            elif c == '"':
                quoted = True
            elif c in "()":
                depth += 1 if c == "(" else -1
                if not depth:
                    break
            i += 1
        out.append((m.start(), i + 1))
    return out


def reference(block: str) -> str:
    m = re.search(r'\(property "Reference" "([^"]+)"', block)
    return m[1] if m else ""


def without_models(text: str, refs: list[str]) -> str:
    for a, b in reversed(footprints(text)):
        if reference(text[a:b]) in refs:
            text = text[:a] + re.sub(r"\n\t\t\(model .*?\n\t\t\)", "", text[a:b], flags=re.S) + text[b:]
    return text


def pivot(text: str, ref: str) -> str:
    """Centre of a part's contacts relative to the board centre, in centimetres, which is what kicad-cli wants."""
    xs, ys = [], []
    for m in re.finditer(r"^\t\(gr_\w+$.*?^\t\)$", text, re.S | re.M):
        if '"Edge.Cuts"' in m[0]:
            for x, y in re.findall(r"\((?:start|mid|end|xy) (-?[\d.]+) (-?[\d.]+)\)", m[0]):
                xs.append(float(x)), ys.append(float(y))
    for a, b in footprints(text):
        if reference(text[a:b]) == ref:
            x, y = map(float, re.search(r"^\t\t\(at (-?[\d.]+) (-?[\d.]+)", text[a:b], re.M).groups())
            return f"'{(x - (min(xs) + max(xs)) / 2) / 10:.2f},{((min(ys) + max(ys)) / 2 - y) / 10:.2f},0'"
    raise SystemExit(f"focus: {ref} is not on the board")


def command(cli: str, board: Path, out: Path, image: dict, text: str) -> list[str]:
    view = image["view"]
    if view not in VIEWS:
        raise SystemExit(f"{image['file']}: unknown view {view!r}, expected one of {', '.join(VIEWS)}")
    width, height = image.get("size", [1600, 1000])
    zoom = image.get("zoom", DEFAULT_ZOOM[view])
    angles = VIEWS[view]
    if "rotate" in image:  # quoted, because kicad-cli reads a leading minus as an option
        angles = ["--side", VIEWS[view][1], "--perspective", "--rotate", f"'{image['rotate']}'"]
    if "focus" in image:
        angles = [*angles, "--pivot", pivot(text, image["focus"])]
    return [cli, "pcb", "render", str(board), "-o", str(out), "--width", str(width), "--height", str(height),
            "--quality", "high", "--background", "transparent" if image.get("transparent") else "opaque",
            "--use-board-stackup-colors", "--zoom", str(zoom), *angles]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", type=Path, default=Path("."))
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--boards", type=Path, help="checkout that has the board files, when they are on another branch")
    ap.add_argument("--only", action="append", default=[], help="file name from the manifest; repeat for more")
    ap.add_argument("--kicad-cli", default="kicad-cli")
    ap.add_argument("--log-base64", action="store_true", help="also print each image, for logs without artifacts")
    a = ap.parse_args(argv)
    repo = a.repo.resolve()
    source = find_manifest(repo)
    data = json.loads(source.read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA:
        raise SystemExit(f"{source}: schema must be {SCHEMA}")
    a.out.mkdir(parents=True, exist_ok=True)
    done = 0
    for image in data["images"]:
        if image["kind"] != "render" or image.get("frozen") or (a.only and image["file"] not in a.only):
            continue
        board = (a.boards or repo) / image["source"]
        if not board.is_file() and image.get("source_ref"):
            print(f"kept {image['file']}: its board file is on {image['source_ref']}, redraw it from that branch")
            continue
        if not board.is_file():
            raise SystemExit(f"{image['file']}: {image['source']} does not exist")
        target = a.out / image["file"]
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp:  # kicad-cli may write next to the board; keep the source clean
            draft = Path(tmp) / "view.png"
            text = board.read_text(encoding="utf-8")
            use = board
            if image.get("hide"):
                shutil.copytree(board.parent, Path(tmp) / "board")
                use = Path(tmp) / "board" / board.name
                use.write_text(without_models(text, image["hide"]), encoding="utf-8")
            subprocess.run(command(a.kicad_cli, use, draft, image, text), check=True, cwd=use.parent, stdout=subprocess.DEVNULL)
            target.write_bytes(draft.read_bytes())
        image["source_sha256"] = sha256(board)
        done += 1
        print(f"rendered {image['file']} from {image['source']}")
        if a.log_base64:
            print(f"::group::{image['file']} base64\nBEGIN-RENDER {image['file']}")
            print(base64.encodebytes(target.read_bytes()).decode(), end="")  # short lines: long ones are cut
            print("END-RENDER\n::endgroup::", flush=True)  # before the next render writes its own lines
    (a.out / "renders.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"render_board: {done} view(s)")
    return 1 if a.only and not done else 0


if __name__ == "__main__":
    sys.exit(main())
