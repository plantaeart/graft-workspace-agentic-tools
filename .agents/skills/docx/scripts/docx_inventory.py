#!/usr/bin/env python3
"""Inventory of a .docx as markdown: review markup (tracked changes) first, page setup, heading outline, every
body paragraph with its [index], style and text, tables, headers and footers, images, footnotes, bookmarks,
content controls, fields, comments, text boxes. Read this before planning any edit.

Usage: python3 docx_inventory.py doc.docx [-o inventory.md] [--range 10-40,55]
--range limits the paragraph and table listings to body paragraph indexes (other sections stay complete).
"""

import argparse
import re
import sys
from pathlib import Path

from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from docx_kit import (
    describe_sdt,
    heading_level,
    iter_fields,
    locator,
    open_doc,
    paragraphs,
    review_authors,
    review_markup,
    row_texts,
    style_chain,
    tables,
    text_of,
    xml_parts,
    xp,
)

EMU_CM = 360000
BLOCKS = ".//*[self::w:p or self::w:tbl][not(ancestor::w:tbl or ancestor::w:txbxContent or ancestor::mc:Fallback)]"


def parse_range(spec, n):
    """'3,5-7' -> {3, 5, 6, 7} (0-based indexes); None -> all."""
    if not spec:
        return set(range(n))
    out = set()
    for part in spec.split(","):
        a, _, b = part.partition("-")
        out.update(range(int(a), int(b or a) + 1))
    return {i for i in out if 0 <= i < n}


def one_line(s, limit=160):
    s = " | ".join(line.strip() for line in s.splitlines() if line.strip())
    return s if len(s) <= limit else s[: limit - 1] + "…"


def style_name(par):
    return par.style.name if par.style else "Normal"


def review_section(doc):
    found = review_markup(doc)
    if not found:
        return ["## REVIEW MARKUP", "", "none: no tracked changes.", ""]
    out = [
        "## REVIEW MARKUP",
        "",
        "**STOP: this document has tracked changes, which this toolkit does not support.** Ask the user to accept or "
        "reject them in Word first, or to agree to untracked edits (`allow_review_markup=True`).",
        "",
    ]
    for part, counts in found.items():
        out.append(f"- {part}: " + ", ".join(f"{n} {k}" for k, n in counts.items()))
    out += [f"- authors: {', '.join(sorted(review_authors(doc)))}", ""]
    return out


def page_setup(doc):
    out = [
        "## Page setup",
        "",
        "| Section | Start | Size (cm) | Orientation | Margins T/R/B/L (cm) | Header / footer |",
        "|---|---|---|---|---|---|",
    ]
    for i, s in enumerate(doc.sections):
        w, h = (s.page_width or 0) / EMU_CM, (s.page_height or 0) / EMU_CM
        margins = " / ".join(
            f"{(v or 0) / EMU_CM:.1f}" for v in (s.top_margin, s.right_margin, s.bottom_margin, s.left_margin)
        )
        hf = [f"{k} {'linked' if getattr(s, k).is_linked_to_previous else 'own'}" for k in ("header", "footer")]
        if s.different_first_page_header_footer:
            hf.append("different first page")
        out.append(
            f"| {i} | {s.start_type.name.lower()} | {w:.1f} × {h:.1f} | {s.orientation.name.lower()} | "
            f"{margins} | {', '.join(hf)} |"
        )
    return out + [""]


def outline(pars):
    lines = []
    for i, p in enumerate(pars):
        level = heading_level(style_name(p))
        if level is not None and text_of(p).strip():
            label = "Title" if level == 0 else f"H{level}"
            lines.append(f"{'  ' * max(level - 1, 0)}- {label} [{i}] {one_line(text_of(p), 100)}")
    return ["## Outline", ""] + (lines or ["no headings (no paragraph uses a Heading style)"]) + [""]


def tags(p, fields_by_p):
    out = []
    if xp(p._p, "./w:pPr/w:numPr") or any(xp(s.element, "./w:pPr/w:numPr") for s in style_chain(p.style)):
        out.append("list")
    if xp(p._p, "./w:pPr/w:sectPr"):
        out.append("SECTION BREAK")
    if xp(p._p, ".//w:br[@w:type='page'] | ./w:pPr/w:pageBreakBefore"):
        out.append("page break")
    if xp(p._p, ".//w:drawing | .//w:pict"):
        out.append("image")
    if xp(p._p, ".//w:footnoteReference"):
        out.append("footnote")
    out += [f"bookmark {b}" for b in xp(p._p, ".//w:bookmarkStart/@w:name") if not b.startswith("_")]
    out += [f"field {f.code}" for f in fields_by_p.get(p._p, []) if f.code]
    if xp(p._p, ".//w:sdt") or xp(p._p, "ancestor::w:sdt"):
        out.append("content control")
    n = len(xp(p._p, "./w:r | ./w:hyperlink/w:r"))
    if n > 1:
        out.append(f"{n} runs")
    return out


