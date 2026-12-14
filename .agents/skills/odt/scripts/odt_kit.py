#!/usr/bin/env python3
"""Helpers to edit and extend .odt documents (OpenDocument Text) as raw ODF XML while keeping the document's own
formatting. Counterpart of docx_kit.py: same names and call shapes where the concept maps.

Import from a document build script:

    sys.path.insert(0, os.environ["ODT_KIT"])
    from odt_kit import *
    doc = open_doc("source.odt")
    assert_no_review_markup(doc)      # stops on tracked changes: tracked changes are NOT supported
    use_theme("theme.json")           # palette produced by odt_theme.py (optional)
    ...
    save_doc(doc, "out/doc.odt")

Rules the helpers follow: find paragraphs and tables by their text (no-break spaces are normalised), edit at run level
so formatting survives, and raise instead of silently dropping fields, hyperlinks, images or tracked changes. Edits
are always written untracked. Styles are named by their display name ("Heading 1", "Text body"): paragraphs, tables,
cells and runs are lxml elements.

Colours are 6-hex strings without '#', or a palette role of T ("primary", "surface"...). Lengths are cm floats.
Fields (page number, date...) are computed by LibreOffice when the document is shown. The table of contents and the
caption numbers are written with their text; call refresh_fields(doc) as the last step before saving. Page numbers
in a TOC are NOT computed (they appear after Tools > Update > All Indexes in LibreOffice).
"""

import copy
import io
import re
import sys
from pathlib import Path

from lxml import etree

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "shared"))
from odf_core import Package, fill_text, get, pkg_of, prefixed, q, sub, xp  # noqa: E402
from odf_theme import hexcolor, load_palette  # noqa: E402
from odf_theme import ink as _ink  # noqa: E402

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
FIELDS = {
    "page-number": ("text:page-number", {"text:select-page": "current"}),
    "page-count": ("text:page-count", {}),
    "date": ("text:date", {}),
    "time": ("text:time", {}),
    "title": ("text:title", {}),
    "author": ("text:initial-creator", {}),
    "file-name": ("text:file-name", {"text:display": "name-and-extension"}),
}
# Elements whose text belongs to another container than the paragraph that holds them.
FOREIGN = {q(f"draw:{n}") for n in ("frame",)} | {q("text:note"), q("office:annotation")}


class Doc:
    """An open .odt: the body is the office:text element of content.xml."""

    def __init__(self, pkg):
        if pkg.kind != "text":
            raise ValueError("not a text document")
        self.pkg = pkg
        pkg.xml("content.xml")  # parse both parts so pkg_of works on their elements
        pkg.xml("styles.xml")

    @property
    def body(self):
        return self.pkg.body

    @property
    def element(self):
        return self.pkg.content

    def save(self, path):
        _collect_garbage(self.pkg)
        self.pkg.save(path)


def open_doc(path):
    return Doc(Package.open(path))


def template(path):
    """A document with the styles and page layout of path (an .odt or .ott) and an empty body."""
    import tempfile

    import odt_new

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "t.odt"
        odt_new.new_document(out, template=path)
        return open_doc(out)


def save_doc(doc, path):
    doc.save(path)


def use_theme(path):
    """Load the 'palette' of a theme.json written by odt_theme.py into T (missing keys keep defaults)."""
    return load_palette(T, path)


def ink(fill):
    """Readable text colour on a given fill."""
    return _ink(T, fill)


def _hex(c: str) -> str:
    return hexcolor(T, c)


def _collect_garbage(pkg):
    keep = {h.removeprefix("./").rstrip("/") for root in (pkg.content, pkg.styles) for h in xp(root, "//@xlink:href")}
    for name in pkg.names():
        if name.startswith("Pictures/") and name not in keep:
            pkg.drop(name)


# ---------------------------------------------------------------- styles


def style_name(doc, *names):
    """Internal name of a paragraph/character style given by display name ('Heading 1') or internal name. With
    several names the first one the document defines wins (documents from other applications lack some styles)."""
    for name in names:
        enc = name.replace(" ", "_20_")
        for root in (doc.pkg.styles, doc.pkg.content):
            for st in xp(root, "//style:style"):
                if name in (get(st, "style:display-name"), get(st, "style:name")) or enc == get(st, "style:name"):
                    return get(st, "style:name")
    raise KeyError(f"no style {' / '.join(names)!r}; available: {style_names(doc)}")


