#!/usr/bin/env python3
"""Write a Python script that recreates an .odt from nothing but odt_kit calls: its styles and page layout (template),
then every block in order (headings, paragraphs with their runs, lists, tables, captions, images copied to assets/,
table of contents, page breaks, bookmarks, header and footer). Lossy by design: what the kit cannot express is listed
in the script header.

Usage: python3 odt_decompile.py doc.odt -o build_from_scratch.py
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "shared"))
import odt_kit as kit  # noqa: E402
from odf_core import docstring_text, get, q, style_props, to_cm, xp  # noqa: E402


class Writer:
    def __init__(self, doc, out):
        self.doc, self.pkg = doc, doc.pkg
        self.out, self.assets = Path(out), Path(out).parent / "assets"
        self.lines, self.lost = [], set()

    def emit(self, line):
        self.lines.append(line)

    def run(self, text, node):
        fmt = {}
        tp = style_props(self.pkg, get(node, "text:style-name"), "text") if node is not None else {}
        if tp.get("font-weight") == "bold":
            fmt["bold"] = True
        if tp.get("font-style") == "italic":
            fmt["italic"] = True
        if tp.get("color"):
            fmt["color"] = tp["color"].lstrip("#").upper()
        if tp.get("font-size", "").endswith("pt"):
            fmt["size"] = float(tp["font-size"][:-2])
        if node is not None and node.tag == q("text:a") and not get(node, "xlink:href", "").startswith("#"):
            fmt["href"] = get(node, "xlink:href")
        return (text, fmt) if fmt else text

    def runs(self, p):
        out = [self.run(p.text, None)] if p.text else []
        for child in p:
            if child.tag in (q("text:span"), q("text:a")):
                out.append(self.run(kit.text_of(child), child))
            elif child.tag in (q("text:s"), q("text:tab"), q("text:line-break")):
                out.append(" " * int(get(child, "text:c", "1")) if child.tag == q("text:s") else "\n")
            elif child.tag in (q("text:bookmark-start"), q("text:bookmark-end"), q("text:bookmark")):
                pass
            else:
                self.lost.add(f"{child.tag.split('}')[1]} inside paragraphs (kept as its cached text or dropped)")
                if child.tag in (q("text:bookmark-ref"), q("text:sequence")) or child.text:
                    out.append("".join(child.itertext()))
            if child.tail:
                out.append(child.tail)
        merged = []  # adjacent plain strings are one run
        for r in out:
            if merged and isinstance(r, str) and isinstance(merged[-1], str):
                merged[-1] += r
            else:
                merged.append(r)
        return merged[0] if len(merged) == 1 and isinstance(merged[0], str) else merged

    def paragraph(self, p):
        style = kit.style_of(p)
        pp = style_props(self.pkg, get(p, "text:style-name"), "paragraph")
        if pp.get("break-before") == "page" and not kit.text_of(p).strip():
            self.emit("last = page_break(doc)")
        elif seq := xp(p, "text:sequence"):
            label = get(seq[0], "text:name")
            text = (seq[0].tail or "").lstrip(": ")
            self.emit(f"last = add_caption(last, {label!r}, {text!r})")
        elif p.tag == q("text:h"):
            self.emit(f"last = append_heading(doc, {self.runs(p)!r}, {kit.heading_level(p)})")
        else:
            self.emit(f"last = append_paragraph(doc, {self.runs(p)!r}, {style!r})")
        for name in xp(p, "text:bookmark-start/@text:name | text:bookmark/@text:name"):
            self.emit(f"add_bookmark(doc, last, {name!r})")

    def table(self, t):
        rows = kit.row_texts(t)
        widths = [
            round(
                to_cm(style_props(self.pkg, get(c, "table:style-name"), "table-column").get("column-width", "1cm")), 3
            )
            for c in xp(t, "table:table-column")
        ]
        header = bool(xp(t, "table:table-header-rows"))
        self.emit(f"last = add_table(doc, {rows!r}, header={header}, widths={widths!r})")
        if any(
            get(c, "table:number-rows-spanned") or get(c, "table:number-columns-spanned")
            for c in xp(t, ".//table:table-cell")
        ):
            self.lost.add("merged table cells")

    def block(self, el):
        tag = el.tag.split("}")[1]
        if tag in ("p", "h"):
            if xp(el, "draw:frame[draw:image]"):
                self.image(el)
            else:
                self.paragraph(el)
        elif tag == "list":
            items = [self.runs(p) for p in xp(el, ".//text:p")]
            self.emit(
                f"last = append_list(doc, {items!r}, {kit.style_of(xp(el, './/text:p')[0]) if xp(el, './/text:p') else 'List Bullet'!r})"
            )
        elif tag == "table":
            self.table(el)
        elif tag == "table-of-content":
            levels = int(get(xp(el, "text:table-of-content-source")[0], "text:outline-level", "3"))
            self.emit(f"last = add_toc(doc, last, {levels})")
        elif tag in ("sequence-decls", "tracked-changes"):
            pass
        else:
            self.lost.add(f"{tag} blocks")
            self.emit(f"# not reproduced: {tag}")

    def image(self, p):
        fr = xp(p, "draw:frame[draw:image]")[0]
        href = get(xp(fr, "draw:image")[0], "xlink:href")
        if not self.pkg.has(href):
            self.lost.add("linked images")
            return
        self.assets.mkdir(exist_ok=True)
        dest = self.assets / Path(href).name
        dest.write_bytes(self.pkg.read(href))
        alt = "".join(xp(fr, "svg:desc/text()"))
        w = round(to_cm(get(fr, "svg:width")), 2)
        self.emit(f"last = add_image(doc, HERE / 'assets' / {dest.name!r}, last, {alt!r}, width_cm={w})")

    def footer_text(self, p):
        tokens = {q("text:page-number"): "{page}", q("text:page-count"): "{pages}"}
        return (p.text or "") + "".join(tokens.get(c.tag, "".join(c.itertext())) + (c.tail or "") for c in p)

    def run_all(self, source):
        self.emit("last = None")
        for el in self.doc.body:
            self.block(el)
        for where in ("header", "footer"):
            for box in xp(self.pkg.styles, f"office:master-styles/style:master-page[1]/style:{where}"):
                txt = "".join(self.footer_text(p) for p in xp(box, "text:p"))
                self.emit(f"set_header_footer_text(doc, {txt!r}, {where!r})")
        head = [
            f'"""Recreates {docstring_text(source.name)} from nothing but odt_kit calls (written by odt_decompile.py): edit freely.',
            "",
            "Not reproduced: " + (docstring_text("; ".join(sorted(self.lost))) if self.lost else "nothing known"),
            '"""',
            "",
            "import os",
            "import sys",
            "from pathlib import Path",
            "",
            "HERE = Path(__file__).resolve().parent",
            'sys.path.insert(0, os.environ.get("ODT_KIT", str(HERE.parents[2] / ".agents/skills/odt/scripts")))',
            "",
            "from odt_kit import *  # noqa: E402",
            "",
            f"doc = template(HERE / {source.name!r})  # styles and page layout of the source, empty body",
        ]
        tail = [
            "",
            "refresh_fields(doc)",
            'out = HERE / "out" / f"{HERE.name}.odt"',
            "out.parent.mkdir(exist_ok=True)",
            "save_doc(doc, out)",
            'print(f"built {out}")',
        ]
        self.out.write_text("\n".join(head + self.lines + tail) + "\n", encoding="utf-8")


def decompile(path, out):
    path = Path(path)
    Writer(kit.open_doc(path), out).run_all(path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("doc")
    ap.add_argument("-o", "--out", required=True)
    args = ap.parse_args(argv)
    decompile(args.doc, args.out)
    print(f"decompiled: {args.out}")


if __name__ == "__main__":
    main()
