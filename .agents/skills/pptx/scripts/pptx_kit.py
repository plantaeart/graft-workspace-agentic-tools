#!/usr/bin/env python3
"""Helpers to edit and extend .pptx decks with python-pptx while keeping the deck's own style.

Import from a deck build script:

    sys.path.insert(0, os.environ["PPTX_KIT"])
    from pptx_kit import *
    use_theme("theme.json")          # palette produced by pptx_theme.py (optional)

All positions and sizes are EMU ints (914400 per inch, 360000 per cm): use cm()/inch(); line widths too: pt().
Colours are 6-hex strings without '#'. Paragraph specs passed to box()/text():
    paras = [[(text, size_pt, bold, color_or_None[, align "l"|"c"|"r"[, font]]), ...run...], ...paragraph...]
A None colour picks a readable ink for the fill (ink()); font is a family name (e.g. "Consolas"), None = theme font.
Graphical components (cards, flows, lanes, legends ...) working on both pptx and odp: .agents/shared/slide_components.
"""

import copy
import hashlib
import io
import json
from pathlib import Path

from PIL import Image
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
from pptx.enum.dml import MSO_LINE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.oxml.ns import qn
from pptx.util import Cm, Emu, Inches, Pt

# Neutral defaults; use_theme() overrides them with the deck's palette.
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


def use_theme(path):
    """Load the 'palette' of a theme.json written by pptx_theme.py into T (missing keys keep defaults)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    T.update({k: v for k, v in data.get("palette", {}).items() if v})
    return T


def cm(v):
    return int(Cm(v))


def inch(v):
    return int(Inches(v))


def pt(v):
    """Line width in points -> EMU (box line_w, arrow w)."""
    return int(Pt(v))


def cols(n, x0, width, gap):
    """Split [x0, x0+width] into n columns separated by gap: [(x, w), ...]."""
    w = (width - gap * (n - 1)) // n
    return [(x0 + i * (w + gap), w) for i in range(n)]


def _rgb(h):
    return RGBColor.from_string(h)


def luminance(h):
    r, g, b = (int(h[i : i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ink(fill):
    """Readable text colour on a given fill."""
    return T["text"] if fill is None or luminance(fill) > 0.6 else T["white"]


# ---------------------------------------------------------------- finding & text


def norm(s):
    """Text as compared by find(): no-break spaces (U+00A0, U+202F) become plain spaces."""
    return s.replace("\u00a0", " ").replace("\u202f", " ")


def iter_shapes(shapes):
    """All shapes, recursing into groups."""
    for sh in shapes:
        yield sh
        if sh.shape_type == 6:  # group
            yield from iter_shapes(sh.shapes)


def find_all(slide, prefix):
    p = norm(prefix)
    return [s for s in iter_shapes(slide.shapes) if s.has_text_frame and norm(s.text_frame.text).startswith(p)]


def find(slide, prefix, nth=0):
    """Shape whose text starts with prefix. Text is the stable key: shape names repeat inside a slide."""
    hits = find_all(slide, prefix)
    if len(hits) <= nth:
        seen = [s.text_frame.text[:40] for s in iter_shapes(slide.shapes) if s.has_text_frame and s.text_frame.text]
        raise KeyError(f"no shape #{nth} starting with {prefix!r}; texts on slide: {seen}")
    return hits[nth]


def set_para(p, text):
    """Replace a paragraph's text keeping the first run's formatting."""
    runs = p.runs
    if not runs:
        r = p.add_run()
        r.text = text
        return
    runs[0].text = text
    for r in runs[1:]:
        r._r.getparent().remove(r._r)


def set_paras(shape, texts):
    """Set paragraph texts by index; missing paragraphs are cloned from the last one, extra ones removed."""
    tf = shape.text_frame
    while len(tf.paragraphs) < len(texts):
        last = tf.paragraphs[-1]._p
        last.addnext(copy.deepcopy(last))
    for p, t in zip(tf.paragraphs, texts, strict=False):  # more paragraphs than texts: extras removed below
        set_para(p, t)
    for p in tf.paragraphs[len(texts) :]:
        p._p.getparent().remove(p._p)
    return shape


def add_para(shape, text):
    """Append a paragraph formatted like the shape's last one (bullets, spacing, run style)."""
    last = shape.text_frame.paragraphs[-1]._p
    last.addnext(copy.deepcopy(last))
    set_para(shape.text_frame.paragraphs[-1], text)
    return shape


