#!/usr/bin/env python3
"""Check a board README against the Kokeb Labs board README standard. Standard library only.

    python3 .ci/readme_check.py            # the repository in the current folder
    python3 .ci/readme_check.py --repo X   # another checkout

The README carries one marker comment that names the standard's version, the board's stage and its history index:

    <!-- kokeb-board-readme: 2 | stage: design | history: docs/history/index.md -->

Codes: B1xx structure, B2xx images, B3xx links, B4xx wording, B5xx documents. An error fails the run; a warning does not.
Part of the Kokeb Labs board template. Change it there first, then copy it here.
"""
from __future__ import annotations
import argparse, hashlib, json, re, struct, sys
from pathlib import Path
from urllib.parse import unquote

VERSION = "2"
STAGES = ("concept", "design", "prototype", "verified", "released", "deprecated")
SECTIONS = (  # name, required, required for a deprecated board
    ("What it is", True, True),
    ("Why it exists", True, False),
    ("Key features", True, False),
    ("Specifications", True, False),
    ("Block diagram", True, False),
    ("Power distribution", False, False),
    ("Main parts", False, False),
    ("Connectors and interfaces", True, False),
    ("Pinout", False, False),
    ("Board views", True, False),
    ("Dimensions", False, False),
    ("Quick start", True, False),
    ("Working with the design", True, False),
    ("Status and revisions", True, True),
    ("Documents", True, False),
    ("Design history and review", True, True),
    ("Repository map", True, True),
    ("Related projects", False, False),
    ("License", True, True),
)
MANIFESTS = ("docs/renders/renders.json", "docs/assets/renders/renders.json")
FIGURES = "docs/assets/figures/figures.json"  # pictures put together from the renders by .ci/board_figures.py
KINDS = ("render", "schematic", "drawing", "photo", "concept")
STATES = ("imported", "placed", "part-routed", "routed", "released")
NOT_ROUTED = ("imported", "placed", "part-routed")
MIN_WIDTH = 1000
MARKER = re.compile(r"<!--\s*kokeb-board-readme:\s*(\S+)\s*\|\s*stage:\s*(\S+)\s*\|\s*history:\s*(\S+)\s*-->")
STORY = [  # history belongs in the design history file, not in the README
    r"\bhow we got here\b", r"\b(?:project|design|module|board|work|layout)\s+(?:was\s+)?(?:started|began)\b",
    r"\bstarted (?:in|as|on|out)\b", r"\bbegan (?:in|as|on)\b", r"\boriginally\b", r"\bback in\b",
    r"\bwe (?:tried|decided|realised|realized|started|moved|switched)\b", r"\bat first\b", r"\bused to be\b",
    r"\bour journey\b", r"\bthe story\b", r"\bwere all tried\b",
]
PRICE = re.compile(r"(?:[$€£]\s?\d)|(?:\b\d+(?:\.\d+)?\s?(?:USD|EUR)\b)")
LOCAL = re.compile(r"(?:[A-Za-z]:\\\\?Users\\)|(?:(?<![\w./])/(?:home|Users)/\w)")
EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F]")
HTML_IMG = re.compile(r"<img\b[^>]*>", re.I | re.S)
ATTR = re.compile(r"(\w+)\s*=\s*\"([^\"]*)\"", re.S)
MD_IMG = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)[^)]*\)")
MD_LINK = re.compile(r"(?<!!)\[(?:[^\[\]]|!?\[[^\]]*\](?:\([^)]*\))?)*\]\(([^)\s]+)[^)]*\)")
HTML_REF = re.compile(r"\b(?:href|srcset)\s*=\s*\"([^\"]+)\"", re.I)


class Report:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def error(self, code: str, text: str) -> None:
        self.errors.append(f"{code} {text}")

    def warn(self, code: str, text: str) -> None:
        self.warnings.append(f"{code} {text}")


def strip_code(text: str) -> str:
    """The prose: inline code removed, each code block replaced by a word so its section does not look empty."""
    return re.sub(r"`[^`\n]*`", "", strip_code_blocks(text, "(code)"))


def strip_code_blocks(text: str, word: str = "") -> str:
    return re.sub(r"^(```|~~~).*?^\1[^\n]*$", word, text, flags=re.S | re.M)


def slug(heading: str) -> str:
    plain = re.sub(r"[`*]|\[([^\]]*)\]\([^)]*\)", lambda m: m.group(1) or "", heading).strip().lower()
    return re.sub(r"[^\w\- ]", "", plain).replace(" ", "-")


def png_width(data: bytes) -> int | None:
    return struct.unpack(">I", data[16:20])[0] if data[:8] == b"\x89PNG\r\n\x1a\n" else None


def images(text: str) -> list[tuple[str, str]]:
    """(path, alt) of every image, in reading order."""
    found = [(m.start(), m.group(2), m.group(1)) for m in MD_IMG.finditer(text)]
    for m in HTML_IMG.finditer(text):
        attrs = dict((k.lower(), v) for k, v in ATTR.findall(m.group(0)))
        found.append((m.start(), attrs.get("src", ""), attrs.get("alt", "")))
    return [(src, re.sub(r"\s+", " ", alt).strip()) for _, src, alt in sorted(found)]