def style_names(doc):
    return [
        get(s, "style:display-name") or get(s, "style:name") for s in xp(doc.pkg.styles, "//office:styles/style:style")
    ]


def _style_el(pkg, name):
    for root in (pkg.content, pkg.styles):
        hit = xp(root, f'//style:style[@style:name="{name}"]')
        if hit:
            return hit[0]
    return None


def _outline_level(pkg, name):
    """Outline level of a heading style (own or inherited), or None for a body style."""
    while name:
        st = _style_el(pkg, name)
        if st is None:
            return None
        if lvl := get(st, "style:default-outline-level"):
            return int(lvl)
        name = get(st, "style:parent-style-name")
    return None


def heading_level(par):
    """1-9 for a heading (text:h or a paragraph on a heading style), 0 for body text."""
    if par.tag == q("text:h"):
        return int(get(par, "text:outline-level", "1"))
    return _outline_level(pkg_of(par), get(par, "text:style-name")) or 0


def style_of(par):
    """Display name of the paragraph's named style (automatic styles of LibreOffice files resolve to their parent)."""
    pkg = pkg_of(par)
    name = get(par, "text:style-name")
    st = _style_el(pkg, name)
    while st is not None and xp(
        pkg.content, f'office:automatic-styles/style:style[@style:name="{get(st, "style:name")}"]'
    ):
        parent = get(st, "style:parent-style-name")
        if not parent:
            return "Standard"
        st = _style_el(pkg, parent)
    return (get(st, "style:display-name") or get(st, "style:name")) if st is not None else name


# ---------------------------------------------------------------- finding & text


def norm(s):
    """Text as compared by find_*: no-break spaces (U+00A0, U+202F) become plain spaces."""
    return s.replace("\u00a0", " ").replace("\u202f", " ")


def text_of(par):
    """Visible text of a paragraph or heading (fields count with their cached text; frames and notes do not)."""
    out = [par.text or ""]

    def walk(node):
        for child in node:
            if child.tag == q("text:s"):
                out.append(" " * int(get(child, "text:c", "1")))
            elif child.tag == q("text:tab"):
                out.append("\t")
            elif child.tag == q("text:line-break"):
                out.append("\n")
            elif child.tag not in FOREIGN:
                out.append(child.text or "")
                walk(child)
            out.append(child.tail or "")

    walk(par)
    return "".join(out)


def _in(node, tags, stop):
    return any(a.tag in tags for a in node.iterancestors() if a is not stop and a.tag != q("office:text"))


def paragraphs(doc, tables=False):
    """Body paragraphs and headings in document order. Table cells only with tables=True; table-of-contents entries,
    frames and notes never."""
    skip = {q("text:table-of-content"), q("text:illustration-index"), q("text:index-body"), *FOREIGN}
    if not tables:
        skip.add(q("table:table"))
    return [p for p in xp(doc.body, ".//text:p | .//text:h") if not _in(p, skip, doc.body)]


def tables(doc):
    return [
        t
        for t in xp(doc.body, ".//table:table")
        if not _in(t, {q("table:table"), q("text:table-of-content")}, doc.body)
    ]


def find_para(doc, prefix, nth=0, tables=False):
    """Paragraph whose text starts with prefix (the nth match)."""
    p = norm(prefix)
    hits = [x for x in paragraphs(doc, tables) if norm(text_of(x)).startswith(p)]
    if len(hits) <= nth:
        raise KeyError(f"no paragraph #{nth} starting with {prefix!r}")
    return hits[nth]


def find_heading(doc, prefix, level=None, nth=0):
    p = norm(prefix)
    hits = [
        x
        for x in paragraphs(doc)
        if heading_level(x) and (level is None or heading_level(x) == level) and norm(text_of(x)).startswith(p)
    ]
    if len(hits) <= nth:
        raise KeyError(f"no heading #{nth} starting with {prefix!r}")
    return hits[nth]


def _slots(par):
    """(node, 'text'|'tail') pairs holding the plain text of the paragraph's runs (spans and links included)."""
    yield par, "text"
    for node in par.iterdescendants():
        if any(a.tag in FOREIGN for a in node.iterancestors()):
            continue
        if node.tag in (q("text:span"), q("text:a")):
            yield node, "text"
        yield node, "tail"


