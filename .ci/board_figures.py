#!/usr/bin/env python3
"""Draw the README and datasheet figures of a board from docs/model/board.yml and the KiCad board file.

    python3 .ci/board_figures.py                 # write every figure to docs/diagrams/ and docs/assets/figures/
    python3 .ci/board_figures.py --check         # fail if a committed figure is out of date or a fact is wrong
    python3 .ci/board_figures.py --snapshot F    # keep what F, a .kicad_pcb or a netlist, says about parts and nets

Every part, net and contact named in board.yml is looked up in the .kicad_pcb first. A wrong one stops the run, so a
figure cannot show a connection the board does not have. When the board file is on another branch, or only a schematic
exists, board.yml names a snapshot instead: the parts and nets of that file, at that commit. A board with no design yet
says "planned: true"; its diagrams are drawn dashed and nothing is looked up. A repository with several boards has one
board-<name>.yml for each. Needs Python 3.11+, PyYAML, Pillow and fonttools.

Part of the Kokeb Labs board template. Change it there first, then copy it here.
"""
from __future__ import annotations
import argparse, base64, hashlib, html, io, json, math, re, sys
from functools import lru_cache
from pathlib import Path

import yaml
from PIL import ImageFont

SCHEMA = "kokeb.board/1"
MODEL = "docs/model/board.yml"  # board-<name>.yml for each when a repository has several boards
DIAGRAMS = "docs/diagrams"
RENDERS = "docs/renders"  # or docs/assets/renders, whichever the repository has
PICTURES = "docs/assets/figures"
CONTACTS = "docs/datasheet/contacts.csv"

# ------------------------------------------------------------------------------------------------ colours
FILL = {  # block colour, text on it. The same in light and dark, so a part keeps its colour everywhere.
    "hub": ("#2F3038", "#FFFFFF"), "blue": ("#265B9E", "#FFFFFF"), "magenta": ("#A3325A", "#FFFFFF"),
    "purple": ("#7446A6", "#FFFFFF"), "green": ("#2B7A4B", "#FFFFFF"), "gold": ("#EFBB4B", "#151A20"),
    "orange": ("#BF5B13", "#FFFFFF"), "grey": ("#5C6470", "#FFFFFF"), "slate": ("#8593A3", "#151A20"), "olive": ("#66702A", "#FFFFFF"), "teal": ("#14716C", "#FFFFFF"),
    "pink": ("#F3A8C6", "#151A20"), "sky": ("#8CCBEA", "#151A20"), "mint": ("#9AD4B0", "#151A20"),
}
THEME = {
    "light": dict(bg="#FFFFFF", card="#F6F8FA", ink="#151A20", mute="#48586A", line="#C9D1D9", board="#151A20", pin="#A26605",
                  wire=dict(blue="#265B9E", magenta="#A3325A", purple="#7446A6", green="#2B7A4B", gold="#A26605",
                            orange="#BF5B13", grey="#5C6470", hub="#2F3038", teal="#14716C", olive="#66702A", slate="#5B6B7D", pink="#B0447A", sky="#1F7CA6", mint="#3E8E62"),
                  hubline="#2F3038"),
    "dark": dict(bg="#0D1117", card="#161B22", ink="#F0F3F6", mute="#A9B4C0", line="#3A434E", board="#C9D1D9", pin="#EFBB4B",
                 wire=dict(blue="#6FA8F0", magenta="#EB7FA6", purple="#B892E6", green="#62BE87", gold="#EFBB4B",
                           orange="#F09A52", grey="#A3ADB9", hub="#C9D1D9", teal="#4FC2BA", olive="#B9C46A", slate="#A9B8C8", pink="#F3A8C6", sky="#8CCBEA", mint="#9AD4B0"),
                 hubline="#8B96A3"),
}


# ------------------------------------------------------------------------------------------------ the board file
class Board:
    """Footprints, pads, nets and outline from a .kicad_pcb. Standard library only."""

    def __init__(self, path: Path | None):
        self.fp: dict[str, dict] = {}
        self.nets: dict[str, set] = {}
        self.edges: list[list] = []  # the outline as lists of points
        self.layers = self.thickness = 0
        if path is None:
            return
        if path.suffix == ".json":
            return self._snapshot(json.loads(path.read_text(encoding="utf-8")))
        text = path.read_text(encoding="utf-8")
        if path.suffix == ".net":
            return self._netlist(sexpr(text))
        xs, ys = [], []
        for node in self._top(text):
            kind = node[0]
            if kind == "footprint":
                self._footprint(node)
            elif kind.startswith("gr_") and self._kid(node, "layer")[1] == "Edge.Cuts":
                self.edges.append(self._edge(node))
                for tag in ("start", "mid", "end"):
                    p = self._kid(node, tag)
                    if p and kind != "gr_circle":
                        xs.append(float(p[1])), ys.append(float(p[2]))
        self.box = (min(xs), min(ys), max(xs), max(ys))
        self.width, self.height = self.box[2] - self.box[0], self.box[3] - self.box[1]
        self.layers = len(re.findall(r'\(layer "[^"]+"\s+\(type "copper"\)', text))
        m = re.search(r"\(general\s+\(thickness ([\d.]+)", text)
        self.thickness = float(m[1]) if m else 0

    def _edge(self, node):
        """One outline element as points. Arcs become short lines."""
        P = lambda tag: tuple(float(v) for v in self._kid(node, tag)[1:3])
        if node[0] == "gr_line":
            return [P("start"), P("end")]
        if node[0] == "gr_rect":
            (a, b), (c, d) = P("start"), P("end")
            return [(a, b), (c, b), (c, d), (a, d), (a, b)]
        if node[0] == "gr_circle":
            (a, b), e = P("center"), P("end")
            r = math.dist((a, b), e)
            return [(a + r * math.cos(i * math.pi / 24), b + r * math.sin(i * math.pi / 24)) for i in range(49)]
        if node[0] == "gr_arc":
            (ax, ay), (bx, by), (cx, cy) = P("start"), P("mid"), P("end")
            d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
            if abs(d) < 1e-9:
                return [(ax, ay), (cx, cy)]
            ux = ((ax * ax + ay * ay) * (by - cy) + (bx * bx + by * by) * (cy - ay) + (cx * cx + cy * cy) * (ay - by)) / d
            uy = ((ax * ax + ay * ay) * (cx - bx) + (bx * bx + by * by) * (ax - cx) + (cx * cx + cy * cy) * (bx - ax)) / d
            r = math.dist((ux, uy), (ax, ay))
            a0, am, a1 = (math.atan2(y - uy, x - ux) for x, y in ((ax, ay), (bx, by), (cx, cy)))
            sweep = (a1 - a0) % (2 * math.pi)
            if (am - a0) % (2 * math.pi) > sweep:
                sweep -= 2 * math.pi
            return [(ux + r * math.cos(a0 + sweep * i / 12), uy + r * math.sin(a0 + sweep * i / 12)) for i in range(13)]
        return [tuple(float(v) for v in xy[1:3]) for xy in (self._kid(node, "pts") or [])[1:]]

    def _netlist(self, root):
        """Parts and nets of a KiCad netlist (kicad-cli sch export netlist). It has no positions."""
        kids = lambda n, k: [c for c in n if isinstance(c, list) and c and c[0] == k]
        for c in kids(kids(root, "components")[0], "comp"):
            ref = kids(c, "ref")[0][1]
            props = {kids(p, "name")[0][1] for p in kids(c, "property") if kids(p, "name")}
            self.fp[ref] = dict(ref=ref, value=(kids(c, "value") or [["", ""]])[0][1], x=0.0, y=0.0, rot=0.0, pads=[],
                                name=(kids(c, "footprint") or [["", ""]])[0][-1], side="top", dnp="dnp" in props)
        for n in kids(kids(root, "nets")[0], "net"):
            name = kids(n, "name")[0][1]
            for node in kids(n, "node"):
                ref = kids(node, "ref")[0][1]
                fun = (kids(node, "pinfunction") or [["", ""]])[0][1]
                self.fp[ref]["pads"].append(dict(num=kids(node, "pin")[0][1], kind="", net=name, fun=fun, x=0.0, y=0.0, drill=0.0))
                self.nets.setdefault(name, set()).add(ref)

    def _snapshot(self, d):
        nets = d["nets"]
        for ref, (value, name, side, x, y, rot, dnp, pads) in d["parts"].items():
            self.fp[ref] = dict(ref=ref, value=value, name=name, side=side, x=x, y=y, rot=rot, dnp=bool(dnp), pads=[
                dict(num=n, kind="", net=nets[i] if i >= 0 else "", fun=f, x=px, y=py, drill=dr) for n, i, f, px, py, dr in pads])
            for n, i, *_ in pads:
                if i >= 0:
                    self.nets.setdefault(nets[i], set()).add(ref)
        self.edges, self.layers, self.thickness = d["edges"], d["layers"], d["thickness"]
        if d["box"]:
            self.box = tuple(d["box"])
            self.width, self.height = self.box[2] - self.box[0], self.box[3] - self.box[1]

    def snapshot(self, source: dict) -> str:
        """The board as a small text file, one part to a line, so a change is easy to review."""
        names = sorted(self.nets)
        at = {n: i for i, n in enumerate(names)}
        r = lambda v: round(v, 3)
        parts = ",\n".join(f"  {json.dumps(ref)}: " + json.dumps([f["value"], f["name"], f["side"], r(f["x"]), r(f["y"]), f["rot"], int(f["dnp"]), [
            [p["num"], at.get(p["net"], -1), p["fun"], r(p["x"]), r(p["y"]), p["drill"]] for p in f["pads"] if p["num"] or p["net"] or p["drill"]]],
            ensure_ascii=False, separators=(",", ":")) for ref, f in sorted(self.fp.items()))
        head = dict(schema="kokeb.board-snapshot/1", **source, layers=self.layers, thickness=self.thickness, box=[r(v) for v in getattr(self, "box", ())],
                    edges=[[[r(x), r(y)] for x, y in e] for e in self.edges])
        body = ",\n".join(f" {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in head.items())
        return "{\n" + body + ',\n "nets": ' + json.dumps(names, ensure_ascii=False) + ',\n "parts": {\n' + parts + "\n }\n}\n"

    TOK = re.compile(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()]+')

    def _top(self, text):
        for m in re.finditer(r"^\t\((footprint|gr_\w+) ?.*?^\t\)$", text, re.S | re.M):
            stack, cur = [], []
            for t in self.TOK.findall(m[0]):
                if t == "(":
                    stack.append(cur)
                    cur = []
                elif t == ")":
                    done, cur = cur, stack.pop()
                    cur.append(done)
                else:
                    cur.append(t[1:-1].replace('\\"', '"') if t[0] == '"' else t)
            yield cur[0]

    @staticmethod
    def _kid(node, name):
        return next((n for n in node if isinstance(n, list) and n and n[0] == name), None)

    def _footprint(self, node):
        at = [float(v) for v in self._kid(node, "at")[1:4] if re.match(r"^-?[\d.]+$", v)]
        rot = at[2] if len(at) > 2 else 0.0
        props = {p[1]: p[2] for p in node if isinstance(p, list) and p[0] == "property" and len(p) > 2}
        c, s = math.cos(math.radians(-rot)), math.sin(math.radians(-rot))
        pads = []
        for p in (n for n in node if isinstance(n, list) and n[0] == "pad"):
            pat = [float(v) for v in self._kid(p, "at")[1:3]]
            net, drill = self._kid(p, "net"), self._kid(p, "drill")
            pads.append(dict(num=p[1], kind=p[2], net=net[-1] if net else "", fun=(self._kid(p, "pinfunction") or ["", ""])[1],
                             x=at[0] + pat[0] * c - pat[1] * s, y=at[1] + pat[0] * s + pat[1] * c,
                             drill=next((float(v) for v in (drill or [])[1:] if re.match(r"^[\d.]+$", str(v))), 0.0)))
        ref = props.get("Reference", "?") or (pads[0]["num"] if pads else "?")  # a loose hole from an import has no reference
        attr = self._kid(node, "attr") or []
        self.fp[ref] = dict(ref=ref, value=props.get("Value", ""), x=at[0], y=at[1], rot=rot, pads=pads, name=node[1],
                            side="bottom" if self._kid(node, "layer")[1].startswith("B.") else "top", dnp="dnp" in attr)
        for p in pads:
            if p["net"]:
                self.nets.setdefault(p["net"], set()).add(ref)

    def shared(self, a: str, b: str) -> list[str]:
        return sorted(n for n, refs in self.nets.items() if a in refs and b in refs and not self.supply(n))

    SUPPLY = re.compile(r"^(/.*/)?([+]|[A-Z_]*GND|VCC|VDD|VBUS|VIN|VM$|\d+V\d*(_|$))")

    def supply(self, net: str) -> bool:
        """A rail or ground, which says nothing about two parts talking to each other."""
        return bool(self.SUPPLY.match(net)) or len(self.nets.get(net, ())) > 40

    def ground(self, net: str) -> bool:
        return bool(re.search(r"(^|[^A-Z])[A-Z]*GND", net))

    def pin(self, name: str) -> dict:
        ref, num = name.split(".")
        for p in self.fp.get(ref, {}).get("pads", []):
            if p["num"] == num:
                return p
        raise SystemExit(f"wrong: {name} is not on the board")


def sexpr(text: str) -> list:
    """A KiCad file as nested lists. Strings lose their quotes."""
    stack, cur = [], []
    for t in Board.TOK.findall(text):
        if t == "(":
            stack.append(cur)
            cur = []
        elif t == ")":
            done, cur = cur, stack.pop()
            cur.append(done)
        else:
            cur.append(t[1:-1].replace('\\"', '"') if t[0] == '"' else t)
    return cur[0]


def contact_names(folder: Path, refs: set[str]) -> dict[str, dict[str, str]]:
    """Contact names of the given parts, from the symbols inside the schematic sheets: {"J13": {"1": "ETH_A_P", ...}}."""
    kids = lambda n, k: [c for c in n if isinstance(c, list) and c and c[0] == k]
    out: dict[str, dict[str, str]] = {}

    def pins(sym):
        found = {kids(p, "number")[0][1]: kids(p, "name")[0][1] for p in kids(sym, "pin") if kids(p, "number")}
        for unit in kids(sym, "symbol"):
            found |= pins(unit)
        return found

    for sheet in sorted(folder.glob("*.kicad_sch")):
        text = sheet.read_text(encoding="utf-8")
        if not any(f'"{r}"' in text for r in refs):
            continue
        root = sexpr(text)
        lib = {s[1]: s for s in kids(kids(root, "lib_symbols")[0], "symbol")}
        for inst in kids(root, "symbol"):
            names = {p[2] for p in kids(inst, "property") if p[1] == "Reference"}
            key = (kids(inst, "lib_name") or kids(inst, "lib_id"))[0][1]
            for ref in names & refs:
                out.setdefault(ref, {}).update(pins(lib[key]))
    return out


def shared_net(board: Board, a: str, b: str) -> list[str]:
    """Nets two parts share, also through one series part, which clock lines and coupled pairs have."""
    out = board.shared(a, b)
    for ref, fp in board.fp.items():
        if re.match(r"^(R|FB|C|L|JP)\d+$", ref) and len(fp["pads"]) == 2:
            n1, n2 = (p["net"] for p in fp["pads"])
            if board.supply(n1) or board.supply(n2):
                continue
            if (a in board.nets.get(n1, ()) and b in board.nets.get(n2, ())) or (b in board.nets.get(n1, ()) and a in board.nets.get(n2, ())):
                out.append(ref)
    return out


def hub_refs(m) -> list[str]:
    h = m.get("hub", {})
    if h.get("chips"):
        return [r for c in h["chips"] for r in c.get("refs") or [c["ref"]]]
    return h.get("refs") or ([h["ref"]] if h.get("ref") else [])


def chips(m) -> list[dict]:
    """The model once for each main chip, with only the parts and connectors that belong to it. One main part gives the model as it is."""
    main = m.get("hub", {}).get("chips")
    if not main:
        return [m]
    mine = lambda c, k: [x for x in m.get(k) or () if x.get("to") in (c.get("refs") or [c["ref"]])]
    return [dict(m, hub=c, blocks=mine(c, "blocks"), ports=mine(c, "ports")) for c in main]


def second_link(cm) -> dict:
    """The part at the foot of the left column that also connects to the next main chip: {ref, also: {to, bus}}."""
    left = [x for x in [*cm.get("blocks", ()), *cm.get("ports", ())] if x.get("side", "left") == "left"]
    return left[-1] if left and "also" in left[-1] else {}


def leads(b: Board, net: str, chain: list[str]) -> bool:
    """A supply reaches the first part of the chain, straight or behind one fuse, ferrite, coil or resistor, and each part reaches the next."""
    if any(x not in b.fp for x in chain):
        return False
    on = lambda x: {p["net"] for p in b.fp[x]["pads"] if p["net"] in b.nets and not b.ground(p["net"])}
    near = {net} | {n for x in b.nets.get(net, ()) if re.match(r"(F|FB|L|R)\d+$", x) and len(b.fp[x]["pads"]) == 2 for n in on(x)}
    return bool(on(chain[0]) & near) and all(on(x) & on(y) for x, y in zip(chain, chain[1:]))


def verify(m: dict, b: Board) -> list[str]:
    """Everything the model says about connections, looked up in the board file."""
    bad = []
    if m.get("planned"):
        return bad
    need = lambda ok, msg: bad.append(msg) if not ok else None
    hubs = hub_refs(m)

    def reaches(what, refs):
        """Straight to the main part, or along the path the model gives: [U7, U5, U1] with a shared net at every step."""
        if "path" in what:
            for x, y in zip(what["path"], what["path"][1:]):
                need(bool(shared_net(b, x, y)), f"path {' > '.join(what['path'])}: {x} does not reach {y}")
        else:
            own = next(hub_refs(c) for c in chips(m) if what["to"] in hub_refs(c)) if several else hubs
            for r in refs:
                need(any(shared_net(b, h, r) for h in own), f"{r} does not reach {', '.join(own)}. Name the parts between them: path: [{r}, ..., {own[0]}]")

    for h in hubs:
        need(h in b.fp, f"{h} is not on the board")
    several = bool(m["hub"].get("chips"))
    if several:  # each part names its chip, and every link between the chips is on the board
        for x in [*m.get("blocks", []), *m.get("ports", [])]:
            need(x.get("to") in hubs, f"{x['title']}: say which main chip it belongs to: to: {' or '.join(hubs)}")
            need("also" not in x or x in [second_link(c) for c in chips(m)[:-1]], f"{x.get('title')}: a part that also connects to the next main chip goes last on the left")
            need("path" not in x or x.get("to") in (x["path"][0], x["path"][-1]), f"{x['title']}: its path does not reach {x.get('to')}")
        if bad:
            return bad
        for x in filter(None, map(second_link, chips(m))):
            reaches(x["also"], x.get("refs") or [x["ref"]])
        for k in m["hub"].get("links", []):
            need(k["path"][0] in hubs and k["path"][-1] in hubs, f"link {k['title']}: the path must run from one main chip to the other")
            reaches(k, [])
    for blk in m.get("blocks", []):
        refs = blk.get("refs") or [blk["ref"]]
        for ref in refs:
            need(ref in b.fp, f"{ref} is not on the board")
        if "nets" in blk:
            n = len({x for h in hubs for r in refs for x in b.shared(h, r)})
            need(n == blk["nets"], f"{refs[0]}: board.yml says {blk['nets']} nets to {', '.join(hubs)}, the board has {n}")
        for a, c in blk.get("feeds", []):
            need(bool(shared_net(b, a, c)), f"{a} does not reach {c}")
        if "path" in blk or not blk.get("feeds"):
            reaches(blk, refs[:1])
        if "connector" in blk:
            for r in blk["connector"].get("refs") or [blk["connector"]["ref"]]:
                need(r in b.fp, f"{r} is not on the board")
                need(any(shared_net(b, r, x) for x in refs) or "path" in blk["connector"], f"{r} does not reach {refs[0]}. Give the connector a path")
            if "path" in blk["connector"]:
                reaches(blk["connector"], [])
    for port in m.get("ports", []):
        if port.get("bus"):
            reaches(port, port["refs"])
        for r in port["refs"]:
            need(r in b.fp, f"{r} is not on the board")
    pw = m.get("power", {})
    for i in pw.get("inputs", []):
        for p in i["pins"]:
            need(b.pin(p)["net"] == i["net"], f"{p} is on {b.pin(p)['net']}, not {i['net']}")
        if "via" not in i and "to" in i:
            need(b.pin(i["to"])["net"] == i["net"], f"{i['to']} is not on {i['net']}")
    for r in pw.get("rails", []):
        need(r["net"] in b.nets, f"rail {r['net']} is not on the board")
        for p in r["pins"]:
            need(b.pin(p)["net"] == r.get("src", r["net"]), f"{p} is on {b.pin(p)['net']}, not {r.get('src', r['net'])}")
        maker = r.get("ref") or pw.get("ref") or r["pins"][0].split(".")[0]
        for net, *between in map(as_list, as_list(r.get("from"))):  # a net, or [net, the parts between it and the regulator]
            need(net in supply_keys(m), f"rail {r['net']}: {net} is no input and no rail of the model")
            need(any(leads(b, net, [*between, x]) for x in r.get("refs", [maker])), f"rail {r['net']}: {net} does not reach {maker}. Name the parts between them: from: [[{net}, ...]]")
        for ref, *_ in r["feeds"]:
            need(ref in b.nets.get(r["net"], ()), f"{r['net']} does not feed {ref}")
    for net, (rail, *parts) in (pw.get("behind") or {}).items():
        need(rail in supply_keys(m) and net in b.nets and leads(b, rail, parts) and net in {p["net"] for p in b.fp[parts[-1]]["pads"]}, f"behind: {rail} does not reach {net} through {', '.join(parts)}")
    for ref in hubs + [r for blk in m.get("blocks", []) for r in (blk.get("refs") or [blk["ref"]])]:  # the figures show all of them
        for r in pw.get("rails", []):
            need(ref not in b.nets.get(r["net"], ()) or ref in [f[0] for f in r["feeds"]] or ref in r.get("straps", ()) or ref == (r.get("ref") or pw.get("ref")),
                 f"{ref} is on {r['net']}, but the rail does not list it under feeds. A strap, a pull-up or a measurement only? Then name it: straps: [{ref}]")
    return bad


# ------------------------------------------------------------------------------------------------ drawing
class Svg:
    FONTS = {("Sans", 0): "IBMPlexSans-Regular", ("Sans", 1): "IBMPlexSans-SemiBold", ("Mono", 1): "IBMPlexMono-SemiBold",
             ("Mono", 0): "IBMPlexMono-Regular"}

    def __init__(self, w, mode, fonts: Path):
        self.w, self.h, self.mode, self.t, self.fonts, self.out = w, 0, mode, THEME[mode], fonts, []
        self.used: dict[tuple, set] = {}

    def width(self, s, size, bold=0, face="Sans"):
        return _font(str(self.fonts / (self.FONTS[face, bold] + ".ttf"))).getlength(str(s)) * size / 200

    def add(self, s):
        self.out.append(s)

    def rect(self, x, y, w, h, fill="none", stroke="none", sw=1.5, r=6, dash=""):
        self.add(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"'
                 + (f' stroke-dasharray="{dash}"' if dash else "") + "/>")

    def line(self, pts, color, sw=3, dash="", start=False, end=False):
        """A line of right angles with an arrowhead at either end. The heads are drawn, not markers, so every viewer shows them."""
        pts = [tuple(p) for p in pts]
        a = 5 + sw * 1.7
        body = list(pts)
        for flag, i, j in ((start, 0, 1), (end, -1, -2)):
            if flag:
                (x, y), (x2, y2) = pts[i], pts[j]
                d = math.hypot(x2 - x, y2 - y)
                ux, uy = (x2 - x) / d, (y2 - y) / d
                body[i] = (x + ux * a * .8, y + uy * a * .8)
                self.add(f'<path d="M{x:g} {y:g}L{x + ux * a - uy * a * .55:.1f} {y + uy * a + ux * a * .55:.1f}'
                         f'L{x + ux * a + uy * a * .55:.1f} {y + uy * a - ux * a * .55:.1f}z" fill="{color}"/>')
        self.add('<path d="M' + "L".join(f"{x:g} {y:g}" for x, y in body) + f'" fill="none" stroke="{color}" stroke-width="{sw}"'
                 + (f' stroke-dasharray="{dash}"' if dash else "") + ' stroke-linejoin="round"/>')

    def text(self, x, y, s, size=17, color=None, bold=0, anchor="start", face="Sans", fit=0):
        s = str(s)
        w = self.width(s, size, bold, face)
        if fit and w > fit:
            if fit / w < .84:
                raise SystemExit(f"text does not fit: {s!r} needs {w:.0f}, has {fit:.0f}")
            size = round(size * fit / w, 1)
        self.used.setdefault((face, bold), set()).update(s)
        self.add(f'<text x="{x:g}" y="{y:g}" font-family="@{face}{bold}, \'IBM Plex {face}\', {"monospace" if face == "Mono" else "Arial, sans-serif"}" '
                 f'font-size="{size}"{" font-weight=" + chr(34) + "600" + chr(34) if bold else ""} fill="{color or self.t["ink"]}" text-anchor="{anchor}">{html.escape(s)}</text>')

    def block(self, x, y, w, h, tone, title, lines=(), size=19, sub=16.5, align="start", dash="", inset=20, foot=0, corner=0):
        """foot: room kept free at the bottom, for the rail tags. corner: room beside the title, for a mark."""
        fill, ink = FILL[tone]
        self.rect(x, y, w, h, fill, self.t["hubline"] if tone == "hub" else "none", 1.5, 6)
        n = len(lines)
        total = size + n * (sub + 5)
        ty = y + (h - foot - total) / 2 + size * .86
        tx = x + 12 if align == "start" else x + w / 2
        self.text(tx, ty, title, size, ink, 1, align, fit=w - inset - corner)
        for i, s in enumerate(lines):
            self.text(tx, ty + (i + 1) * (sub + 5), s, sub, ink, 0, align, fit=w - inset)

    def frame(self, x, y, w, h, tone, label):
        c = self.t["wire"][tone]
        self.rect(x, y, w, h, c + ("12" if self.mode == "light" else "1F"), c, 1.8, 8, "9 5")
        self.text(x + 10, y + 21, label.upper(), 15, c, 1, face="Mono")

    def image(self, im, x, y, w, h):
        self.add(f'<image x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" href="{data_uri(im)}"/>')

    def pins(self, x, y, n, step, vertical=True, size=6):
        """Small gold contacts, the sign that a grey block is a connector."""
        for i in range(n):
            self.rect(x if vertical else x + i * step, y + i * step if vertical else y, size, size, "#EFBB4B", "none", 0, 1)

    def save(self, title, desc):
        css = "".join(f"@font-face{{font-family:@{f}{b};src:url(data:font/woff2;base64,{_subset(str(self.fonts / (self.FONTS[f, b] + '.ttf')), ''.join(sorted(c)))})}}"
                      for (f, b), c in sorted(self.used.items()))
        # a name of its own per figure: a PDF with several figures would otherwise mix up their font subsets
        own = "K" + hashlib.sha256((self.mode + title + "".join(self.out)).encode()).hexdigest()[:8]
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w:g}" height="{self.h:g}" viewBox="0 0 {self.w:g} {self.h:g}" role="img" aria-labelledby="t d">'
                f'<title id="t">{html.escape(title)}</title><desc id="d">{html.escape(desc)}</desc><!-- IBM Plex, SIL Open Font License 1.1 -->'
                f'<style>{css}</style><rect width="{self.w:g}" height="{self.h:g}" fill="{self.t["bg"]}" rx="10"/>\n' + "\n".join(self.out) + "\n</svg>\n").replace("font-family:@", "font-family:" + own).replace('font-family="@', 'font-family="' + own)


