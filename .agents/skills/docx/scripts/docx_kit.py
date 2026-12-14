#!/usr/bin/env python3
"""Helpers to edit and extend .docx documents with python-docx while keeping the document's own formatting.

Import from a document build script:

    sys.path.insert(0, os.environ["DOCX_KIT"])
    from docx_kit import *
    doc = open_doc("source.docx")
    assert_no_review_markup(doc)      # stops on tracked changes: tracked changes are NOT supported
    use_theme("theme.json")           # palette and fonts produced by docx_theme.py (optional)

Rules the helpers follow: find paragraphs and tables by their text (no-break spaces are normalised), edit at run
level so formatting survives, and raise instead of silently dropping fields, hyperlinks, images or tracked
changes. Edits are always written untracked. Fields (TOC, REF, PAGE...) are only refreshed by Word:
call refresh_fields(path) as the last step after saving.

Colours are 6-hex strings without '#', or a palette role of T ("primary", "surface"...).
"""

import base64
import copy
import functools
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from docx.table import Table
from docx.text.paragraph import Paragraph
from lxml import etree

NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "pic": "http://schemas.openxmlformats.org/drawingml/2006/picture",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
    "w14": "http://schemas.microsoft.com/office/word/2010/wordml",
}

# Neutral defaults; use_theme() overrides them with the document's palette and fonts.
T = {
    "primary": "1F3A5F",
    "secondary": "2E86C1",
    "accent": "F4B942",
    "surface": "F4F7FA",
    "border": "C8CDD3",
    "text": "1F2A37",
    "muted": "8A94A6",
    "white": "FFFFFF",
    "success": "2E9E5B",
    "warning": "E8A33D",
    "danger": "D64545",
}
FONTS = {"heading": "Calibri", "body": "Cambria"}

DOCX_CT = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
DOTX_CT = "application/vnd.openxmlformats-officedocument.wordprocessingml.template.main+xml"


def new_el(tag, attrs=None) -> Any:
    """New XML element by prefixed tag name ('w:r'), typed loosely: python-docx's own typing is too narrow here."""
    return OxmlElement(tag, attrs=attrs)


@functools.cache
def _xpath(expr):
    return etree.XPath(expr, namespaces=NS)


def xp(el, expr, **variables):
    """XPath with the w/r/wp/a/pic/mc/w14 prefixes on any element; $name variables come from keyword arguments."""
    return _xpath(expr)(el, **variables)


def localname(el):
    return etree.QName(el).localname


# ---------------------------------------------------------------- opening and guards


def _retype(src, old, new):
    """Stream of an OPC zip (path or stream) with the main part's content type changed."""
    buf = io.BytesIO()
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "[Content_Types].xml":
                data = data.replace(old.encode(), new.encode())
            zout.writestr(item, data)
    buf.seek(0)
    return buf


def dotx_to_docx(src):
    """python-docx refuses templates: stream of the .dotx as a plain document."""
    return _retype(src, DOTX_CT, DOCX_CT)


def open_doc(path):
    """Open a .docx or .dotx (a template opens as a normal document). Legacy and macro formats stop here."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".doc":
        raise ValueError(f"{path.name}: legacy .doc is out of scope: save it as .docx in Word first")
    if ext in (".docm", ".dotm"):
        raise ValueError(f"{path.name}: macro-enabled files are out of scope (saving would drop the macros)")
    return Document(dotx_to_docx(path) if ext == ".dotx" else str(path))


_STORY_PARTS = re.compile(r"^/word/(header\d*|footer\d*|footnotes|endnotes|comments)\.xml$")


def xml_parts(doc):
    """(name, root element) of the body and of every header, footer, footnote, endnote and comment part.
    Header and footer roots are live; footnotes, endnotes and comments are read-only copies."""
    yield "document", doc.element
    for part in doc.part.package.iter_parts():
        m = _STORY_PARTS.match(str(part.partname))
        if m:
            root = getattr(part, "element", None)
            yield m.group(1) + ".xml", root if root is not None else etree.fromstring(part.blob)


_TRACKED = [
    *("ins", "del", "moveFrom", "moveTo", "rPrChange", "pPrChange", "sectPrChange", "tblPrChange"),
    *("tblGridChange", "tcPrChange", "trPrChange", "numberingChange", "cellIns", "cellDel", "cellMerge"),
]
_TRACKED_XPATH = " | ".join(f".//w:{t}" for t in _TRACKED)


class ReviewMarkupError(Exception):
    """The source holds tracked changes: this kit writes untracked edits and cannot merge with them."""


def review_markup(doc):
    """{part name: Counter(kind)} of tracked changes (insertions, deletions, moves, formatting changes)."""
    found = {}
    for name, root in xml_parts(doc):
        if name.startswith("comments"):
            continue
        counts = Counter(localname(el) for el in xp(root, _TRACKED_XPATH))
        if counts:
            found[name] = counts
    return found


def review_authors(doc):
    authors = Counter()
    for name, root in xml_parts(doc):
        if not name.startswith("comments"):
            authors.update(a for a in xp(root, f"({_TRACKED_XPATH})/@w:author"))
    return authors


def assert_no_review_markup(doc, allow_review_markup=False):
    """Stop when the document has tracked changes. Ask the user: accept or reject them in Word first, or
    agree to edit untracked around them and pass allow_review_markup=True (returns the counts then)."""
    found = review_markup(doc)
    if not found:
        return found
    detail = "; ".join(f"{part}: " + ", ".join(f"{n} {k}" for k, n in c.items()) for part, c in found.items())
    who = ", ".join(sorted(review_authors(doc))) or "unknown"
    if allow_review_markup:
        print(f"warning: source has tracked changes ({detail}); edits are written untracked", file=sys.stderr)
        return found
    raise ReviewMarkupError(
        f"the source has tracked changes ({detail}; by {who}). Tracked changes are not supported: edits would be "
        "written untracked next to them. STOP and ask the user: accept/reject the changes in Word first, or agree "
        "to edit untracked and set allow_review_markup=True in assert_no_review_markup()."
    )


def save_doc(doc, path):
    """Save as .docx, or as .dotx when the document was opened from a template and the path says so."""
    path = Path(path)
    if path.suffix.lower() != ".dotx":
        doc.save(str(path))
        return path
    buf = io.BytesIO()
    doc.save(buf)
    path.write_bytes(_retype(buf, DOCX_CT, DOTX_CT).getvalue())
    return path


# ---------------------------------------------------------------- theme tokens


def use_theme(path):
    """Load 'palette' and 'fonts' of a theme.json written by docx_theme.py into T and FONTS."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    T.update({k: v for k, v in data.get("palette", {}).items() if v})
    FONTS.update({k: v for k, v in data.get("fonts", {}).items() if v})
    return T


