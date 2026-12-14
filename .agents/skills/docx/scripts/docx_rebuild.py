#!/usr/bin/env python3
"""Runtime of the scripts written by docx_decompile.py: one call per document element, explicit values.

    doc = open_template("source.docx")          # the document with its body emptied: styles, numbering, headers,
                                                # footers, theme and the last section's page setup stay
    p = para(doc, "Intro", style="Heading 1", align="center", space_after=6)
    run(p, "bold red", bold=True, color="C00000")
    link(p, "site", url="https://example.com", style="Hyperlink")
    t = table(doc, grid=[120, 120], style="Table Grid")
    c = cell(row(t, header=True), width=120, fill="D9E2F3")     # c.el is the w:tc; para(c, "text") fills it

Units: lengths in points (indents, spacing, table widths, page size, margins), sizes in points, colours as 6-hex.
Every property container also takes `xml="<w:...>"`: the original OOXML of properties without a named argument.
Parents (`doc`, a cell, a content control, a note) are the first argument of para/table/content_control/raw.
"""

import re
from typing import Any

from docx.document import Document as DocumentType
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import parse_xml
from docx.oxml.ns import qn
from docx.shared import Emu
from docx.text.paragraph import Paragraph
from docx.text.run import Run
from docx_kit import NS, add_bookmark, assert_no_review_markup, new_el, open_doc, xp
from docx_new import clear_content
from lxml import etree

__all__ = [
    "open_template",
    "para",
    "run",
    "link",
    "field",
    "field_open",
    "field_close",
    "bookmark",
    "bookmark_start",
    "bookmark_end",
    "image",
    "table",
    "row",
    "cell",
    "section_break",
    "content_control",
    "note",
    "note_mark",
    "raw",
]

XMLNS = {
    **NS,
    "w15": "http://schemas.microsoft.com/office/word/2012/wordml",
    "wp14": "http://schemas.microsoft.com/office/word/2010/wordprocessingDrawing",
    "wps": "http://schemas.microsoft.com/office/word/2010/wordprocessingShape",
    "wpg": "http://schemas.microsoft.com/office/word/2010/wordprocessingGroup",
    "a14": "http://schemas.microsoft.com/office/drawing/2010/main",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
    "v": "urn:schemas-microsoft-com:vml",
    "o": "urn:schemas-microsoft-com:office:office",
    "w10": "urn:schemas-microsoft-com:office:word",
    "w16se": "http://schemas.microsoft.com/office/word/2015/wordml/symex",
    "c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
}
_DECLS = " ".join(f'xmlns:{k}="{v}"' for k, v in XMLNS.items())

D: Any = None  # the document being rebuilt (set by open_template)

# ---------------------------------------------------------------- property tables (shared with the decompiler)
# kwarg -> (child tag, attribute or None for an on/off element, kind, fixed attributes); a tuple of attributes
# means "all carry the same value".


def _e(tag: str, attr: Any = "val", kind: str = "str", **fixed: str):
    return tag, attr, kind, fixed


