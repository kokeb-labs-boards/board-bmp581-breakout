#!/usr/bin/env python3
"""Write the product datasheet PDF of a board.

    python3 .ci/board_datasheet.py              # docs/datasheet/datasheet.md + datasheet.yml + board.yml -> the PDF
    python3 .ci/board_datasheet.py --pages out  # also save every page as a PNG

The text is in docs/datasheet/datasheet.md. Tables, connector cards and figures come from docs/model/board.yml and the
figures that .ci/board_figures.py drew, so the PDF and the README show the same facts. A page that is too full stops the
build. Needs PyYAML, Pillow, Markdown, WeasyPrint and PyMuPDF; no browser.

Part of the Kokeb Labs board template. Change it there first, then copy it here.
"""
from __future__ import annotations
import argparse, html, re, sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import board_figures as bf

HERE = "docs/datasheet"
TBD = '<span class="tbd">TBD</span>'
SEP = "&nbsp;&nbsp;&nbsp;/&nbsp;&nbsp;&nbsp;"
e = lambda s: html.escape(str(s))

CSS = """
@font-face{font-family:Plex;font-weight:400;src:url("FONTS/IBMPlexSans-Regular.ttf")}
@font-face{font-family:Plex;font-weight:600;src:url("FONTS/IBMPlexSans-SemiBold.ttf")}
@font-face{font-family:PlexMono;font-weight:400;src:url("FONTS/IBMPlexMono-Regular.ttf")}
@font-face{font-family:PlexMono;font-weight:600;src:url("FONTS/IBMPlexMono-SemiBold.ttf")}
@page{size:A4;margin:25mm 15mm 17mm;
  @top-left{content:"";width:100%;border-bottom:1.3pt solid #151a20;margin-bottom:4.4mm;background:url("LOCKUP-LIGHT") no-repeat left 0 bottom 2.4mm/auto 8.2mm}
  @top-right{content:string(running);font:600 6.8pt PlexMono;letter-spacing:.06em;color:#a26605;white-space:nowrap;border-bottom:1.3pt solid #151a20;margin-bottom:4.4mm;vertical-align:bottom;padding-bottom:2.6mm}
  @bottom-left{content:"FOOT";font:400 6.8pt PlexMono;letter-spacing:.06em;color:#48586a;width:100%;border-top:.8pt solid #d5dade;margin-bottom:5mm;white-space:pre}
  @bottom-right{content:counter(page,decimal-leading-zero);font:600 8pt PlexMono;color:#151a20;border-top:.8pt solid #d5dade;margin-bottom:5mm}}
@page cover{margin:0;background:#0b0b0c;@top-left{content:none;border:0;background:none}@top-right{content:none;border:0}@bottom-left{content:none;border:0}@bottom-right{content:none;border:0}}
*{box-sizing:border-box}
body{margin:0;font-family:Plex,sans-serif;color:#151a20;font-size:8.6pt;line-height:1.38}
.page{break-before:page}
.run{string-set:running content();height:0;overflow:hidden;font-size:0;line-height:0}
.gold{width:17mm;height:3pt;background:#efbb4b;margin-top:-1.7mm}
h1{font-size:23pt;line-height:1.1;margin:5mm 0 1.6mm;font-weight:600;letter-spacing:-.01em}
.lede{font-size:9.6pt;color:#48586a;margin:0 0 3mm;max-width:172mm}
h2{font-size:10.6pt;font-weight:600;margin:4.4mm 0 1.8mm;padding-left:2.6mm;border-left:2.4pt solid #efbb4b;line-height:1.15}
p{margin:0 0 1.6mm}
a{color:#006862;text-decoration:none}
sup.ref{font-family:PlexMono;font-size:5.6pt;color:#a26605;vertical-align:.45em;line-height:0;font-weight:600}
.tbd{font-family:PlexMono;font-weight:600;font-size:7pt;color:#a64b20;background:#fbeee6;border-radius:2px;padding:0 1.2mm}
table{width:100%;border-collapse:collapse;font-size:7.9pt;margin:0 0 1mm}
thead th{background:#151a20;color:#fff;text-align:left;font-weight:600;padding:1.5mm 2mm;font-size:7.4pt}
td{padding:1.35mm 2mm;border-bottom:.6pt solid #e3e8eb;vertical-align:top}
tbody tr:nth-child(even) td{background:#f7f8f9}
td:first-child{font-weight:600}
td.nw{white-space:nowrap}
table.num td:nth-child(n+2):nth-child(-n+5){font-family:PlexMono;font-size:7.5pt;text-align:right;width:17mm}
table.num th:nth-child(n+2):nth-child(-n+5){text-align:right}
table.num td:nth-child(6),table.num th:nth-child(6){width:24mm;text-align:right}
.features{display:grid;grid-template-columns:1fr 1fr;gap:2.2mm 6mm}
.columns{display:grid;grid-template-columns:1fr 1fr;gap:2.4mm 6mm;margin-top:4mm}
.features>p,.columns>p{border-top:.8pt solid #e3e8eb;padding-top:1.5mm;margin:0;color:#48586a;font-size:8pt}
.features strong,.columns strong{display:block;color:#151a20;font-size:8.8pt;margin-bottom:.4mm}
.note{background:#fbf4ef;border-left:3pt solid #a64b20;border-radius:2px;padding:2.2mm 3.2mm;margin:3.4mm 0 1mm}
.note b{font-size:8.8pt;display:block;margin-bottom:.6mm}
.note p{margin:0;color:#3c4a59;font-size:8pt}
figure{margin:1mm 0 2mm;text-align:center}
figure img{max-width:100%}
.card{border:.8pt solid #d5dade;border-radius:4px;overflow:hidden;break-inside:avoid;margin-bottom:2.1mm;display:flex;height:29.4mm}
.card img{display:block;width:39mm;height:29.4mm;object-fit:cover;flex:none}
.card div{padding:2mm 4mm}
.card h3{font-size:9.4pt;margin:0 0 .6mm;font-weight:600}
.card p{margin:0 0 .5mm;font-size:7.7pt;color:#3c4a59}
.card span{color:#48586a;display:inline-block;width:13mm}
.sources{margin:0;padding-left:6mm;font-size:8pt;color:#3c4a59}
.sources li{margin-bottom:1.2mm}
.fine{font-size:7.5pt;color:#48586a;margin-top:5mm}
.cover{page:cover;position:relative;width:210mm;height:297mm;color:#fff;overflow:hidden;
  background:radial-gradient(ellipse 120mm 62mm at 105mm 150mm,#5d656e 0%,#30353b 45%,#131416 85%,#0b0b0c 100%)}
.cover .logo{position:absolute;left:13mm;top:12.7mm;width:59mm}
.cover .title{position:absolute;left:17mm;top:42mm}
.cover h1{font-size:40pt;margin:0;letter-spacing:.01em;color:#fff}
.cover .title p{font-size:13pt;color:#d5d8d6;margin:2.5mm 0 0}
.cover .hero{position:absolute;left:10mm;top:94mm;width:190mm}
.cover .tag{position:absolute;left:17mm;top:216mm;font:600 8.8pt PlexMono;color:#daad58;letter-spacing:.06em}
.cover .claim{position:absolute;left:17mm;top:225mm;font-size:11.4pt;margin:0;width:176mm}
.cover nav{position:absolute;left:17mm;right:17mm;top:243mm;line-height:1.75}
.cover nav a{font-weight:600;font-size:7.8pt;color:#daad58;margin-right:4mm;white-space:nowrap}
.cover nav b{font-family:PlexMono;color:#fff;margin-right:.8mm}
.cover .foot{position:absolute;left:17mm;right:17mm;top:272mm;border-top:.8pt solid #424d56;padding-top:4mm;font:600 7.4pt PlexMono;color:#d5d8d6;letter-spacing:.05em}
.cover .foot span+span{float:right}
"""