def replace(par, old, new):
    """Substring replacement inside a single run (keeps formatting). Raises if old spans runs."""
    o = norm(old)
    for node, attr in _slots(par):
        value = getattr(node, attr)
        if value and o in norm(value) and not (node is par and attr == "tail"):
            setattr(node, attr, norm(value).replace(o, new))
            return par
    raise KeyError(f"{old!r} not found in a single run of {text_of(par)[:40]!r}")


def replace_all(doc, old, new):
    """replace() over every paragraph (tables included) where old sits in one run; returns the count."""
    n = 0
    for p in paragraphs(doc, tables=True):
        while True:
            try:
                replace(p, old, new)
            except KeyError:
                break
            n += 1
            if norm(old) in norm(new):
                break
    return n


_DROP = {
    q("text:a"),
    q("text:bookmark-ref"),
    q("text:sequence"),
    q("text:note"),
    q("draw:frame"),
    q("text:page-number"),
}


def set_text(par, text, force=False):
    """Replace a paragraph's text keeping the first run's formatting. Refuses to drop links, fields, notes or images
    unless force=True."""
    lost = [c.tag.split("}")[1] for c in par.iterdescendants() if c.tag in _DROP]
    if lost and not force:
        raise ValueError(f"paragraph holds {sorted(set(lost))}: they would be lost (force=True to drop them)")
    span = next(iter(xp(par, "text:span")), None)
    style = get(span, "text:style-name") if span is not None else None
    keep = [c for c in par if c.tag in (q("text:bookmark"), q("text:bookmark-start"), q("text:bookmark-end"))]
    for child in list(par):
        par.remove(child)
    par.text = None
    holder = sub(par, "text:span", {"text:style-name": style}) if style else par
    fill_text(holder, text)
    for b in keep:
        par.append(b)
    return par


def _runs(parent, runs, pkg=None):
    """Append runs: str, or (text, {bold, italic, color, size, font, href}) tuples."""
    pkg = pkg or pkg_of(parent)
    if isinstance(runs, str):
        runs = [runs]
    for r in runs:
        text, fmt = (r, {}) if isinstance(r, str) else r
        if href := fmt.get("href"):
            node = sub(
                parent, "text:a", {"xlink:type": "simple", "xlink:href": href, "text:style-name": "Internet_20_link"}
            )
            fill_text(node, text)
            continue
        props = {}
        if fmt.get("bold"):
            props["fo:font-weight"] = "bold"
        if fmt.get("italic"):
            props["fo:font-style"] = "italic"
        if fmt.get("color"):
            props["fo:color"] = _hex(fmt["color"])
        if fmt.get("size"):
            props["fo:font-size"] = f"{fmt['size']}pt"
        if fmt.get("font"):
            props["style:font-name"] = fmt["font"]
        if props:
            node = sub(parent, "text:span", {"text:style-name": pkg.auto_style("text", {"text": props})})
            fill_text(node, text)
        else:
            _fill_inline(parent, text)


def _fill_inline(parent, text):
    """Plain text appended after the current last child (tail) or into parent.text."""
    tmp = etree.Element(q("text:span"))
    fill_text(tmp, text)
    if len(parent):
        parent[-1].tail = (parent[-1].tail or "") + (tmp.text or "")
    else:
        parent.text = (parent.text or "") + (tmp.text or "")
    for child in tmp:
        parent.append(child)


def _new_paragraph(doc, text, style):
    if style is None:
        style = "Text body"
    name = style_name(doc, style)
    lvl = _outline_level(doc.pkg, name)
    if lvl:
        p = etree.Element(q("text:h"), {q("text:style-name"): name, q("text:outline-level"): str(lvl)})
    else:
        p = etree.Element(q("text:p"), {q("text:style-name"): name})
    _runs(p, text, doc.pkg)
    return p


def insert_paragraph_after(par, text, style=None):
    """New paragraph after par (style: display name, default: par's own). text may be runs (see append_paragraph)."""
    doc = _DocShim(par)
    p = _new_paragraph(doc, text, style or style_of(par))
    par.addnext(p)
    return p


def insert_paragraph_before(par, text, style=None):
    doc = _DocShim(par)
    p = _new_paragraph(doc, text, style or style_of(par))
    par.addprevious(p)
    return p