def replace(slide, prefix, old, new, nth=0):
    """Substring replacement inside a single run (keeps formatting). Raises if old spans runs."""
    sh = find(slide, prefix, nth)
    o = norm(old)
    for p in sh.text_frame.paragraphs:
        for r in p.runs:
            if o in norm(r.text):
                r.text = norm(r.text).replace(o, new)
                return sh
    raise KeyError(f"{old!r} not found in a single run of {prefix!r}")


# ---------------------------------------------------------------- shapes


def fill_paras(tf, paras, space_after=2):
    """Write paragraph specs into a text frame (see module doc). Empty runs are skipped so blank
    lines keep their own size instead of the 18 pt default."""
    for i, runs in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(space_after)
        align = "l"
        for run in runs:
            t, size, bold, color = run[:4]
            if len(run) > 4:
                align = run[4]
            if t == "":
                p.font.size = Pt(size)
                continue
            r = p.add_run()
            r.text = t
            r.font.size = Pt(size)
            r.font.bold = bold
            r.font.color.rgb = _rgb(color or tf._parent_fill_ink)
            if len(run) > 5 and run[5]:
                r.font.name = run[5]
        p.alignment = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}[align]


BOX_PAD = (108000, 18000, 90000, 18000)  # left, top, right, bottom insets (EMU) of box() text
NO_PAD = (0, 0, 0, 0)
# Shape names shared with odp_kit, so the same call works on both formats.
SHAPE_NAMES = {
    "round": MSO_SHAPE.ROUNDED_RECTANGLE,
    "rect": MSO_SHAPE.RECTANGLE,
    "oval": MSO_SHAPE.OVAL,
    "chevron": MSO_SHAPE.CHEVRON,
    "pentagon": MSO_SHAPE.PENTAGON,
}


def box(
    slide,
    x,
    y,
    w,
    h,
    paras=(),
    fill: str | None = "surface",
    line: str | None = "border",
    line_w=12700,
    dash=False,
    shape=MSO_SHAPE.ROUNDED_RECTANGLE,
    radius=0.08,
    anchor="ctr",
    ins=BOX_PAD,
):
    """Shape with optional text. fill/line accept palette keys ('primary') or hex; None = no fill/line.
    shape: an MSO_SHAPE or a name shared with odp_kit: 'round' | 'rect' | 'oval' | 'chevron' | 'pentagon'."""
    fill, line = (T.get(fill, fill) if fill else None), (T.get(line, line) if line else None)
    shape = SHAPE_NAMES[shape] if isinstance(shape, str) else shape
    s = slide.shapes.add_shape(shape, Emu(x), Emu(y), Emu(w), Emu(h))
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = radius
    s.shadow.inherit = False
    if fill:
        s.fill.solid()
        s.fill.fore_color.rgb = _rgb(fill)
    else:
        s.fill.background()
    if line:
        s.line.color.rgb = _rgb(line)
        s.line.width = Emu(line_w)
        if dash:
            s.line.dash_style = MSO_LINE.DASH
    else:
        s.line.fill.background()
    tf = s.text_frame
    tf.word_wrap = True
    tf.margin_left, tf.margin_top, tf.margin_right, tf.margin_bottom = (Emu(v) for v in ins)
    tf.vertical_anchor = {"ctr": MSO_ANCHOR.MIDDLE, "t": MSO_ANCHOR.TOP, "b": MSO_ANCHOR.BOTTOM}[anchor]
    tf._parent_fill_ink = ink(fill)
    fill_paras(tf, paras)
    return s


def text(slide, x, y, w, h, paras, anchor="t"):
    """Frameless text box (no padding, so it aligns with neighbouring shapes)."""
    return box(slide, x, y, w, h, paras, fill=None, line=None, shape=MSO_SHAPE.RECTANGLE, anchor=anchor, ins=NO_PAD)