def body(doc, pars, wanted):
    fields_by_p = {}
    for f in iter_fields(doc.element.body):
        fields_by_p.setdefault(f.p, []).append(f)
    index = {p._p: i for i, p in enumerate(pars)}
    out = [
        "## Body",
        "",
        "`[index] style | text` (index = position among body paragraphs; tables are listed under Tables)",
        "",
    ]
    t = 0
    for el in xp(doc.element.body, BLOCKS):
        if el.tag == qn("w:tbl"):
            out.append(f"<table {t}>")
            t += 1
        elif index[el] in wanted:
            p = Paragraph(el, doc)
            extra = f" ⟨{', '.join(tg)}⟩" if (tg := tags(p, fields_by_p)) else ""
            out.append(f"[{index[el]}] {style_name(p)} | {one_line(text_of(p))}{extra}")
    return out + [""]


def table_section(doc, pars, wanted):
    index = {p._p: i for i, p in enumerate(pars)}
    out = ["## Tables", ""]
    for n, t in enumerate(tables(doc)):
        after = index.get((xp(t._tbl, "preceding::w:p[not(ancestor::w:tbl)][1]") or [None])[0], -1)
        if after not in wanted and after + 1 not in wanted:
            continue
        rows = row_texts(t)
        merged = bool(xp(t._tbl, ".//w:gridSpan | .//w:vMerge"))
        style = t.style.name if t.style else "none"
        size = f"{len(rows)} rows × {max(len(r) for r in rows)} cols"
        out.append(f"### Table {n}: {size}, style {style}, merged cells: {'yes' if merged else 'no'}, after [{after}]")
        out.append("")
        out.append("header: " + " | ".join(one_line(c, 40) for c in rows[0]))
        for r, row in enumerate(rows[1:], 1):
            out.append(f"- row {r}: " + " | ".join(one_line(c, 60) for c in row))
        out.append("")
    return out if len(out) > 2 else out + ["none", ""]


def header_footer_section(doc):
    out = ["## Headers and footers", ""]
    for i, s in enumerate(doc.sections):
        for label, part in (
            ("header", s.header),
            ("first-page header", s.first_page_header),
            ("even-page header", s.even_page_header),
            ("footer", s.footer),
            ("first-page footer", s.first_page_footer),
            ("even-page footer", s.even_page_footer),
        ):
            if part.is_linked_to_previous:
                continue
            root = part._get_or_add_definition().element
            codes = ", ".join(sorted({f.code for f in iter_fields(root)}))
            text = one_line("\n".join("".join(xp(p, ".//w:t/text()")) for p in xp(root, ".//w:p")), 100)
            if text or codes:
                out.append(f"- section {i} {label}: {text or '(empty)'}" + (f" ⟨fields: {codes}⟩" if codes else ""))
    return out + (["none"] if len(out) == 2 else []) + [""]


def image_section(doc, where):
    out = ["## Images", ""]
    for name, root in xml_parts(doc):
        if name.startswith(("footnotes", "endnotes", "comments")):
            continue
        for d in xp(root, ".//w:drawing"):
            box = (xp(d, "./wp:inline | ./wp:anchor") or [None])[0]
            if box is None or not xp(d, ".//pic:pic | .//a:blip"):
                continue
            ext = xp(box, "./wp:extent")[0]
            alt = xp(box, "string(./wp:docPr/@descr)")
            kind = "inline" if box.tag.endswith("inline") else "floating"
            loc = where(xp(d, "ancestor::w:p[1]")[0]) if name == "document" else name
            size = f"{int(ext.get('cx')) / EMU_CM:.1f} × {int(ext.get('cy')) / EMU_CM:.1f} cm"
            out.append(f"- {loc}: {kind} {size}, alt: {alt or 'MISSING'}")
    return out + (["none"] if len(out) == 2 else []) + [""]


def notes_section(doc):
    out = ["## Footnotes and endnotes", ""]
    for name, root in xml_parts(doc):
        if name.startswith(("footnotes", "endnotes")):
            for n in xp(root, "./*[not(@w:type)]"):
                out.append(f"- {name[:-5]} {n.get(qn('w:id'))}: {one_line(''.join(xp(n, './/w:t/text()')), 120)}")
    return out + (["none"] if len(out) == 2 else []) + [""]


