#!/usr/bin/env python3
"""Inventory of an .odt as markdown: page setup, styles in use, then every block in order (headings, paragraphs with
their style, lists, tables with their cells, images, captions, links, fields, bookmarks, header and footer text).
Read this before planning any edit.

Usage: python3 odt_inventory.py doc.odt [-o inventory.md]
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "shared"))
import odt_kit as kit  # noqa: E402
from odf_core import get, q, xp  # noqa: E402


def one_line(s, limit=160):
    s = " | ".join(line.strip() for line in s.splitlines() if line.strip())
    return s if len(s) <= limit else s[: limit - 1] + "…"


def page_setup(doc):
    ms = xp(doc.pkg.styles, "office:master-styles/style:master-page")
    out = []
    for m in ms:
        pl = xp(
            doc.pkg.styles,
            f'//style:page-layout[@style:name="{get(m, "style:page-layout-name")}"]/style:page-layout-properties',
        )
        if pl:
            a = pl[0]
            size = f"{get(a, 'fo:page-width')} × {get(a, 'fo:page-height')}"
            margins = " ".join(f"{k[0].upper()}{get(a, 'fo:margin-' + k)}" for k in ("top", "bottom", "left", "right"))
            out.append(f"{get(m, 'style:display-name') or get(m, 'style:name')}: {size}, margins {margins}")
        for where in ("header", "footer"):
            for box in xp(m, f"style:{where}"):
                out.append(f"  {where}: {one_line(' '.join(kit.text_of(p) for p in xp(box, 'text:p')))}")
    return out


def describe(doc, el, i):
    tag = el.tag.split("}")[1]
    if tag in ("p", "h"):
        lvl = kit.heading_level(el)
        label = f"H{lvl}" if lvl else "p"
        extras = []
        if links := xp(el, ".//text:a/@xlink:href"):
            extras.append("links: " + ", ".join(links))
        if fields := [f["kind"] for f in kit.iter_fields(el)]:
            extras.append("fields: " + ", ".join(fields))
        if bm := kit.bookmark_names(el):
            extras.append("bookmarks: " + ", ".join(bm))
        if xp(el, ".//draw:image"):
            alt = " ".join(xp(el, ".//svg:desc/text()")) or "(no alt)"
            extras.append(f"image alt={alt!r}")
        tail = f" [{'; '.join(extras)}]" if extras else ""
        return [f"- [{i}] {label} ({kit.style_of(el)}): {one_line(kit.text_of(el))}{tail}"]
    if tag == "list":
        return [f"- [{i}] list: " + " | ".join(one_line(kit.text_of(p), 40) for p in xp(el, ".//text:p"))]
    if tag == "table":
        lines = [f"- [{i}] table {len(kit._rows(el))}×{len(xp(el, 'table:table-column'))}"]
        lines += ["  | " + " | ".join(one_line(c, 40) for c in row) + " |" for row in kit.row_texts(el)]
        return lines
    if tag == "table-of-content":
        return [
            f"- [{i}] table of contents: " + " | ".join(one_line(kit.text_of(p), 30) for p in xp(el, ".//text:p")[1:])
        ]
    if tag == "section":
        return [f"- [{i}] section {get(el, 'text:name')}"]
    return [f"- [{i}] {tag}"]


def inventory(path):
    doc = kit.open_doc(path)
    paras = kit.paragraphs(doc, tables=True)
    styles = Counter(kit.style_of(p) for p in paras)
    out = [f"# Inventory: {Path(path).name}", "", f"{len(paras)} paragraphs · {len(kit.tables(doc))} tables"]
    out += ["", "## Page setup", *page_setup(doc), "", "## Styles in use"]
    out += [f"- {name}: {n}" for name, n in styles.most_common()]
    out += ["", "## Content"]
    for i, el in enumerate(doc.body, 1):
        if el.tag != q("text:sequence-decls"):
            out += describe(doc, el, i)
    if marks := {k: v for k, v in kit.review_markup(doc).items() if v}:
        out += ["", f"## Review markup (not supported by the kit): {marks}"]
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("doc")
    ap.add_argument("-o", "--out")
    args = ap.parse_args(argv)
    md = inventory(args.doc)
    if args.out:
        Path(args.out).write_text(md, encoding="utf-8")
        print(f"inventory: {args.out}")
    else:
        sys.stdout.write(md)


if __name__ == "__main__":
    main()