class Doc:
    def __init__(self, repo: Path, config: Path):
        self.repo, self.config = repo, config
        self.d = yaml.safe_load(config.read_text(encoding="utf-8"))
        self.m, self.b, self.table = bf.load(repo, repo / self.d.get("model", bf.MODEL))
        self.text = repo / HERE / self.d.get("text", "datasheet.md")
        self.cited: list[str] = []

    def cite(self, keys: str) -> str:
        out = []
        for k in keys.split(","):
            k = k.strip()
            if k not in self.d["sources"]:
                raise SystemExit(f"datasheet.md cites {k}, which datasheet.yml does not list")
            if k not in self.cited:
                self.cited.append(k)
            out.append(str(self.cited.index(k) + 1))
        return f'<sup class="ref">[{",".join(out)}]</sup>'

    # ---- blocks made from board.yml
    def specs(self):
        rows = "".join(f"<tr><td>{e(a)}</td><td>{e(v)}</td></tr>" for a, v, *_ in self.m["specs"])
        return f'<table><tbody>{rows}</tbody></table>'

    def parts(self):
        a = lambda url, text: f'<a href="{e(url)}">{e(text)}</a>' if url else e(text)
        rows = "".join(f'<tr><td>{r}</td><td>{e(job)}</td><td>{a(page, part)}</td><td>{a(ds, "Datasheet") if ds else ""}</td></tr>'
                       for r, job, part, page, ds in self.m["parts"])
        return f"<table><thead><tr><th>Ref</th><th>Job</th><th>Part</th><th>From the maker</th></tr></thead><tbody>{rows}</tbody></table>"

    def cards(self, refs=""):
        """Connector cards, all of them or those named: {{connector-cards J1 J2}}."""
        out, pre = [], self.m.get("prefix", "")
        for c in self.m["connectors"]:
            if refs and not set(refs.split()) & set(c["refs"]):
                continue
            pic = self.repo / bf.PICTURES / "connectors" / f"{pre}{c.get('picture', c['refs'][0])}.jpg"
            links = c.get("links") or {}
            link = lambda key, text: f'<a href="{e(links[key])}">{e(text)}</a>' if key in links else e(text)
            note = f"<p>{e(c['note'])}.</p>" if c.get("note") else ""
            image = f'<img src="{pic.as_uri()}" alt="">' if pic.is_file() else ""
            details = f'<p><span>Details</span>{link("datasheet", "maker’s datasheet or drawing")}</p>' if "datasheet" in links else ""
            out.append(f'<div class="card">{image}<div><h3>{e(", ".join(c["refs"]))}: {e(c["title"])}</h3>'
                       f'<p>{e(c["carries"])}.</p>{note}<p><span>Fitted</span>{link("part", c["part"])}</p><p><span>Mates</span>{link("mate", c["mate"])}</p>'
                       f'{details}</div></div>')
        return f'<div class="cards">{"".join(out)}</div>'

    def figure(self, name, width=0):
        name = self.m.get("prefix", "") + name
        for p, w in ((self.repo / bf.DIAGRAMS / f"{name}.svg", 158), (self.repo / bf.PICTURES / f"{name}.png", 176)):
            if p.is_file():
                w = {"module": 154, "power": 168, "pinout": 158, "carrier-pinout": 180, "connectors": 166, "dimensions": 168}.get(name.removeprefix(self.m.get("prefix", "")), w)
                if name.endswith("module"):
                    w = 172
                w = width or w
                return f'<figure><img src="{p.as_uri()}" style="width:{w}mm" alt="{e(self.m.get("alt", {}).get(name, name))}"></figure>'
        raise SystemExit(f"figure {name} is missing. Run python3 .ci/board_figures.py")

    def sources(self):
        return '<ol class="sources">' + "".join(f"<li>{e(self.d['sources'][k])}</li>" for k in self.cited) + "</ol>"

    # ---- text
    def body(self, text: str) -> str:
        import markdown

        def note(m):
            return f'<div class="note" markdown="1"><b>{e(m[1])}</b>\n\n{m[2].strip()}\n\n</div>\n'
        text = re.sub(r"^!!! (.+)\n((?:.+\n?)+)", note, text, flags=re.M)
        text = re.sub(r"^::: (\w+)\n(.*?)^:::$", r'<div class="\1" markdown="1">\n\n\2\n</div>', text, flags=re.S | re.M)
        out = markdown.markdown(text, extensions=["tables", "md_in_html"])
        out = re.sub(r"<table>\s*<thead>\s*<tr>\s*<th>Parameter</th>\s*<th>Min</th>", '<table class="num"><thead><tr><th>Parameter</th><th>Min</th>', out)
        blocks = {"specs": self.specs, "parts": self.parts, "connector-cards": self.cards, "sources": self.sources}
        out = re.sub(r"\[src:([\w, -]+)\]", lambda m: self.cite(m[1]), out)
        out = re.sub(r"\bTBD\b", TBD, out)
        out = re.sub(r"<td>(\d+ \w+ \d{4})</td>", r'<td class="nw">\1</td>', out)
        out = re.sub(r"(?:<p>)?\{\{figure:([\w-]+)(?: (\d+))?\}\}(?:</p>)?", lambda m: self.figure(m[1], int(m[2] or 0)), out)  # a number: width in mm
        out = re.sub(r"(?:<p>)?\{\{([\w-]+)(?: ([\w ]+))?\}\}(?:</p>)?", lambda m: blocks[m[1]](m[2]) if m[2] else blocks[m[1]](), out)
        return out

    def render(self) -> tuple[bytes, list[str]]:
        m, d = self.m, self.d
        text = re.sub(r"<!--.*?-->", "", self.text.read_text(encoding="utf-8"), flags=re.S)
        pages = []
        for part in re.split(r"^# ", text, flags=re.M)[1:]:
            head, _, rest = part.partition("\n")
            title, short, lede = (x.strip() for x in head.split("|", 2))
            pages.append((title, short, lede, self.body(rest)))
        assets = self.repo / m["assets"]
        index = "".join(f'<a href="#p{i + 2}"><b>{i + 2:02d}</b>{e(p[1])}</a> ' for i, p in enumerate(pages))
        status = f'{d["status"]} product data'.upper()
        hero = f'<img class="hero" src="{(self.repo / d["picture"]).as_uri()}" alt="" style="{e(d.get("picture_style", ""))}">' if d.get("picture") else ""
        number = f'{m["doc"]}{SEP}' if m.get("doc") else ""
        out = (f'<section class="cover" id="p1"><img class="logo" src="{(assets / "lockup-dark.svg").as_uri()}" alt="Kokeb Labs">'
               f'<div class="title"><h1>{e(m["name"])}</h1><p>{e(m["subtitle"])}</p></div>'
               f'{hero}'
               f'<div class="tag">{e(d["tagline"])}</div><p class="claim">{e(d["claim"])}</p><nav>{index}</nav>'
               f'<div class="foot"><span>PRODUCT DATASHEET{SEP}{status}{SEP}BOARD REVISION {m["revision"]}</span><span>{number}{d["edition"]}</span></div></section>')
        for i, (title, short, lede, body) in enumerate(pages):
            out += (f'<section class="page" id="p{i + 2}"><div class="run">{e(m["name"])}   /   {i + 2:02d}   {e(short.upper())}</div><div class="gold"></div>'
                    f"<h1>{e(title)}</h1><p class='lede'>{e(lede)}</p>{body}</section>")
        out += f'<p class="fine">© 2026 Kokeb Labs. Product names belong to their owners. This document describes a design and is not an offer.</p>'
        foot = f'{m["doc"] + "   /   " if m.get("doc") else m["name"].upper() + "   /   "}EDITION {d["edition"]}   /   {status}   /   {d["date"].upper()}'
        css = (CSS.replace("FONTS", (assets / "fonts").as_uri()).replace("LOCKUP-LIGHT", (assets / "lockup-light.svg").as_uri()).replace("FOOT", foot))
        import weasyprint
        doc = weasyprint.HTML(string=f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{e(m["name"])} product datasheet</title>'
                                     f"<style>{css}</style></head><body>{out}</body></html>", base_url=str(self.repo)).render()
        if len(doc.pages) != len(pages) + 1:
            at = {}
            for n, p in enumerate(doc.pages):
                for a in p.anchors:
                    at.setdefault(a, n + 1)
            over = [pages[i][0] for i in range(len(pages)) if at.get(f"p{i + 3}", len(doc.pages) + 1) - at[f"p{i + 2}"] > 1]
            raise SystemExit(f"too much for one page: {', '.join(over)}")
        return doc.write_pdf(), [m["name"], *(p[0] for p in pages)]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", type=Path, default=Path("."))
    ap.add_argument("--pages", type=Path, help="folder for a PNG of every page")
    ap.add_argument("--check", action="store_true", help="only tell whether the committed PDF is up to date")
    a = ap.parse_args(argv)
    if a.check and bf.no_layout_yet(a.repo.resolve()):
        return 0
    repo = a.repo.resolve()
    return max((make(repo, c, a) for c in sorted((repo / HERE).glob("datasheet*.yml"))), default=0)