def is_url(ref: str) -> bool:
    return bool(re.match(r"[a-z][a-z0-9+.-]*:|//", ref, re.I))


def check_structure(text: str, plain: str, repo: Path, rep: Report) -> None:
    marker = MARKER.search(text)
    stage = None
    if not marker:
        rep.error("B101", "marker comment missing: <!-- kokeb-board-readme: 2 | stage: ... | history: ... -->")
    else:
        version, stage, history = marker.groups()
        if version != VERSION:
            rep.error("B102", f"marker names version {version}, this check is version {VERSION}")
        if stage not in STAGES:
            rep.error("B103", f"stage {stage!r} is not one of {', '.join(STAGES)}")
        if not is_url(history) and not (repo / history).is_file():
            rep.error("B104", f"design history index {history} does not exist")
        body = plain.split("## Design history and review", 1)
        if len(body) == 2 and history not in body[1]:
            rep.error("B105", f"Design history and review does not link {history}")
    if len(re.findall(r"^# \S|<h1\b", plain, re.M)) != 1:
        rep.error("B106", "exactly one title is needed")
    heads = [h.strip() for h in re.findall(r"^## (.+)$", plain, re.M)]
    names = [name for name, _, _ in SECTIONS]
    for name, required, deprecated in SECTIONS:
        if (deprecated if stage == "deprecated" else required) and name not in heads:
            rep.error("B110", f"section missing: ## {name}")
    for head in heads:
        if head not in names:
            rep.error("B111", f"section not in the standard: ## {head}")
        elif heads.count(head) > 1:
            rep.error("B112", f"section appears twice: ## {head}")
    known = [h for h in heads if h in names]
    if known != sorted(known, key=names.index):
        rep.error("B113", "sections are out of order; expected " + ", ".join(sorted(known, key=names.index)))
    for name in known:
        part = re.split(rf"^## {re.escape(name)}\s*$", plain, maxsplit=1, flags=re.M)[-1]
        if not re.split(r"^## ", part, maxsplit=1, flags=re.M)[0].strip():
            rep.error("B114", f"section is empty: ## {name}")
    status = plain.split("## Status and revisions", 1)
    if stage in STAGES and len(status) == 2 and stage not in re.split(r"^## ", status[1], maxsplit=1, flags=re.M)[0].lower():
        rep.error("B115", f"Status and revisions does not name the stage {stage!r} given in the marker")
    if "{{" in plain:
        rep.error("B116", "a {{placeholder}} of the template is still in the text")


def check_images(plain: str, repo: Path, rep: Report) -> None:
    manifest = next((repo / m for m in MANIFESTS if (repo / m).is_file()), None)
    entries: dict[str, dict] = {}
    if manifest is None:
        rep.error("B201", f"image manifest missing: {MANIFESTS[0]}")
    for manifest in [m for m in (manifest, repo / FIGURES) if m and m.is_file()]:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        if data.get("schema") != "kokeb.renders/1":
            rep.error("B202", f"{manifest.name}: schema must be kokeb.renders/1")
        for e in data.get("images", []):
            name = e.get("file", "?")
            path = (manifest.parent / name).resolve()
            entries[str(path)] = e
            missing = [k for k in ("kind", "revision", "source") if not e.get(k)]
            if missing:
                rep.error("B203", f"{name}: manifest entry lacks {', '.join(missing)}")
            if e.get("kind") not in KINDS:
                rep.error("B204", f"{name}: kind {e.get('kind')!r} is not one of {', '.join(KINDS)}")
            if not path.is_file():
                rep.error("B205", f"{name}: listed in the manifest but not in the repository")
            if e.get("kind") == "render":
                if e.get("state") not in STATES:
                    rep.error("B206", f"{name}: state {e.get('state')!r} is not one of {', '.join(STATES)}")
                source = repo / e.get("source", "")
                if e.get("source_ref"):
                    if not e.get("source_commit"):
                        rep.error("B207", f"{name}: a source on another branch needs source_commit")
                elif not source.is_file():
                    rep.error("B208", f"{name}: source {e.get('source')} does not exist")
                elif not e.get("frozen") and hashlib.sha256(source.read_bytes()).hexdigest() != e.get("source_sha256"):
                    rep.error("B209", f"{name}: out of date, {e['source']} changed since it was rendered")
    shown = images(plain)
    local = [(src, alt) for src, alt in shown if src and not is_url(src)]
    if not local:
        rep.error("B220", "no image in the README")
        return
    first_section = re.search(r"^## ", plain, re.M)
    if not images(plain[: first_section.start()] if first_section else plain):
        rep.error("B221", "no hero image above the first section")
    for src, alt in local:
        path = (repo / unquote(src.split("#")[0].split("?")[0])).resolve()
        if len(alt) < 15:
            rep.error("B222", f"{src}: alt text must say what the picture shows")
        if not path.is_file():
            rep.error("B223", f"{src}: image does not exist")
            continue
        data = path.read_bytes()
        if data.startswith(b"version https://git-lfs"):
            rep.error("B224", f"{src}: stored in Git LFS; README images are plain files so they show everywhere")
        width = png_width(data)
        if width is not None:
            if width < MIN_WIDTH:
                rep.warn("B225", f"{src}: {width} px wide, at least {MIN_WIDTH} expected")
            entry = entries.get(str(path))
            if entry is None:
                rep.error("B226", f"{src}: not listed in the image manifest, so its source is unknown")
            elif entry.get("kind") == "concept" and "concept" not in alt.lower():
                rep.error("B227", f"{src}: a concept image must be called one in its alt text")
            elif entry.get("kind") == "render" and entry.get("state") in NOT_ROUTED and "not routed" not in alt.lower() \
                    and "partly routed" not in alt.lower():
                rep.error("B228", f"{src}: the board is {entry['state']}; say 'not routed' or 'partly routed' in the alt text")
        elif path.suffix.lower() in (".jpg", ".jpeg", ".webp") and str(path) not in entries:
            rep.error("B226", f"{src}: not listed in the image manifest, so its source is unknown")