@lru_cache(None)
def _font(path):
    return ImageFont.truetype(path, 200)


@lru_cache(None)
def _subset(path, chars):
    import logging
    from fontTools import subset
    logging.getLogger('fontTools').setLevel(logging.ERROR)
    from fontTools.ttLib import TTFont
    font = TTFont(path, recalcTimestamp=False)
    opt = subset.Options()
    opt.flavor, opt.layout_features, opt.hinting, opt.desubroutinize = "woff2", ["kern"], False, True
    sub = subset.Subsetter(opt)
    sub.populate(text=chars)
    sub.subset(font)
    buf = io.BytesIO()
    font.flavor = "woff2"
    font.save(buf)
    return base64.b64encode(buf.getvalue()).decode()


def tone(m, group):
    return "hub" if group == "hub" else m["groups"][group]["tone"]


def signals(m, b):
    """Chips of the carrier connector, with the count taken from the contact names or the nets on the board."""
    out = []
    for label, pat, note, *_ in m["carrier"]["signals"]:
        if m.get("planned"):
            out.append(note or label)
            continue
        hits = sorted({p["fun"] if re.search(pat, p["fun"]) else p["net"] for r in m["carrier"]["refs"] for p in b.fp[r]["pads"]
                       if (re.search(pat, p["fun"]) or re.search(pat, p["net"])) and not p["net"].startswith("unconnected-")})
        if not hits:
            raise SystemExit(f"carrier signal {label}: no contact matches {pat}")
        out.append(f"{len(hits)} × {label}" if note == "#" else note or label)
    return out


# ---- module diagrams -------------------------------------------------------------------------------------------
def groups_of(m, side):
    out = []
    for blk in m["blocks"]:
        if blk["side"] == side:
            if out and out[-1][0] == blk["group"]:
                out[-1][1].append(blk)
            else:
                out.append((blk["group"], [blk]))
    return out


def edge_tab(s, x, y, w, h, title, ref, side):
    tight = w <= 50 or len(ref) > 4  # J1101 and the like need the whole width
    s.block(x, y, w, h, "grey", ref, [title], 17 if w > 50 and not tight else 16 if len(ref) < 6 else 14, 15 if w > 50 else 13.5, "middle", inset=4 if tight else 20)
    s.pins(x + w - 3 if side == "right" else x - 3, y + 8, 4, (h - 22) / 3)


def balance(items, room, gap):
    """Split (text, width) items over the fewest rows, with rows as even as they can be."""
    total = sum(w for _, w in items) + gap * (len(items) - 1)
    for n in range(max(1, math.ceil(total / room)), len(items) + 1):
        best = None

        def walk(rest, left, done, worst):
            nonlocal best
            if best and worst >= best[0]:
                return
            if left == 1:
                w = sum(c for _, c in rest) + gap * (len(rest) - 1)
                if rest and w <= room and (best is None or max(worst, w) < best[0]):
                    best = (max(worst, w), done + [rest])
                return
            w = -gap
            for i, (_, c) in enumerate(rest[: len(rest) - left + 1]):
                w += c + gap
                if w > room:
                    break
                walk(rest[i + 1:], left - 1, done + [rest[: i + 1]], max(worst, w))

        walk(items, n, [], 0)
        if best:
            return best[1]
    raise SystemExit("the carrier signals do not fit")


def side_column(s, m, side, x, y, w, inner, outline_x, hubx, ports=(), bh=82, gap=12, vgap=16, tabw=58, board=None):
    """One column of grouped blocks, with straight buses to the processor. Returns where it ended and each block's y."""
    ends = {}
    sgn = 1 if side == "left" else -1
    for grp, blks in groups_of(m, side):
        tn = tone(m, grp)
        strip = lambda blk: 32 if blk.get("connector", {}).get("strip") else 0
        h = 30 + len(blks) * bh + sum(map(strip, blks)) + (len(blks) - 1) * gap + 10
        s.frame(x, y, w, h, tn, m["groups"][grp]["label"])
        by = y + 30
        for blk in blks:
            fed = supply_tags(m, board, blk.get("refs") or [blk["ref"]], blk.get("tags"))
            on_it = supply_tags(m, board, blk["connector"].get("refs") or [blk["connector"]["ref"]], blk["connector"].get("tags")) if "connector" in blk else []
            if strip(blk):  # not on the free edge: the connector hangs on its part
                s.rect(x + 10, by + bh - 12, w - 20, 44, FILL["grey"][0], "none", 0, 6)
                s.text(x + 22, by + bh + 21, f"{blk['connector']['title']}, {blk['connector']['ref']}", 16, "#FFFFFF", 1, fit=w - 40 - tags_width(s, on_it))
                draw_tags(s, on_it, x + w - 15 - tags_width(s, on_it), by + bh + 4)
            s.block(x + 10, by, w - 20, bh, tn, blk["title"], blk["lines"], foot=29 if fed else 0)
            draw_tags(s, fed, x + 19, by + bh - 32)
            mid = by + bh / 2
            x1, x2 = (x + w - 10, hubx) if side == "left" else (x + 10, hubx)
            c = s.t["wire"][tn]
            flow = blk.get("flow", "out" if grp == "clocks" else "both")  # out: from this part to the main part
            s.line([(x1, mid), (x2, mid)], c, 4 if blk.get("nets", 0) > 20 else 3, start=flow != "out", end=flow != "in")
            s.text((x1 + x2) / 2 + sgn * 5, mid - 10, blk["bus"], 16, c, 1, "middle", "Mono")
            if "connector" in blk and not strip(blk):
                tw, th = tabw, 56
                tx = outline_x - 34 if side == "left" else outline_x + 34 - tw
                xa, xb = (x + 10, tx + tw) if side == "left" else (x + w - 10, tx)
                s.line([(xa, mid), (xb, mid)], c, 3)
                edge_tab(s, tx, mid - th / 2, tw, th, blk["connector"]["title"], blk["connector"]["ref"], side)
                for n, one in enumerate(on_it):
                    wide = tags_width(s, [one])
                    draw_tags(s, [one], max(2, min(s.w - 2 - wide, tx + tw / 2 - wide / 2)), mid + th / 2 - 7 + 26 * n)
            ends[(blk.get("refs") or [blk["ref"]])[0]] = by
            by += bh + strip(blk) + gap
        y += h + vgap
    if ports:
        by = y
        c = s.t["wire"]["grey"]
        for p in ports:
            fed = supply_tags(m, board, p["refs"], p.get("tags"))
            bx, bw = (outline_x - 14, x + w - 10 - outline_x + 14) if side == "left" else (x + 10, outline_x + 14 - x - 10)
            beside = fed and s.width(p["line"], 16) + tags_width(s, fed) + 32 < bw
            ph = 53 if beside else 78 if fed else 50
            s.block(bx, by, bw, ph, "grey", p["title"], [p["line"]], 18, 16, foot=0 if ph < 60 else 28)
            s.pins(bx - 3 if side == "left" else bx + bw - 3, by + 7, 4, 10)
            draw_tags(s, fed, bx + bw - 7 - tags_width(s, fed) if beside else bx + 9, by + ph - (28 if beside else 31))
            if p.get("bus"):
                x1 = bx + bw if side == "left" else bx
                flow = p.get("flow", "both")
                s.line([(x1, by + ph / 2), (hubx, by + ph / 2)], c, 3, start=flow != "out", end=flow != "in")
                s.text((x1 + hubx) / 2 + sgn * 5, by + ph / 2 - 9, p["bus"], 16, c, 1, "middle", "Mono")
            by += ph + 10
        y = by - 10 + vgap
    return y - vgap, ends