def luminance(h):
    r, g, b = (int(h[i : i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def rgb(color):
    """Hex of a palette role or of a hex string."""
    return T.get(color) or color


def ink(fill):
    """Readable text colour on a given fill."""
    return T["text"] if luminance(rgb(fill)) > 0.6 else T["white"]


def style_run(run, color=None, font=None, size=None, bold=None, italic=None):
    """Direct formatting of a run from tokens: color (role or hex), font ("heading", "body" or a name), size pt.
    Prefer a paragraph or character style when the formatting repeats."""
    if color is not None:
        run.font.color.rgb = RGBColor.from_string(rgb(color))
    if font is not None:
        run.font.name = FONTS.get(font, font)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold
    if italic is not None:
        run.font.italic = italic
    return run


# ---------------------------------------------------------------- finding


def norm(s):
    """Text as compared by find_*(): no-break spaces (U+00A0, U+202F) become plain spaces."""
    return s.replace("\u00a0", " ").replace("\u202f", " ")


_NOT_NESTED = "not(ancestor::mc:Fallback)"


def paragraphs(doc, tables=False):
    """Body paragraphs in order (the inventory's [index]), including those inside block-level content controls.
    tables=True adds paragraphs of table cells and text boxes."""
    skip = _NOT_NESTED if tables else f"not(ancestor::w:tbl or ancestor::w:txbxContent) and {_NOT_NESTED}"
    return [Paragraph(p, doc) for p in xp(doc.element.body, f".//w:p[{skip}]")]


def tables(doc):
    """Top-level tables in order (the inventory's table index)."""
    expr = ".//w:tbl[not(ancestor::w:tbl or ancestor::w:txbxContent)]"
    return [Table(t, doc) for t in xp(doc.element.body, expr)]


def heading_level(style_name):
    """1-9 for 'Heading N', 0 for 'Title', None for anything else."""
    if style_name == "Title":
        return 0
    m = re.fullmatch(r"Heading (\d)", style_name or "")
    return int(m.group(1)) if m else None


def style_chain(style):
    while style is not None:
        yield style
        style = style.base_style


def text_of(par):
    """Paragraph text as seen by replace(): runs, including those in hyperlinks."""
    return "".join(r.text for r in _runs(par._p))


def find_para(doc, prefix, nth=0, tables=False):
    """Paragraph whose text starts with prefix (the nth match). Text is the stable key, not the index."""
    p = norm(prefix)
    hits = [x for x in paragraphs(doc, tables) if norm(text_of(x)).startswith(p)]
    if len(hits) <= nth:
        seen = [text_of(x)[:40] for x in paragraphs(doc, tables) if text_of(x)]
        raise KeyError(f"no paragraph #{nth} starting with {prefix!r}; texts in the document: {seen}")
    return hits[nth]


def find_heading(doc, prefix, level=None, nth=0):
    """Heading paragraph (style Heading N / Title) whose text starts with prefix, optionally of one level."""
    p = norm(prefix)
    hits = [
        x
        for x in paragraphs(doc)
        if (lv := heading_level(x.style.name if x.style else None)) is not None
        and (level is None or lv == level)
        and norm(text_of(x)).startswith(p)
    ]
    if len(hits) <= nth:
        seen = [
            text_of(x)[:40] for x in paragraphs(doc) if heading_level(x.style.name if x.style else None) is not None
        ]
        raise KeyError(f"no heading #{nth} (level {level}) starting with {prefix!r}; headings: {seen}")
    return hits[nth]


# ---------------------------------------------------------------- runs and text

_PLAIN = {"rPr", "t", "tab", "cr", "noBreakHyphen", "lastRenderedPageBreak"}
_RUNS = "./w:r | ./w:hyperlink/w:r | ./w:sdt/w:sdtContent/w:r | ./w:smartTag/w:r"


def _runs(p):
    return xp(p, _RUNS)


def _is_plain(r):
    """True when a run holds only text (and line breaks): rewriting its text loses nothing."""
    return all(
        localname(c) in _PLAIN or (localname(c) == "br" and c.get(qn("w:type")) in (None, "textWrapping")) for c in r
    )


def _splice(runs, start, end, new):
    """Replace text[start:end] of the concatenated run texts: merge into the first affected run."""
    spans, pos = [], 0
    for r in runs:
        spans.append((pos, pos + len(r.text)))
        pos += len(r.text)
    hit = [i for i, (a, b) in enumerate(spans) if b > start and a < end]
    first, last = hit[0], hit[-1]
    if not all(_is_plain(r) for r in runs[first : last + 1]):
        raise ValueError("the text to replace spans a field, image, footnote mark or similar: edit around it")
    head = runs[first].text[: start - spans[first][0]]
    tail = runs[last].text[end - spans[last][0] :]
    if first == last:
        runs[first].text = head + new + tail
        return
    runs[first].text = head + new
    for r in runs[first + 1 : last]:
        if _is_plain(r):
            r.getparent().remove(r)
    if tail:
        runs[last].text = tail
    else:
        runs[last].getparent().remove(runs[last])


def _replace_in(p, old, new):
    want, n, pos = norm(old), 0, 0
    while True:
        runs = _runs(p)
        i = norm("".join(r.text for r in runs)).find(want, pos)
        if i < 0:
            return n
        _splice(runs, i, i + len(want), new)
        pos, n = i + len(new), n + 1


def replace(par, old, new):
    """Replace every `old` in the paragraph by `new` at run level: the first affected run keeps its formatting,
    also when `old` spans several runs. Returns the count; KeyError when absent; ValueError when the match
    crosses a field, image or footnote mark."""
    if not old:
        raise ValueError("old must not be empty")
    n = _replace_in(par._p, old, new)
    if not n:
        raise KeyError(f"{old!r} not found in paragraph {text_of(par)[:60]!r}")
    return n


def replace_all(doc, old, new):
    """replace() in every paragraph of the body, tables, text boxes, headers and footers. Footnotes and
    comments are not touched. Returns the count; KeyError when nothing matched."""
    if not old:
        raise ValueError("old must not be empty")
    n = sum(
        _replace_in(p, old, new)
        for name, root in xml_parts(doc)
        if name == "document" or name.startswith(("header", "footer"))
        for p in xp(root, f".//w:p[{_NOT_NESTED}]")
    )
    if not n:
        raise KeyError(f"{old!r} not found in the document")
    return n


_KEEP = {"pPr", "r", "bookmarkStart", "bookmarkEnd", "proofErr"}


def _set_p_text(p, text, force=False):
    runs = _runs(p)
    stray = [c for c in p if localname(c) not in _KEEP]
    if (stray or not all(_is_plain(r) for r in runs)) and not force:
        raise ValueError(
            "paragraph has fields, hyperlinks, images or similar: use replace() on its text parts "
            "(or force=True to drop them)"
        )
    if runs:
        for r in runs[1:]:
            r.getparent().remove(r)
        for c in stray:
            if c is not runs[0].getparent():
                p.remove(c)
        runs[0].text = text
        return
    r = new_el("w:r")
    mark = xp(p, "./w:pPr/w:rPr")
    if mark:  # an empty paragraph keeps its formatting in the paragraph mark
        r.append(copy.deepcopy(mark[0]))
    p.append(r)
    r.text = text


def set_text(par, text, force=False):
    """Set the paragraph text keeping the first run's formatting. Stops (ValueError) on paragraphs with fields,
    hyperlinks or images unless force=True. For a partial edit use replace()."""
    _set_p_text(par._p, text, force)
    return par


# ---------------------------------------------------------------- paragraphs


def _strip_ids(el):
    """Remove what must stay unique in a copy: paragraph ids, bookmarks, comment anchors."""
    for x in xp(el, ".//w:bookmarkStart | .//w:bookmarkEnd | .//w:commentRangeStart | .//w:commentRangeEnd"):
        x.getparent().remove(x)
    for x in xp(el, ".//w:r[w:commentReference]"):
        x.getparent().remove(x)
    for x in el.iter():
        for a in ("paraId", "textId"):
            x.attrib.pop(f"{{{NS['w14']}}}{a}", None)


def _new_paragraph(model, text, style):
    """Empty-bodied copy of `model` (paragraph properties and first run's formatting) holding `text`."""
    p = copy.deepcopy(model._p)
    ppr = p.pPr
    first = next(iter(_runs(model._p)), None)
    for c in list(p):
        if c is not ppr:
            p.remove(c)
    para = Paragraph(p, model._parent)
    if style is not None:  # the model's direct formatting belongs to its old style
        if ppr is not None:
            p.remove(ppr)
        para.style = style
    elif ppr is not None:
        for x in xp(ppr, "./w:sectPr | ./w:pPrChange"):
            ppr.remove(x)
    if text:
        run = para.add_run(text)
        if style is None and first is not None and first.rPr is not None:
            run._r.insert(0, copy.deepcopy(first.rPr))
    _strip_ids(p)
    return para


def insert_paragraph_after(par, text, style=None):
    """New paragraph after `par`, cloned from it (style, numbering, spacing, first run's formatting), except
    after a heading or caption, where it takes the style's "next paragraph" style (Normal) like pressing Enter.
    With `style` only that style applies: use it to change kind (e.g. a heading after body text)."""
    if style is None and par.style is not None and par.style.next_paragraph_style.style_id != par.style.style_id:
        style = par.style.next_paragraph_style
    new = _new_paragraph(par, text, style)
    par._p.addnext(new._p)
    return new


def insert_paragraph_before(par, text, style=None):
    new = _new_paragraph(par, text, style)
    par._p.addprevious(new._p)
    return new


def delete_paragraph(par):
    """Remove a paragraph. Stops on section-break paragraphs and on field parts that would be left unbalanced."""
    p = par._p
    if xp(p, "./w:pPr/w:sectPr"):
        raise ValueError("this paragraph carries a section break (page setup, headers): deleting it merges sections")
    kinds = Counter(f.get(qn("w:fldCharType")) for f in xp(p, ".//w:fldChar"))
    if kinds["begin"] != kinds["end"]:
        raise ValueError("this paragraph holds the start or the end of a field spanning paragraphs (a TOC?)")
    if localname(p.getparent()) == "tc" and len(xp(p.getparent(), "./w:p")) == 1:
        raise ValueError("a table cell needs one paragraph: use set_cell(cell, '')")
    p.getparent().remove(p)


def section_blocks(heading):
    """Body elements from a heading paragraph to just before the next heading of the same or a higher level."""
    level = heading_level(heading.style.name if heading.style else None)
    if level is None or heading._p.getparent().tag != qn("w:body"):
        raise ValueError("pass a body-level heading paragraph (see find_heading)")
    blocks = [heading._p]
    for el in heading._p.itersiblings():
        if el.tag == qn("w:sectPr"):
            break
        if el.tag == qn("w:p"):
            style = Paragraph(el, heading._parent).style
            lv = heading_level(style.name if style else None)
            if lv is not None and lv <= level:
                break
        blocks.append(el)
    return blocks


def delete_section(heading):
    """Delete a heading and everything under it up to the next heading of the same or a higher level."""
    blocks = section_blocks(heading)
    if any(xp(b, ".//w:sectPr") for b in blocks):
        raise ValueError("the section contains a section break: delete it by hand")
    for b in blocks:
        b.getparent().remove(b)
    return len(blocks)


# ---------------------------------------------------------------- tables


def _cell_tcs(tr):
    return xp(tr, "./w:tc")


def _tc_text(tc):
    return "\n".join("".join(r.text for r in _runs(p)) for p in xp(tc, "./w:p"))


def row_texts(table):
    """Cell texts of every row (merged cells appear once)."""
    return [[_tc_text(tc) for tc in _cell_tcs(tr)] for tr in xp(table._tbl, "./w:tr")]


def find_table(doc, header_text, nth=0):
    """Table whose first row contains header_text."""
    want = norm(header_text)
    hits = [t for t in tables(doc) if want in norm(" | ".join(row_texts(t)[0]))]
    if len(hits) <= nth:
        seen = [" | ".join(row_texts(t)[0])[:50] for t in tables(doc) if row_texts(t)]
        raise KeyError(f"no table #{nth} with {header_text!r} in its first row; header rows: {seen}")
    return hits[nth]


def _set_tc(tc, text):
    """Text of a cell keeping run formatting: a str for one paragraph, a list of str for several."""
    if xp(tc, "./w:tbl"):
        raise ValueError("the cell contains a nested table: edit its own cells")
    ps = xp(tc, "./w:p")
    lines = [text] if isinstance(text, str) else list(text)
    filled = [p for p in ps if "".join(r.text for r in _runs(p))]
    if isinstance(text, str) and len(filled) > 1:
        raise ValueError(f"the cell has {len(filled)} paragraphs with text: pass a list of strings, one per paragraph")
    while len(ps) < len(lines):
        extra = copy.deepcopy(ps[-1])
        _strip_ids(extra)
        ps[-1].addnext(extra)
        ps.append(extra)
    for p, line in zip(ps, lines, strict=False):
        _set_p_text(p, line)
    for p in ps[len(lines) :]:
        p.getparent().remove(p)


def set_cell(cell, text):
    """Set a cell's text keeping the first run's formatting. `text` is a str, or a list of str for a cell with
    several paragraphs (a str on a cell with several filled paragraphs stops with ValueError)."""
    _set_tc(cell._tc, text)
    return cell


def add_row(table, values, like=-1):
    """Insert a row after row `like` (default: append) cloned from it, with `values` as cell texts.
    Pick `like` = a body row, not a header or total row."""
    rows = xp(table._tbl, "./w:tr")
    src = rows[like]
    tcs = _cell_tcs(src)
    if len(values) != len(tcs):
        raise ValueError(f"row has {len(tcs)} cells, got {len(values)} values")
    new = copy.deepcopy(src)
    _strip_ids(new)
    for x in xp(new, "./w:trPr/w:tblHeader"):
        x.getparent().remove(x)
    for tc, v in zip(_cell_tcs(new), values, strict=True):
        _set_tc(tc, v)
    src.addnext(new)
    return new


def delete_row(table, row):
    """Delete a row by index or by the text its first cell starts with. Stops on rows in vertical merges."""
    rows = xp(table._tbl, "./w:tr")
    if isinstance(row, str):
        want = norm(row)
        matches = [r for r in rows if norm(_tc_text(_cell_tcs(r)[0])).startswith(want)]
        if not matches:
            raise KeyError(f"no row starting with {row!r}")
        row = rows.index(matches[0])
    tr = rows[row]
    if xp(tr, ".//w:vMerge"):
        raise ValueError("the row is part of a vertically merged cell: edit the table by hand")
    if len(rows) == 1:
        raise ValueError("cannot delete the only row: delete the table")
    table._tbl.remove(tr)


_TCPR_AFTER_SHD = ("w:noWrap", "w:tcMar", "w:textDirection", "w:tcFitText", "w:vAlign", "w:hideMark")


def shade_cell(cell, color):
    """Cell background: palette role or hex."""
    tcpr = cell._tc.get_or_add_tcPr()
    for old in xp(tcpr, "./w:shd"):
        tcpr.remove(old)
    shd = new_el("w:shd")
    for k, v in (("val", "clear"), ("color", "auto"), ("fill", rgb(color))):
        shd.set(qn(f"w:{k}"), v)
    tcpr.insert_element_before(shd, *_TCPR_AFTER_SHD)
    return cell


def _block_before_or_after_table(target):
    return target.tag == qn("w:tbl") or (target.getnext() is not None and target.getnext().tag == qn("w:tbl"))


def add_table(doc, rows, style="Table Grid", after=None, header=True, header_fill=None):
    """New table from a list of rows (lists of str), placed after a paragraph (or at the end). The first row
    is a repeating bold header; header_fill (role or hex) shades it with readable text. `style` must exist
    in the document (see `docx_theme.py`). Two adjacent tables merge in Word: keep a paragraph between."""
    if not rows or len({len(r) for r in rows}) != 1:
        raise ValueError("rows must be a non-empty list of lists of the same length")
    if after is not None and _block_before_or_after_table(after._element):
        raise ValueError("adjacent tables merge in Word: put a paragraph between them")
    table = doc.add_table(rows=len(rows), cols=len(rows[0]))
    table.style = style
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            table.cell(r, c).text = str(v)
    if header:
        table.rows[0]._tr.get_or_add_trPr().append(new_el("w:tblHeader"))
        for cell in table.rows[0].cells:
            if header_fill:
                shade_cell(cell, header_fill)
            for run in cell.paragraphs[0].runs:
                run.font.bold = True
                if header_fill:
                    style_run(run, color=ink(header_fill))
    if after is not None:
        after._element.addnext(table._tbl)
    return table


# ---------------------------------------------------------------- images, links, fields, bookmarks


def add_image(doc, path, after, alt, width_cm=None):
    """Picture in a new paragraph after `after` (a paragraph or table), as wide as width_cm or its natural
    size, never wider than the text area. `alt` is the alternative text (required: accessibility)."""
    par = doc.add_paragraph()
    run = par.add_run()
    pic = run.add_picture(str(path), width=Cm(width_cm) if width_cm else None)
    sec = doc.sections[-1]
    limit = sec.page_width - sec.left_margin - sec.right_margin
    if pic.width > limit:
        pic.height, pic.width = int(pic.height * limit / pic.width), limit
    xp(run._r, ".//wp:docPr")[0].set("descr", alt)
    after._element.addnext(par._p)
    return par


def add_hyperlink(doc, par, text, url=None, anchor=None):
    """Append a hyperlink to an external `url` or to an `anchor` (a bookmark name) of this document, in character
    style Hyperlink (created when the document has none)."""
    if (url is None) == (anchor is None):
        raise ValueError("pass either url or anchor")
    if "Hyperlink" not in doc.styles:
        link = doc.styles.add_style("Hyperlink", WD_STYLE_TYPE.CHARACTER, builtin=True)
        link.font.color.rgb, link.font.underline = RGBColor(0x05, 0x63, 0xC1), True
    h = new_el("w:hyperlink")
    if url is not None:
        h.set(qn("r:id"), par.part.relate_to(url, RT.HYPERLINK, is_external=True))
    else:
        h.set(qn("w:anchor"), anchor)
    h.set(qn("w:history"), "1")
    r = new_el("w:r")
    rpr = new_el("w:rPr")
    style = new_el("w:rStyle")
    style.set(qn("w:val"), "Hyperlink")
    rpr.append(style)
    r.append(rpr)
    r.text = text
    h.append(r)
    par._p.append(h)
    return par


def _fld(kind):
    r = new_el("w:r")
    f = new_el("w:fldChar")
    f.set(qn("w:fldCharType"), kind)
    r.append(f)
    return r


def add_field(par, instr, result=""):
    """Append a field (e.g. 'PAGE', 'REF mark \\h') with a cached result. Word recomputes it on
    refresh_fields(); a non-empty result keeps the document readable without Word."""
    instr_run = new_el("w:r")
    it = new_el("w:instrText")
    it.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    it.text = f" {instr.strip()} "
    instr_run.append(it)
    res = new_el("w:r")
    res.text = result
    par._p.extend([_fld("begin"), instr_run, _fld("separate"), res, _fld("end")])
    return par


def add_toc(after, levels="1-3"):
    """Table-of-contents field in a new Normal paragraph after `after`. Empty until refresh_fields()."""
    return add_field(insert_paragraph_after(after, "", style="Normal"), f'TOC \\o "{levels}" \\h \\z \\u')


def add_caption(block, label, text, where="after"):
    """Caption paragraph ('Table 3: text') with a SEQ field, before or after a paragraph or table. Tables
    are captioned above, figures below. Numbers of later captions are corrected by refresh_fields()."""
    p = new_el("w:p")
    par = Paragraph(p, block._parent)
    par.style = "Caption"
    par.add_run(f"{label} ")
    (block._element.addnext if where == "after" else block._element.addprevious)(p)
    root = block._element.getroottree().getroot()
    order = {el: i for i, el in enumerate(root.iter(qn("w:p")))}
    earlier = [
        f for f in iter_fields(root) if f.code == "SEQ" and f.instr.split()[1:2] == [label] and order[f.p] < order[p]
    ]
    n = len(earlier) + 1
    add_field(par, f"SEQ {label} \\* ARABIC", str(n))
    par.add_run(f": {text}")
    return par


def add_ref(doc, par, bookmark, switches="\\h"):
    """Cross-reference field to a bookmark (its text as cached result)."""
    return add_field(par, f"REF {bookmark} {switches}", bookmark_text(doc, bookmark))


_BOOKMARK = re.compile(r"[A-Za-z_]\w{0,39}")


def add_bookmark(doc, par, name):
    """Bookmark a whole paragraph (target of REF/PAGEREF fields and internal links)."""
    if not _BOOKMARK.fullmatch(name):
        raise ValueError("bookmark names start with a letter, contain letters/digits/_ and have at most 40 characters")
    if name in bookmark_names(doc.element):
        raise ValueError(f"bookmark {name!r} already exists")
    ids = [int(i) for i in xp(doc.element, "//w:bookmarkStart/@w:id") if i.isdigit()]
    bid = str(max(ids, default=0) + 1)
    start = new_el("w:bookmarkStart", attrs={qn("w:id"): bid, qn("w:name"): name})
    ppr = par._p.pPr
    if ppr is not None:
        ppr.addnext(start)
    else:
        par._p.insert(0, start)
    par._p.append(new_el("w:bookmarkEnd", attrs={qn("w:id"): bid}))
    return par


def bookmark_names(root):
    return [b.get(qn("w:name")) for b in xp(root, ".//w:bookmarkStart")]


def bookmark_text(doc, name):
    """Text between a bookmark's start and end."""
    starts = xp(doc.element, "//w:bookmarkStart[@w:name=$n]", n=name)
    if not starts:
        raise KeyError(f"no bookmark {name!r}; bookmarks: {bookmark_names(doc.element)}")
    end_id, out, inside = starts[0].get(qn("w:id")), [], False
    for el in doc.element.iter():
        if el is starts[0]:
            inside = True
        elif el.tag == qn("w:bookmarkEnd") and el.get(qn("w:id")) == end_id:
            break
        elif inside and el.tag == qn("w:t"):
            out.append(el.text or "")
        elif inside and el.tag == qn("w:p") and out:
            out.append("\n")
    return "".join(out).strip("\n")


class Field:
    """A field as found in the XML: instruction, cached result (one line per paragraph) and its paragraph."""

    def __init__(self, instr, p, dirty=False, separated=False):
        self.instr, self.p, self.dirty, self.separated = instr, p, dirty, separated
        self.lines, self._last = [], None

    def add(self, text, p):
        if self._last is p:
            self.lines[-1] += text
        else:
            self.lines.append(text)
            self._last = p

    @property
    def code(self):
        return (self.instr.split() or [""])[0].upper()

    @property
    def result(self):
        return "\n".join(self.lines)

    @property
    def has_result(self):
        return bool(self.result.strip())


def iter_fields(root):
    """Complex (fldChar) and simple (fldSimple) fields below root in document order, nested ones included."""
    out, stack = [], []
    for el in xp(root, ".//w:fldChar | .//w:instrText | .//w:fldSimple | .//w:r/w:t | .//w:r/w:tab"):
        tag = localname(el)
        if tag == "fldChar":
            kind = el.get(qn("w:fldCharType"))
            if kind == "begin":
                dirty = el.get(qn("w:dirty")) in ("1", "true")
                out.append(Field("", (xp(el, "ancestor::w:p[1]") or [None])[0], dirty))
                stack.append(out[-1])
            elif kind == "separate" and stack:
                stack[-1].separated = True
            elif kind == "end" and stack:
                stack.pop()
        elif tag == "instrText" and stack and not stack[-1].separated:
            stack[-1].instr += el.text or ""
        elif tag == "fldSimple":
            f = Field(el.get(qn("w:instr")) or "", (xp(el, "ancestor::w:p[1]") or [None])[0])
            f.lines = ["".join(xp(el, ".//w:t/text()"))] if xp(el, ".//w:t") else []
            out.append(f)
        elif any(f.separated for f in stack):
            p = xp(el, "ancestor::w:p[1]")[0]
            for f in stack:
                if f.separated:
                    f.add("\t" if tag == "tab" else el.text or "", p)
    return out


# ---------------------------------------------------------------- content controls, headers and footers


_SDT_KINDS = {
    "text": "plain text",
    "date": "date",
    "dropDownList": "dropdown",
    "comboBox": "combo box",
    "picture": "picture",
    "docPartObj": "building block",
    "docPartList": "building block",
    "checkbox": "checkbox",
    "citation": "citation",
    "bibliography": "bibliography",
    "group": "group",
    "equation": "equation",
}


def describe_sdt(sdt):
    """dict(tag, alias, kind, placeholder, bound, text) of a content control element."""
    pr = (xp(sdt, "./w:sdtPr") or [None])[0]
    kinds = [_SDT_KINDS[localname(c)] for c in pr if localname(c) in _SDT_KINDS] if pr is not None else []
    return {
        "tag": xp(sdt, "string(./w:sdtPr/w:tag/@w:val)"),
        "alias": xp(sdt, "string(./w:sdtPr/w:alias/@w:val)"),
        "kind": kinds[0] if kinds else "rich text",
        "placeholder": bool(xp(sdt, "./w:sdtPr/w:showingPlcHdr")),
        "bound": bool(xp(sdt, "./w:sdtPr/w:dataBinding")),
        "text": "".join(xp(sdt, "./w:sdtContent//w:t/text()")),
    }


def _fill_sdt(sdt, text):
    info = describe_sdt(sdt)
    if info["bound"]:
        raise ValueError(f"{info['alias'] or info['tag']!r} is bound to document data: Word restores it on open")
    if info["kind"] not in ("plain text", "rich text", "date", "dropdown", "combo box"):
        raise ValueError(f"cannot fill a {info['kind']} content control")
    if info["kind"] == "dropdown":
        items = xp(sdt, "./w:sdtPr/w:dropDownList/w:listItem")
        allowed = [i.get(qn("w:displayText")) or i.get(qn("w:value")) for i in items]
        if text not in allowed:
            raise ValueError(f"{text!r} is not one of the dropdown items {allowed}")
    content = xp(sdt, "./w:sdtContent")[0]
    ps = xp(content, "./w:p")
    if len(ps) > 1:
        raise ValueError("multi-paragraph content control: edit its paragraphs with find_para/replace")
    if ps:
        _set_p_text(ps[0], text)
        runs = _runs(ps[0])
    else:
        runs = xp(content, "./w:r")
        for r in runs[1:]:
            content.remove(r)
        runs[0].text = text
    for x in xp(runs[0], "./w:rPr/w:rStyle[@w:val='PlaceholderText']"):
        x.getparent().remove(x)
    for x in xp(sdt, "./w:sdtPr/w:showingPlcHdr"):
        x.getparent().remove(x)


def fill_sdt(doc, tag_or_alias, text):
    """Fill every content control (form field) tagged or titled `tag_or_alias`, keeping its formatting.
    Returns how many were filled. Stops on bound, checkbox, picture and multi-paragraph controls."""
    roots = [r for n, r in xml_parts(doc) if n == "document" or n.startswith(("header", "footer"))]
    every = [s for root in roots for s in xp(root, ".//w:sdt")]
    hits = [s for s in every if tag_or_alias in (describe_sdt(s)["tag"], describe_sdt(s)["alias"])]
    if not hits:
        names = sorted({n for s in every for n in (describe_sdt(s)["tag"], describe_sdt(s)["alias"]) if n})
        raise KeyError(f"no content control tagged or titled {tag_or_alias!r}; available: {names}")
    for s in hits:
        _fill_sdt(s, text)
    return len(hits)


def set_header_footer_text(doc, text, where="footer", section=0, kind="primary"):
    """Text of a section's header or footer (first paragraph), keeping the first run's formatting. Stops on
    paragraphs holding fields such as PAGE: edit those with replace(). A header linked to the previous
    section edits the shared one. where: 'header'|'footer'; kind: 'primary'|'first'|'even'."""
    sec = doc.sections[section]
    if kind == "first":
        sec.different_first_page_header_footer = True
    elif kind == "even":
        doc.settings.odd_and_even_pages_header_footer = True
    prefix = {"primary": "", "first": "first_page_", "even": "even_page_"}[kind]
    return set_text(getattr(sec, prefix + where).paragraphs[0], text)


def set_footer_tabs(doc, section=0):
    """Right-aligned and centred tab stops of the Header and Footer styles at the text width of a section."""
    sec = doc.sections[section]
    width = sec.page_width - sec.left_margin - sec.right_margin
    for name in ("Header", "Footer"):
        tabs = doc.styles[name].paragraph_format.tab_stops
        tabs.clear_all()
        tabs.add_tab_stop(width // 2, WD_TAB_ALIGNMENT.CENTER)
        tabs.add_tab_stop(width, WD_TAB_ALIGNMENT.RIGHT)


# ---------------------------------------------------------------- Word COM


def _powershell(script, timeout=240):
    """Run a PowerShell script from WSL with UTF-8 output. WSL interop sometimes times out after ~10 s ("accept4
    failed 110") before the script starts, in bursts: the same call works when repeated, so retry up to 6 times."""
    attempts = 6
    while True:
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", f"[Console]::OutputEncoding=[Text.Encoding]::UTF8; {script}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            cwd="/mnt/c",
        )
        attempts -= 1
        if attempts == 0 or "accept4 failed" not in res.stderr:
            return res
        time.sleep(1)


_REFRESH = """
$ErrorActionPreference = 'Stop'
$w = New-Object -ComObject Word.Application
$w.Visible = $false
$w.DisplayAlerts = 0
try {{
  $d = $w.Documents.Open('{tmp}\\doc{ext}', $false, $true, $false)
  try {{
    for ($pass = 0; $pass -lt 2; $pass++) {{
      foreach ($r in $d.StoryRanges) {{
        for ($x = $r; $x -ne $null; $x = $x.NextStoryRange) {{ [void]$x.Fields.Update() }}
      }}
    }}
    [IO.File]::WriteAllText('{tmp}\\flat.xml', $d.WordOpenXML, (New-Object Text.UTF8Encoding $false))
  }} finally {{ $d.Close($false) }}
}} finally {{ $w.Quit() }}
"""
PKG = "{http://schemas.microsoft.com/office/2006/xmlPackage}"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"


def flat_opc_to_docx(flat_xml, dst):
    """Write Word's flat OPC export (Document.WordOpenXML, a single XML file) as a .docx package."""
    parts, types = [], []
    for part in etree.fromstring(flat_xml):
        name, content_type, body = part.attrib[f"{PKG}name"], part.attrib[f"{PKG}contentType"], part[0]
        if body.tag == f"{PKG}xmlData":
            # every child, not just body[0]: customXml parts start with a <?mso-contentType?> PI before the root
            data = b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + b"".join(
                etree.tostring(c, encoding="UTF-8", xml_declaration=False, with_tail=False) for c in body
            )
        else:
            data = base64.b64decode(body.text or "")
        parts.append((name.lstrip("/"), data))
        types.append(
            f'<Default Extension="rels" ContentType="{content_type}"/>'
            if name.endswith(".rels")
            else f'<Override PartName="{name}" ContentType="{content_type}"/>'
        )
    entries = "".join(dict.fromkeys(types))
    manifest = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="{CT}">{entries}</Types>'
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", manifest)
        for name, data in parts:
            z.writestr(name, data)


def refresh_fields(path):
    """Update every field, TOC and table of figures of a saved .docx or .dotx through Word (COM from WSL) and rewrite
    the file with the result. Word only reads a copy in the Windows temp folder (it never saves, so this also
    works with view-only Office). Prints a warning and returns False when Word is unavailable or fails: the
    file is then left as it was. Never raises."""
    path = Path(path)
    tmp = None
    try:
        win_temp = _powershell("$env:TEMP").stdout.strip()
        if not win_temp:
            raise RuntimeError("no Windows temp folder")
        tmp_win = f"{win_temp}\\office-fields-{os.getpid()}"
        tmp = Path(subprocess.run(["wslpath", "-u", tmp_win], capture_output=True, text=True).stdout.strip())
        tmp.mkdir(parents=True, exist_ok=True)
        shutil.copy(path, tmp / f"doc{path.suffix}")
        res = _powershell(_REFRESH.format(tmp=tmp_win.replace("'", "''"), ext=path.suffix))
        if res.returncode:
            raise RuntimeError(((res.stderr or res.stdout).strip() or f"exit {res.returncode}").splitlines()[0])
        flat_opc_to_docx((tmp / "flat.xml").read_bytes(), tmp / "new.docx")
        open_doc(tmp / "new.docx")  # must open before it replaces the original
        shutil.copy(tmp / "new.docx", path)
        return True
    except Exception as e:  # noqa: BLE001 - the contract is: warn and skip, never raise
        print(
            f"warning: fields NOT refreshed ({e}). Fields and the TOC keep their cached values; "
            "ask the user to open the file in Word and press Ctrl+A, F9.",
            file=sys.stderr,
        )
        return False
    finally:
        for _ in range(5):  # Word may still hold the copy for a moment after quitting
            if tmp is None:
                break
            shutil.rmtree(tmp, ignore_errors=True)
            if not tmp.exists():
                break
            time.sleep(1)


# ---------------------------------------------------------------- where is it (inventory and check)


def locator(doc):
    """Function mapping a paragraph element to 'para 12' (body index) or 'table 2' (top-level table index)."""
    index = {p._p: i for i, p in enumerate(paragraphs(doc))}
    tbls = {t._tbl: i for i, t in enumerate(tables(doc))}

    def where(p):
        if p is None:
            return "?"
        if p in index:
            return f"para {index[p]}"
        for anc in xp(p, "ancestor::w:tbl"):
            if anc in tbls:
                return f"table {tbls[anc]}"
        return "text box or other"

    return where