class _DocShim:
    """The package of an element, shaped like a Doc for the helpers that only need styles."""

    def __init__(self, node):
        self.pkg = pkg_of(node)
        self.body = self.pkg.body


def delete_paragraph(par):
    """Remove a paragraph; refuses when it holds the only copy of a bookmark target."""
    if xp(par, ".//text:bookmark | .//text:bookmark-start"):
        names = xp(par, ".//text:bookmark/@text:name | .//text:bookmark-start/@text:name")
        refs = [
            n
            for n in names
            if xp(pkg_of(par).body, f'.//text:bookmark-ref[@text:ref-name="{n}"] | .//text:a[@xlink:href="#{n}"]')
        ]
        if refs:
            raise ValueError(f"paragraph holds bookmark(s) {refs} that are referenced elsewhere")
    par.getparent().remove(par)


def section_blocks(heading):
    """The heading and the siblings after it up to the next heading of the same or a higher level."""
    level = heading_level(heading)
    blocks = [heading]
    for sib in heading.itersiblings():
        if sib.tag in (q("text:h"), q("text:p")) and 0 < heading_level(sib) <= level:
            break
        blocks.append(sib)
    return blocks


def delete_section(heading):
    for b in section_blocks(heading):
        b.getparent().remove(b)


# ---------------------------------------------------------------- append (documents built from scratch)


def append_paragraph(doc, text, style=None):
    """Paragraph at the end of the body. text: a str or runs [str | (text, {bold, italic, color, size, font, href})]."""
    p = _new_paragraph(doc, text, style)
    doc.body.append(p)
    return p


def append_heading(doc, text, level=1):
    return append_paragraph(doc, text, f"Heading {level}")


def append_list(doc, items, style="List Bullet"):
    """Bullet list at the end of the body; items are str or runs."""
    name = style_name(doc, style)
    lst = sub(doc.body, "text:list", {"text:style-name": name})
    for it in items:
        li = sub(lst, "text:list-item")
        p = sub(li, "text:p", {"text:style-name": name})
        _runs(p, it, doc.pkg)
    return lst


def page_break(doc):
    """An empty paragraph that starts a new page."""
    st = doc.pkg.auto_style("paragraph", {"paragraph": {"fo:break-before": "page"}})
    return sub(doc.body, "text:p", {"text:style-name": st})


# ---------------------------------------------------------------- tables


def _cells(tr):
    return xp(tr, "table:table-cell | table:covered-table-cell")


def _rows(table):
    return xp(table, ".//table:table-row")


def cell_text(cell):
    return "\n".join(text_of(p) for p in xp(cell, "text:p | text:h"))


def row_texts(table):
    return [[cell_text(c) for c in _cells(tr)] for tr in _rows(table)]


def find_table(doc, header_text, nth=0):
    """Table whose first row has a cell starting with header_text."""
    h = norm(header_text)
    hits = [t for t in tables(doc) if any(norm(x).startswith(h) for x in row_texts(t)[0])]
    if len(hits) <= nth:
        raise KeyError(f"no table #{nth} with a header starting with {header_text!r}")
    return hits[nth]


def set_cell(cell, text):
    """Replace a cell's text keeping its first paragraph's formatting."""
    paras = xp(cell, "text:p")
    if not paras:
        raise ValueError("cell has no paragraph")
    for extra in paras[1:]:
        cell.remove(extra)
    set_text(paras[0], str(text))
    return cell


def add_row(table, values, like=-1):
    """Append a row cloned from row `like` (default: the last) with new texts."""
    rows = _rows(table)
    model = rows[like]
    new = copy.deepcopy(model)
    for c, v in zip(_cells(new), values, strict=True):
        set_cell(c, v)
    rows[-1].addnext(new)
    return new


def delete_row(table, row):
    """Remove a row by 0-based index (or element); refuses to leave the table empty."""
    rows = _rows(table)
    tr = rows[row] if isinstance(row, int) else row
    if len(rows) == 1:
        raise ValueError("cannot delete the only row of a table")
    tr.getparent().remove(tr)


def _cell_props(pkg, cell):
    st = _style_el(pkg, get(cell, "table:style-name"))
    props = xp(st, "style:table-cell-properties") if st is not None else []
    return dict(props[0].attrib) if props else {}