def hub(s, m, x, y, w, h, tags=()):
    s.rect(x, y, w, h, FILL[m["hub"].get("tone", "hub")][0], s.t["hubline"], 2, 8)
    cx = x + w / 2
    lines, cores, memory = (m["hub"].get(k) or [] for k in ("lines", "cores", "memory"))
    tall = 44 + 30 * len(tags) + (6 if tags else 0) + 24 * len(lines) + (8 if lines and (cores or memory) else 0) + 72 * len(cores) + 44 * len(memory)
    cy = y + max(6, (h - tall) / 2)
    size = min(23, 23 * (w - 14) / s.width(m["hub"]["title"], 23, 1) + 2) if w < 140 else 23
    s.text(cx, cy + 24, m["hub"]["title"], round(size, 1), "#FFFFFF", 1, "middle", fit=w - 14)
    cy += 44
    for t in lines:
        s.text(cx, cy + 12, t, 16.5, "#FFFFFF", 0, "middle", fit=w - 14)
        cy += 24
    for t in tags:  # the rails that feed it, one under the other
        draw_tags(s, [t], cx - tags_width(s, [t]) / 2, cy)
        cy += 30
    cy += 6 if tags else 0
    cy += 8 if lines and (cores or memory) else 0
    for name, spec in cores:
        s.rect(x + 14, cy, w - 28, 62, "#45475A", "none", 0, 5)
        s.text(cx, cy + 27, name, 18, "#FFFFFF", 1, "middle", fit=w - 34)
        s.text(cx, cy + 49, spec, 16.5, "#EFBB4B", 1, "middle")
        cy += 72
    for t in memory:
        s.rect(x + 14, cy, w - 28, 34, "none", "#8B90A3", 1.3, 5)
        s.text(cx, cy + 23, t, 16.5, "#FFFFFF", 0, "middle")
        cy += 44


def chip_links(s, m, x, y1, w, y2):
    """The connections between two main chips, side by side in the gap between them."""
    links = m["hub"].get("links", [])
    step = w / max(1, len(links))
    for n, k in enumerate(links):
        c = s.t["wire"][k.get("tone", "teal")]
        size = 15 if step < 80 else 16
        lx = x + step * n + (step - s.width(k["title"], size, 1, "Mono") - 12) / 2 + 2
        s.line([(lx, y1), (lx, y2)], c, 3, start=k.get("flow", "both") != "down", end=k.get("flow", "both") != "up")
        s.text(lx + 10, (y1 + y2) / 2 + 5, k["title"], size, c, 1, face="Mono")


def outline(s, m, x, y, w, h):
    s.rect(x, y, w, h, s.t["card"], s.t["board"], 3, 20, "12 7" if m.get("planned") else "")


# ---- laid out like a schematic top sheet: power band, parts left and right, main connectors down the side ----
SIGNAL_KIND = (("Power", r"^\+?\d.* V|cell|battery|supply|power|24 V", "orange"), ("Ethernet", r"ethernet|RGMII|RMII", "green"), ("USB", r"usb", "purple"),
               ("Display", r"display|dsi|lvds|hdmi|touch|backlight", "pink"), ("Storage", r"sd card|storage|emmc", "blue"),
               ("Serial", r"uart|spi|i²c|i2c|can|rs-|serial|one-wire", "teal"), ("Audio", r"i²s|sai|pdm|audio", "sky"),
               ("Safety", r"^$", "magenta"), ("Control", r"^$", "magenta"), ("I/O", r"analog|adc|dac|sense", "olive"), ("I/O", r"", "slate"))


def signal_groups(m, b):
    """Chips of the main connectors, grouped by kind of signal: [(kind, [(text, tone, mark), ...]), ...]."""
    found = {}
    for (label, _, note, *group), text in zip(m["carrier"]["signals"], signals(m, b)):
        kind, _, tn = next(k for k in SIGNAL_KIND[::-1] if k[0] == group[0]) if group else next(k for k in SIGNAL_KIND if re.search(k[1], f"{label} {note}", re.I))
        found.setdefault(kind, []).append((text, tn))
    ins, outs = supplies(m, True)
    keys, letter = supply_keys(m), {id(i): k for i, k in zip(m["power"]["inputs"], input_keys(m))}
    last = own_rails(m)[-1:] if one_maker(m) else []
    power = [(i.get("chip") or ", ".join(x for x in (i["title"], i.get("range")) if x), "orange", letter[id(i)]) for i in ins]
    for o in outs:
        key = keys.get(o.get("net") or (last[0]["net"] if last else ""), "")
        power.append((o.get("chip") or ", ".join(x for x in (o["title"], o.get("limit")) if x), "orange", key))
    if power:
        found["Power"] = power + found.get("Power", [])
    return [(k, found[k]) for k in dict.fromkeys(k for k, *_ in SIGNAL_KIND) if k in found]


def chip_rows(s, items, room, size=16, gap=6):
    """(text, width) rows of chips that fill the room."""
    return balance([(it, s.width(it[0], size, 1) + 14 + (22 if len(it) > 2 and it[2] else 0)) for it in items], room, gap)


def signal_chips(s, rows, x, y, room, size=16, gap=6, h=28):
    for r in rows:
        extra = (room - sum(c for _, c in r) - gap * (len(r) - 1)) / len(r)
        cx = x
        for (n, tn, *key), cw in r:
            s.rect(cx, y, cw + extra, h, FILL[tn][0], "none", 0, 5)
            shift = 11 if key and key[0] else 0
            if shift:
                mark(s, cx + (cw + extra - s.width(n, size, 1)) / 2 - 3, y + h / 2, key[0], 9, "#FFFFFF", FILL[tn][0])
            s.text(cx + (cw + extra) / 2 + shift, y + h / 2 + size * .36, n, size, FILL[tn][1], 1, "middle")
            cx += cw + extra + gap
        y += h + 6
    return y