RPR = {
    "bold": _e("b", None, "bool"),
    "bold_cs": _e("bCs", None, "bool"),
    "italic": _e("i", None, "bool"),
    "italic_cs": _e("iCs", None, "bool"),
    "caps": _e("caps", None, "bool"),
    "small_caps": _e("smallCaps", None, "bool"),
    "no_proof": _e("noProof", None, "bool"),
    "strike": _e("strike", None, "bool"),
    "hidden": _e("vanish", None, "bool"),
    "font": _e("rFonts", ("ascii", "hAnsi")),
    "color": _e("color"),
    "char_spacing": _e("spacing", kind="pt"),
    "size": _e("sz", kind="half"),
    "size_cs": _e("szCs", kind="half"),
    "highlight": _e("highlight"),
    "underline": _e("u"),
    "vert_align": _e("vertAlign"),
    "lang": _e("lang"),
}
PPR = {
    "keep_next": _e("keepNext", None, "bool"),
    "keep_lines": _e("keepLines", None, "bool"),
    "page_break_before": _e("pageBreakBefore", None, "bool"),
    "widow_control": _e("widowControl", None, "bool"),
    "num_id": _e("numPr/numId", kind="int"),
    "num_level": _e("numPr/ilvl", kind="int"),
    "space_before": _e("spacing", "before", "pt"),
    "space_after": _e("spacing", "after", "pt"),
    "line": _e("spacing", "line", "int"),
    "line_rule": _e("spacing", "lineRule"),
    "indent_left": _e("ind", "left", "pt"),
    "indent_right": _e("ind", "right", "pt"),
    "indent_first": _e("ind", "firstLine", "pt"),
    "indent_hanging": _e("ind", "hanging", "pt"),
    "contextual_spacing": _e("contextualSpacing", None, "bool"),
    "align": _e("jc"),
    "outline_level": _e("outlineLvl", kind="int"),
}
TBLPR = {
    "width": _e("tblW", "w", "pt", type="dxa"),
    "align": _e("jc"),
    "indent": _e("tblInd", "w", "pt", type="dxa"),
    "layout": _e("tblLayout", "type"),
    "look": _e("tblLook", "val", "look"),
}
TRPR = {
    "header": _e("tblHeader", None, "bool"),
    "cant_split": _e("cantSplit", None, "bool"),
    "height": _e("trHeight", "val", "pt"),
    "height_rule": _e("trHeight", "hRule"),
}
TCPR = {
    "width": _e("tcW", "w", "pt", type="dxa"),
    "span": _e("gridSpan", kind="int"),
    "vmerge": _e("vMerge", kind="vmerge"),
    "fill": _e("shd", "fill", "str", val="clear", color="auto"),
    "valign": _e("vAlign"),
    "no_wrap": _e("noWrap", None, "bool"),
}
SECT = {
    "start": _e("type"),
    "page_w": _e("pgSz", "w", "pt"),
    "page_h": _e("pgSz", "h", "pt"),
    "orient": _e("pgSz", "orient"),
    "margin_top": _e("pgMar", "top", "pt"),
    "margin_right": _e("pgMar", "right", "pt"),
    "margin_bottom": _e("pgMar", "bottom", "pt"),
    "margin_left": _e("pgMar", "left", "pt"),
    "margin_header": _e("pgMar", "header", "pt"),
    "margin_footer": _e("pgMar", "footer", "pt"),
    "margin_gutter": _e("pgMar", "gutter", "pt"),
    "columns": _e("cols", "num", "int"),
    "column_space": _e("cols", "space", "pt"),
    "title_page": _e("titlePg", None, "bool"),
}

# Schema order of the children of each container (lowercase-insensitive local names; unknown ones go last).
ORDER = {
    "pPr": "pStyle keepNext keepLines pageBreakBefore framePr widowControl numPr suppressLineNumbers pBdr shd tabs "
    "suppressAutoHyphens kinsoku wordWrap overflowPunct topLinePunct autoSpaceDE autoSpaceDN bidi adjustRightInd "
    "snapToGrid spacing ind contextualSpacing mirrorIndents suppressOverlap jc textDirection textAlignment "
    "textboxTightWrap outlineLvl divId cnfStyle rPr sectPr pPrChange",
    "rPr": "rStyle rFonts b bCs i iCs caps smallCaps strike dstrike outline shadow emboss imprint noProof snapToGrid "
    "vanish webHidden color spacing w kern position sz szCs highlight u effect bdr shd fitText vertAlign rtl cs em "
    "lang eastAsianLayout specVanish oMath",
    "tblPr": "tblStyle tblpPr tblOverlap bidiVisual tblStyleRowBandSize tblStyleColBandSize tblW jc tblCellSpacing "
    "tblInd tblBorders shd tblLayout tblCellMar tblLook tblCaption tblDescription",
    "tcPr": "cnfStyle tcW gridSpan hMerge vMerge tcBorders shd noWrap tcMar textDirection tcFitText vAlign hideMark",
    "sectPr": "headerReference footerReference footnotePr endnotePr type pgSz pgMar paperSrc pgBorders lnNumType "
    "pgNumType cols formProt vAlign noEndnote titlePg textDirection bidi rtlGutter docGrid printerSettings",
}
ORDER = {k: v.split() for k, v in ORDER.items()}
LOOK = {"firstRow": 0x20, "lastRow": 0x40, "firstColumn": 0x80, "lastColumn": 0x100, "noHBand": 0x200, "noVBand": 0x400}
_SIDES = ("header", "footer")
_KINDS = ("default", "first", "even")
HEADER_REFS = {f"{s}_{k}": (s, k) for s in _SIDES for k in _KINDS}  # kwarg of section_break -> (header|footer, type)