def shade_cell(cell, color):
    """Background colour of a cell (palette role or hex)."""
    pkg = pkg_of(cell)
    props = {prefixed(k): v for k, v in _cell_props(pkg, cell).items()}
    props["fo:background-color"] = _hex(color)
    cell.set(q("table:style-name"), pkg.auto_style("table-cell", {"table-cell": props}))
    return cell


def add_table(doc, rows, after=None, header=True, header_fill=None, widths=None):
    """Table with thin borders, header row on header_fill (default: primary). Inserted after the element `after`,
    or at the end of the body. widths: column widths in cm (default: equal, 16 cm in all)."""
    pkg = doc.pkg
    ncol = len(rows[0])
    widths = widths or [16 / ncol] * ncol
    fill = header_fill or "primary"
    tstyle = pkg.auto_style("table", {"table": {"style:width": f"{sum(widths)}cm", "table:align": "left"}})
    tbl = etree.Element(q("table:table"), {q("table:style-name"): tstyle})
    for w in widths:
        sub(
            tbl,
            "table:table-column",
            {"table:style-name": pkg.auto_style("table-column", {"table-column": {"style:column-width": f"{w}cm"}})},
        )
    border = f"0.05pt solid {_hex('border')}"
    pad = {
        "fo:padding-left": "0.15cm",
        "fo:padding-right": "0.15cm",
        "fo:padding-top": "0.08cm",
        "fo:padding-bottom": "0.08cm",
    }
    holder = sub(tbl, "table:table-header-rows") if header else tbl
    for i, row in enumerate(rows):
        head = header and i == 0
        tr = sub(holder if head else tbl, "table:table-row")
        for val in row:
            bg = _hex(fill) if head else (_hex("surface") if i % 2 == 0 else "#FFFFFF")
            cs = pkg.auto_style("table-cell", {"table-cell": {"fo:background-color": bg, "fo:border": border, **pad}})
            c = sub(tr, "table:table-cell", {"table:style-name": cs, "office:value-type": "string"})
            p = sub(
                c,
                "text:p",
                {
                    "text:style-name": style_name(
                        doc,
                        *(("Table Heading", "Table Contents", "Standard") if head else ("Table Contents", "Standard")),
                    )
                },
            )
            if head:
                _runs(p, [(str(val), {"color": ink(fill), "bold": True})], pkg)
            else:
                fill_text(p, str(val))
        if head and header:
            holder = tbl
    _insert(doc, tbl, after)
    return tbl


def _insert(doc, el, after):
    if after is None:
        doc.body.append(el)
    else:
        after.addnext(el)


# ---------------------------------------------------------------- images, links, fields, references


def add_image(doc, path, after, alt, width_cm=None):
    """Picture in its own paragraph after `after`, with alt text; width in cm (default: 16, or the image's own
    size when smaller); returns the paragraph."""
    from PIL import Image

    data = Path(path).read_bytes()
    if Path(path).suffix.lower() == ".svg":
        ratio = 1.0
    else:
        with Image.open(io.BytesIO(data)) as im:
            ratio = im.width / im.height
    w = width_cm or 12.0
    href = doc.pkg.add_picture(data, Path(path).suffix)
    p = etree.Element(q("text:p"), {q("text:style-name"): style_name(doc, "Standard")})
    n = len(xp(doc.body, ".//draw:frame")) + 1
    frame = {"draw:style-name": _frame_style(doc), "draw:name": f"Image{n}", "text:anchor-type": "as-char"}
    fr = sub(p, "draw:frame", {**frame, "svg:width": f"{w}cm", "svg:height": f"{round(w / ratio, 3)}cm"})
    sub(
        fr, "draw:image", {"xlink:href": href, "xlink:type": "simple", "xlink:show": "embed", "xlink:actuate": "onLoad"}
    )
    sub(fr, "svg:desc", text=alt)
    _insert(doc, p, after)
    return p


def _frame_style(doc):
    return doc.pkg.auto_style(
        "graphic",
        {"graphic": {"style:vertical-pos": "top", "style:vertical-rel": "baseline", "fo:margin-top": "0cm"}},
        prefix="fr",
    )


