#!/usr/bin/env python3
"""Write a Python script that recreates an .odp from nothing but odp_kit calls: its masters (template), slides,
shapes, text runs, tables, charts and pictures (copied to assets/), to read and edit. Lossy by design: what the kit
cannot express is listed in the script header and as `# not reproduced:` comments.

Usage: python3 odp_decompile.py deck.odp -o build_from_scratch.py
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "shared"))
import odp_kit as kit  # noqa: E402
from odf_chart import read_chart  # noqa: E402
from odf_core import get, q, style_props, to_cm, xp  # noqa: E402

GEOMETRY = {v: k for k, v in kit._GEOMETRY.items()}
ALIGN = {"start": "l", "left": "l", "center": "c", "end": "r", "right": "r"}


def hexc(v):
    return v.lstrip("#").upper() if v and v.startswith("#") else None


def pt(v, default):
    return float(v[:-2]) if v and v.endswith("pt") else default


def cmv(v, default=0.0):
    try:
        return round(to_cm(v), 3)
    except ValueError, TypeError:
        return default


class Writer:
    def __init__(self, prs, out):
        self.prs, self.pkg = prs, prs.pkg
        self.out, self.assets = Path(out), Path(out).parent / "assets"
        self.lines, self.lost = [], set()

    def props(self, node, kind):
        return style_props(self.pkg, get(node, "draw:style-name") or get(node, "table:style-name"), kind)

    def runs(self, p):
        pstyle = get(p, "text:style-name")
        pp, tp = style_props(self.pkg, pstyle, "paragraph"), style_props(self.pkg, pstyle, "text")
        align = ALIGN.get(pp.get("text-align", "start"), "l")

        def run(text, sprops):
            t = {**tp, **sprops}
            return (text, pt(t.get("font-size"), 18.0), t.get("font-weight") == "bold", hexc(t.get("color")), align)

        out = []
        if p.text:
            out.append(run(p.text, {}))
        for child in p:
            if child.tag == q("text:span"):
                out.append(run(kit.para_text(child), style_props(self.pkg, get(child, "text:style-name"), "text")))
            elif child.tag == q("text:line-break"):
                out.append(run("\n", {}))
            elif child.tag == q("text:s"):
                out.append(run(" " * int(get(child, "text:c", "1")), {}))
            if child.tail:
                out.append(run(child.tail, {}))
        merged = []
        for r in out:  # adjacent runs with the same look are one run
            if merged and merged[-1][1:] == r[1:]:
                merged[-1] = (merged[-1][0] + r[0], *r[1:])
            else:
                merged.append(r)
        return merged or [("", 18.0, False, None, align)]

    def paras(self, shape):
        return [self.runs(p) for p in kit._own_paras(shape)]

    def emit(self, line):
        self.lines.append(line)

    def geom(self, node):
        return tuple(cmv(get(node, f"svg:{k}")) for k in ("x", "y", "width", "height"))

    def box(self, node):
        g = self.props(node, "graphic")
        geo = xp(node, "draw:enhanced-geometry")
        shape = GEOMETRY.get(get(geo[0], "draw:type"), "rect") if geo else "rect"
        if geo and get(geo[0], "draw:type") not in GEOMETRY:
            self.lost.add(f"geometry {get(geo[0], 'draw:type')!r} drawn as a rectangle")
        fill = hexc(g.get("fill-color")) if g.get("fill") != "none" else None
        line = hexc(g.get("stroke-color")) if g.get("stroke") not in (None, "none") else None
        anchor = {"middle": "ctr", "top": "t", "bottom": "b"}.get(g.get("textarea-vertical-align", "top"), "t")
        ins = tuple(cmv(g.get(f"padding-{s}"), 0.0) for s in ("left", "top", "right", "bottom"))
        radius = (
            round(int(get(geo[0], "draw:modifiers")) / 21600, 3)
            if geo and shape == "round" and get(geo[0], "draw:modifiers")
            else 0.08
        )
        w = round(cmv(g.get("stroke-width"), 0.035) * 72 / 2.54, 2)
        x, y, ww, hh = self.geom(node)
        args = f"fill={fill!r}, line={line!r}, line_w={w}, dash={g.get('stroke') == 'dash'}, shape={shape!r}, radius={radius}, anchor={anchor!r}, ins={ins!r}"
        self.emit(f"last = box(s, {x}, {y}, {ww}, {hh}, {self.paras(node)!r}, {args})")

    def points(self, node):
        x, y, w, h = self.geom(node)
        vb = [float(v) for v in get(node, "svg:viewBox").split()]
        pts = []
        for pair in get(node, "draw:points").split():
            px, py = (float(v) for v in pair.split(","))
            pts.append((round(x + px / vb[2] * w, 3), round(y + py / vb[3] * h, 3)))
        return pts

    def shape(self, node, depth=0):
        tag = node.tag.split("}")[1]
        if tag == "g":
            self.lost.add("groups are flattened")
            for child in node:
                if child.tag in kit.SHAPES:
                    self.shape(child, depth + 1)
        elif tag == "custom-shape" or tag in ("rect", "ellipse"):
            self.box(node)
        elif tag == "polygon":
            g = self.props(node, "graphic")
            fill = hexc(g.get("fill-color")) or "surface"
            self.emit(
                f"last = poly(s, {self.points(node)!r}, fill={fill!r}, line={hexc(g.get('stroke-color')) if g.get('stroke') != 'none' else None!r})"
            )
        elif tag == "polyline":
            g = self.props(node, "graphic")
            w = round(cmv(g.get("stroke-width"), 0.08) * 72 / 2.54, 2)
            self.emit(
                f"last = curve(s, {self.points(node)!r}, color={hexc(g.get('stroke-color')) or 'muted'!r}, w={w}, dash={g.get('stroke') == 'dash'})"
            )
        elif tag == "line":
            g = self.props(node, "graphic")
            c = [cmv(get(node, f"svg:{k}")) for k in ("x1", "y1", "x2", "y2")]
            w = round(cmv(g.get("stroke-width"), 0.05) * 72 / 2.54, 2)
            self.emit(
                f"last = arrow(s, {c[0]}, {c[1]}, {c[2]}, {c[3]}, color={hexc(g.get('stroke-color')) or 'muted'!r}, w={w}, dash={g.get('stroke') == 'dash'}, head={'marker-end' in g})"
            )
        elif tag == "frame":
            self.frame(node)
        else:
            self.lost.add(f"{tag} shapes")
            self.emit(f"# not reproduced: {tag}")

    def frame(self, node):
        x, y, w, h = self.geom(node)
        if (ch := read_chart(self.pkg, node)) is not None:
            kind, cats, series = ch
            self.emit(f"last = chart(s, {x}, {y}, {w}, {h}, {kind!r}, {cats!r}, {series!r}, labels=True)")
            self.lost.add("chart colours, axes and fonts are reset to the kit's defaults")
        elif tbl := xp(node, "table:table"):
            self.table(node, tbl[0], x, y)
        elif img := xp(node, "draw:image"):
            href = get(img[0], "xlink:href")
            if not self.pkg.has(href):
                self.emit(f"# not reproduced: image {href!r}")  # repr: a line break must not end the comment
                return
            self.assets.mkdir(exist_ok=True)
            dest = self.assets / Path(href).name
            dest.write_bytes(self.pkg.read(href))
            self.emit(f"last = picture(s, HERE / 'assets' / {dest.name!r}, {x}, {y}, {w}, {h})")
        else:
            self.lost.add("text frames and OLE objects")
            self.emit("# not reproduced: frame")

    def table(self, node, tbl, x, y):
        widths = [
            cmv(
                get(c, "table:style-name")
                and style_props(self.pkg, get(c, "table:style-name"), "table-column").get("column-width")
            )
            for c in xp(tbl, "table:table-column")
        ]
        rows = xp(tbl, "table:table-row")
        texts = [
            [
                "\n".join(kit.para_text(p) for p in xp(c, ".//text:p"))
                for c in xp(r, "table:table-cell | table:covered-table-cell")
            ]
            for r in rows
        ]
        rh = (
            cmv(style_props(self.pkg, get(rows[0], "table:style-name"), "table-row").get("row-height"), 0.65)
            if rows
            else 0.65
        )
        self.emit(f"last = t = table(s, {texts!r}, {x}, {y}, {widths!r}, row_h={rh}, header=False, zebra=False)")
        for r, row in enumerate(rows):
            for c, cell in enumerate(xp(row, "table:table-cell")):
                cp = style_props(self.pkg, get(cell, "table:style-name"), "table-cell")
                run = self.runs(xp(cell, "text:p")[0])[0] if xp(cell, "text:p") else ("", 10.0, False, None, "l")
                fill = hexc(cp.get("background-color")) or "FFFFFF"
                self.emit(
                    f"style_cell(cell(t, {r}, {c}), {texts[r][c]!r}, fill={fill!r}, color={run[3]!r}, bold={run[2]}, size={run[1]}, align={run[4]!r})"
                )
                if span := get(cell, "table:number-rows-spanned"):
                    self.emit(
                        f"merge_label(t, {c}, {r}, {r + int(span) - 1}, {texts[r][c]!r}, fill={fill!r}, vertical=False)"
                    )
        if any(get(c, "table:number-columns-spanned") for c in xp(tbl, ".//table:table-cell")):
            self.lost.add("column spans of tables")

    def slide(self, i, slide):
        layout = next(
            (get(m, "style:display-name") or get(m, "style:name"))
            for m in xp(self.pkg.styles, "office:master-styles/style:master-page")
            if get(m, "style:name") == get(slide, "draw:master-page-name")
        )
        ph = {
            c: kit.shape_text(f)
            for c in ("title", "subtitle")
            for f in xp(slide, f'draw:frame[@presentation:class="{c}"]')
        }
        self.emit(f"\n# --- slide {i} ---")
        self.emit(
            f"s = new_slide(prs, layout_named(prs, {layout!r}), title={ph.get('title')!r}, subtitle={ph.get('subtitle')!r})"
        )
        for f in xp(slide, 'draw:frame[@presentation:class="outline"]'):
            self.emit(f"set_paras(placeholder(s, 'outline'), {[kit.para_text(p) for p in kit._own_paras(f)]!r})")
        self.emit("S.append(s)")
        for shape in slide:
            if shape.tag in kit.SHAPES and not xp(shape, "@presentation:class"):
                n = len(self.lines)
                self.shape(shape)
                if len(self.lines) > n and (t := kit.link_target(self.prs, shape)) is not None:
                    self.emit(f"links.append((last, {self.prs.slides.index(t)}))")
        if notes := kit.get_notes(slide):
            self.emit(f"set_notes(s, {notes!r})")

    def run(self, source):
        for i, slide in enumerate(self.prs.slides, 1):
            self.slide(i, slide)
        head = [
            f'"""Recreates {source.name} from nothing but odp_kit calls (written by odp_decompile.py): edit freely.',
            "",
            # document text (geometry names) must not close the docstring
            "Not reproduced: " + ("; ".join(sorted(self.lost)).replace('"""', "'''") if self.lost else "nothing known"),
            '"""',
            "",
            "import os",
            "import sys",
            "from pathlib import Path",
            "",
            "HERE = Path(__file__).resolve().parent",
            'sys.path.insert(0, os.environ.get("ODP_KIT", str(HERE.parents[2] / ".agents/skills/odp/scripts")))',
            "",
            "from odp_kit import *  # noqa: E402",
            "",
            f'prs = template(HERE / "{source.name}")  # masters, styles and size of the source, no slides',
            "S, links = [], []",
        ]
        tail = [
            "",
            "for el, n in links:",
            "    link_to(el, S[n])",
            'out = HERE / "out" / f"{HERE.name}.odp"',
            "out.parent.mkdir(exist_ok=True)",
            "prs.save(out)",
            'print(f"built {out} ({len(prs.slides)} slides)")',
        ]
        self.out.write_text("\n".join(head + self.lines + tail) + "\n", encoding="utf-8")


def decompile(path, out):
    path = Path(path)
    Writer(kit.open_deck(path), out).run(path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("deck")
    ap.add_argument("-o", "--out", required=True)
    args = ap.parse_args(argv)
    decompile(args.deck, args.out)
    print(f"decompiled: {args.out}")


if __name__ == "__main__":
    main()