def _pt(v):
    x = int(v) / 20
    return int(x) if x == int(x) else x


def _half(v):
    x = int(v) / 2
    return int(x) if x == int(x) else x


# kind -> (attribute text -> value, value -> attribute text)
KINDS = {
    "str": (str, str),
    "int": (int, str),
    "pt": (_pt, lambda x: str(round(x * 20))),
    "half": (_half, lambda x: str(round(x * 2))),
}


def look_flags(val):
    """Attributes of w:tblLook that spell out the hex bit mask `val`."""
    return {k: "1" if int(val, 16) & bit else "0" for k, bit in LOOK.items()}


def _w(name):
    return qn(f"w:{name}")


def _sub(parent, path):
    """Child by 'a/b' path, created when missing."""
    for name in path.split("/"):
        child = parent.find(_w(name))
        if child is None:
            child = new_el(f"w:{name}")
            parent.append(child)
        parent = child
    return parent


def _sort(pr, order):
    rank = {name: i for i, name in enumerate(order)}
    pr[:] = sorted(pr, key=lambda c: rank.get(etree.QName(c).localname, len(rank)))


def _parse(xml):
    return list(parse_xml(f"<w:x {_DECLS}>{xml}</w:x>"))


def _apply(pr, spec, kw, order):
    """Write keyword properties (and the raw `xml`) as children of pr, in schema order."""
    raw = kw.pop("xml", "")
    for key, value in kw.items():
        if key not in spec:
            raise TypeError(f"unknown property {key!r}; known: {', '.join(spec)}")
        tag, attr, kind, fixed = spec[key]
        if value is None:
            continue
        el = _sub(pr, tag)
        if attr is None:
            if not value:
                el.set(_w("val"), "0")
        elif kind == "vmerge":
            if value == "restart":
                el.set(_w("val"), "restart")
        elif kind == "look":
            el.set(_w("val"), value)
            el.attrib.update({_w(k): look_flags(value)[k] for k in LOOK})
        else:
            for a in attr if isinstance(attr, tuple) else (attr,):
                el.set(_w(a), KINDS[kind][1](value))
            for a, v in fixed.items():
                el.set(_w(a), v)
    if raw:
        pr.extend(_parse(raw))
    for num in pr.findall(_w("numPr")):
        num[:] = sorted(num, key=lambda c: c.tag != _w("ilvl"))
    _sort(pr, order)
    return pr


def _style(pr, tag, name):
    """Set the style child (pStyle, rStyle, tblStyle) from a style name; unknown names raise KeyError."""
    el = new_el(f"w:{tag}")
    el.set(_w("val"), D.styles[name].style_id)
    pr.insert(0, el)


# ---------------------------------------------------------------- containers


class Node:
    """A table, row, cell, hyperlink or content control being filled: `el` is its XML element."""

    def __init__(self, el):
        self.el = el

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass


def _host(parent: Any):
    if isinstance(parent, Paragraph):
        return parent._p
    if isinstance(parent, DocumentType):
        return xp(parent.element, "./w:body")[0]
    return parent.el


def _append(host, el):
    if host.tag == _w("body") and len(host) and host[-1].tag == _w("sectPr"):
        host[-1].addprevious(el)
    else:
        host.append(el)
    return el