def add_hyperlink(doc, par, text, url=None, anchor=None):
    """Link at the end of par: an external url or an in-document bookmark (anchor)."""
    if (url is None) == (anchor is None):
        raise ValueError("give exactly one of url / anchor")
    a = sub(
        par,
        "text:a",
        {"xlink:type": "simple", "xlink:href": url or f"#{anchor}", "text:style-name": "Internet_20_link"},
    )
    fill_text(a, text)
    return a


def add_field(par, kind, result=""):
    """Field at the end of par: page-number, page-count, date, time, title, author, file-name."""
    if kind not in FIELDS:
        raise KeyError(f"field kind must be one of {', '.join(FIELDS)}")
    tag, attrs = FIELDS[kind]
    return sub(par, tag, attrs, text=result)


def add_bookmark(doc, par, name):
    """Bookmark around the whole paragraph."""
    if name in bookmark_names(doc.body):
        raise ValueError(f"bookmark {name!r} already exists")
    start = etree.Element(q("text:bookmark-start"), {q("text:name"): name})
    start.tail, par.text = par.text, None
    par.insert(0, start)
    sub(par, "text:bookmark-end", {"text:name": name})
    return par


def bookmark_names(root):
    return xp(root, ".//text:bookmark/@text:name | .//text:bookmark-start/@text:name")


def _flow(node):
    """Document-order events of a paragraph: ('text', str) and ('start'|'end', bookmark name)."""
    if node.text:
        yield "text", node.text
    for child in node:
        if child.tag == q("text:bookmark-start"):
            yield "start", get(child, "text:name")
        elif child.tag == q("text:bookmark-end"):
            yield "end", get(child, "text:name")
        elif child.tag == q("text:s"):
            yield "text", " " * int(get(child, "text:c", "1"))
        elif child.tag == q("text:tab"):
            yield "text", "\t"
        elif child.tag not in FOREIGN:
            yield from _flow(child)
        if child.tail:
            yield "text", child.tail


def bookmark_text(doc, name):
    """Text between a bookmark's start and end (a point bookmark has none)."""
    start = xp(doc.body, f'.//text:bookmark-start[@text:name="{name}"]')
    if not start:
        if name in bookmark_names(doc.body):
            return ""
        raise KeyError(f"no bookmark {name!r}")
    on, out = False, []
    for kind, value in _flow(start[0].getparent()):
        if kind == "start" and value == name:
            on = True
        elif kind == "end" and value == name:
            break
        elif kind == "text" and on:
            out.append(value)
    return "".join(out)


def add_ref(doc, par, bookmark, fmt="text"):
    """Cross-reference to a bookmark at the end of par; fmt: text | page | number (cached: the bookmark's text)."""
    cached = bookmark_text(doc, bookmark) if fmt == "text" else "1"
    return sub(par, "text:bookmark-ref", {"text:ref-name": bookmark, "text:reference-format": fmt}, text=cached)


def add_caption(block, label, text, where="after"):
    """Numbered caption (label 'Table', 'Figure'...) after or before a table or picture paragraph; renumbers all."""
    doc = _DocShim(block)
    p = etree.Element(q("text:p"), {q("text:style-name"): style_name(doc, "Caption", "Standard")})
    p.text = f"{label} "
    seq = sub(
        p,
        "text:sequence",
        {
            "text:name": label,
            "text:ref-name": f"ref{label}{id(p)}",
            "text:formula": f"ooow:{label}+1",
            "style:num-format": "1",
        },
        text="1",
    )
    seq.tail = f": {text}"
    (block.addnext if where == "after" else block.addprevious)(p)
    _renumber(doc.body)
    return p


def _renumber(body):
    """Number the sequences (captions) 1, 2, 3 in document order, except those that restart per chapter."""
    chaptered = set(xp(body, ".//text:sequence-decl[@text:display-outline-level != '0']/@text:name"))
    counts = {}
    for seq in xp(body, ".//text:sequence"):
        name = get(seq, "text:name")
        if name in chaptered:
            continue
        counts[name] = counts.get(name, 0) + 1
        seq.text = str(counts[name])