def pill(
    slide,
    x,
    y,
    w,
    h,
    label,
    fill: str | None = "surface",
    line: str | None = "secondary",
    size=10,
    color=None,
    bold=True,
    dash=False,
):
    """Rounded label / tag / chip."""
    return box(
        slide,
        x,
        y,
        w,
        h,
        [[(label, size, bold, color, "c")]],
        fill=fill,
        line=line,
        radius=0.5,
        dash=dash,
        ins=(36000, 0, 36000, 0),
    )


def circle(slide, cx, cy, d, label="", fill="primary", size=11, color=None):
    """Circle centred on (cx, cy), e.g. a numbered step or timeline dot."""
    return box(
        slide,
        cx - d // 2,
        cy - d // 2,
        d,
        d,
        [[(label, size, True, color, "c")]] if label else (),
        fill=fill,
        line=None,
        shape=MSO_SHAPE.OVAL,
        ins=NO_PAD,
    )


def step(slide, x, y, w, h, label, first=False, fill="primary", size=13, color=None, dash=False):
    """Chevron step of a process chain (first=True gives the flat-backed pentagon).
    No text inset: chevron geometry already narrows the text area."""
    return box(
        slide,
        x,
        y,
        w,
        h,
        [[(label, size, True, color, "c")]],
        fill=fill,
        line="muted" if dash else None,
        dash=dash,
        shape=MSO_SHAPE.PENTAGON if first else MSO_SHAPE.CHEVRON,
        ins=NO_PAD,
    )