def open_template(path):
    """The document at `path` with its body content, comments and footnote/endnote texts removed; stops on tracked
    changes (not supported)."""
    global D
    D = open_doc(path)
    assert_no_review_markup(D)
    clear_content(D)
    for part in D.part.package.iter_parts():
        if re.fullmatch(r"/word/(foot|end)notes\.xml", str(part.partname)):
            root = etree.fromstring(part.blob)
            for n in xp(root, "./*[not(@w:type)]"):
                root.remove(n)
            part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    return D


def raw(parent, xml):
    """Append original OOXML (elements without relationships to other parts) to a parent or paragraph."""
    for el in _parse(xml):
        _append(_host(parent), el)


# ---------------------------------------------------------------- paragraphs and runs


def para(parent, text="", style=None, fmt=None, **kw):
    """New paragraph at the end of `parent` (doc, cell, content control, note) holding `text` as one run formatted
    by the dict `fmt` (RPR names, style, xml). kw: PPR names and `xml`."""
    p = _append(_host(parent), new_el("w:p"))
    if style or kw:
        ppr = new_el("w:pPr")
        p.append(ppr)
        if style:
            _style(ppr, "pStyle", style)
        _apply(ppr, PPR, kw, ORDER["pPr"])
    par = Paragraph(p, D)
    if text:
        run(par, text, **(fmt or {}))
    return par


def _new_run(parent, style, kw):
    r = _append(_host(parent), new_el("w:r"))
    if style or kw:
        rpr = new_el("w:rPr")
        r.append(rpr)
        if style:
            _style(rpr, "rStyle", style)
        _apply(rpr, RPR, kw, ORDER["rPr"])
    return r


_TEXT = re.compile("([\t\n\f\v\u2011\u00ad])")
_BREAKS = {"\n": {}, "\f": {"type": "page"}, "\v": {"type": "column"}}
_HYPHENS = {"\u2011": "noBreakHyphen", "\u00ad": "softHyphen"}


def run(parent, text="", style=None, **kw):
    """Run of text in a paragraph, hyperlink or content control; \\t is a tab, \\n a line break, \\f a page break,
    \\v a column break, U+2011 a no-break hyphen, U+00AD a soft hyphen. kw: RPR names and `xml`."""
    r = _new_run(parent, style, kw)
    for piece in _TEXT.split(text):
        if piece == "\t":
            r.append(new_el("w:tab"))
        elif piece in _BREAKS:
            r.append(new_el("w:br", {_w(k): v for k, v in _BREAKS[piece].items()}))
        elif piece in _HYPHENS:
            r.append(new_el(f"w:{_HYPHENS[piece]}"))
        elif piece:
            t = new_el("w:t")
            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            t.text = piece
            r.append(t)
    return Run(r, D)


def link(parent, text=None, url=None, anchor=None, tooltip=None, **fmt):
    """Hyperlink to an external `url` and/or an `anchor` (bookmark of this document). With `text` it holds one run
    (fmt: style and RPR names); without, fill the returned node with run(link, ...)."""
    h = new_el("w:hyperlink")
    if url:
        part = _part(parent)
        h.set(qn("r:id"), part.relate_to(url, RT.HYPERLINK, is_external=True))
    if anchor:
        h.set(_w("anchor"), anchor)
    if tooltip:
        h.set(_w("tooltip"), tooltip)
    h.set(_w("history"), "1")
    _append(_host(parent), h)
    node = Node(h)
    if text is not None:
        run(node, text, **fmt)
    elif fmt:
        raise TypeError("run formatting needs a text: pass it to run(link, ...)")
    return node


def _part(parent):
    return getattr(parent, "part", None) or D.part


def _fld_char(parent, kind, style, kw):
    r = _new_run(parent, style, kw)
    r.append(new_el("w:fldChar", {_w("fldCharType"): kind}))