def signal_column(s, m, b, x, y, w, h=0):
    """The main connectors as a grey column on the right edge. Returns its height and where each kind starts."""
    room, groups = w - 30, signal_groups(m, b)
    rows = {k: chip_rows(s, items, room) for k, items in groups}
    named = lambda k, items: len(items) > 1 and not all(k in t for t, *_ in items)  # a heading where the chips do not say it
    need = 66 + sum(len(rows[k]) * 34 + (22 if named(k, items) else 0) for k, items in groups) + 8 * len(groups)
    space = 8 + min(26, max(0, h - need) / len(groups))
    s.rect(x, y, w, max(h, need), FILL["grey"][0], "none", 0, 8)
    s.text(x + 12, y + 27, m["carrier"].get("short", m["carrier"]["title"]), 19, "#FFFFFF", 1, fit=w - 26)
    s.text(x + 12, y + 49, m["carrier"].get("side_line", ", ".join(m["carrier"]["refs"])), 16, "#FFFFFF", fit=w - 26)
    s.pins(x + w - 3, y + 14, int((max(h, need) - 24) // 16), 16)
    cy, at = y + 62, {}
    for k, items in groups:
        if named(k, items):
            s.text(x + 12, cy + 15, k.upper(), 14.5, "#FFFFFF", 1, face="Mono")
            cy += 22
        at[k] = cy + 14
        cy = signal_chips(s, rows[k], x + 12, cy, room) + space
    return max(h, need), at


def as_list(v):
    return list(v) if isinstance(v, (list, tuple)) else [v] if v else []


def input_keys(m) -> list[str]:
    """Every supply that comes in has a letter, in the order of the model."""
    return ["ABCDEFGH"[n] for n in range(len(m["power"].get("inputs", [])))]


def supply_keys(m) -> dict[str, str]:
    """net: the letter of the input or the number of the rail. The same mark is used in every figure.
    The numbers are the start order where the board has one with a step per rail, otherwise the order of the list."""
    keys = {i["net"]: k for i, k in zip(m["power"].get("inputs", []), input_keys(m)) if i.get("net")}
    rails = [r for r in m["power"].get("rails", []) if r["net"] not in keys]
    order = [str(r.get("order", "")) for r in rails]
    order = [o if len(o) < 3 else "0" for o in order]
    if not all(order) or len(set(order)) < len(order):
        order = [str(n) for n in range(1, len(rails) + 1)]
    return keys | {r["net"]: o for r, o in zip(rails, order)}


def own_rails(m):
    """The rails this board makes. A supply that parts take straight from an input keeps the letter of the input."""
    given = {i.get("net") for i in m["power"].get("inputs", [])}
    return [r for r in m["power"].get("rails", []) if r["net"] not in given]


def in_volts(i):
    return i.get("volts") or (re.findall(r"[\d.]+ V", f"{i['title']} {i.get('range') or ''}") or [i["title"]])[0]


def supply_tags(m, b, refs, own=None):
    """The supplies of these parts or connectors: [([marks], text), ...], one tag per voltage.
    Parts: from the feeds of the model, which verify() compares with the board. Connectors: read from the board, straight on
    the contact, behind a fuse, ferrite or coil, or as the pull-up of an I2C line. own: text to print instead of a voltage."""
    keys, tags, pw = supply_keys(m), {}, m["power"]
    volts = {i["net"]: in_volts(i) for i in pw.get("inputs", []) if i.get("net")} | {r["net"]: r["volts"] for r in pw.get("rails", [])}
    behind = {n: v[0] for n, v in (pw.get("behind") or {}).items()}  # net after a switch or a fuse: [supply, the parts between]
    found = []
    for r in pw.get("rails", []):  # a feed can name the ferrite or resistor in front of the part
        fed = {f[0] for f in r["feeds"]}
        fed |= {q for f in fed if re.match(r"(FB|R)\d+$", str(f)) and f in b.fp for pad in b.fp[f]["pads"] if pad["net"] != r["net"] for q in b.nets.get(pad["net"], ())}
        found += [r["net"]] if set(refs) & fed else []
    for ref in refs:
        if not re.match(r"[JXPC]", ref) or ref not in b.fp:
            continue
        for p in b.fp[ref]["pads"]:
            near = [p["net"]]
            if behind.get(p["net"], p["net"]) not in keys and not b.ground(p["net"]):
                near += [q["net"] for r in b.nets.get(p["net"], ()) if re.match(r"(F|FB|L)\d+$", r) and len(b.fp[r]["pads"]) == 2 for q in b.fp[r]["pads"]]
            if re.search(r"SCL|SDA", f"{p['net']} {p['fun']}", re.I):
                near += [q["net"] for r in b.nets.get(p["net"], ()) if re.match(r"R\d+$", r) and len(b.fp[r]["pads"]) == 2 for q in b.fp[r]["pads"]]
            found += [behind.get(n, n) for n in near if behind.get(n, n) in keys]
    found += [n for n, k in keys.items() if k in (own or {}) and any(p["net"] == n for r in refs if r in b.fp for p in b.fp[r]["pads"])]  # named by the model and on the board
    if m.get("planned"):  # nothing to read yet, so the model says it: tags: {A: ""}
        found += [n for n, k in keys.items() if k in (own or {})]
        own = {k: v for k, v in (own or {}).items() if v}
    for net in sorted(set(found), key=list(keys).index):
        tags.setdefault((own or {}).get(keys[net], volts[net]), []).append(keys[net])
    return [(k, v) for v, k in tags.items() if v]


def tags_width(s, tags, size=14):
    return sum(3 + 19 * len(n) + 3 + s.width(v, size, 1) + 7 for n, v in tags) + 5 * max(0, len(tags) - 1)


def mark(s, x, y, key, r=9, fill="", ink="#FFFFFF"):
    """The mark of a supply: an orange number for a rail, a grey letter for an input."""
    s.rect(x - r, y - r, 2 * r, 2 * r, fill or FILL["orange" if key[0].isdigit() else "grey"][0], "none", 0, r)
    s.text(x, y + r * .52, key, round(r * (1.5 if len(key) < 2 else 1.25), 1), ink, 1, "middle")


def draw_tags(s, tags, x, y, size=14):
    for n, v in tags:
        w = tags_width(s, [(n, v)], size)
        s.rect(x, y, w, 24, s.t["bg"], s.t["wire"]["orange"], 1.5, 12)
        for i, one in enumerate(n):
            mark(s, x + 12.5 + 19 * i, y + 12, one)
        s.text(x + 6 + 19 * len(n), y + 17, v, size, s.t["ink"], 1)
        x += w + 5


def rows_of_tags(s, tags, room, size=14):
    """Tags over as many rows as they need."""
    rows = [[]]
    for t in tags:
        if rows[-1] and tags_width(s, rows[-1] + [t], size) > room:
            rows.append([])
        rows[-1].append(t)
    return [r for r in rows if r]


def supplies(m, on_main):
    """Inputs and outputs that are on the main connectors, or the ones that are not."""
    refs, pw = set(m.get("carrier", {}).get("refs", ())), m["power"]
    outs = pw.get("outputs") or ([pw["output"]] if "output" in pw else [])
    here = lambda i: bool(i.get("main") or refs & set(re.findall(r"[A-Z]+\d+", str(i["where"])))) == on_main
    return [i for i in pw["inputs"] if here(i)], [o for o in outs if here(o)]


def sheet_sides(m):
    """Parts that have a connector of their own go to the left edge, the others stay between the main part and the main connectors."""
    if "carrier" not in m:
        return m
    out = []
    for blk in m["blocks"]:
        side = blk.get("sheet", "left" if "connector" in blk else "right")
        out.append(dict(blk, side=side, **({"connector": dict(blk["connector"], strip=True)} if side == "right" and "connector" in blk else {})))
    return dict(m, blocks=out, ports=[dict(p, side="left") for p in m.get("ports", ())])


def input_lines(i):
    return [t for t in (i.get("range"), i.get("limit")) if t]


def lower_first(t):
    """For a phrase that moves into a sentence. Part names and units keep their capital."""
    return re.sub(r"^(?!Arm )[A-Z](?=[a-z]+( |$))", lambda k: k[0].lower(), t)


def one_maker(m):
    """The part that makes every rail, when there is one, like a power management chip."""
    ref = m["power"].get("ref")
    return bool(ref) and all(r.get("ref", ref) == ref for r in own_rails(m))


def sources_of(m, r):
    keys = supply_keys(m)
    return [keys[n] for n, *_ in map(as_list, as_list(r.get("from"))) if n in keys]


def rail_pill(s, r, key, x, y, w, h=32):
    s.rect(x, y, w, h, s.t["bg"], s.t["wire"]["orange"], 1.8, h / 2)
    mark(s, x + 17, y + h / 2, key, 10.5)
    s.text(x + 35, y + h / 2 + 6, r["volts"], 17, s.t["ink"], 1)
    s.text(x + w - 13, y + h / 2 + 5.5, r["name"], 15, s.t["mute"], 0, "end", fit=w - 54 - s.width(r["volts"], 17, 1))


def rail_row(s, m, r, key, x, y, cell, pill, gap=26, h=32):
    """One rail of a chip that makes them all: the regulator inside the chip, then the rail."""
    s.rect(x, y, cell, h, "#FFFFFF2B", "none", 0, 5)
    src = [] if r.get("rating") else [k for k in sources_of(m, r) if k[0].isdigit()]
    side = r.get("rating") or ("from" if src else "")
    s.text(x + 9, y + h / 2 + 6, r["source"], 16, "#FFFFFF", 1, fit=cell - 16 - (s.width(side, 15) + 6 + 22 * len(src) if side else 0))
    for n, k in enumerate(src):
        mark(s, x + cell - 17 - 22 * n, y + h / 2, k, 10, "#FFFFFF", FILL["orange"][0])
    s.text(x + cell - 8 - (24 if src else 0), y + h / 2 + 6, side, 15, "#FFFFFF", 0, "end")
    s.line([(x + cell + 8, y + h / 2), (x + cell + 8 + gap, y + h / 2)], s.t["wire"]["orange"], 3, end=True)
    rail_pill(s, r, key, x + cell + 8 + gap, y, pill, h)


def rail_cell(s, m, r, key, x, y, w, h=44, share=.47):
    """One rail of a board with several regulators: the regulator with the supply it runs from, then the rail."""
    cell, src, orange = round(w * share), sources_of(m, r), FILL["orange"]
    s.rect(x, y, cell, h, orange[0], "none", 0, 6)
    s.text(x + 10, y + 19, r["source"], 16, "#FFFFFF", 1, fit=cell - 16)
    tx = x + 10
    if r.get("rating"):
        s.text(tx, y + 37, r["rating"], 15, "#FFFFFF")
        tx += s.width(r["rating"], 15) + 10
    if src:
        word = "from" if tx == x + 10 else "from"
        s.text(tx, y + 37, word, 15, "#FFFFFF")
        for n, k in enumerate(src):
            mark(s, tx + s.width(word, 15) + 13 + 20 * n, y + 32, k, 9, "#FFFFFF", orange[0])
        tx += s.width(word, 15) + 8 + 20 * len(src)
    if tx > x + cell - 2:
        raise SystemExit(f"rail {r['net']}: rating and sources do not fit")
    s.line([(x + cell, y + h / 2), (x + cell + 24, y + h / 2)], s.t["wire"]["orange"], 3, end=True)
    rail_pill(s, r, key, x + cell + 24, y + h / 2 - 16, w - cell - 24)


def source_tile(s, i, key, x, y, w, h, one_line=False):
    lines = input_lines(i)
    if one_line and len(lines) > 1:
        lines = [", ".join(lines[:1] + [lower_first(t) for t in lines[1:]])]
    s.block(x, y, w, h, "grey", f"{i['title']}, {i['where']}" if i.get("where") else i["title"], lines, 18, 15.5, corner=22)
    mark(s, x + w - 17, y + 17, key, 10, "#FFFFFF", FILL["grey"][0])


def rails_title(m):
    if m["power"].get("rails_title"):
        return m["power"]["rails_title"]
    if not own_rails(m):
        return "No regulator on this board. The supply goes straight to every part"
    keys = supply_keys(m)
    in_order = all(r.get("order") and keys[r["net"]] == (str(r["order"]) if len(str(r["order"])) < 3 else "0") for r in own_rails(m))
    return "Rails, in start order" if in_order else "Rails"


def power_flow(s, m, x, y, w, edge, lanes_x=(), right=0):
    """The power band, read from left to right: source, switch or gauge, regulator, rail.
    Supplies from the main connectors come in on lanes along the top. lanes_x: where each one rises on the right.
    Returns the height of the band and the bottom of the last rail."""
    pw, c, keys = m["power"], s.t["wire"]["orange"], supply_keys(m)
    letter = {id(i): k for i, k in zip(pw["inputs"], input_keys(m))}
    rails, single = own_rails(m), one_maker(m)
    lanes, left = supplies(m, True)[0], supplies(m, False)[0]
    tw, th = 164, 78 if any(len(input_lines(i)) > 1 for i in left) else 56
    if not single:
        shift = lambda i: x + 12 - edge if i.get("edge") is False and any(k.get("edge") is not False for k in left) else 0
        tw = max([tw] + [min(228, shift(i) + math.ceil(max(s.width(f"{i['title']}, {i['where']}", 18, 1) + 44, *[s.width(k, 15.5) + 24 for k in input_lines(i)]))) for i in left])
    top = y + (34 + 30 * len(lanes) + 26 if lanes else 48)
    need = len(left) * (th + 12) - 12
    if single:
        mx, mw, cell, rh = x + 292, 284, 118, 39
        h_m = max(len(rails) * rh + 9, need)
    else:
        all_in = bool(left) and all(i.get("edge") is False for i in left)
        rx = (x + 12 if all_in else edge) + tw + 24 if left else x + 14
        room = (right or x + w - 14) - rx
        cols = 1 if len(rails) < 4 or room < 660 else 2
        per, rh = math.ceil(len(rails) / cols), 52
        h_m = max(per * rh - 6, need)
    h = top - y + h_m + 14
    s.frame(x, y, w, h, "orange", m["groups"]["power"]["label"])
    # the lanes from the main connectors: the outermost one is the highest, so no two lines cross
    for k, (i, lx) in enumerate(zip(lanes, lanes_x)):
        ly = y + 42 + 30 * k
        text = ", ".join([f"{i['title']} from {i['where']}"] + [lower_first(t) for t in input_lines(i)])
        if single:
            ex = mx + 22 + 26 * k
            s.line([(lx, y + h), (lx, ly), (ex, ly), (ex, top)], c, 4, end=True)
            tx = mx + 22 + 26 * len(lanes)
        else:
            tx = x + 96 if not left else edge + tw + 40
            s.line([(lx, y + h), (lx, ly), (tx + 8, ly)], c, 4)
            mark(s, tx + 9, ly, letter[id(i)], 11)
        s.text(tx + 26, ly - 8, text, 15.5, s.t["ink"], 1, fit=lx - tx - 40)
        if single:
            mark(s, tx + 9, ly - 13, letter[id(i)])
    title_y = top - 10
    if single:  # the part that makes the rails, with its regulators inside
        s.rect(mx, top, mw, h_m, FILL["orange"][0], "none", 0, 7)
        maker, tx = pw["blocks"][0], mx + 13
        ty = top + h_m / 2 - (len(maker["lines"]) * 22) / 2 + 2
        s.text(tx, ty, maker["title"], 19, "#FFFFFF", 1, fit=mw - cell - 29)
        for n, t in enumerate(maker["lines"], 1):
            s.text(tx, ty + 22 * n + 2, t, 16.5, "#FFFFFF", fit=mw - cell - 29)
        for n, r in enumerate(rails):
            rail_row(s, m, r, keys[r["net"]], mx + mw - cell - 8, top + 8 + n * rh, cell, 190)
        s.text(mx + mw + 26, title_y, rails_title(m), 15.5, c, 1)
        low = top + 8 + (len(rails) - 1) * rh + 32
    else:
        cw = min((room - 28 * (cols - 1)) / cols, 600)
        start = top + (h_m - (per * rh - 6)) / 2
        for n, r in enumerate(rails):
            rail_cell(s, m, r, keys[r["net"]], rx + (n // per) * (cw + 28), start + (n % per) * rh, cw)
        s.text(rx, start - 10, rails_title(m), 15.5, c, 1)
        low = start + (per - 1) * rh + 38
    # the other sources, on the board edge or, when they come through a board-to-board connector, just inside it
    gap = (h_m - len(left) * th) / (len(left) + 1)
    for n, i in enumerate(left):
        ay, off = top + gap + n * (th + gap), i.get("unused")
        mid, col = ay + th / 2, s.t["mute"] if off else c
        inside = i.get("edge") is False
        ex = x + 12 if inside else edge
        source_tile(s, i, letter[id(i)], ex, ay, tw if ex == edge or single or all_in else edge + tw - ex, th)
        if not inside:
            s.pins(edge - 3, ay + 9, 5 if th > 60 else 3, 13.5)
        if not single:
            continue
        if "via" in i:
            part = next((p for p in pw["blocks"] if p.get("ref") == i["via"]["ref"]), None)
            vx, vw = edge + tw + 16, mx - 24 - (edge + tw + 16)
            s.line([(edge + tw, mid), (vx, mid)], col, 3.5, "5 5" if off else "")
            if part and not off:
                line = f"{part['ref']}, {part['lines'][0]}"
                s.block(vx, mid - 27, vw, 54, "orange", part["title"], [line if s.width(line, 15) < vw - 14 else part["lines"][0]], 16, 15, "middle", inset=10)
            else:
                name, _, state = i["via"]["title"].partition(", ")
                s.rect(vx, mid - 27, vw, 54, s.t["bg"], col, 1.8, 6, "5 4")
                s.text(vx + vw / 2, mid - 3, name, 16, s.t["ink"], 1, "middle", fit=vw - 10)
                s.text(vx + vw / 2, mid + 17, state or "off", 15, s.t["mute"], 0, "middle", fit=vw - 10)
            s.line([(vx + vw, mid), (mx, mid)], col, 3.5, "5 5" if off else "", end=True)
        else:
            s.line([(edge + tw, mid), (mx, mid)], col, 3.5, "5 5" if off else "", end=True)
    return h, low


def key_line(m):
    letters = any(k.isalpha() for k in supply_keys(m).values())
    return f"The number {'or letter ' if letters else ''}on a part or connector is the supply on it"


def hub_tags(m, b):
    """The supplies of the main part. A board-to-board connector as the main part shows what comes in through it."""
    refs = hub_refs(m)
    own = [([k], in_volts(i)) for i, k in zip(m["power"]["inputs"], input_keys(m)) if refs and refs[0][0] in "JXP" and set(refs) & set(re.findall(r"[A-Z]+\d+", str(i["where"])))]
    return own or supply_tags(m, b, refs)


def sheet_diagram(m, b, mode, fonts):
    """Desktop: a power band over the whole board, parts on both sides of the main part, main connectors on the right edge."""
    m = sheet_sides(m)
    side = "carrier" in m
    W = 1040
    s = Svg(W, mode, fonts)
    c = s.t["wire"]["orange"]
    ox, pt, by = 44, 12, 28
    ow = W - 74 if side else W - 88
    x_l = ox + 20
    if side:
        cw, hw, gap, kw = 194, 142, 52, 244
        hx = x_l + cw + gap
        x_r = hx + hw + gap
    else:
        cw, hw, kw = 252, 210, 0
        x_r = ox + ow - 20 - cw
        hx = W / 2 - hw / 2
    kx = ox + ow + 16 - kw
    ins, outs = supplies(m, True)
    step = 76 if len(ins) < 3 else 52
    down, up = kx + 8, [kx + 162 - step * k for k in range(len(ins))]  # the first input is the outermost
    flow = dict(lanes_x=up, right=up[-1] - 16 if up else 0)
    band, _ = power_flow(Svg(W, mode, fonts), m, ox + 20, by, ow - 40, ox - 14, **flow)
    top = by + band + 52
    bh = 111
    probe = Svg(W, mode, fonts)
    parts, link, spans, y0 = chips(m), 74, [], top
    cols = lambda cm: [[p for p in cm.get("ports", ()) if p.get("side", "left") == k] for k in ("left", "right")]
    for cm in parts:  # one main chip under the other, each with its own parts beside it
        pl, pr = cols(cm)
        yl, _ = side_column(probe, cm, "left", x_l, y0, cw, 0, ox, hx, pl, bh=bh, board=b)
        yr, _ = side_column(probe, cm, "right", x_r, y0, cw, 0, ox + ow, hx + hw, pr, bh=bh, board=b)
        spans.append((y0, max(yl, yr)))
        y0 = max(yl, yr) + link
    end = spans[-1][1]
    if side:
        need, _ = signal_column(Svg(W, mode, fonts), m, b, kx, top, kw)
        end = max(yl, yr + 52, top + need)
    s.h = end + 22 + 10
    outline(s, m, ox, pt, ow, end + 22 - pt)
    _, rail_end = power_flow(s, m, ox + 20, by, ow - 40, ox - 14, **flow)
    s.text(x_l, by + band + 31, key_line(m), 16, c, 1)
    re_ = {}
    for cm, (y0, y1) in zip(parts, spans):
        pl, pr = cols(cm)
        _, le = side_column(s, cm, "left", x_l, y0, cw, 0, ox, hx, pl, bh=bh, board=b)
        two = second_link(cm)
        if two:  # from the foot of the part, through the gap, to the next main chip
            col, flow, mid = s.t["wire"][two["also"].get("tone") or tone(m, two["group"])], two["also"].get("flow", "both"), y1 + link / 2 + 6
            foot = le[(two.get("refs") or [two["ref"]])[0]] + bh
            s.line([(x_l + cw - 34, foot), (x_l + cw - 34, mid), (hx + 20, mid), (hx + 20, y1 + link)], col, 3, start=flow != "out", end=flow != "in")
            s.text((x_l + cw + hx) / 2 - 4, mid - 10, two["also"]["bus"], 16, col, 1, "middle", "Mono")
        re_ |= side_column(s, cm, "right", x_r, y0, cw, 0, ox + ow, hx + hw, pr, bh=bh, board=b)[1]
    tags = hub_tags(m, b)
    if tags and hub_refs(m) and hub_refs(m)[0][0] in "JXP" and not supply_tags(m, b, []) and any(set(hub_refs(m)) & set(re.findall(r"[A-Z]+\d+", str(i["where"]))) for i in m["power"]["inputs"]):
        cx = hx + hw / 2 + (40 if s.width(key_line(m), 16, 1) + x_l > hx + hw / 2 - 10 else 0)
        s.line([(cx, top), (cx, by + band)], c, 5, end=True)
        s.text(cx + 12, by + band + 31, "Supplies in", 16, c, 1)
    for n, (cm, (y0, y1)) in enumerate(zip(parts, spans)):
        y1 = end if n == len(parts) - 1 else y1
        hub(s, cm, hx, y0, hw, y1 - y0, tags=hub_tags(cm, b))
        if n:
            aside = 34 if second_link(parts[n - 1]) else 0
            chip_links(s, m, hx + aside, spans[n - 1][1], hw - aside, y0)
    if not side:
        return s
    if outs:
        straight = one_maker(m) and len(outs) == 1 and outs[0].get("net", own_rails(m)[-1]["net"]) == own_rails(m)[-1]["net"]
        s.line([(down, rail_end if straight else by + band), (down, top)], c, 4, end=True)
        s.text(down + 9, by + band + 31, outs[0]["title"] if len(outs) == 1 and len(ins) < 3 else "Out", 15, c, 1)
    letter = {id(i): k for i, k in zip(m["power"]["inputs"], input_keys(m))}
    words = len(ins) < 3 and all(s.width(i.get("tab", i["title"]), 15, 1) < (step - 11 if n else 56) for n, i in enumerate(ins))
    for i, x in zip(ins, up):
        s.line([(x, top), (x, by + band - 1)], c, 4, end=True)
        if words:
            s.text(x + 9, by + band + 31, i.get("tab", i["title"]), 15, c, 1)
        else:
            mark(s, x + 17, by + band + 26, letter[id(i)], 10)
    _, at = signal_column(s, m, b, kx, top, kw, end - top)
    lines = []
    for blk in m["blocks"]:
        if "to_carrier" in blk and blk["side"] == "right":
            tn = tone(m, blk["group"])
            y1 = re_[(blk.get("refs") or [blk["ref"]])[0]] + bh / 2
            kind = next((k for k, _, t in SIGNAL_KIND if t == blk.get("signal", tn) and k in at), None)
            lines.append((y1, at.get(kind, y1), tn, blk["to_carrier"]))
    lines = [(y1, y2 + 34 * sum(k[1] == y2 for k in lines[:n]), *rest) for n, (y1, y2, *rest) in enumerate(lines)]  # two lines to one kind end on two rows
    for n, (y1, y2, tn, text) in enumerate(sorted(lines, key=lambda k: -k[0])):
        col, mid = s.t["wire"][tn], x_r + cw + 18 - (0 if len(lines) < 2 else 8 * n)
        s.line([(x_r + cw - 10, y1), (kx, y1)] if abs(y1 - y2) < 3 else [(x_r + cw - 10, y1), (mid, y1), (mid, y2), (kx + 10, y2)], col, 3, start=True, end=True)
        s.text((mid + kx) / 2, y2 - 10, text, 16, col, 1, "middle", face="Mono", fit=kx - mid - 6)
    yy = yr + 34
    s.line([(hx + hw, yy), (kx, yy)], s.t["wire"]["hub"], 6, start=True, end=True)
    s.text(x_r + cw / 2, yy - 11, m["carrier"]["bus"], 16, s.t["wire"]["hub"], 1, "middle", "Mono")
    return s


def sheet_phone(m, b, mode, fonts):
    """Phone: the same facts in the same order from top to bottom, at a width that keeps the text readable at 375 px."""
    m = sheet_sides(m)
    side, single = "carrier" in m, one_maker(m)
    W = 480
    s = Svg(W, mode, fonts)
    c, keys, pw = s.t["wire"]["orange"], supply_keys(m), m["power"]
    ox, ow, x0, w0 = 6, W - 12, 18, W - 36
    rails = own_rails(m)
    ins = supplies(m, True)[0] + supplies(m, False)[0]
    main = {id(i) for i in supplies(m, True)[0]}
    letter = {id(i): k for i, k in zip(pw["inputs"], input_keys(m))}
    y, th = 24, 54
    tw = 240 if single else w0 - 24
    py = y + 32
    if single:
        my = py + len(ins) * 62 + 16
        ry, rh = my + 62, 40
    else:
        ry, rh = py + len(ins) * 62 + 26, 52
    band = ry + len(rails) * rh + 8 - y
    top = y + band + 40
    # parts: two columns, with the main part as a bar on top and a stem between them that names each bus
    stem, step = 62, 12
    cwid = (w0 - stem - 2 * 24) / 2
    fed_of = lambda blk: supply_tags(m, b, blk.get("refs") or [blk["ref"]], blk.get("tags"))
    conn_of = lambda blk: supply_tags(m, b, blk["connector"].get("refs") or [blk["connector"]["ref"]], blk["connector"].get("tags"))

    def measure(cm, top):
        """What one main chip and its parts need, and where they end."""
        tags = hub_tags(cm, b)
        strong = cm["hub"].get("cores") or []
        small = list(cm["hub"].get("memory") or [])
        lines = cm["hub"].get("lines") or []
        cores = [(n, t, True) for n, t in strong] + [(*(t.rsplit(" ", 1) if len(t.split()) == 3 else (t, "")), False) for t in small]
        tag_rows = rows_of_tags(s, tags, w0 - 24, 15)
        inline = len(tag_rows) == 1 and tags_width(s, tags, 15) + s.width(cm["hub"]["title"], 22, 1) < w0 - 40
        text = []
        for t in lines:
            if text and s.width(text[-1] + ", " + t, 16) < w0 - 28 and not text[-1].endswith(":"):
                text[-1] += ", " + lower_first(t)
            else:
                text.append(text and text[-1].endswith(":") and f"{text.pop()} {t}" or t)
        bar = 44 + (0 if inline else 30 * len(tag_rows)) + 22 * len(text) + (68 if cores else 0) + (6 if text and not cores else 0)
        items = {"left": [], "right": []}
        for blk in cm["blocks"]:
            n = len(rows_of_tags(s, fed_of(blk), cwid - 14))
            items[blk["side"]].append((blk, 80 + 28 * n, (28 + (26 if conn_of(blk) else 0)) if "connector" in blk else 0))
        for p in cm.get("ports", ()):
            items[p.get("side", "left")].append((p, 58 + 27 * len(rows_of_tags(s, fed_of(p), cwid - 14)), 0))
        ends = {k: sum(h + e + step for _, h, e in v) for k, v in items.items()}
        return dict(cm=cm, top=top, tags=tags, tag_rows=tag_rows, inline=inline, cores=cores, text=text, bar=bar, items=items, low=top + bar + 14 + max(ends.values()))

    found, link, foot = [], 50, 24  # a bar closes each main chip but the last, so the links to the next one start on it
    for cm in chips(m):
        found.append(measure(cm, found[-1]["low"] + foot + link if found else top))
    low = found[-1]["low"]
    if side:
        cy = low + 44
        groups = signal_groups(m, b)
        rows_ = {k: chip_rows(s, i, w0 - 118) for k, i in groups}
        ch = 62 + sum(len(r) * 34 for r in rows_.values()) + 6 * len(groups) + 6
        s.h = cy + ch + 10
        outline(s, m, ox, 10, ow, cy + ch - 24 - 10)
    else:
        s.h = low + 16
        outline(s, m, ox, 10, ow, low + 6 - 10)
    s.frame(x0, y, w0, band, "orange", m["groups"]["power"]["label"])
    for n, i in enumerate(ins):  # each source runs down on the right. The first is the outermost, so no two lines cross
        yy, off, lx = py + n * 62, i.get("unused"), x0 + w0 - 24 - 14 * n
        source_tile(s, i, letter[id(i)], x0 + 12, yy, tw, th, True)
        if i.get("edge") is not False:
            s.pins(x0 + 9, yy + 8, 3, 15)
        if single:
            col = s.t["mute"] if off else c
            s.line([(x0 + 12 + tw, yy + 34), (lx, yy + 34), (lx, my)], col, 3.5, "5 5" if off else "", end=True)
            note = pw.get("main_note", "from carrier") if id(i) in main else i["via"]["title"] if "via" in i else ""
            s.text(x0 + 12 + tw + 8, yy + 26, note, 15.5, s.t["ink"], 1, fit=lx - x0 - tw - 26)
    if single:
        maker, cell = pw["blocks"][0], 146
        s.rect(x0 + 12, my, w0 - 24, 54, FILL["orange"][0], "none", 0, 7)
        s.rect(x0 + 12, my + 40, cell + 12, ry + len(rails) * 40 - my - 40, FILL["orange"][0], "none", 0, 7)
        s.text(x0 + 24, my + 24, maker["title"], 19, "#FFFFFF", 1)
        s.text(x0 + 24, my + 45, ", ".join(maker["lines"]), 16, "#FFFFFF", fit=w0 - 48)
        for n, r in enumerate(rails):
            rail_row(s, m, r, keys[r["net"]], x0 + 18, ry + n * 40, cell, w0 - 24 - cell - 12 - 28)
    else:
        s.text(x0 + 12, ry - 10, rails_title(m).replace(" on this board. The supply goes straight", ". The supply goes straight"), 16, c, 1, fit=w0 - 24)
        for n, r in enumerate(rails):
            rail_cell(s, m, r, keys[r["net"]], x0 + 12, ry + n * rh, w0 - 24)
    s.text(x0, y + band + 26, key_line(m), 16, c, 1, fit=w0)
    for nth, k in enumerate(found):
        cm, top, tags, tag_rows, inline, cores, text, bar, items, low = (k[x] for x in ("cm", "top", "tags", "tag_rows", "inline", "cores", "text", "bar", "items", "low"))
        if nth:
            aside = W / 2 - stem / 2 - 4 if second_link(found[nth - 1]["cm"]) else x0 + 60
            chip_links(s, m, aside, top - link, x0 + w0 - (0 if aside > x0 + 60 else 60) - aside, top)
        # the main part
        hx = W / 2 - stem / 2
        fill = FILL[cm["hub"].get("tone", "hub")][0]
        s.rect(hx, top + bar - 10, stem, low - top - bar + 10, fill, s.t["hubline"], 2, 8)
        s.rect(x0, top, w0, bar, fill, s.t["hubline"], 2, 8)
        if nth < len(found) - 1:
            s.rect(hx, low - 10, stem, foot, fill, s.t["hubline"], 0, 0)
            two = second_link(cm)
            fx = hx if two else x0
            s.rect(fx, low + foot - 14, x0 + w0 - fx, 14, fill, s.t["hubline"], 2, 7)
            if two:  # beside the stem, down to the next main chip
                col, flow = s.t["wire"][two["also"].get("tone") or tone(m, two["group"])], two["also"].get("flow", "both")
                lx, out = x0 + cwid + 12, top + bar + 14 + sum(h + e + step for _, h, e in items["left"][:-1]) + items["left"][-1][1] - 14
                s.line([(x0 + cwid, out), (lx, out), (lx, low + foot + link)], col, 3, start=flow != "out", end=flow != "in")
                s.text(lx - 10, low + foot + link / 2 + 5, two["also"]["bus"], 16, col, 1, "end", "Mono")
        s.text(x0 + 14, top + 30, cm["hub"]["title"], 22, "#FFFFFF", 1)
        yy = top + 44
        if inline:
            draw_tags(s, tags, x0 + w0 - 10 - tags_width(s, tags, 15), top + 11, 15)
        else:
            for row in tag_rows:
                draw_tags(s, row, x0 + 12, yy, 15)
                yy += 30
        for t in text:
            s.text(x0 + 14, yy + 13, t, 16, "#FFFFFF", fit=w0 - 28)
            yy += 22
        cwd = (w0 - 20 - 8 * (len(cores) - 1)) / max(1, len(cores))
        for n, (name, spec, big) in enumerate(cores):
            xx = x0 + 10 + n * (cwd + 8)
            s.rect(xx, yy, cwd, 58, "#45475A" if big else "none", "none" if big else "#8B90A3", 1.3, 5)
            s.text(xx + cwd / 2, yy + (25 if spec else 35), name, 16, "#FFFFFF", 1 if spec else 0, "middle", fit=cwd - 8)
            s.text(xx + cwd / 2, yy + 46, spec, 16, "#EFBB4B" if big else "#FFFFFF", int(big), "middle", fit=cwd - 8)
        # the parts, each with its bus named on the stem
        body = []
        for edge, x in (("left", x0), ("right", x0 + w0 - cwid)):
            yy, px = top + bar + 14, (x - 3 if edge == "left" else x + cwid - 3)
            for blk, hh, extra in items[edge]:
                port = "group" not in blk
                tn = "grey" if port else tone(m, blk["group"])
                fed = rows_of_tags(s, fed_of(blk), cwid - 14)
                if extra:
                    conn = blk["connector"]
                    s.rect(x, yy + hh - 14, cwid, extra + 14, FILL["grey"][0], "none", 0, 6)
                    s.text(x + 12, yy + hh + 19, f"{conn['title']}, {conn['ref']}", 16, "#FFFFFF", 1, fit=cwid - 20)
                    draw_tags(s, conn_of(blk)[:2], x + 8, yy + hh + 26)
                    s.pins(px, yy + hh + 4, 2, 11)
                s.block(x, yy, cwid, hh, tn, blk["title"], [blk["line"]] if port else blk["lines"], 18, 16, foot=28 * len(fed))
                for n, row in enumerate(fed):
                    draw_tags(s, row, x + 8, yy + hh - 32 - 27 * (len(fed) - 1 - n))
                if port:
                    s.pins(px, yy + 9, 4, 12)
                mid, col = yy + hh / 2, s.t["wire"][tn]
                if blk.get("bus"):
                    flow = blk.get("flow", "out" if blk.get("group") == "clocks" else "both")
                    a, z = (x + cwid, hx) if edge == "left" else (x, hx + stem)
                    s.line([(a, mid), (z, mid)], col, 3, start=flow != "out", end=flow != "in")
                    body.append((edge, mid, blk["bus"]))
                if "to_carrier" in blk and side and (blk, hh, extra) == items[edge][-1]:
                    xx = x + cwid / 2
                    s.line([(xx, yy + hh), (xx, cy)], col, 3, start=True, end=True)
                    s.text(xx + (10 if edge == "right" else -10), cy - 14, blk["to_carrier"], 16, col, 1, "start" if edge == "right" else "end", "Mono")
                yy += hh + extra + step
        for edge, yb, t in body:
            other = [o[1] for o in body if o[0] != edge and abs(o[1] - yb) < 20]
            ty = yb + 5 if not other else yb - 5 if yb < other[0] or (yb == other[0] and edge == "left") else yb + 14
            s.text(hx + (6 if edge == "left" else stem - 6), ty, t, 16, "#FFFFFF", 1, "start" if edge == "left" else "end", "Mono", fit=stem - 10)
    if not side:
        return s
    s.line([(W / 2, low), (W / 2, cy)], s.t["wire"]["hub"], 6, start=True, end=True)
    s.text(W / 2 - 14, low + 27, m["carrier"]["bus"], 16, s.t["wire"]["hub"], 1, "end", "Mono")
    s.rect(x0, cy, w0, ch, FILL["grey"][0], "none", 0, 8)
    s.text(x0 + 14, cy + 26, m["carrier"]["title"], 19, "#FFFFFF", 1)
    s.text(x0 + 14, cy + 48, m["carrier"]["line"], 16, "#FFFFFF", fit=w0 - 28)
    y = cy + 60
    for k, _ in groups:
        s.text(x0 + 14, y + 20, k, 16, "#FFFFFF", 1)
        y = signal_chips(s, rows_[k], x0 + 106, y, w0 - 118) + 6
    s.pins(x0 + 16, cy + ch - 3, int((w0 - 26) // 16), 16, False)
    return s


def power_tree(m, b, mode, fonts):
    """Inputs on top, the power path below, then one row per rail: what makes it, the rail, what it feeds.
    With "order" on the rails, the rows are numbered in start order. "from" names the rail that a regulator runs from."""
    W, pw = 768, m["power"]
    s = Svg(W, mode, fonts)
    c, x0, w0 = s.t["wire"]["orange"], 16, W - 32
    ins, letters, keys = pw["inputs"], input_keys(m), supply_keys(m)
    iw = min(360, (w0 - 14 * (len(ins) - 1)) / len(ins))
    y = 40
    s.text(x0, 24, "INPUTS" if len(ins) > 1 else "INPUT", 15, s.t["mute"], 1, face="Mono")
    vy, by = y + 92, y + 92 + (62 if any("via" in i for i in ins) else 14)
    for i, inp in enumerate(ins):
        x = x0 + i * (iw + 14)
        off = inp.get("unused")
        s.block(x, y, iw, 76, "grey", f"{inp['title']}, {inp['where']}" if inp["where"] else inp["title"], [t for t in (inp["range"], inp["limit"]) if t], 18, 15.5, corner=20)
        mark(s, x + iw - 16, y + 17, letters[i], 10, "#FFFFFF", FILL["grey"][0])
        col = s.t["mute"] if off else c
        mid = x + iw / 2
        if "via" in inp:
            s.line([(mid, y + 76), (mid, vy)], col, 3.5, "5 5" if off else "")
            s.rect(x + 8, vy, iw - 16, 32, s.t["bg"], col, 1.8, 6, "5 4" if off else "")
            s.text(mid, vy + 22, inp["via"]["title"], 16, s.t["mute"] if off else s.t["ink"], 1, "middle", fit=iw - 24)
            s.line([(mid, vy + 32), (mid, by)], col, 3.5, "5 5" if off else "", end=True)
        elif not inp.get("apart"):  # a supply that never meets the others, like the battery of a clock
            s.line([(mid, y + 76), (mid, by)], col, 3.5, end=True)
    s.rect(x0, by, w0, 62, FILL["orange"][0], "none", 0, 8)
    s.text(x0 + 16, by + 26, pw["title"], 20, "#FFFFFF", 1, fit=w0 - 32)
    s.text(x0 + 16, by + 49, f"{pw['bus']['title']} {pw['bus']['text']}".strip(), 16.5, "#FFFFFF", fit=w0 - 32)
    y = by + 62
    in_order = rails_title(m) == "Rails, in start order" or all(str(r.get("order", "")) == keys[r["net"]] for r in own_rails(m))
    ordered = any(r.get("order") for r in pw["rails"]) and not in_order  # the numbers of the rails say it already
    lead = 66 if ordered else 0
    rw = 160 if not ordered and len({r.get("rating", "") for r in pw["rails"]}) < 2 else 118  # room for a part number where there is no order column
    rw = min(198, max([rw] + [math.ceil(s.width(r["source"], 17, 1)) + 22 + (math.ceil(s.width(r["rating"], 15)) + 8 if r.get("rating") and not r.get("from_text") else 0) for r in pw["rails"]]))
    cols = (x0, x0 + lead, x0 + lead + rw + 22, x0 + lead + rw + 22 + 208)
    for x, t in zip(cols if ordered else cols[1:], ("START", "REGULATOR", "RAIL", "FEEDS") if ordered else (pw.get("maker_title", "MADE BY"), "RAIL, IN START ORDER" if in_order else "RAIL", "FEEDS")):
        s.text(x, y + 26, t, 15, s.t["mute"], 1, face="Mono")
    y += 38
    centre, last = {}, None
    for r in pw["rails"]:
        # the chips first, to know how many lines they take
        lines, row, used = [], [], 0
        room = x0 + w0 - cols[3]
        for name, grp in dict.fromkeys((name, grp) for _, name, grp in r["feeds"]):  # parts that share a name share a chip
            cw = s.width(name, 16, 1) + 20
            if used + cw > room:
                lines.append(row)
                row, used = [], 0
            row.append((name, grp, cw))
            used += cw + 8
        lines.append(row)
        rating = r.get("rating", "")
        under = r.get("from_text", "")
        if under and rating:  # both on the second line
            under, rating = f"{rating}, {under}", ""
        if "from" in r and last != r["from"] and not under and isinstance(r["from"], str) and r["from"] in keys:
            under = "from " + next((f"{q['volts']} {q['name']}" for q in pw["rails"] if q["net"] == r["from"]), next((i["title"][0].lower() + i["title"][1:] for i in pw["inputs"] if i.get("net") == r["from"]), r["from"]))
        rh = 58 if under else 44
        h = max(48, len(lines) * 36 + 6, rh + 4)
        mid = y + h / 2
        if ordered and r.get("order"):
            s.rect(cols[0], mid - 16, 50, 32, s.t["card"], s.t["line"], 1.3, 16)
            s.text(cols[0] + 25, mid + 6, r["order"] if len(r["order"]) < 3 else "0", 17, s.t["ink"], 1, "middle")
        if last and last == r.get("from"):  # this regulator runs from the rail just above
            up = centre[r["from"]]
            s.line([(cols[2] + 40, up + 22), (cols[2] + 40, mid - rh / 2 - 7), (cols[1] + rw / 2, mid - rh / 2 - 7), (cols[1] + rw / 2, mid - rh / 2)], c, 3)
        centre[r["net"]], last = mid, r["net"]
        s.rect(cols[1], mid - rh / 2, rw, rh, FILL["orange"][0], "none", 0, 6)
        ty = mid + (6 if not under else -5)
        s.text(cols[1] + 10, ty, r["source"], 17, "#FFFFFF", 1, fit=rw - 18 - (s.width(rating, 15) + 8 if rating else 0))
        s.text(cols[1] + rw - 8, ty, rating, 15, "#FFFFFF", 0, "end")
        if under:
            s.text(cols[1] + 10, mid + 18, under, 15, "#FFFFFF", fit=rw - 18)
        s.line([(cols[1] + rw, mid), (cols[2], mid)], c, 4, end=True)
        s.rect(cols[2], mid - 22, 186, 44, s.t["bg"], c, 2.4, 22)
        mark(s, cols[2] + 20, mid, keys[r["net"]], 11)
        s.text(cols[2] + 37, mid + 6, r["volts"], 17, s.t["ink"], 1)
        s.text(cols[2] + 174, mid + 6, r["name"], 15, s.t["mute"], 0, "end", fit=130 - s.width(r["volts"], 17, 1))
        s.line([(cols[2] + 186, mid), (cols[3] - 2, mid)], c, 4, end=True)
        ly = mid - (len(lines) * 36 - 6) / 2
        for ln in lines:
            cx = cols[3] + 4
            for name, grp, cw in ln:
                fill, ink = FILL[tone(m, grp)]
                s.rect(cx, ly, cw, 30, fill, s.t["hubline"] if grp == "hub" else "none", 1, 5)
                s.text(cx + cw / 2, ly + 21, name, 16, ink, 1, "middle")
                cx += cw + 8
            ly += 36
        y += h + 14
    s.h = y + 2
    return s


# ------------------------------------------------------------------------------------------------ contacts
def contacts(m, b, repo):
    """Every contact of every connector: name, kind, processor pin, firmware function and net, all looked up."""
    mux = {}
    if m.get("pinmap"):
        mux = {r["net"]: (r["pin"], r["ioc_signal"] or "") for r in json.loads((repo / m["pinmap"]).read_text(encoding="utf-8"))["rows"]}
    rules = m.get("contacts") or {}
    rename = [(re.compile(a), z) for a, z in rules.get("rename") or []]
    kinds = [(k, re.compile(p)) for k, p in {**(rules.get("kinds") or {}), **{f"{k} ": p for k, p in COMMON_KINDS.items() if not rules.get("only")}}.items()]
    out = {}
    if m.get("planned"):
        return out
    for c in m["connectors"]:
        if not c.get("count"):
            continue
        for ref in c["refs"]:
            rows = []
            for p in b.fp[ref]["pads"]:
                if not p["num"] or not re.match(c.get("contacts", r"^\d+$"), p["num"]):
                    continue
                if p["num"].isdigit() and int(p["num"]) > c["count"]:
                    continue  # mounting tabs
                nc = p["net"].startswith("unconnected-") or not p["net"]
                pin, func = mux.get(p["net"], ("", ""))
                name = c.get("names", {}).get(p["num"]) or (p["fun"] if not p["fun"].isdigit() else "")
                func = "" if func.startswith("GPIO_Analog") else func.removeprefix("S_").replace("GPIO_Output", "GPIO out").replace("GPIO_Input", "GPIO in").replace("DEBUG_JTMS-", "").replace("DEBUG_JTCK-", "")
                if not name:
                    name = pin or p["net"]
                name = name.rsplit("/", 1)[-1] if name.startswith("/") else name  # sheet path of a local net
                for rx, z in rename:
                    name = rx.sub(z, name)
                kind = "nc" if nc else next((k.strip() for k, rx in kinds if any(rx.search(v) for v in (name, p["net"], func if name == pin else ""))), "io")
                rows.append(dict(ref=ref, num=p["num"], name=name, kind=kind, pin=pin, func=func, net="" if nc else p["net"], x=p["x"], y=p["y"]))
            seen = {}
            inward = lambda r: min(r["x"] - b.box[0], b.box[2] - r["x"], r["y"] - b.box[1], b.box[3] - r["y"])
            for r in rows:  # a contact with a hole and an edge pad is shown at the hole
                if r["num"] not in seen or inward(r) > inward(seen[r["num"]]):
                    seen[r["num"]] = r
            if len(seen) != c["count"]:
                raise SystemExit(f"{ref}: board.yml says {c['count']} contacts, the board has {len(seen)}")
            out[ref] = seen
    return out


def contact_table(m, table) -> str:
    import csv
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["Contact", "Name", "Kind", "Processor pin", "Function in the current firmware", "Net"])
    for ref, rows in table.items():
        for r in rows.values():
            w.writerow([f"{ref}-{r['num']}", r["name"], KIND_LABEL[r["kind"]], r["pin"], r["func"], r["net"]])
    return buf.getvalue()


COMMON_KINDS = {  # used after the board's own rules. First match on the name, the net or the function wins
    "ground": r"(^|[^A-Z])[A-Z]?GND|^(SHIELD|VSS|PE)", "power": r"^\+|^[+]?\d+V\d*|^V(CC|DD|BUS|IN|OUT|M|S|SYS|BAT)|_\d+V\d*(_|$)|^\d[\d.]* V",
    "ethernet": r"(?i)eth|rgmii|rmii|^MDI|^(TX|RX)[DP]?[+-]$", "usb": r"(?i)usb|^D[+-]$|^CC\d|^SBU", "display": r"(?i)dsi|lvds|hdmi|backlight|_bl_",
    "storage": r"(?i)^sd_|sdio|sdmmc|emmc|_sd_", "serial": r"(?i)uart|spi|i2c|can_|canh|canl|rs485|(^|_)(scl|sda|miso|mosi|sck|cs|tx|rx|txd|rxd|rts|cts)(_|n|\d|$)",
    "audio": r"(?i)i2s|sai|pdm", "analog": r"(?i)adc|analog|(^|_)ai\d|sense|temp|ntc|vref", "debug": r"(?i)swd|swclk|jtag|t(ms|ck|di|do)$|reset|rst|boot|(^|_)en(_|$)"}
KIND_LABEL = {"power": "Power", "ground": "Ground", "ethernet": "Ethernet", "usb": "USB", "display": "Display", "storage": "SD card",
              "serial": "UART, SPI, I2C, CAN", "audio": "Audio", "analog": "Analog", "debug": "Debug, control, other", "io": "GPIO, PWM", "nc": "Not connected"}
KINDS_NAMED = dict(KIND_LABEL)
KIND_TONE = {"power": "orange", "ground": "hub", "ethernet": "green", "usb": "purple", "display": "pink", "storage": "blue",
             "serial": "teal", "audio": "sky", "analog": "olive", "debug": "grey", "io": "slate", "nc": "none"}


# ------------------------------------------------------------------------------------------------ pictures from the renders
def render(repo: Path, m: dict, view: str) -> Path:
    """A render of this board. renders: a folder and the start of the file names, when a repository has several boards."""
    return repo / (m.get("renders", RENDERS + "/") + view + ".png")


def picture(path: Path, rotate=0, width=0):
    from PIL import Image
    im = Image.open(path).convert("RGBA")
    if rotate:
        im = im.transpose({90: Image.ROTATE_90, 180: Image.ROTATE_180, 270: Image.ROTATE_270}[rotate])
    if width and im.width > width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    return im


def cut_out(im):
    """Drop the soft shadow around a straight view, so the board sits on any background. Vias are filled or covered with
    solder mask on the real board, so openings as small as a via are closed too; mounting and header holes stay open."""
    from PIL import Image, ImageChops, ImageFilter
    clear = im.getchannel("A").point(lambda v: 255 if v < 235 else 0)
    large = clear.filter(ImageFilter.MinFilter(15)).filter(ImageFilter.MaxFilter(21))
    solid = ImageChops.invert(ImageChops.multiply(clear, large))
    base = Image.new("RGBA", im.size, "#171512")
    base.alpha_composite(im)
    base.putalpha(solid)
    return base


def data_uri(im) -> str:
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def board_edges(im):
    """Where the board outline sits in a straight-down render. The median over all rows ignores parts that stick out."""
    a = im.getchannel("A").point(lambda v: 255 if v > 250 else 0)
    w, h = a.size
    px = a.load()
    rows, cols = [], []
    x0, y0, x1, y1 = a.getbbox()
    for y in range(y0, y1, max(1, (y1 - y0) // 160)):
        line = [x for x in range(x0, x1) if px[x, y]]
        if line:
            rows.append((line[0], line[-1] + 1))
    for x in range(x0, x1, max(1, (x1 - x0) // 160)):
        line = [y for y in range(y0, y1) if px[x, y]]
        if line:
            cols.append((line[0], line[-1] + 1))
    mid = lambda v: sorted(v)[len(v) // 2]
    return mid([r[0] for r in rows]), mid([c[0] for c in cols]), mid([r[1] for r in rows]), mid([c[1] for c in cols])


class View:
    """A straight render placed on a figure, with board millimetres mapped to figure units."""

    def __init__(self, s, m, b, repo, side, x, y, w, turn=0):
        """side top or bottom, both as KiCad shows them, so the text on the board reads the right way. turn 90: left end up."""
        im = cut_out(picture(render(repo, m, side)))
        ex0, ey0, ex1, ey1 = board_edges(im)
        k = (ex1 - ex0) / b.width
        pad = 70  # keep parts that overhang the edge
        im = im.crop((max(0, int(ex0 - pad)), max(0, int(ey0 - pad)), min(im.width, int(ex1 + pad)), min(im.height, int(ey1 + pad))))
        ox, oy = ex0 - max(0, int(ex0 - pad)), ey0 - max(0, int(ey0 - pad))
        if turn == 90:
            H = im.height
            im = im.transpose(4)  # quarter turn clockwise
            f = w / b.height
            s.image(im, x - (H - oy - b.height * k) * f / k, y - ox * f / k, im.width * f / k, im.height * f / k)
            self.at = lambda px, py: (x + (b.box[3] - py) * f, y + (px - b.box[0]) * f)
            self.h = b.width * f
        else:
            f = w / b.width
            s.image(im, x - ox * f / k, y - oy * f / k, im.width * f / k, im.height * f / k)
            self.at = lambda px, py: (x + ((b.box[2] - px) if side == "bottom" else (px - b.box[0])) * f, y + (py - b.box[1]) * f)
            self.h = b.height * f
        self.k = f


def chip(s, x, y, w, h, text, kind, size=16, anchor="middle"):
    fill, ink = FILL.get(KIND_TONE[kind], ("none", None))
    if kind == "nc":
        s.rect(x, y, w, h, s.t["bg"], s.t["line"], 1.2, 5)
        ink = "#7A8694"
    else:
        s.rect(x, y, w, h, fill, "none", 0, 5)
    s.text(x + w / 2, y + h / 2 + size * .36, text, size, ink, 1, "middle", fit=w - 8)


def legend(s, kinds, x, y, w):
    items = [(KIND_LABEL[k], s.width(KIND_LABEL[k], 16) + 34, k) for k in KIND_LABEL if k in kinds]
    rows = balance([((n, k), c) for n, c, k in items], w, 12)
    for row in rows:
        cx = x + (w - sum(c for _, c in row) - 12 * (len(row) - 1)) / 2
        for (n, k), c in row:
            fill = FILL.get(KIND_TONE[k], (s.t["bg"],))[0]
            s.rect(cx, y, 20, 20, fill, s.t["line"] if k == "nc" else "none", 1.2, 4)
            s.text(cx + 27, y + 16, n, 16)
            cx += c + 12
        y += 30
    return y


def card_pinout(s, m, table):
    """Every connector as a card of numbered contacts, packed in rows. For boards without rows of header contacts."""
    W, used, y, x, high = s.w, set(), 0, 20, 0
    for card in m["pinout"]["cards"]:
        ref = card["ref"]
        rows, per = list(table[ref].values()), card.get("columns", 1)
        longest = max(s.width(r["name"] if r["kind"] != "nc" else "NC", 16, 1) for r in rows)
        numw = max(30, max(s.width(r["num"], 16, 1, "Mono") for r in rows) + 10)
        colw = numw + 4 + min(240, max(56, longest + 16))
        cw = max(per * colw + 6 * (per - 1), s.width(f"{ref}  {card['title']}", 18, 1) + 4)
        if x > 20 and x + cw > W - 20:
            y, x, high = y + high + 16, 20, 0
        s.text(x, y + 24, f"{ref}  {card['title']}", 18, None, 1)
        for j, r in enumerate(rows):
            rx, ry = x + (j % per) * (colw + 6), y + 38 + (j // per) * 34
            s.rect(rx, ry, numw, 28, "#FFFFFF", FILL.get(KIND_TONE[r["kind"]], ("#C9D1D9",))[0], 2, 5)
            s.text(rx + numw / 2, ry + 20, r["num"], 16, None, 1, "middle", "Mono")
            chip(s, rx + numw + 4, ry, colw - numw - 4, 28, r["name"] if r["kind"] != "nc" else "NC", r["kind"], 16)
            used.add(r["kind"])
        high = max(high, 42 + math.ceil(len(rows) / per) * 34)
        x += cw + 26
    y = legend(s, used, 20, y + high + 18, W - 40)
    s.text(W / 2, y + 20, m["pinout"].get("note", "Colour: what the contact is for."), 16, s.t["mute"], 0, "middle")
    s.h = y + 34
    return s


def fig_pinout(m, b, repo, table, fonts):
    """The header contacts beside the board, the small connectors below it."""
    W = 1000
    s = Svg(W, "light", fonts)
    if "left" not in m["pinout"]:
        return card_pinout(s, m, table)
    left, right = m["pinout"]["left"], m["pinout"]["right"]
    bw = 330
    bx, by = (W - bw) / 2, 44
    v = View(s, m, b, repo, "top", bx, by, bw, 90)
    used = set()
    for ref, sgn in ((left, -1), (right, 1)):
        ty = min(v.at(r["x"], r["y"])[1] for r in table[ref].values()) - 34
        s.text(bx - 26 if sgn < 0 else bx + bw + 26, ty, ref, 21, None, 1, "end" if sgn < 0 else "start")
        for r in table[ref].values():
            px, py = v.at(r["x"], r["y"])
            edge = bx - 20 if sgn < 0 else bx + bw + 20
            c = FILL.get(KIND_TONE[r["kind"]], ("#7A8694",))[0]
            s.line([(px, py), (edge, py)], c, 2.5)
            s.add(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="6" fill="#EFBB4B" stroke="#151A20" stroke-width="1.5"/>')
            nx = edge - 34 if sgn < 0 else edge
            s.rect(nx, py - 14, 34, 28, "#FFFFFF", c, 2, 5)
            s.text(nx + 17, py + 6, r["num"], 16, None, 1, "middle", "Mono")
            cx = nx - 6 - 110 if sgn < 0 else nx + 40
            chip(s, cx, py - 14, 110, 28, r["name"], r["kind"], 17)
            used.add(r["kind"])
            if r["func"] and r["func"].replace("_", " ") != r["name"]:
                s.text(cx - 10 if sgn < 0 else cx + 120, py + 6, r["func"].replace("_", " "), 16, s.t["mute"], 0, "end" if sgn < 0 else "start")
    y = by + v.h + 40
    cards = m["pinout"]["cards"]
    cw = (W - 40 - 14 * (len(cards) - 1)) / len(cards)
    ch = 0
    for i, card in enumerate(cards):
        ref = card["ref"]
        rows = [r for r in table[ref].values()]
        per = card.get("columns", 1)
        x = 20 + i * (cw + 14)
        h = 46 + math.ceil(len(rows) / per) * 34 + 6
        ch = max(ch, h)
        s.text(x, y + 22, f"{ref}  {card['title']}", 18, None, 1)
        colw = (cw - 6 * (per - 1)) / per
        for j, r in enumerate(rows):
            rx, ry = x + (j % per) * (colw + 6), y + 38 + (j // per) * 34
            s.rect(rx, ry, 30, 28, "#FFFFFF", FILL.get(KIND_TONE[r["kind"]], ("#C9D1D9",))[0], 2, 5)
            s.text(rx + 15, ry + 20, r["num"], 16, None, 1, "middle", "Mono")
            chip(s, rx + 34, ry, colw - 34, 28, r["name"] if r["kind"] != "nc" else "NC", r["kind"], 16)
            used.add(r["kind"])
    y += ch + 18
    y = legend(s, used, 20, y, W - 40)
    s.text(W / 2, y + 20, m["pinout"]["note"], 16, s.t["mute"], 0, "middle")
    s.h = y + 34
    return s


def fig_carrier(m, b, repo, table, fonts, refs=None, titles=None, note=None):
    """Two-row connectors, contact by contact, each in its own column. Seen from the side they are plugged in from."""
    named = bool(refs)
    refs = refs or m["carrier"]["refs"]
    titles, note = titles or m["pinout"]["carrier_titles"], note or m["pinout"]["carrier_note"]
    W, row = 560 * len(refs) if len(refs) > 1 else 700, 26
    s = Svg(W, "light", fonts)
    half = (W - 40) / len(refs)
    used, top, most = set(), 132, 0
    for i, ref in enumerate(refs):
        x0 = 20 + i * half
        cx = x0 + half / 2
        rows = list(table[ref].values())
        flat = len({round(r["x"], 1) for r in rows}) > len({round(r["y"], 1) for r in rows})  # the connector lies along x
        along, across = ("x", "y") if flat else ("y", "x")
        ys = sorted({round(r[along], 3) for r in rows}, reverse=not flat)  # flipped over the long edge: y runs up
        first = next(r for r in rows if r["num"] == min((q["num"] for q in rows), key=lambda n: (len(n), n)))
        flip = b.fp[ref]["side"] == "top"  # the rows as they are seen from the mating side, not mirrored
        if ys.index(round(first[along], 3)) > len(ys) / 2 and named:
            ys.reverse()  # contact 1 at the top: a half turn, so left and right change too
            flip = not flip
        xs = sorted({round(r[across], 3) for r in rows})
        most = max(most, len(ys))
        s.text(cx, 34, f"{ref}  {titles[i]}", 22, None, 1, "middle", fit=half - 20)
        s.rect(cx - 52, top - 30, 104, len(ys) * row + 34, "#3A3F48", "none", 0, 10)
        s.rect(cx - 17, top - 12, 34, len(ys) * row - 2, "#1E2127", "none", 0, 6)
        procs = any(r["pin"] for r in rows)
        wide = 108 if procs else half / 2 - 114
        for r in rows:
            py = top + ys.index(round(r[along], 3)) * row
            sgn = -1 if (round(r[across], 3) <= (xs[0] + xs[-1]) / 2) != flip else 1
            c = FILL.get(KIND_TONE[r["kind"]], ("#9AA6B1",))[0]
            s.rect(cx + (sgn * 34) - 14, py - 4, 28, 8, "#EFBB4B", "none", 0, 2)
            s.line([(cx + sgn * 50, py), (cx + sgn * 62, py)], c, 2.5)
            nx = cx + sgn * 62 - (36 if sgn < 0 else 0)
            s.rect(nx, py - 11, 36, 22, "#EFBB4B" if r["num"] == "1" else "#FFFFFF", c, 1.8, 4)
            s.text(nx + 18, py + 5.5, r["num"], 15, None, 1, "middle", "Mono")
            chx = nx - 4 - wide if sgn < 0 else nx + 40
            chip(s, chx, py - 11, wide, 22, r["name"] if r["kind"] != "nc" else "NC", r["kind"], 15)
            if r["pin"]:
                s.text(chx - 6 if sgn < 0 else chx + 114, py + 5.5, r["pin"].split("-")[0], 15, s.t["mute"], 0, "end" if sgn < 0 else "start", "Mono")
            used.add(r["kind"])
    s.text(W / 2, 64, note, 17, s.t["mute"], 0, "middle", fit=W - 40)
    y = top + most * row + 26
    s.h = legend(s, used, 20, y, W - 40) + 8
    return s


def tag_map(s, m, b, repo):
    """For a board with many connectors: its name on every connector. The table under the picture says what it is."""
    W, bw, bx, y = s.w, 900, 50, 0
    for side in ("top", "bottom"):
        refs = [r for c in m["connectors"] for r in c["refs"] if r in b.fp and b.fp[r]["side"] == side]
        if not refs:
            continue
        s.text(20, y + 30, "Top" if side == "top" else "Underside", 21, None, 1)
        v = View(s, m, b, repo, side, bx, y + 62, bw)
        done = []
        for r in sorted(refs, key=lambda r: b.fp[r]["y"]):
            ps = [p for p in b.fp[r]["pads"] if p["num"]] or [b.fp[r]]
            px, py = v.at((min(p["x"] for p in ps) + max(p["x"] for p in ps)) / 2, (min(p["y"] for p in ps) + max(p["y"] for p in ps)) / 2)
            w = s.width(r, 18, 1) + 18
            px = min(max(px, w / 2 + 4), W - w / 2 - 4)
            for _ in range(12):  # move down until it covers no other name
                hit = next(((qx, qy, qw) for qx, qy, qw in done if abs(qx - px) < (w + qw) / 2 + 4 and abs(qy - py) < 32), None)
                if not hit:
                    break
                py = hit[1] + 32
            done.append((px, py, w))
            s.rect(px - w / 2, py - 14, w, 28, "#FFFFFF", "#A26605", 2, 6)
            s.text(px, py + 6.5, r, 18, "#151A20", 1, "middle")
        y += 62 + v.h + 40
    s.h = y
    return s


def fig_connectors(m, b, repo, fonts):
    """Where every connector is, on the top and the underside."""
    W = 1000
    s = Svg(W, "light", fonts)
    if m.get("connector_map") == "tags":
        return tag_map(s, m, b, repo)
    bw, bx, y = 820, 90, 0
    for side in ("top", "bottom"):
        items = [(c, r) for c in m["connectors"] for r in c["refs"] if r in b.fp and b.fp[r]["side"] == side]
        if not items:
            continue
        s.text(20, y + 30, "Top" if side == "top" else "Underside", 21, None, 1)
        v = View(s, m, b, repo, side, bx, y + 104, bw)
        up, down = [], []
        for c, r in items:
            px, py = v.at(b.fp[r]["x"], b.fp[r]["y"])
            (down if r in c.get("label_below", []) else up).append((px, py, f"{r}  {c['short'] if isinstance(c['short'], str) else c['short'][c['refs'].index(r)]}"))
        for lst, ly in ((up, y + 62), (down, y + 104 + v.h + 26)):
            lst.sort()
            spots, x = [], 14
            for px, py, t in lst:
                w = s.width(t, 18, 1) + 24
                lx = max(x, min(px - w / 2, W - 14 - w))
                spots.append([lx, w])
                x = lx + w + 10
            over = x - 10 - (W - 14)
            for i in range(len(spots) - 1, -1, -1):  # push back what ran over the right side
                if over <= 0:
                    break
                limit = (spots[i + 1][0] - 10 if i + 1 < len(spots) else W - 14) - spots[i][1]
                spots[i][0] = min(spots[i][0], limit)
            for (px, py, t), (lx, w) in zip(lst, spots):
                mx = min(max(px, lx + 12), lx + w - 12)
                edge = ly + 30 if ly < py else ly
                pts = [(mx, edge), (px, py)] if abs(mx - px) < 2 else [(mx, edge), (mx, edge + (14 if ly < py else -14)), (px, edge + (14 if ly < py else -14)), (px, py)]
                s.line(pts, "#FFFFFF", 5.5)
                s.line(pts, "#A26605", 2.5)
                s.add(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="7" fill="#EFBB4B" stroke="#151A20" stroke-width="2"/>')
                s.rect(lx, ly, w, 30, "#FFFFFF", "#A26605", 2, 6)
                s.text(lx + w / 2, ly + 21, t, 18, None, 1, "middle")
        y += 104 + v.h + (70 if down else 30)
    s.h = y
    return s


def fig_dimensions(m, b, repo, mode, fonts):
    """Outline, mounting holes and carrier connector centres in millimetres, from the board file."""
    W = 768
    s = Svg(W, mode, fonts)
    k = min(560 / b.width, 620 / b.height)
    ox, oy = 104 + (560 - b.width * k) / 2, 96
    X, Y = (lambda x: ox + (x - b.box[0]) * k), (lambda y: oy + (y - b.box[1]) * k)
    w, h = b.width * k, b.height * k
    ink, mute = s.t["ink"], s.t["mute"]

    def tick(x, y):
        s.add(f'<path d="M{x - 4:.1f} {y + 4:.1f}L{x + 4:.1f} {y - 4:.1f}" stroke="{ink}" stroke-width="1.8"/>')

    def dimx(x1, x2, y, t, frm):
        for x in (x1, x2):
            s.line([(x, frm), (x, y + (6 if y > frm else -6))], mute, 1)
            tick(x, y)
        s.line([(x1, y), (x2, y)], ink, 1.3)
        tw = s.width(t, 17, 1, "Mono") + 12
        s.rect((x1 + x2 - tw) / 2, y - 12, tw, 24, s.t["bg"], "none", 0, 0)
        s.text((x1 + x2) / 2, y + 6, t, 17, None, 1, "middle", "Mono")

    def dimy(y1, y2, x, t, frm):
        for y in (y1, y2):
            s.line([(frm, y), (x + (6 if x > frm else -6), y)], mute, 1)
            tick(x, y)
        s.line([(x, y1), (x, y2)], ink, 1.3)
        s.rect(x - 32, (y1 + y2) / 2 - 12, 64, 24, s.t["bg"], "none", 0, 0)
        s.text(x, (y1 + y2) / 2 + 6, t, 17, None, 1, "middle", "Mono")

    if m["dimensions"].get("corner"):
        s.rect(ox, oy, w, h, s.t["card"], s.t["board"], 2.5, m["dimensions"]["corner"] * k)
    else:  # the outline as it is in the board file
        for e in b.edges:
            s.add('<path d="M' + "L".join(f"{X(x):.1f} {Y(y):.1f}" for x, y in e) + f'" fill="none" stroke="{s.t["board"]}" stroke-width="2.5" stroke-linecap="round"/>')
    holes = [f for r, f in b.fp.items() if m["dimensions"].get("holes") and re.match(m["dimensions"]["holes"], r)]
    sizes = [max([p["drill"] for p in f["pads"]] or [0]) for f in holes]
    d = sizes[0] if sizes else 0
    for f, d in zip(holes, sizes):
        s.add(f'<circle cx="{X(f["x"]):.1f}" cy="{Y(f["y"]):.1f}" r="{d / 2 * k:.1f}" fill="{s.t["bg"]}" stroke="{ink}" stroke-width="1.8"/>')
    boxes = {}
    for ref in m["dimensions"]["show"]:
        ps = [p for p in b.fp[ref]["pads"] if p["num"]]
        x1, x2, y1, y2 = min(p["x"] for p in ps) - .5, max(p["x"] for p in ps) + .5, min(p["y"] for p in ps) - .4, max(p["y"] for p in ps) + .4
        under = b.fp[ref]["side"] == "bottom"
        c = s.t["wire"]["blue" if under else "grey"]
        s.rect(X(x1), Y(y1), (x2 - x1) * k, (y2 - y1) * k, c + "22", c, 1.6, 3, "6 4" if under else "")
        boxes[ref] = (X((x1 + x2) / 2), Y((y1 + y2) / 2))
        tall = (y2 - y1) > (x2 - x1) * 2
        if tall:
            s.add(f'<g transform="rotate(-90 {boxes[ref][0]:.1f} {boxes[ref][1]:.1f})">')
        s.text(boxes[ref][0] - (52 if tall and (y2 - y1) * k > 115 else 0), boxes[ref][1] + 6, ref, 17, None, 1, "middle")
        if tall:
            s.add("</g>")
    measured = [f for f in holes if re.match(m["dimensions"].get("measure", ""), f["ref"])]  # measure: only these holes get dimension lines
    hx, hy = sorted({round(f["x"], 3) for f in measured}), sorted({round(f["y"], 3) for f in measured})
    dimx(ox, ox + w, 28, f"{b.width:.2f}", oy)
    if len(hx) > 1:
        dimx(X(hx[0]), X(hx[-1]), 62, f"{hx[-1] - hx[0]:.2f}", Y(hy[0]))
    dimy(oy, oy + h, ox + w + 62, f"{b.height:.2f}", ox + w)
    if len(hy) > 1:
        dimy(Y(hy[0]), Y(hy[-1]), ox - 58, f"{hy[-1] - hy[0]:.2f}", X(hx[0]))
    y = oy + h + 40
    chain = m["dimensions"].get("chain", m.get("carrier", {}).get("refs", []) if m["dimensions"].get("corner") else [])
    if len(chain) == 2:  # two connectors along the board
        a, z = sorted((b.fp[r] for r in chain), key=lambda f: f["x"])
        dimx(ox, X(a["x"]), y, f"{a['x'] - b.box[0]:.2f}", oy + h)
        dimx(X(a["x"]), X(z["x"]), y, f"{z['x'] - a['x']:.2f}", Y(max(p["y"] for p in a["pads"])))
        y += 44
    count = {}
    for v in sizes:
        count[v] = count.get(v, 0) + 1
    each = " and ".join(f"{n} hole{'s' if n > 1 else ''}, {v:.2f} mm" for v, n in sorted(count.items(), reverse=True))
    if len(count) > 2:  # many sizes: a shorter form
        each = "Holes: " + ", ".join(f"{n} × {v:.2f}" for v, n in sorted(count.items(), reverse=True)) + " mm"
    under = any(b.fp[r]["side"] == "bottom" for r in m["dimensions"]["show"])
    left = 46
    s.text(left, y, (each + ". " if each else "") + ("Dashed blue: underside. " if under else "") + "Millimetres.", 17, mute, fit=W - left - 20)
    if not render(repo, m, "edge").is_file():
        s.h = y + 20
        return s
    # side elevation, heights from the render of the board's own 3D models
    im = picture(render(repo, m, "edge"))
    top_h, bot_h, prof = elevation(im, b)
    y += 34
    base = y + top_h * k + 6
    s.rect(ox, base, w, b.thickness * k, s.t["board"], "none", 0, 1)
    c = s.t["wire"]["grey"]
    for sgn, pts in prof:
        yy = base if sgn < 0 else base + b.thickness * k
        path = "".join(f"L{ox + px * k:.1f} {yy + sgn * v * k:.1f}" for px, v in pts)
        s.add(f'<path d="M{ox + pts[0][0] * k:.1f} {yy:.1f}{path}L{ox + pts[-1][0] * k:.1f} {yy:.1f}z" fill="{c}" opacity=".55"/>')
    dimy(base - top_h * k, base, ox + w + 62, f"{top_h:.1f}", ox + w)
    dimy(base, base + b.thickness * k, ox - 46, f"{b.thickness:.1f}", ox)
    y = base + (b.thickness + bot_h) * k + 34
    s.text(left, y, f"Side view. Parts reach {top_h:.1f} mm above and {bot_h:.1f} mm below the board, from the 3D models.", 17, mute)
    s.h = y + 16
    return s


def elevation(im, b):
    """Highest part above and below the board along its length, in millimetres."""
    a = im.getchannel("A").point(lambda v: 255 if v > 250 else 0)
    x0, y0, x1, y1 = a.getbbox()
    px = a.load()
    counts = {y: sum(1 for x in range(x0, x1, 3) if px[x, y]) for y in range(y0, y1)}
    full = max(counts.values())
    solid = [y for y, n in counts.items() if n > full * .97]
    t0, t1 = solid[0], solid[-1] + 1
    ex = [x for x in range(x0, x1) if px[x, (t0 + t1) // 2]]
    k = (t1 - t0) / b.thickness
    kx = (ex[-1] + 1 - ex[0]) / b.width
    k = kx if .88 < kx / k < 1.13 else k  # the length is the better measure, unless a part hangs over the edge
    prof = []
    for sgn in (-1, 1):
        pts = []
        for x in range(x0, x1, 6):
            ys = [y for y in (range(y0, t0) if sgn < 0 else range(t1, y1)) if px[x, y]]
            pts.append(((x - ex[0]) / k, ((t0 - ys[0]) if sgn < 0 else (ys[-1] + 1 - t1)) / k if ys else 0))
        prof.append((sgn, pts))
    return max(v for _, v in prof[0][1]), max(v for _, v in prof[1][1]), prof


def hero(repo, m, out: Path):
    """Both sides of the board in one picture: two renders from the same camera and light, on one plain backdrop."""
    from PIL import Image
    pics = []
    W, H = 2200, 1180
    for name, scale in zip(("hero-bottom", "hero-top"), m.get("hero_scale", (.62, .69))):  # smaller for boards that are nearly square, so the two stay apart
        c = picture(render(repo, m, name))
        c = c.crop(c.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox())
        f = min(W * scale / c.width, H * (.98 if name == "hero-top" else .9) / c.height)
        pics.append(c.resize((round(c.width * f), round(c.height * f)), Image.LANCZOS))
    ramp = Image.new("L", (1, 256))
    ramp.putdata(list(range(256)))
    im = Image.composite(Image.new("RGB", (W, H), "#D9E0E7"), Image.new("RGB", (W, H), "#FAFBFC"), ramp.resize((W, H))).convert("RGBA")
    im.alpha_composite(pics[0], (W - pics[0].width - 36, 24))
    im.alpha_composite(pics[1], (36, max(0, H - pics[1].height - 24)))
    im.convert("RGB").save(out, quality=90, optimize=True, progressive=True)


def closeup(repo, m, ref, out: Path):
    """A connector close-up on the same backdrop as the header."""
    from PIL import Image
    c = picture(render(repo, m, f"connectors/{ref}"), 0, 720)
    im = Image.new("RGBA", c.size, "#EEF1F4")
    im.alpha_composite(c)
    im.convert("RGB").save(out, quality=86, optimize=True, progressive=True)


def plain_view(repo, m, side, out: Path):
    """The straight view of one side on a light card, so a dark board stays visible in GitHub's dark mode."""
    from PIL import Image
    c = cut_out(picture(render(repo, m, side)))
    c = c.crop(c.getbbox())
    c = c.resize((1500, round(c.height * 1500 / c.width)), Image.LANCZOS)
    im = Image.new("RGBA", (1600, c.height + 100), "#EEF1F4")
    im.alpha_composite(c, (50, 50))
    im.convert("RGB").save(out, quality=88, optimize=True, progressive=True)


def to_png(svg: str, out: Path, width: float, scale=1.6):
    """Rasterise a figure that holds a render. GitHub does not show pictures inside an SVG."""
    import pymupdf
    import weasyprint
    h = float(re.search(r'height="([\d.]+)"', svg)[1])
    uri = "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()
    pdf = weasyprint.HTML(string=f"<style>@page{{size:{width}px {h}px;margin:0}}body{{margin:0}}img{{display:block;width:{width}px}}</style><img src='{uri}'>").write_pdf()
    page = pymupdf.open("pdf", pdf)[0]
    page.get_pixmap(matrix=pymupdf.Matrix(scale * 96 / 72, scale * 96 / 72)).save(out)
    from PIL import Image
    Image.open(out).convert("RGB").quantize(256, dither=0).save(out, optimize=True)


# ------------------------------------------------------------------------------------------------ README tables
def readme_blocks(m) -> dict[str, str]:
    """What the README takes from board.yml. It sits between <!-- board:name --> and <!-- /board:name -->."""
    out, pre = {}, m.get("prefix", "")
    out["module"] = picture_tag(m, f"{pre}module", True)
    out["specs"] = "\n".join(["| Parameter | Value | Source |", "| --- | --- | --- |", *(f"| {a} | {v} | {f'[{s}]({p})' if p else s} |" for a, v, s, p in m["specs"])])
    if m.get("parts"):
        rows = []
        for r, job, part, page, ds in m["parts"]:
            maker = ", ".join(x for x in (f"[Product page]({page})" if page else "", f"[{'datasheet' if page else 'Datasheet'}]({ds})" if ds else "") if x) or "No page found"
            rows.append(f"| {r} | {job} | {part} | {maker} |")
        out["parts"] = "\n".join(["| Ref | Job | Part | From the maker |", "| --- | --- | --- | --- |", *rows])
    pics = [c for c in m["connectors"] if c.get("picture") is not False]
    rows = ["| Picture | Connector | Mates with |", "| --- | --- | --- |"] if pics else ["| Connector | Mates with |", "| --- | --- |"]
    for c in m["connectors"]:
        links = c.get("links") or {}
        link = lambda key, text: f"[{text}]({links[key]})" if key in links else text
        ref = c.get("picture", c["refs"][0])
        note = f" {c['note']}." if c.get("note") else ""
        cell = (f"| <img src=\"{PICTURES}/connectors/{pre}{ref}.jpg\" alt=\"Close view of {' and '.join(c['refs'][:4])}, {c['title']}, on the board\" width=\"230\"> " if ref else "| ") if pics else ""
        sheet = f"<br><br>[Maker's datasheet]({links['datasheet']})" if "datasheet" in links else ""
        rows.append(f"{cell}| **{', '.join(c['refs'])}: {c['title']}**<br>{c['carries']}.{note}<br><br>Fitted: {link('part', c['part'])} "
                    f"| {link('mate', c['mate'])}{sheet} |")
    out["connectors"] = "\n".join(rows)
    return {pre + k: v for k, v in out.items()}


def light_and_dark(light: str, dark: str) -> str:
    """One file that follows the reader's light or dark setting. The phone figure is one, because GitHub rewrites colour
    rules on <source> for readers who set a theme, and a rule that also holds a width could then match on a desktop."""
    body = lambda s, k: re.sub(r"</?svg[^>]*>|<title.*?</title>|<desc.*?</desc>|<!--.*?-->", "", s, flags=re.S).replace("<style>", f'<g class="{k}"><style>', 1).strip() + "</g>"
    head = light[: light.index("<style>")]
    return (head + "<style>.dark{display:none}@media (prefers-color-scheme:dark){.dark{display:inline}.light{display:none}}</style>\n"
            + body(light, "light") + "\n" + body(dark, "dark") + "\n</svg>\n")


def picture_tag(m, name, phone=False) -> str:
    """A figure for light and dark pages, with a narrower drawing for phones when there is one."""
    alt = html.escape(" ".join(str((m.get("alt") or {}).get("module", f"Block diagram of {m['name']}")).split()), quote=True)
    src = lambda media, f: f'  <source media="{media}" srcset="{DIAGRAMS}/{f}.svg">'
    rows = [src("(max-width: 640px)", f"{name}-phone")] if phone else []
    width = "100%" if phone else "680"
    return "\n".join(['<p align="center">', "<picture>", *rows, src("(prefers-color-scheme: dark)", f"{name}.dark"),
                      f'  <img src="{DIAGRAMS}/{name}.svg" alt="{alt}" width="{width}">', "</picture>", "</p>"])


def fill_readme(m, text: str) -> str:
    for name, body in readme_blocks(m).items():
        text = re.sub(rf"(<!-- board:{name} -->\n).*?(\n<!-- /board:{name} -->)", lambda k: k[1] + body + k[2], text, flags=re.S)
    return text


def button(m, fonts, title, line):
    """The datasheet button at the top of the README."""
    s = Svg(430, "light", fonts)
    s.h = 64
    s.rect(0, 0, 430, 64, "#151A20", "#EFBB4B", 2, 10)
    s.rect(14, 12, 32, 40, "#EFBB4B", "none", 0, 4)
    s.text(30, 38, "PDF", 13, "#151A20", 1, "middle")
    s.text(62, 29, title, 19, "#FFFFFF", 1, fit=318)
    s.text(62, 50, line, 15, "#EFBB4B", fit=318)
    s.line([(402, 20), (402, 43)], "#FFFFFF", 3, end=True)
    s.line([(390, 48), (414, 48)], "#FFFFFF", 3)
    return s


def digest(repo: Path, *extra) -> str:
    """One hash over everything the pictures are made from. Kept with them, so a check can tell when they are stale."""
    files = set(extra) | set((repo / RENDERS).rglob("*.png"))
    for path in models(repo):
        m = yaml.safe_load(path.read_text(encoding="utf-8"))
        files |= {path, *(repo / m[k] for k in ("pinmap",) if m.get(k))}
        if not m.get("planned"):
            files.add(repo / (m["snapshot"]["file"] if m.get("snapshot") else m["pcb"]))
    h = hashlib.sha256()
    for p in sorted(files):
        h.update(p.relative_to(repo).as_posix().encode() + hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", type=Path, default=Path("."))
    ap.add_argument("--only", action="append", default=[], help="figure name; repeat for more")
    ap.add_argument("--check", action="store_true", help="compare the drawn figures with the committed ones")
    ap.add_argument("--snapshot", type=Path, help="a .kicad_pcb or .net file to keep as the snapshot that board.yml names")
    ap.add_argument("--model", type=Path, help="with --snapshot: which board.yml, when there are several")
    a = ap.parse_args(argv)
    repo = a.repo.resolve()
    if a.snapshot:
        return keep_snapshot(repo, a.model or models(repo)[0], a.snapshot)
    if a.check and no_layout_yet(repo):
        return 0
    stale, listed = [], []
    for path in models(repo):
        listed += draw_board(repo, path, a, stale)
    old = repo / PICTURES / "figures.json"
    if a.check:
        if old.is_file() and json.loads(old.read_text(encoding="utf-8")).get("inputs_sha256") != digest(repo) or (listed and not old.is_file()):
            stale.append(old)
        for p in dict.fromkeys(stale):
            print(f"out of date: {p.relative_to(repo)}. Run python3 .ci/board_figures.py")
        return 1 if stale else 0
    if not a.only and listed:
        data = dict(schema="kokeb.renders/1", tool=".ci/board_figures.py", inputs_sha256=digest(repo), images=sorted(listed, key=lambda i: i["file"]))
        old.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 0


def draw_board(repo: Path, path: Path, a, stale: list) -> list[dict]:
    """Every figure of one board. Returns the pictures for the image list."""
    m, b, table = load(repo, path)
    fonts, pre, alt = repo / m["assets"] / "fonts", m.get("prefix", ""), m.get("alt") or {}
    plain = lambda s: re.sub(r"base64,[A-Za-z0-9+/=]+|K[0-9a-f]{8}", "", s)  # font bytes differ between fonttools versions

    def write(out: Path, data: str):
        out.parent.mkdir(parents=True, exist_ok=True)
        if a.check:
            if not out.is_file() or plain(out.read_text(encoding="utf-8")) != plain(data):
                stale.append(out)
        else:
            out.write_text(data, encoding="utf-8", newline="\n")
            print(f"wrote {out.relative_to(repo)}")

    want = lambda n: not a.only or n in a.only
    module = {"module": sheet_diagram, "module-phone": sheet_phone}
    drawn = {**(module if "module" in m.get("figures", ["module"]) else {}), **({"power": power_tree} if "power" in m.get("figures", ["power"]) else {})}
    figures = [(n, lambda mode, f=f: f(m, b, mode, fonts)) for n, f in drawn.items()]
    if m.get("dimensions"):
        figures.append(("dimensions", lambda mode: fig_dimensions(m, b, repo, mode, fonts)))
    for name, draw in figures:
        if want(name):
            text = str(alt.get(name.split("-")[0], ""))
            drawn = {mode: draw(mode).save(f"{m['name']}: {name}", text if name == "module" else " ".join(text.split())) for mode in THEME}
            if name.endswith("-phone"):
                write(repo / DIAGRAMS / f"{pre}{name}.svg", light_and_dark(drawn["light"], drawn["dark"]))
                continue
            for mode, data in drawn.items():
                write(repo / DIAGRAMS / f"{pre}{name}{'.dark' if mode == 'dark' else ''}.svg", data)
    if want("contacts") and table:
        write(repo / CONTACTS.replace("contacts.csv", f"{pre}contacts.csv"), contact_table(m, table))
    if want("readme") and (repo / "README.md").is_file():
        write(repo / "README.md", fill_readme(m, (repo / "README.md").read_text(encoding="utf-8")))
    if want("button") and m.get("button"):
        s = button(m, fonts, *m["button"])
        write(repo / DIAGRAMS / f"{pre}datasheet-button.svg", s.save("Download the datasheet", " ".join(m["button"])).replace('rx="10"/>\n', 'rx="10" opacity="0"/>\n', 1))
    # pictures that need the renders. A board without a layout has none
    out, made = repo / PICTURES, []
    have = lambda *v: all(render(repo, m, x).is_file() for x in v)
    pin = m.get("pinout") or {}
    jobs = []
    if table and ("cards" in pin or "left" in pin) and ("left" not in pin or have("top")):
        jobs.append(("pinout", "png", lambda p: figure_png(fig_pinout(m, b, repo, table, fonts), "pinout", p)))
    if "carrier_titles" in pin:
        jobs.append(("carrier-pinout", "png", lambda p: figure_png(fig_carrier(m, b, repo, table, fonts), "carrier-pinout", p)))
    for fig in pin.get("tall") or []:  # large two-row connectors: {name, refs, titles, note}
        jobs.append((fig["name"], "png", lambda p, f=fig: figure_png(fig_carrier(m, b, repo, table, fonts, f["refs"], f["titles"], f["note"]), f["name"], p)))
    if have("top") and m["connectors"]:
        jobs.append(("connectors", "png", lambda p: figure_png(fig_connectors(m, b, repo, fonts), "connectors", p)))
    if have("hero-top", "hero-bottom"):
        jobs.append(("hero", "jpg", lambda p: hero(repo, m, p)))
    for side in ("top", "bottom"):
        if have(side):
            jobs.append((side, "jpg", lambda p, side=side: plain_view(repo, m, side, p)))
    for c in m["connectors"]:
        ref = c.get("picture", c["refs"][0])
        if ref and have(f"connectors/{ref}"):
            jobs.append((f"connectors/{pre}{ref}", "jpg", lambda p, ref=ref: closeup(repo, m, ref, p)))

    def figure_png(s, name, p):
        to_png(s.save(m["name"], alt.get(name, "")), p, s.w)

    group = {"top": "views", "bottom": "views"}
    for name, ext, job in jobs:
        file = f"{'' if '/' in name else pre}{name}.{ext}"
        made.append(dict(file=file, kind="drawing", revision=m["revision"], source=m.get("pcb") or m.get("snapshot", {}).get("source", MODEL)))
        if not a.check and want("closeups" if "/" in name else group.get(name, name)):
            (out / file).parent.mkdir(parents=True, exist_ok=True)
            job(out / file)
            print(f"wrote {PICTURES}/{file}")
        elif a.check and not (out / file).is_file():
            stale.append(out / file)
    return made


def models(repo: Path) -> list[Path]:
    return sorted((repo / MODEL).parent.glob("board*.yml"))


def keep_snapshot(repo: Path, path: Path, source: Path) -> int:
    """Write what a board file or a netlist says about parts, nets and outline to the file that board.yml names."""
    m = yaml.safe_load((repo / path).read_text(encoding="utf-8"))
    snap = m["snapshot"]
    b = Board(source)
    if source.suffix == ".kicad_pcb":
        name_contacts(b, source.parent, {r for c in m["connectors"] for r in c["refs"]})
    out = repo / snap["file"]
    out.write_text(b.snapshot(dict(source=snap["source"], ref=snap["ref"], commit=snap["commit"], source_sha256=hashlib.sha256(source.read_bytes()).hexdigest())),
                   encoding="utf-8", newline="\n")
    print(f"wrote {snap['file']}: {len(b.fp)} parts, {len(b.nets)} nets")
    return 0


def name_contacts(b: Board, folder: Path, refs: set[str]) -> None:
    """Contact names from the schematic beside the board, for connectors whose pads do not carry them."""
    refs = {r for r in refs if r in b.fp}
    for ref, names in contact_names(folder, refs).items():
        for p in b.fp[ref]["pads"]:
            p["fun"] = names.get(p["num"], "") or p["fun"]


def no_layout_yet(repo: Path) -> bool:
    """A new board has no facts file yet, or one that still describes the template."""
    if models(repo) and not any("{{" in p.read_text(encoding="utf-8") for p in models(repo)):
        return False
    print("docs/model/board.yml is not filled in yet, so there are no figures or datasheet to check")
    return True


def load(repo: Path, path: Path | None = None):
    """The model, the board and its contact table, checked against each other."""
    global RENDERS
    if (repo / "docs/assets/renders/renders.json").is_file():
        RENDERS = "docs/assets/renders"
    path = path or models(repo)[0]
    m = yaml.safe_load(path.read_text(encoding="utf-8"))
    if m.get("schema") != SCHEMA:
        raise SystemExit(f"{path.name}: schema must be {SCHEMA}")
    m.setdefault("connectors", [])
    if m.get("planned"):
        return m, Board(None), {}
    if m.get("snapshot"):
        b = Board(repo / m["snapshot"]["file"])
    else:
        b = Board(repo / m["pcb"])
        name_contacts(b, (repo / m["pcb"]).parent, {r for c in m["connectors"] for r in c["refs"]})
    for c in m["connectors"]:
        for ref in c["refs"]:
            if ref not in b.fp:
                raise SystemExit(f"wrong: connector {ref} is not on the board")
    KIND_LABEL.update({**KINDS_NAMED, **((m.get("contacts") or {}).get("labels") or {})})  # a board may name a kind after what it has
    bad = verify(m, b)
    if bad:
        raise SystemExit("\n".join("wrong: " + x for x in bad))
    return m, b, contacts(m, b, repo)


if __name__ == "__main__":
    sys.exit(main())