def arrow(slide, x1, y1, x2, y2, color="muted", w=19050, dash=False, head=True):
    """Straight connector with a triangle head at (x2, y2)."""
    color = T.get(color, color)
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Emu(x1), Emu(y1), Emu(x2), Emu(y2))
    c.line.color.rgb = _rgb(color)
    c.line.width = Emu(w)
    if dash:
        c.line.dash_style = MSO_LINE.DASH
    if head:
        ln = c.line._get_or_add_ln()
        ln.append(ln.makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"}))
    return c


def curve(slide, pts, color="secondary", w=28575, dash=False):
    """Open polyline through pts [(x, y), ...]; 30+ points look smooth. For illustrative trends."""
    color = T.get(color, color)
    fb = slide.shapes.build_freeform(pts[0][0], pts[0][1], scale=1.0)
    fb.add_line_segments(pts[1:], close=False)
    s = fb.convert_to_shape()
    s.fill.background()
    s.shadow.inherit = False
    s.line.color.rgb = _rgb(color)
    s.line.width = Emu(w)
    if dash:
        s.line.dash_style = MSO_LINE.DASH
    return s


def s_curve(x0, y0, x1, y1, n=40, steep=9.0):
    """Points of a logistic S-curve from (x0, y0) to (x1, y1) (y in EMU, slide y grows downward)."""
    import math

    lo, hi = 1 / (1 + math.exp(steep / 2)), 1 / (1 + math.exp(-steep / 2))
    pts = []
    for k in range(n + 1):
        t = k / n
        v = (1 / (1 + math.exp(-steep * (t - 0.5))) - lo) / (hi - lo)
        pts.append((int(x0 + t * (x1 - x0)), int(y0 + v * (y1 - y0))))
    return pts


# ---------------------------------------------------------------- icons & drawn visuals

_SVG_EXT = "{96DAC541-7B7A-43D3-8B79-37D633B846F1}"
_ASVG = "http://schemas.microsoft.com/office/drawing/2016/SVG/main"
_svg_parts = {}  # (package id, svg sha1, colour) -> Part: one media part per icon and colour


def icon(slide, svg, cx, cy, size, color="primary"):
    """SVG icon (e.g. Lucide, fetched with `just icons`) as a native picture centred on (cx, cy), 'currentColor'
    replaced by color. PowerPoint 2016+ draws the SVG and can recolour it; the PNG fallback is transparent, so
    viewers without SVG support (LibreOffice, Google Slides) show nothing."""
    color = T.get(color, color)
    raw = Path(svg).read_text(encoding="utf-8")
    blob = raw.replace("currentColor", f"#{color}").encode()
    pkg = slide.part.package
    key = (id(pkg), hashlib.sha1(blob).hexdigest()[:10], color)
    if key not in _svg_parts:
        uri = PackURI(f"/ppt/media/icon-{Path(svg).stem}-{key[1]}.svg")
        # a deck built earlier already holds this part (name = content hash): reuse it, a second breaks the zip
        existing = next((p for p in pkg.iter_parts() if p.partname == uri), None)
        _svg_parts[key] = existing or Part(uri, "image/svg+xml", pkg, blob)
    png = io.BytesIO()
    Image.new("RGBA", (8, 8), (0, 0, 0, 0)).save(png, "PNG")
    pic = slide.shapes.add_picture(png, Emu(cx - size // 2), Emu(cy - size // 2), Emu(size), Emu(size))
    rid = slide.part.relate_to(
        _svg_parts[key], "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
    )
    blip = pic._element.blipFill.blip
    ext_lst = blip.makeelement(qn("a:extLst"), {})
    ext = ext_lst.makeelement(qn("a:ext"), {"uri": _SVG_EXT})
    svg_blip = ext.makeelement(f"{{{_ASVG}}}svgBlip", {qn("r:embed"): rid}, nsmap={"asvg": _ASVG})
    ext.append(svg_blip)
    ext_lst.append(ext)
    blip.append(ext_lst)
    return pic


def icon_circle(slide, svg, cx, cy, d, fill="primary", color="white"):
    """Icon inside a filled circle (avatar, status dot, step marker)."""
    c = circle(slide, cx, cy, d, fill=fill)
    icon(slide, svg, cx, cy, d * 55 // 100, color)
    return c


def chip(slide, x, y, w, h, svg, paras, fill="white", line: str | None = "border", color="primary"):
    """Card with a leading icon; the text starts after the icon."""
    s = box(slide, x, y, w, h, paras, fill=fill, line=line, ins=(h * 9 // 10, 18000, 90000, 18000))
    icon(slide, svg, x + h // 2, y + h // 2, h // 2, color)
    return s


def bubble(slide, x, y, w, h, paras, tail=(0.62, 0.15), fill="surface", line: str | None = "border"):
    """Speech bubble. tail = (dx, dy) of the tail tip from the centre, in fractions of w and h:
    (0.62, 0.15) points right, (-0.56, 0.2) points left, (0, 0.8) points down."""
    s = box(slide, x, y, w, h, paras, fill=fill, line=line, shape=MSO_SHAPE.ROUNDED_RECTANGULAR_CALLOUT)
    s.adjustments[0], s.adjustments[1] = tail
    return s


def poly(slide, pts, fill="surface", line: str | None = None, w=19050):
    """Closed freeform through pts [(x, y), ...]: a drawn shape (iceberg, mountain, zone) no preset gives."""
    fb = slide.shapes.build_freeform(pts[0][0], pts[0][1], scale=1.0)
    fb.add_line_segments(pts[1:], close=True)
    s = fb.convert_to_shape()
    s.shadow.inherit = False
    s.fill.solid()
    s.fill.fore_color.rgb = _rgb(T.get(fill, fill))
    if line:
        s.line.color.rgb = _rgb(T.get(line, line))
        s.line.width = Emu(w)
    else:
        s.line.fill.background()
    return s


def nbsp_fr(t):
    """French typography: no-break space inside « » and before : ; ? ! so a line never starts with them."""
    for a in (" »", " :", " ;", " ?", " !"):
        t = t.replace(a, "\u00a0" + a[1])
    return t.replace("« ", "«\u00a0")


# ---------------------------------------------------------------- charts & tables


def bar_chart(slide, x, y, w, h, cats, vals, colors=None, horizontal=True, labels=True, num_fmt="#,##0", font=11):
    """Native, editable single-series bar/column chart; categories read top-down when horizontal."""
    cd = CategoryChartData()
    cd.categories = cats
    cd.add_series("s", vals)
    kind = XL_CHART_TYPE.BAR_CLUSTERED if horizontal else XL_CHART_TYPE.COLUMN_CLUSTERED
    ch = slide.shapes.add_chart(kind, Emu(x), Emu(y), Emu(w), Emu(h), cd).chart
    ch.has_legend = False
    ch.has_title = False
    plot = ch.plots[0]
    plot.gap_width = 45
    plot.vary_by_categories = False
    for i, col in enumerate(colors or ["primary"] * len(vals)):
        f = plot.series[0].points[i].format.fill
        f.solid()
        f.fore_color.rgb = _rgb(T.get(col, col))
    if labels:
        plot.has_data_labels = True
        dl = plot.data_labels
        dl.number_format = num_fmt
        dl.number_format_is_linked = False
        dl.font.size = Pt(font + 1)
        dl.font.bold = True
        dl.font.color.rgb = _rgb(T["text"])
        dl.position = XL_LABEL_POSITION.OUTSIDE_END
    va = ch.value_axis
    va.visible = False
    va.has_major_gridlines = False
    ca = ch.category_axis
    ca.tick_labels.font.size = Pt(font)
    ca.tick_labels.font.color.rgb = _rgb(T["text"])
    ca.format.line.color.rgb = _rgb(T["border"])
    if horizontal:
        ca.reverse_order = True
    return ch


def cell_borders(cell, color="border", w=9525):
    """Thin borders on a table cell (no python-pptx API; ln* must precede the fill in tcPr)."""
    color = T.get(color, color)
    tcPr = cell._tc.get_or_add_tcPr()
    for tag in ("a:lnL", "a:lnR", "a:lnT", "a:lnB"):
        old = tcPr.find(qn(tag))
        if old is not None:
            tcPr.remove(old)
    for i, tag in enumerate(("lnL", "lnR", "lnT", "lnB")):
        ln = tcPr.makeelement(qn(f"a:{tag}"), {"w": str(w)})
        sf = ln.makeelement(qn("a:solidFill"), {})
        sf.append(sf.makeelement(qn("a:srgbClr"), {"val": color}))
        ln.append(sf)
        tcPr.insert(i, ln)


def style_cell(cell, value, fill="white", color=None, bold=False, size=10, align="l", vertical=False):
    fill = T.get(fill, fill)
    cell.margin_left, cell.margin_right = Emu(cm(0.15)), Emu(cm(0.08))
    cell.margin_top = cell.margin_bottom = Emu(cm(0.02))
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    cell.fill.solid()
    cell.fill.fore_color.rgb = _rgb(fill)
    cell_borders(cell)
    p = cell.text_frame.paragraphs[0]
    p.text = ""
    r = p.add_run()
    r.text = value
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.color.rgb = _rgb(T.get(color, color) if color else ink(fill))
    p.alignment = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}[align]
    if vertical:
        cell._tc.get_or_add_tcPr().set("vert", "vert270")


def table(slide, rows, x, y, col_w, row_h=234000, header=True, size=10, zebra=True):
    """Styled table: header row in primary, zebra body, thin borders, theme style removed.
    Returns the python-pptx Table; restyle cells afterwards with style_cell() or merge them."""
    gs = slide.shapes.add_table(len(rows), len(col_w), Emu(x), Emu(y), Emu(sum(col_w)), Emu(row_h * len(rows)))
    tbl = gs.table
    tblPr = tbl._tbl.tblPr
    for k in ("bandRow", "firstRow"):
        tblPr.set(k, "0")
    sid = tblPr.find(qn("a:tableStyleId"))
    if sid is not None:
        tblPr.remove(sid)
    for j, cw in enumerate(col_w):
        tbl.columns[j].width = Emu(cw)
    for i, row in enumerate(rows):
        tbl.rows[i].height = Emu(row_h)
        for j, val in enumerate(row):
            if i == 0 and header:
                style_cell(tbl.cell(i, j), val, fill="primary", bold=True, size=size)
            else:
                style_cell(tbl.cell(i, j), val, fill="surface" if zebra and i % 2 else "white", size=size)
    return tbl


def merge_label(tbl, col, r0, r1, label, fill="primary", vertical=True, size=9):
    """Merge a column over rows r0..r1 into one group label (e.g. a stage name, written vertically)."""
    top = tbl.cell(r0, col)
    if r1 > r0:
        top.merge(tbl.cell(r1, col))
    style_cell(top, label, fill=fill, bold=True, size=size, align="c", vertical=vertical)
    return top


# ---------------------------------------------------------------- slides


def layout_named(prs, name):
    for layout in prs.slide_layouts:
        if layout.name == name:
            return layout
    raise KeyError(f"no layout {name!r}; available: {[lay.name for lay in prs.slide_layouts]}")


def move_slide(prs, slide, index):
    """Move slide to 0-based position index."""
    lst = prs.slides._sldIdLst
    el = next(e for e in lst if e.id == slide.slide_id)
    lst.remove(el)
    lst.insert(index, el)


def new_slide(prs, layout, title=None, subtitle=None, index=None):
    """Add a slide on layout, fill its first two placeholders (top-most first), move it to index."""
    s = prs.slides.add_slide(layout)
    phs = sorted(s.placeholders, key=lambda p: p.top or 0)
    for ph, value in zip(phs, (title, subtitle), strict=False):  # layouts may have 0-2 placeholders
        if value is not None:
            ph.text_frame.text = value
    if index is not None:
        move_slide(prs, s, index)
    return s


def duplicate_slide(prs, src, index=None):
    """Copy a slide (shapes, pictures, links, background) onto its layout. Charts/OLE/SmartArt
    are refused: their parts would be shared, so editing one copy would change the other."""
    new = prs.slides.add_slide(src.slide_layout)
    for ph in list(new.placeholders):
        ph._element.getparent().remove(ph._element)
    rid = {}
    for r in src.part.rels.values():
        kind = r.reltype.rsplit("/", 1)[-1]
        if kind in ("slideLayout", "notesSlide"):
            continue
        if kind in (
            "chart",
            "oleObject",
            "package",
            "diagramData",
            "diagramLayout",
            "diagramQuickStyle",
            "diagramColors",
        ):
            raise NotImplementedError(f"duplicate_slide: slide has a {kind} part; rebuild it instead of copying")
        rid[r.rId] = (
            new.part.relate_to(r.target_ref, r.reltype, is_external=True)
            if r.is_external
            else new.part.relate_to(r.target_part, r.reltype)
        )
    tree = new.shapes._spTree
    for el in src.shapes._spTree.iterchildren():
        if el.tag in (qn("p:nvGrpSpPr"), qn("p:grpSpPr")):
            continue
        el = copy.deepcopy(el)
        for node in el.iter():
            for attr in (qn("r:embed"), qn("r:id"), qn("r:link")):
                if node.get(attr) in rid:
                    node.set(attr, rid[node.get(attr)])
        tree.append(el)
    bg = src._element.cSld.find(qn("p:bg"))
    if bg is not None:
        new._element.cSld.insert(0, copy.deepcopy(bg))
    if index is not None:
        move_slide(prs, new, index)
    return new


def delete_slide(prs, slide):
    """Remove a slide so that slides added later save cleanly. python-pptx names a new slide part after the slide
    count, which clashes with a surviving slideN.xml (duplicate zip entry, file refused by PowerPoint): the
    remaining parts are renamed in order, and every click link to the deleted slide is dropped (a dangling link
    would keep its part, and its old name, in the package)."""
    for other in prs.slides:
        for rel in list(other.part.rels.values()):
            if other.slide_id != slide.slide_id and not rel.is_external and rel.target_part is slide.part:
                for h in other._element.xpath(f'.//a:hlinkClick[@r:id="{rel.rId}"]'):
                    h.getparent().remove(h)
                other.part.drop_rel(rel.rId)
    lst = prs.slides._sldIdLst
    el = next(e for e in lst if e.id == slide.slide_id)
    prs.part.drop_rel(el.rId)
    lst.remove(el)
    prs.part.rename_slide_parts([e.rId for e in lst])


def clone_shape(src, dst_slide, dx=0, dy=0):
    """Copy a shape (text, style) onto a slide, dropping copied hyperlinks (their rIds belong to the source)."""
    el = copy.deepcopy(src._element)
    for h in list(el.iter(qn("a:hlinkClick"))):
        h.getparent().remove(h)
    dst_slide.shapes._spTree.append(el)
    sh = dst_slide.shapes[-1]
    sh.left, sh.top = sh.left + dx, sh.top + dy
    return sh


def link_to(shape, target_slide):
    """Make a shape jump to another slide when clicked in slideshow mode."""
    for el in list(shape._element.iter(qn("a:hlinkClick"))):
        el.getparent().remove(el)
    shape.click_action.target_slide = target_slide
    return shape