def bookmark_section(doc, where):
    out = ["## Bookmarks", "", "(`_Toc…` heading anchors of the TOC are only counted)", ""]
    hidden = 0
    for b in xp(doc.element, "//w:bookmarkStart"):
        name = b.get(qn("w:name"))
        if name.startswith("_Toc"):
            hidden += 1
        elif name != "_GoBack":
            # a bookmark may sit between paragraphs (body or table level): report the next one
            p = xp(b, "(ancestor::w:p | following::w:p)[1]")[0]
            out.append(f"- {name}: {where(p)} {one_line(''.join(xp(p, './/w:t/text()')), 60)}")
    if hidden:
        out.append(f"- {hidden} _Toc… anchors")
    return out + (["none"] if len(out) == 4 else []) + [""]


def sdt_section(doc, where):
    out = ["## Content controls", ""]
    for name, root in xml_parts(doc):
        if name == "document" or name.startswith(("header", "footer")):
            for s in xp(root, ".//w:sdt"):
                d = describe_sdt(s)
                if d["kind"] == "building block":
                    continue  # TOC, cover page: the fields section lists the TOC
                loc = where(xp(s, "(.//w:p | ancestor::w:p)[1]")[0]) if name == "document" else name
                flags = (" PLACEHOLDER (not filled)" if d["placeholder"] else "") + (
                    " bound to data" if d["bound"] else ""
                )
                ident = f"tag={d['tag'] or '-'} title={d['alias'] or '-'}"
                out.append(f"- {loc}: {ident} [{d['kind']}]{flags} text: {one_line(d['text'], 60)}")
    return out + (["none"] if len(out) == 2 else []) + [""]


def field_section(doc, where):
    out = ["## Fields", ""]
    for name, root in xml_parts(doc):
        if name.startswith(("footnotes", "endnotes", "comments")):
            continue
        for f in iter_fields(root):
            loc = where(f.p) if name == "document" and f.p is not None else name
            cached = f"cached: {one_line(f.result, 50)}" if f.has_result else "NO CACHED RESULT"
            out.append(f"- {loc}: `{one_line(f.instr.strip(), 70)}` {cached}{' (dirty)' if f.dirty else ''}")
    return out + (["none"] if len(out) == 2 else []) + [""]


def comment_section(doc, where):
    out = ["## Comments", ""]
    ids = {c.get(qn("w:id")): c for c in xp(doc.element, "//w:commentRangeStart")}
    for c in doc.comments:
        start = ids.get(str(c.comment_id))
        loc = where(xp(start, "ancestor::w:p[1]")[0]) if start is not None else "?"
        out.append(f"- {loc} #{c.comment_id} {c.author}: {one_line(c.text, 100)}")
    return out + (["none"] if len(out) == 2 else []) + [""]


def textbox_section(doc):
    out = ["## Text boxes", ""]
    for box in xp(doc.element.body, ".//w:txbxContent[not(ancestor::mc:Fallback)]"):
        out.append(f"- {one_line(' '.join(box.itertext()), 100)}")
    return out + (["none"] if len(out) == 2 else []) + [""]


def inventory(path, spec=None):
    doc = open_doc(path)
    pars = paragraphs(doc)
    wanted = parse_range(spec, len(pars))
    where = locator(doc)
    stats = (
        f"{len(pars)} paragraphs, {len(tables(doc))} tables, {len(doc.sections)} sections, "
        f"{len(doc.inline_shapes)} inline images"
    )
    out = [f"# Inventory: {Path(path).name}", "", stats, ""]
    out += review_section(doc) + page_setup(doc) + outline(pars) + body(doc, pars, wanted)
    out += table_section(doc, pars, wanted) + header_footer_section(doc) + image_section(doc, where)
    out += notes_section(doc) + bookmark_section(doc, where) + sdt_section(doc, where)
    out += field_section(doc, where) + comment_section(doc, where) + textbox_section(doc)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("doc")
    ap.add_argument("-o", "--out")
    ap.add_argument("--range", help="body paragraph indexes, e.g. 10-40,55")
    args = ap.parse_args(argv)
    md = inventory(args.doc, args.range)
    if args.out:
        Path(args.out).write_text(md, encoding="utf-8")
        print(f"inventory: {args.out}")
    else:
        sys.stdout.write(md)


if __name__ == "__main__":
    main()