def make(repo: Path, config: Path, a) -> int:
    """One datasheet. A repository with several boards has a datasheet-<name>.yml for each."""
    doc = Doc(repo, config)
    d, m = doc.d, doc.m
    inputs = bf.digest(repo, doc.text, config, *repo.glob(bf.DIAGRAMS + "/*.svg"))
    out = repo / d["output"]
    if a.check:
        if out.is_file() and inputs.encode() in out.read_bytes():
            return 0
        print(f"out of date: {d['output']}. Run python3 .ci/board_datasheet.py")
        return 1
    import pymupdf
    raw, titles = doc.render()
    pdf = pymupdf.open("pdf", raw)
    pdf.set_toc([[1, t, i + 1] for i, t in enumerate(titles)])
    subject = ", ".join(x for x in (m.get("doc"), f"edition {d['edition']}", d["status"].lower(), f"board revision {m['revision']}") if x)
    pdf.set_metadata(dict(title=f"{m['name']} product datasheet", author="Kokeb Labs", subject=subject))
    out.write_bytes(pdf.tobytes(garbage=4, deflate=True, no_new_id=True) + f"\n% inputs {inputs}\n".encode())
    if a.pages:
        a.pages.mkdir(parents=True, exist_ok=True)
        for i, p in enumerate(pdf):
            p.get_pixmap(dpi=110).save(a.pages / f"{m.get('prefix', '')}page-{i + 1:02d}.png")
    print(f"wrote {d['output']}: {len(pdf)} pages, {out.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