def field_open(parent, instr, style=None, **kw):
    """Start of a field whose result follows as ordinary content, possibly in later paragraphs (TOC): the
    matching field_close() ends it. A field in one place is simpler: field()."""
    _fld_char(parent, "begin", style, kw)
    r = _new_run(parent, style, kw)
    r.append(it := new_el("w:instrText"))
    it.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    it.text = f" {instr.strip()} "
    _fld_char(parent, "separate", style, kw)


def field_close(parent, style=None, **kw):
    _fld_char(parent, "end", style, kw)


def field(parent, instr, result="", style=None, simple=False, fmt=None, **kw):
    """Field ('PAGE', 'REF mark \\h', 'SEQ Table \\* ARABIC') with its cached result; Word recomputes it on
    refresh_fields(). style/kw format the runs of the field and its result, or `fmt` (a dict) the result alone;
    simple=True writes the one-element w:fldSimple form."""
    fmt = {"style": style, **kw} if fmt is None else fmt
    if simple:
        fs = _append(_host(parent), new_el("w:fldSimple", {_w("instr"): f" {instr.strip()} "}))
        return run(Node(fs), result, **fmt)
    field_open(parent, instr, style, **kw)
    if result:
        run(parent, result, **fmt)
    field_close(parent, style, **kw)


def bookmark(par, name):
    """Bookmark the whole paragraph; call it after the paragraph's content is complete."""
    return add_bookmark(D, par, name)


def bookmark_start(parent, name):
    ids = [int(i) for i in xp(D.element, "//w:bookmarkStart/@w:id")]
    attrs = {_w("id"): str(max(ids, default=0) + 1), _w("name"): name}
    _append(_host(parent), new_el("w:bookmarkStart", attrs))


def bookmark_end(parent, name):
    (bid,) = xp(D.element, "//w:bookmarkStart[@w:name=$n]/@w:id", n=name)
    _append(_host(parent), new_el("w:bookmarkEnd", {_w("id"): bid}))


def image(parent, path, width, height, alt, title=None, style=None, crop=None, anchor="", sppr="", **kw):
    """Picture from a file; width/height in points; alt is the alternative text. crop=(left, top, right, bottom) in
    percent; anchor is the original XML of a floating picture's wp:anchor (position, wrapping) and sppr that of
    its pic:spPr (outline, effects, rotation). kw: RPR names."""
    r = _new_run(parent, style, kw)
    shape = Run(r, D).add_picture(str(path), width=Emu(round(width * 12700)), height=Emu(round(height * 12700)))
    inline: Any = shape._inline
    if crop:
        sides = {k: str(round(v * 1000)) for k, v in zip("ltrb", crop, strict=True) if v}
        xp(inline, ".//a:blip")[0].addnext(new_el("a:srcRect", sides))
    if sppr:
        old = xp(inline, ".//pic:spPr")[0]
        old.getparent().replace(old, _parse(sppr)[0])
    if anchor:
        (box,) = _parse(anchor)
        box.extend(xp(inline, "./wp:docPr | ./wp:cNvGraphicFramePr | ./a:graphic"))
        inline.getparent().replace(inline, box)
    (doc_pr,) = xp(r, ".//wp:docPr")
    doc_pr.set("descr", alt)
    if title:
        doc_pr.set("title", title)


# ---------------------------------------------------------------- notes, content controls, sections


class _Note(Node):
    """A footnote or endnote body: paragraphs go in; leaving the `with` block writes the part."""

    def __init__(self, el, part):
        super().__init__(el)
        self.part = part

    def __exit__(self, *exc):
        root = self.el.getroottree().getroot()
        self.part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def note(parent, kind, style=None, **kw):
    """Footnote or endnote ('footnote' | 'endnote') referenced from `parent`; `with note(p, "footnote") as n:` then
    para(n, ...) writes its text (start with note_mark(paragraph) for the number)."""
    part = next(p for p in D.part.package.iter_parts() if str(p.partname) == f"/word/{kind}s.xml")
    root = etree.fromstring(part.blob)
    nid = str(max((int(i) for i in xp(root, "./*/@w:id")), default=0) + 1)
    el = etree.SubElement(root, _w(kind), {_w("id"): nid})
    _new_run(parent, style, kw).append(new_el(f"w:{kind}Reference", {_w("id"): nid}))
    return _Note(el, part)