def check_datasheet(plain: str, repo: Path, stage: str | None, rep: Report) -> None:
    """The product datasheet is one tap from the top of the page, and the file is there."""
    if stage in ("concept", "deprecated"):
        return
    top = re.split(r"^## ", plain, maxsplit=1, flags=re.M)[0]
    links = [r for r in [m.group(1) for m in MD_LINK.finditer(top)] + HTML_REF.findall(top) if re.search(r"-Datasheet\.pdf(\?raw=true)?$", r)]
    if not links:
        rep.error("B501", "no link to the product datasheet PDF above the first section")
    for ref in links:
        path = repo / unquote(ref.split("?")[0])
        if path.is_file() and not path.read_bytes().startswith(b"%PDF"):
            rep.error("B502", f"{ref}: not a PDF, perhaps a Git LFS pointer")
    for name in re.findall(r"<!-- board:([\w-]+) -->", plain):
        if not re.search(rf"<!-- board:{name} -->\n(?!\n|<!-- /).*?\n<!-- /board:{name} -->", plain, re.S):
            rep.error("B503", f"the {name} table is empty or its end marker is missing; run python3 .ci/board_figures.py")


def check_links(plain: str, repo: Path, rep: Report) -> None:
    anchors: dict[Path, set[str]] = {}

    def anchors_of(path: Path) -> set[str]:
        if path not in anchors:
            body = strip_code_blocks(path.read_text(encoding="utf-8", errors="replace"))
            anchors[path] = {slug(h) for h in re.findall(r"^#{1,6} (.+)$", body, re.M)}
        return anchors[path]

    for ref in [m.group(1) for m in MD_LINK.finditer(plain)] + HTML_REF.findall(plain):
        if is_url(ref):
            continue
        target, _, anchor = ref.partition("#")
        target = target.removesuffix("?raw=true")
        path = (repo / unquote(target)).resolve() if target else repo / "README.md"
        if not path.exists():
            rep.error("B301", f"link target does not exist: {ref}")
        elif anchor and path.suffix == ".md" and anchor not in anchors_of(path):
            rep.error("B302", f"no heading for the anchor in {ref}")


def check_wording(text: str, plain: str, rep: Report) -> None:
    prose = MD_LINK.sub(lambda m: re.sub(r"\]\([^)]*\)$", "]", m.group(0)), plain)
    for pattern in STORY:
        for m in re.finditer(pattern, prose, re.I):
            rep.error("B401", f"history in the README ({m.group(0)!r}); move it to the design history file")
    for m in PRICE.finditer(prose):
        rep.error("B402", f"price in the README ({m.group(0)!r}); quotes live with the manufacturing package")
    for m in LOCAL.finditer(text):
        rep.error("B403", f"path of somebody's computer ({m.group(0)!r})")
    for m in EMOJI.finditer(plain):
        rep.error("B404", f"symbol U+{ord(m.group(0)):04X} in the text; write the status as a word")


def check(repo: Path) -> Report:
    rep, readme = Report(), repo / "README.md"
    if not readme.is_file():
        rep.error("B100", "README.md does not exist")
        return rep
    text = readme.read_text(encoding="utf-8")
    plain = strip_code(text)
    check_structure(text, plain, repo, rep)
    check_images(plain, repo, rep)
    check_links(plain, repo, rep)
    marker = MARKER.search(text)
    check_datasheet(plain, repo, marker.group(2) if marker else None, rep)
    check_wording(text, plain, rep)
    return rep


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", type=Path, default=Path("."))
    a = ap.parse_args(argv)
    rep = check(a.repo.resolve())
    for line in rep.errors:
        print("ERROR", line)
    for line in rep.warnings:
        print("warning", line)
    print(f"readme_check: {len(rep.errors)} error(s), {len(rep.warnings)} warning(s)")
    return 1 if rep.errors else 0


if __name__ == "__main__":
    sys.exit(main())