def add_toc(doc, after, levels=3):
    """Table of contents after `after`, listing the headings up to `levels` (without page numbers)."""
    toc = etree.Element(q("text:table-of-content"), {q("text:name"): "Contents_kit1", q("text:protected"): "false"})
    src = sub(toc, "text:table-of-content-source", {"text:outline-level": str(levels)})
    sub(
        src,
        "text:index-title-template",
        {"text:style-name": style_name(doc, "Contents Heading", "Index Heading", "Standard")},
        text="Contents",
    )
    sub(
        sub(toc, "text:index-body"),
        "text:index-title",
        {"text:style-name": "Standard", "text:name": "Table of Contents1_Head"},
    )
    after.addnext(toc)
    _fill_toc(doc, toc)
    return toc


def _fill_toc(doc, toc):
    body = xp(toc, "text:index-body")[0]
    for child in list(body):
        if child.tag != q("text:index-title"):
            body.remove(child)
    title = (xp(body, "text:index-title") or [None])[0]
    if title is None:
        title = etree.Element(
            q("text:index-title"), {q("text:style-name"): "Standard", q("text:name"): "Contents_kit1_Head"}
        )
        body.insert(0, title)
    for child in list(title):
        title.remove(child)
    sub(
        title,
        "text:p",
        {"text:style-name": style_name(doc, "Contents Heading", "Index Heading", "Standard")},
        text="Contents",
    )
    levels = int(get(xp(toc, "text:table-of-content-source")[0], "text:outline-level", "3"))
    for h in paragraphs(doc):
        if 0 < heading_level(h) <= levels:
            p = sub(
                body, "text:p", {"text:style-name": style_name(doc, f"Contents {min(heading_level(h), 9)}", "Standard")}
            )
            fill_text(p, text_of(h))


def refresh_fields(doc):
    """Recompute what the file stores as text: caption numbers, entries of the tables of contents this kit made
    (a TOC written by LibreOffice keeps its entries and page numbers: update it there), cached bookmark references."""
    _renumber(doc.body)
    for toc in xp(doc.body, './/text:table-of-content[starts-with(@text:name, "Contents_kit")]'):
        _fill_toc(doc, toc)
    for ref in xp(doc.body, './/text:bookmark-ref[@text:reference-format="text"]'):
        ref.text = bookmark_text(doc, get(ref, "text:ref-name"))


def iter_fields(root):
    """Dicts {kind, name, result, node} for fields and references of a part (body or a header/footer)."""
    tags = [
        "text:bookmark-ref",
        "text:sequence",
        "text:page-number",
        "text:page-count",
        "text:date",
        "text:time",
        "text:title",
        "text:initial-creator",
        "text:file-name",
    ]
    for node in xp(root, " | ".join(f".//{t}" for t in tags)):
        yield {
            "kind": node.tag.split("}")[1],
            "name": get(node, "text:ref-name") or get(node, "text:name"),
            "result": "".join(node.itertext()),
            "node": node,
        }


def set_header_footer_text(doc, text, where="footer", master=None):
    """Text of the header or footer of a master page (default: the first). {page} and {pages} become fields."""
    ms = xp(doc.pkg.styles, "office:master-styles/style:master-page")
    m = next(x for x in ms if master in (None, get(x, "style:name"))) if ms else None
    if m is None:
        raise KeyError("no master page")
    for old in xp(m, f"style:{where}"):
        m.remove(old)
    box = sub(m, f"style:{where}")
    p = sub(box, "text:p", {"text:style-name": style_name(doc, where.capitalize(), "Standard")})
    last = None
    for tok in re.split(r"(\{pages?\})", text):
        if tok in ("{page}", "{pages}"):
            tag, attrs = FIELDS["page-number" if tok == "{page}" else "page-count"]
            last = sub(p, tag, attrs, text="1")
        elif last is None:
            p.text = (p.text or "") + tok
        else:
            last.tail = (last.tail or "") + tok
    return p


# ---------------------------------------------------------------- review markup


def review_markup(doc):
    """Counts of what the file holds that this kit never writes: {'tracked changes': n, 'comments': n}."""
    return {
        "tracked changes": len(xp(doc.body, ".//text:changed-region")),
        "comments": len(xp(doc.body, ".//office:annotation")),
    }


class ReviewMarkupError(Exception):
    pass


def assert_no_review_markup(doc, allow_review_markup=False):
    found = {k: v for k, v in review_markup(doc).items() if v and k == "tracked changes"}
    if found and not allow_review_markup:
        raise ReviewMarkupError(
            f"document has {found}: tracked changes are not supported (accept or reject them first)"
        )