def note_mark(parent, kind="footnote", style=None, **kw):
    """The automatic number at the start of a note's first paragraph."""
    _new_run(parent, style, kw).append(new_el(f"w:{kind}Ref"))


def content_control(parent, xml="", end_xml=""):
    """Content control (w:sdt) with the original properties `xml` (children of w:sdtPr); use as a `with` block
    whose paragraphs, tables or runs are its content: `with content_control(doc, xml) as s: para(s, ...)`."""
    sdt = _append(_host(parent), new_el("w:sdt"))
    sdt.append(pr := new_el("w:sdtPr"))
    pr.extend(_parse(xml))
    if end_xml:
        sdt.append(end := new_el("w:sdtEndPr"))
        end.extend(_parse(end_xml))
    sdt.append(content := new_el("w:sdtContent"))
    return Node(content)


def section_break(par, xml="", **kw):
    """The section ending with this paragraph: page setup (SECT names, in points), `header_default`, `footer_first`...
    (file names of the template's header/footer parts) and raw `xml`."""
    refs = {k: kw.pop(k) for k in HEADER_REFS if k in kw}
    ppr = par._p.get_or_add_pPr()
    sect = new_el("w:sectPr")
    ppr.append(sect)
    for key, name in refs.items():
        side, kind = HEADER_REFS[key]
        rel = next(r for r in D.part.rels.values() if r.reltype.endswith(f"/{side}") and r.target_ref.endswith(name))
        sect.append(new_el(f"w:{side}Reference", {_w("type"): kind, qn("r:id"): rel.rId}))
    _apply(sect, SECT, {**kw, "xml": xml}, ORDER["sectPr"])
    _sort(ppr, ORDER["pPr"])


# ---------------------------------------------------------------- tables


def table(parent, grid, style=None, **kw):
    """Table with column widths `grid` (points). kw: TBLPR names and `xml`. Add rows with row(), cells with cell()."""
    tbl = _append(_host(parent), new_el("w:tbl"))
    tbl.append(pr := new_el("w:tblPr"))
    if style:
        _style(pr, "tblStyle", style)
    _apply(pr, TBLPR, kw, ORDER["tblPr"])
    if pr.find(_w("tblW")) is None:  # "auto" is what Word assumes without it
        pr.append(new_el("w:tblW", {_w("w"): "0", _w("type"): "auto"}))
        _sort(pr, ORDER["tblPr"])
    tbl.append(g := new_el("w:tblGrid"))
    g.extend(new_el("w:gridCol", {_w("w"): str(round(w * 20))}) for w in grid)
    return Node(tbl)


def row(tbl, ex="", **kw):
    """Row of a table. kw: TRPR names and `xml`; `ex` is the original XML of its table-property exceptions."""
    tr = new_el("w:tr")
    tbl.el.append(tr)
    if ex:
        tr.append(exceptions := new_el("w:tblPrEx"))
        exceptions.extend(_parse(ex))
    if kw:
        tr.append(pr := new_el("w:trPr"))
        _apply(pr, TRPR, kw, [])
    return Node(tr)


def cell(tr, text=None, fmt=None, **kw):
    """Cell of a row. kw: TCPR names and `xml`. `text` makes it one paragraph with one run formatted by `fmt`; without
    it, fill the cell with para(cell, ...) (a cell needs at least one paragraph)."""
    tc = new_el("w:tc")
    tr.el.append(tc)
    if kw:
        tc.append(pr := new_el("w:tcPr"))
        _apply(pr, TCPR, kw, ORDER["tcPr"])
    node = Node(tc)
    if text is not None:
        para(node, text, fmt=fmt)
    return node
