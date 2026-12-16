#!/usr/bin/env python3
"""Helpers to build and edit .odp decks (OpenDocument Impress) as raw ODF XML while keeping the deck's own style.
Counterpart of pptx_kit.py: same names, same call shapes, cm and pt instead of EMU.

Import from a deck build script:

    sys.path.insert(0, os.environ["ODP_KIT"])
    from odp_kit import *
    prs = open_deck("source.odp")          # Deck: .slides (draw:page elements), .layouts, .width/.height in cm
    use_theme("theme.json")                # palette produced by odp_theme.py (optional)
    ...
    prs.save("out/deck.odp")

Units: positions and sizes are floats in cm (cm(1.2) is just 1.2, inch(1) is 2.54), line widths (pt()) and font
sizes in pt.
Colours are 6-hex strings without '#' or palette keys ('primary'). Paragraph specs passed to box()/text():
    paras = [[(text, size_pt, bold, color_or_None[, align "l"|"c"|"r"[, font]]), ...run...], ...paragraph...]
A None colour picks a readable ink for the fill (ink()); font is a family name (e.g. "Consolas"), None = theme font.
Graphical components (cards, flows, lanes, legends ...) working on both pptx and odp: .agents/shared/slide_components.
Shapes are lxml elements of the slide (draw:custom-shape, draw:frame ...); a table is its table:table element,
reached cell by cell with cell(tbl, row, col).
"""

import copy
import hashlib
import math
import sys
from pathlib import Path

from lxml import etree

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "shared"))
import odf_core as core  # noqa: E402
from odf_chart import add_chart  # noqa: E402
from odf_core import Package, fill_text, get, pkg_of, q, sub, xp  # noqa: E402
from odf_theme import hexcolor, load_palette  # noqa: E402
from odf_theme import ink as _ink  # noqa: E402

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
BOX_PAD = (0.3, 0.05, 0.25, 0.05)  # left, top, right, bottom insets (cm) of box() text
NO_PAD = (0, 0, 0, 0)
SHAPES = {
    q(f"draw:{n}")
    for n in ("frame", "rect", "ellipse", "polygon", "polyline", "line", "custom-shape", "path", "connector", "g")
}


def use_theme(path):
    """Load the 'palette' of a theme.json written by odp_theme.py into T (missing keys keep defaults)."""
    return load_palette(T, path)


def cm(v):
    return float(v)


def inch(v):
    return float(v) * 2.54


def pt(v):
    """Line width in points (box line_w, arrow w): already the unit, kept for parity with pptx_kit."""
    return float(v)


def cols(n, x0, width, gap):
    """Split [x0, x0+width] into n columns separated by gap: [(x, w), ...]."""
    w = (width - gap * (n - 1)) / n
    return [(x0 + i * (w + gap), w) for i in range(n)]


def ink(fill):
    """Readable text colour on a given fill."""
    return _ink(T, fill)


def _hex(c: str) -> str:
    return hexcolor(T, c)


def _len(v):
    return f"{round(v, 4)}cm"


# ---------------------------------------------------------------- deck


class Deck:
    """An open .odp: slides are draw:page elements of content.xml, layouts are the master pages of styles.xml."""

    def __init__(self, pkg):
        if pkg.kind != "presentation":
            raise ValueError("not a presentation")
        self.pkg = pkg
        pkg.xml("content.xml")  # parsed parts are registered, so pkg_of() works on their elements
        pkg.xml("styles.xml")

    @property
    def slides(self):
        return xp(self.pkg.body, "draw:page")

    @property
    def layouts(self):
        masters = xp(self.pkg.styles, "office:master-styles/style:master-page")
        return [get(m, "style:display-name") or get(m, "style:name") for m in masters]

    @property
    def masters(self):
        """Internal names of the master pages, in the order of `layouts`."""
        return xp(self.pkg.styles, "office:master-styles/style:master-page/@style:name")

    @property
    def size(self):
        """(width, height) in cm of the page layout of the first master page."""
        first = xp(self.pkg.styles, "office:master-styles/style:master-page")[0]
        pl = xp(self.pkg.styles, f'//style:page-layout[@style:name="{get(first, "style:page-layout-name")}"]')[0]
        props = xp(pl, "style:page-layout-properties")[0]
        return core.to_cm(get(props, "fo:page-width")), core.to_cm(get(props, "fo:page-height"))

    @property
    def width(self):
        return self.size[0]

    @property
    def height(self):
        return self.size[1]

    def save(self, path):
        _collect_garbage(self.pkg)
        self.pkg.save(path)


def open_deck(path):
    return Deck(Package.open(path))


def template(path):
    """A deck with the masters, styles and size of path (an .odp or .otp) and no slides."""
    import tempfile

    import odp_new

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "t.odp"
        odp_new.new_deck(out, template=path)
        return open_deck(out)


def _refs(pkg):
    """Parts referenced by xlink:href from the document parts: pictures and embedded objects."""
    found = set()
    for root in (pkg.content, pkg.styles):
        for h in xp(root, "//@xlink:href"):
            found.add(h.removeprefix("./").rstrip("/"))
    return found


def _collect_garbage(pkg):
    """Drop pictures and chart objects no slide references any more (after delete_slide or a replaced chart)."""
    keep = _refs(pkg)
    for name in pkg.names():
        head = name.split("/")[0]
        if (
            name.startswith("Pictures/")
            and name not in keep
            or head.startswith("Object ")
            and head not in keep
            and name != head + "/"
        ):
            pkg.drop(name)
    man = pkg.xml("META-INF/manifest.xml")
    for e in xp(man, "manifest:file-entry"):
        path = get(e, "manifest:full-path", "")
        if path.startswith("Object ") and path.endswith("/") and path.rstrip("/") not in keep:
            man.remove(e)


# ---------------------------------------------------------------- finding & text


def norm(s):
    """Text as compared by find(): no-break spaces (U+00A0, U+202F) become plain spaces."""
    return s.replace("\u00a0", " ").replace("\u202f", " ")


def iter_shapes(parent):
    """All shapes of a slide or group, recursing into groups."""
    for sh in parent:
        if sh.tag in SHAPES:
            yield sh
            if sh.tag == q("draw:g"):
                yield from iter_shapes(sh)


def _own_paras(shape):
    if shape.tag == q("draw:g") or xp(shape, ".//table:table"):
        return []
    return xp(shape, ".//text:p | .//text:h")


def para_text(p):
    out = []
    for n in p.iter():
        if n is p:
            out.append(p.text or "")
        elif n.tag == q("text:s"):
            out.append(" " * int(get(n, "text:c", "1")))
        elif n.tag == q("text:tab"):
            out.append("\t")
        elif n.tag == q("text:line-break"):
            out.append("\n")
        elif n.tag in (q("text:span"), q("text:a")):
            out.append(n.text or "")
        if n is not p:
            out.append(n.tail or "")
    return "".join(out)


def shape_text(shape):
    return "\n".join(para_text(p) for p in _own_paras(shape))


def placeholder(slide, cls):
    """The slide's placeholder frame of that class: 'title', 'subtitle' or 'outline'."""
    hits = xp(slide, f'draw:frame[@presentation:class="{cls}"]')
    if not hits:
        raise KeyError(f"slide has no {cls} placeholder")
    return hits[0]


def find_all(slide, prefix):
    p = norm(prefix)
    return [s for s in iter_shapes(slide) if _own_paras(s) and norm(shape_text(s)).startswith(p)]


def find(slide, prefix, nth=0):
    """Shape whose text starts with prefix. Text is the stable key: shape names repeat inside a slide."""
    hits = find_all(slide, prefix)
    if len(hits) <= nth:
        seen = [shape_text(s)[:40] for s in iter_shapes(slide) if shape_text(s)]
        raise KeyError(f"no shape #{nth} starting with {prefix!r}; texts on slide: {seen}")
    return hits[nth]


def _fill_text(parent, text):
    """Replace the content of a text:p or text:span by text."""
    for child in list(parent):
        parent.remove(child)
    parent.text = None
    fill_text(parent, text)


def set_para(p, text):
    """Replace a paragraph's text keeping the first run's formatting."""
    span = next(iter(xp(p, "text:span")), None)
    if span is None:
        _fill_text(p, text)
        return
    style = span.get(q("text:style-name"))
    for child in list(p):
        p.remove(child)
    p.text = None
    span = sub(p, "text:span", {"text:style-name": style} if style else None)
    _fill_text(span, text)


def _unit(p):
    """The element cloned to add a paragraph: the paragraph, or its list item inside a bullet list."""
    return p.getparent() if p.getparent().tag == q("text:list-item") else p


def set_paras(shape, texts):
    """Set paragraph texts by index; missing paragraphs are cloned from the last one, extra ones removed."""
    paras = _own_paras(shape)
    if not paras:
        raise ValueError("shape has no text to clone a paragraph from")
    while len(paras) < len(texts):
        last = _unit(paras[-1])
        last.addnext(copy.deepcopy(last))
        paras = _own_paras(shape)
    for p, t in zip(paras, texts, strict=False):
        set_para(p, t)
    for p in paras[len(texts) :]:
        unit = _unit(p)
        unit.getparent().remove(unit)
    return shape


def add_para(shape, text):
    """Append a paragraph formatted like the shape's last one (bullets, spacing, run style)."""
    last = _unit(_own_paras(shape)[-1])
    last.addnext(copy.deepcopy(last))
    set_para(_own_paras(shape)[-1], text)
    return shape


def replace(slide, prefix, old, new, nth=0):
    """Substring replacement inside a single run (keeps formatting). Raises if old spans runs."""
    sh = find(slide, prefix, nth)
    o = norm(old)
    for p in _own_paras(sh):
        for node in [p, *xp(p, "text:span")]:
            for attr in ("text", "tail"):
                value = getattr(node, attr)
                if value and o in norm(value) and not (attr == "tail" and node is p):
                    setattr(node, attr, norm(value).replace(o, new))
                    return sh
    raise KeyError(f"{old!r} not found in a single run of {prefix!r}")


# ---------------------------------------------------------------- styles


def _ensure(pkg, name, tag, attrs):
    styles = xp(pkg.styles, "office:styles")[0]
    if not xp(styles, f'{tag}[@draw:name="{name}"]'):
        sub(styles, tag, {"draw:name": name, **attrs})


def _gstyle(pkg, props=None, text=None):
    parent = "standard" if xp(pkg.styles, '//style:style[@style:name="standard"][@style:family="graphic"]') else None
    return pkg.auto_style("graphic", {"graphic": props or {}, **({"text": text} if text else {})}, parent=parent)


def _graphic(pkg, fill, line, line_w, dash, anchor, ins, extra=None):
    g = {"draw:shadow": "hidden", "draw:auto-grow-height": "false", "draw:auto-grow-width": "false"}
    g["draw:fill"], g["draw:stroke"] = ("solid", "solid") if fill and line else ("solid" if fill else "none", "none")
    if line:
        g["draw:stroke"] = "dash" if dash else "solid"
        g["svg:stroke-color"], g["svg:stroke-width"] = _hex(line), f"{round(line_w * 2.54 / 72, 4)}cm"
        if dash:
            _ensure(
                pkg,
                "Dash",
                "draw:stroke-dash",
                {"draw:style": "rect", "draw:dots1": "1", "draw:dots1-length": "0.2cm", "draw:distance": "0.15cm"},
            )
            g["draw:stroke-dash"] = "Dash"
    else:
        g["draw:stroke"] = "none"
    if fill:
        g["draw:fill-color"] = _hex(fill)
    pl, pt, pr, pb = ins
    g.update(
        {
            "fo:padding-left": _len(pl),
            "fo:padding-top": _len(pt),
            "fo:padding-right": _len(pr),
            "fo:padding-bottom": _len(pb),
            "draw:textarea-vertical-align": {"ctr": "middle", "t": "top", "b": "bottom"}[anchor],
            "draw:textarea-horizontal-align": "justify",
            "fo:wrap-option": "wrap",
        }
    )
    g.update(extra or {})
    return _gstyle(pkg, g)


_ALIGN = {"l": "start", "c": "center", "r": "end"}


def fill_paras(parent, paras, fill_ink=None, space_after=2):
    """Write paragraph specs into parent (a shape or text box element). Empty runs are skipped so blank lines
    keep their own size instead of the 18 pt default."""
    pkg = pkg_of(parent)
    for runs in paras:
        align, size = "l", None
        for run in runs:
            size = size or run[1]
            if len(run) > 4:
                align = run[4]
        pstyle = pkg.auto_style(
            "paragraph",
            {
                "paragraph": {
                    "fo:text-align": _ALIGN[align],
                    "fo:margin-top": "0cm",
                    "fo:margin-bottom": _len(space_after * 2.54 / 72),
                },
                "text": {"fo:font-size": f"{size or 12}pt"},
            },
        )
        p = sub(parent, "text:p", {"text:style-name": pstyle})
        for run in runs:
            t, rsize, bold, color = run[:4]
            if t == "":
                continue
            props = {
                "fo:font-size": f"{rsize}pt",
                "fo:font-weight": "bold" if bold else "normal",
                "fo:color": _hex(color or fill_ink or T["text"]),
            }
            if len(run) > 5 and run[5]:
                props["fo:font-family"] = run[5]
            tstyle = pkg.auto_style("text", {"text": props})
            span = sub(p, "text:span", {"text:style-name": tstyle})
            _fill_text(span, t)


# ---------------------------------------------------------------- shapes


def _place(el, x, y, w, h):
    el.set(q("svg:x"), _len(x))
    el.set(q("svg:y"), _len(y))
    el.set(q("svg:width"), _len(w))
    el.set(q("svg:height"), _len(h))


def _points(pts, x0, y0):
    return " ".join(f"{round((px - x0) * 1000)},{round((py - y0) * 1000)}" for px, py in pts)


def _poly_shape(slide, tag, pts, style):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    x0, y0 = min(xs), min(ys)
    w, h = max(max(xs) - x0, 0.001), max(max(ys) - y0, 0.001)
    el = sub(
        slide,
        tag,
        {
            "draw:style-name": style,
            "draw:layer": "layout",
            "svg:viewBox": f"0 0 {round(w * 1000)} {round(h * 1000)}",
            "draw:points": _points(pts, x0, y0),
        },
    )
    _place(el, x0, y0, w, h)
    return el


_GEOMETRY = {
    "rect": "rectangle",
    "round": "round-rectangle",
    "oval": "ellipse",
    "chevron": "chevron",
    "pentagon": "pentagon-right",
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
    line_w=1.0,
    dash=False,
    shape="round",
    radius=0.08,
    anchor="ctr",
    ins=BOX_PAD,
):
    """Shape with optional text. fill/line accept palette keys ('primary') or hex; None = no fill/line.
    shape: 'round' (rounded rectangle) | 'rect' | 'oval' | 'chevron' | 'pentagon'."""
    pkg = pkg_of(slide)
    fill, line = (T.get(fill, fill) if fill else None), (T.get(line, line) if line else None)
    style = _graphic(pkg, fill, line, line_w, dash, anchor, ins)
    # custom-shape wraps its text to the shape; the legacy draw:rect / draw:ellipse do not
    el = sub(slide, "draw:custom-shape", {"draw:style-name": style, "draw:layer": "layout"})
    _place(el, x, y, w, h)
    fill_paras(el, paras, fill_ink=ink(fill))
    geo = {"svg:viewBox": "0 0 21600 21600", "draw:type": _GEOMETRY[shape]}
    if shape == "round":
        geo["draw:modifiers"] = str(round(radius * 21600))
    sub(el, "draw:enhanced-geometry", geo)
    return el


def text(slide, x, y, w, h, paras, anchor="t"):
    """Frameless text box (no padding, so it aligns with neighbouring shapes)."""
    return box(slide, x, y, w, h, paras, fill=None, line=None, shape="rect", anchor=anchor, ins=NO_PAD)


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
        ins=(0.1, 0, 0.1, 0),
    )


def circle(slide, cx, cy, d, label="", fill="primary", size=11, color=None):
    """Circle centred on (cx, cy), e.g. a numbered step or timeline dot."""
    return box(
        slide,
        cx - d / 2,
        cy - d / 2,
        d,
        d,
        [[(label, size, True, color, "c")]] if label else (),
        fill=fill,
        line=None,
        shape="oval",
        ins=NO_PAD,
    )


def step(slide, x, y, w, h, label, first=False, fill="primary", size=13, color=None, dash=False):
    """Chevron step of a process chain (first=True gives the flat-backed pentagon)."""
    return box(
        slide, x, y, w, h, [[(label, size, True, color, "c")]], fill=fill, line="muted" if dash else None, dash=dash,
        shape="pentagon" if first else "chevron", ins=NO_PAD,
    )  # fmt: skip


def arrow(slide, x1, y1, x2, y2, color="muted", w=1.5, dash=False, head=True):
    """Straight connector with a triangle head at (x2, y2). w in pt."""
    pkg = pkg_of(slide)
    g = {
        "draw:stroke": "dash" if dash else "solid",
        "svg:stroke-color": _hex(color),
        "svg:stroke-width": _len(w * 2.54 / 72),
    }
    if dash:
        _ensure(
            pkg,
            "Dash",
            "draw:stroke-dash",
            {"draw:style": "rect", "draw:dots1": "1", "draw:dots1-length": "0.2cm", "draw:distance": "0.15cm"},
        )
        g["draw:stroke-dash"] = "Dash"
    if head:
        _ensure(pkg, "Arrow", "draw:marker", {"svg:viewBox": "0 0 20 30", "svg:d": "m10 0-10 30h20z"})
        g.update({"draw:marker-end": "Arrow", "draw:marker-end-width": "0.35cm", "draw:marker-end-center": "false"})
    el = sub(slide, "draw:line", {"draw:style-name": _gstyle(pkg, g), "draw:layer": "layout"})
    for k, v in (("x1", x1), ("y1", y1), ("x2", x2), ("y2", y2)):
        el.set(q(f"svg:{k}"), _len(v))
    return el


def curve(slide, pts, color="secondary", w=2.25, dash=False):
    """Open polyline through pts [(x, y), ...]; 30+ points look smooth. For illustrative trends. w in pt."""
    pkg = pkg_of(slide)
    g = {
        "draw:fill": "none",
        "draw:stroke": "dash" if dash else "solid",
        "svg:stroke-color": _hex(color),
        "svg:stroke-width": _len(w * 2.54 / 72),
    }
    if dash:
        _ensure(
            pkg,
            "Dash",
            "draw:stroke-dash",
            {"draw:style": "rect", "draw:dots1": "1", "draw:dots1-length": "0.2cm", "draw:distance": "0.15cm"},
        )
        g["draw:stroke-dash"] = "Dash"
    return _poly_shape(slide, "draw:polyline", pts, _gstyle(pkg, g))


def s_curve(x0, y0, x1, y1, n=40, steep=9.0):
    """Points of a logistic S-curve from (x0, y0) to (x1, y1) (y in cm, slide y grows downward)."""
    lo, hi = 1 / (1 + math.exp(steep / 2)), 1 / (1 + math.exp(-steep / 2))
    pts = []
    for k in range(n + 1):
        t = k / n
        v = (1 / (1 + math.exp(-steep * (t - 0.5))) - lo) / (hi - lo)
        pts.append((x0 + t * (x1 - x0), y0 + v * (y1 - y0)))
    return pts


def poly(slide, pts, fill="surface", line: str | None = None, w=1.5):
    """Closed freeform through pts [(x, y), ...]: a drawn shape (iceberg, mountain, zone) no preset gives."""
    pkg = pkg_of(slide)
    style = _graphic(pkg, T.get(fill, fill), T.get(line, line) if line else None, w, False, "ctr", NO_PAD)
    return _poly_shape(slide, "draw:polygon", pts, style)


def bubble(slide, x, y, w, h, paras, tail=(0.62, 0.15), fill="surface", line: str | None = "border"):
    """Speech bubble. tail = (dx, dy) of the tail tip from the centre, in fractions of w and h:
    (0.62, 0.15) points right, (-0.56, 0.2) points left, (0, 0.8) points down. Drawn as a triangle under a box."""
    cx, cy = x + w / 2, y + h / 2
    tip = (cx + tail[0] * w, cy + tail[1] * h)
    if abs(tail[0]) * h >= abs(tail[1]) * w:  # leaves through the left or right edge
        ex = x + w if tail[0] > 0 else x
        base = [(ex, cy - h * 0.15), (ex, cy + h * 0.15)]
    else:
        ey = y + h if tail[1] > 0 else y
        base = [(cx - w * 0.08, ey), (cx + w * 0.08, ey)]
    poly(slide, [base[0], tip, base[1]], fill=fill, line=line, w=1.0)
    return box(slide, x, y, w, h, paras, fill=fill, line=line)


def nbsp_fr(t):
    """French typography: no-break space inside « » and before : ; ? ! so a line never starts with them."""
    for a in (" »", " :", " ;", " ?", " !"):
        t = t.replace(a, "\u00a0" + a[1])
    return t.replace("« ", "«\u00a0")


# ---------------------------------------------------------------- pictures, icons, charts, tables


def _picture(slide, data, ext):
    """Store image bytes once per content hash and return the href."""
    pkg = pkg_of(slide)
    cache = pkg.__dict__.setdefault("_pic_cache", {})
    key = hashlib.sha1(data).hexdigest()
    if key not in cache:
        hit = next((n for n in pkg.names() if n.startswith("Pictures/") and pkg.read(n) == data), None)
        cache[key] = hit or pkg.add_picture(data, ext)
    return cache[key]


def _frame_image(slide, href, x, y, w, h):
    fr = sub(slide, "draw:frame", {"draw:style-name": _gstyle(pkg_of(slide)), "draw:layer": "layout"})
    _place(fr, x, y, w, h)
    sub(
        fr, "draw:image", {"xlink:href": href, "xlink:type": "simple", "xlink:show": "embed", "xlink:actuate": "onLoad"}
    )
    return fr


def picture(slide, path, x, y, w=None, h=None):
    """Image file (png, jpg, gif, svg) at (x, y); one side may be omitted to keep the aspect ratio."""
    path = Path(path)
    data = path.read_bytes()
    if path.suffix.lower() == ".svg":
        ratio = 1.0
    else:
        import io

        from PIL import Image

        with Image.open(io.BytesIO(data)) as im:
            ratio = im.width / im.height
    if w is not None and h is None:
        h = w / ratio
    elif h is not None and w is None:
        w = h * ratio
    elif w is None or h is None:
        raise ValueError("give w or h")
    return _frame_image(slide, _picture(slide, data, path.suffix), x, y, w, h)


def icon(slide, svg, cx, cy, size, color="primary"):
    """SVG icon (e.g. Lucide, fetched with `just icons`) as a native picture centred on (cx, cy), 'currentColor'
    replaced by color. LibreOffice and other ODF apps draw the SVG itself."""
    raw = Path(svg).read_text(encoding="utf-8")
    data = raw.replace("currentColor", _hex(color)).encode()
    return _frame_image(slide, _picture(slide, data, "svg"), cx - size / 2, cy - size / 2, size, size)


def icon_circle(slide, svg, cx, cy, d, fill="primary", color="white"):
    """Icon inside a filled circle (avatar, status dot, step marker)."""
    c = circle(slide, cx, cy, d, fill=fill)
    icon(slide, svg, cx, cy, d * 0.55, color)
    return c


def chip(slide, x, y, w, h, svg, paras, fill="white", line: str | None = "border", color="primary"):
    """Card with a leading icon; the text starts after the icon."""
    s = box(slide, x, y, w, h, paras, fill=fill, line=line, ins=(h * 1.0, 0.05, 0.25, 0.05))
    icon(slide, svg, x + h / 2, y + h / 2, h / 2, color)
    return s


def bar_chart(slide, x, y, w, h, cats, vals, colors=None, horizontal=True, labels=True, num_fmt="#,##0", font=11):
    """Native, editable single-series bar/column chart; categories read top-down when horizontal.
    num_fmt is kept for signature parity: LibreOffice formats the labels from the data."""
    cols_ = [T.get(c, c) for c in colors] if colors else [T["primary"]] * len(vals)
    return add_chart(
        pkg_of(slide), slide, x, y, w, h, "bar" if horizontal else "column", list(cats), [("s", list(vals))],
        colors=[cols_[0]], point_colors=cols_, labels=labels, legend=False, font=font,
    )  # fmt: skip


def chart(slide, x, y, w, h, kind, cats, series, colors=None, labels=False, legend=None, font=11):
    """Native chart: kind 'bar' (horizontal) | 'column' | 'line' | 'area' | 'pie'; series [(name, values), ...]."""
    cols_ = [T.get(c, c) for c in colors] if colors else None
    return add_chart(
        pkg_of(slide),
        slide,
        x,
        y,
        w,
        h,
        kind,
        list(cats),
        series,
        colors=cols_,
        labels=labels,
        legend=legend,
        font=font,
    )


def cell(tbl, row, col):
    """The table:table-cell (or covered cell) at 0-based (row, col) of a table made by table()."""
    return xp(tbl, "table:table-row")[row].xpath("table:table-cell | table:covered-table-cell", namespaces=core.NS)[col]


def style_cell(c, value, fill="white", color=None, bold=False, size=10, align="l", vertical=False, border="border"):
    pkg = pkg_of(c)
    fill = T.get(fill, fill)
    b = f"0.03cm solid {_hex(border)}" if border else "none"
    props = {
        "table-cell": {
            "fo:background-color": _hex(fill),
            "fo:padding-left": "0.15cm",
            "fo:padding-right": "0.08cm",
            "fo:padding-top": "0.02cm",
            "fo:padding-bottom": "0.02cm",
            "fo:border": b,
            "style:vertical-align": "middle",
            **({"style:writing-mode": "tb-rl"} if vertical else {}),
        }
    }
    for child in list(c):
        c.remove(child)
    if c.tag == q("table:table-cell"):
        c.set(q("table:style-name"), pkg.auto_style("table-cell", props))
        c.set(q("office:value-type"), "string")
    fill_paras(
        c, [[(value, size, bold, T.get(color, color) if color else None, align)]], fill_ink=ink(fill), space_after=0
    )
    return c


def table(slide, rows, x, y, col_w, row_h=0.65, header=True, size=10, zebra=True):
    """Styled table: header row in primary, zebra body, thin borders. col_w: column widths in cm.
    Returns the table:table element; restyle cells afterwards with cell()/style_cell() or merge_label()."""
    pkg = pkg_of(slide)
    total = sum(col_w)
    fr = sub(slide, "draw:frame", {"draw:style-name": _gstyle(pkg), "draw:layer": "layout"})
    _place(fr, x, y, total, row_h * len(rows))
    tstyle = pkg.auto_style("table", {"table": {"style:width": _len(total), "table:align": "left"}})
    tbl = sub(fr, "table:table", {"table:style-name": tstyle})
    for cw in col_w:
        sub(
            tbl,
            "table:table-column",
            {"table:style-name": pkg.auto_style("table-column", {"table-column": {"style:column-width": _len(cw)}})},
        )
    rstyle = pkg.auto_style(
        "table-row", {"table-row": {"style:row-height": _len(row_h), "style:min-row-height": _len(row_h)}}
    )
    for i, row in enumerate(rows):
        tr = sub(tbl, "table:table-row", {"table:style-name": rstyle})
        for val in row:
            c = sub(tr, "table:table-cell")
            if i == 0 and header:
                style_cell(c, val, fill="primary", bold=True, size=size)
            else:
                style_cell(c, val, fill="surface" if zebra and i % 2 else "white", size=size)
    return tbl


def merge_label(tbl, col, r0, r1, label, fill="primary", vertical=True, size=9):
    """Merge a column over rows r0..r1 into one group label (e.g. a stage name, written vertically)."""
    top = cell(tbl, r0, col)
    for r in range(r0 + 1, r1 + 1):
        old = cell(tbl, r, col)
        cov = etree.Element(q("table:covered-table-cell"))
        old.addprevious(cov)
        old.getparent().remove(old)
    if r1 > r0:
        top.set(q("table:number-rows-spanned"), str(r1 - r0 + 1))
    style_cell(top, label, fill=fill, bold=True, size=size, align="c", vertical=vertical)
    return top


# ---------------------------------------------------------------- slides


def layout_named(prs, name):
    """The name of a master page (what ODF calls a slide layout); KeyError lists the available ones."""
    for m in xp(prs.pkg.styles, "office:master-styles/style:master-page"):
        if name in (get(m, "style:display-name"), get(m, "style:name")):
            return get(m, "style:name")
    raise KeyError(f"no layout {name!r}; available: {prs.layouts}")


def _unique_name(prs, base="page"):
    used = set(xp(prs.pkg.body, "draw:page/@draw:name"))
    n = len(used) + 1
    while f"{base}{n}" in used:
        n += 1
    return f"{base}{n}"


def move_slide(prs, slide, index):
    """Move slide to 0-based position index."""
    body = prs.pkg.body
    body.remove(slide)
    others = xp(body, "draw:page")
    if index >= len(others):
        (others[-1].addnext(slide)) if others else body.append(slide)
    else:
        others[index].addprevious(slide)


def new_slide(prs, layout, title=None, subtitle=None, index=None):
    """Add a slide on a master page (layout_named), fill its first two placeholders (top-most first), move it to
    index. The placeholders are the master page's title / subtitle / outline frames, copied with their geometry."""
    pkg = prs.pkg
    master = xp(pkg.styles, f'office:master-styles/style:master-page[@style:name="{layout}"]')[0]
    page = sub(
        pkg.body,
        "draw:page",
        {
            "draw:name": _unique_name(prs),
            "draw:style-name": pkg.auto_style(
                "drawing-page", {"drawing-page": {"draw:background-size": "border"}}, prefix="dp"
            ),
            "draw:master-page-name": layout,
        },
    )
    phs = [
        f
        for f in xp(master, "draw:frame[@presentation:class]")
        if get(f, "presentation:class") in ("title", "subtitle", "outline")
    ]
    phs.sort(key=lambda f: core.to_cm(get(f, "svg:y", "0cm")))
    for ph, value in zip(phs, (title, subtitle), strict=False):
        _placeholder(pkg, page, ph, value)
    for ph in phs[2:]:
        _placeholder(pkg, page, ph, None)
    if index is not None:
        move_slide(prs, page, index)
    return page


def _placeholder(pkg, page, master_frame, value):
    cls = get(master_frame, "presentation:class")
    style = pkg.auto_style("presentation", {}, parent=get(master_frame, "presentation:style-name"), prefix="pr")
    fr = sub(page, "draw:frame", {"presentation:style-name": style, "draw:layer": "layout", "presentation:class": cls})
    for k in ("svg:x", "svg:y", "svg:width", "svg:height"):
        fr.set(q(k), get(master_frame, k))
    tb = sub(fr, "draw:text-box")
    holder = tb
    if cls == "outline":
        lst = sub(
            tb,
            "text:list",
            {"text:style-name": "ListBullet"}
            if xp(pkg.styles, '//text:list-style[@style:name="ListBullet"]')
            else None,
        )
        holder = sub(lst, "text:list-item")
    p = sub(holder, "text:p")
    if value is not None:
        _fill_text(p, value)
    return fr


def duplicate_slide(prs, src, index=None):
    """Copy a slide (shapes, pictures, links, charts, background). Chart objects are copied, not shared."""
    pkg = prs.pkg
    new = copy.deepcopy(src)
    new.set(q("draw:name"), _unique_name(prs))
    for obj in xp(new, ".//draw:object"):
        old = get(obj, "xlink:href").removeprefix("./").rstrip("/")
        n = 1
        while pkg.has(f"Object {n}/content.xml"):
            n += 1
        fresh = f"Object {n}"
        for name in [x for x in pkg.names() if x.startswith(old + "/") and not x.endswith("/")]:
            pkg.put(fresh + name[len(old) :], pkg.read(name), "text/xml")
        pkg.add_manifest(fresh + "/", "application/vnd.oasis.opendocument.chart")
        obj.set(q("xlink:href"), f"./{fresh}")
    src.addnext(new)
    if index is not None:
        move_slide(prs, new, index)
    return new


def delete_slide(prs, slide):
    """Remove a slide; links that jumped to it are dropped. Unreferenced pictures and charts are removed on save."""
    name = get(slide, "draw:name")
    for ev in xp(prs.pkg.body, f'.//presentation:event-listener[@xlink:href="#{name}"]'):
        holder = ev.getparent()
        holder.remove(ev)
        if not len(holder):
            holder.getparent().remove(holder)
    prs.pkg.body.remove(slide)


def clone_shape(src, dst_slide, dx=0, dy=0):
    """Copy a shape (text, style) onto a slide, dropping click links; dx/dy shift it in cm."""
    el = copy.deepcopy(src)
    for ev in xp(el, ".//office:event-listeners"):
        ev.getparent().remove(ev)
    for fx, fy in (("svg:x", "svg:y"), ("svg:x1", "svg:y1"), ("svg:x2", "svg:y2")):
        for attr, d in ((fx, dx), (fy, dy)):
            if (v := el.get(q(attr))) is not None:
                el.set(q(attr), _len(core.to_cm(v) + d))
    dst_slide.append(el)
    return el


def link_to(shape, target_slide):
    """Make a shape jump to another slide when clicked in slideshow mode."""
    for ev in xp(shape, "office:event-listeners"):
        shape.remove(ev)
    holder = etree.Element(q("office:event-listeners"))
    sub(
        holder,
        "presentation:event-listener",
        {
            "script:event-name": "dom:click",
            "presentation:action": "show",
            "xlink:href": "#" + get(target_slide, "draw:name"),
            "xlink:type": "simple",
            "xlink:show": "embed",
            "xlink:actuate": "onRequest",
        },
    )
    shape.insert(0, holder)
    return shape


def link_target(prs, shape):
    """The slide a shape jumps to, or None."""
    hits = xp(shape, "office:event-listeners/presentation:event-listener/@xlink:href")
    if not hits:
        return None
    return next((s for s in prs.slides if get(s, "draw:name") == hits[0].lstrip("#")), None)


def set_notes(slide, notes):
    """Speaker notes of a slide (replaces existing ones)."""
    for old in xp(slide, "presentation:notes"):
        slide.remove(old)
    n = sub(slide, "presentation:notes")
    sub(
        n,
        "draw:page-thumbnail",
        {
            "presentation:class": "page",
            "draw:layer": "layout",
            "svg:width": "14cm",
            "svg:height": "7.9cm",
            "svg:x": "3.5cm",
            "svg:y": "2.1cm",
        },
    )
    fr = sub(
        n,
        "draw:frame",
        {
            "presentation:class": "notes",
            "draw:layer": "layout",
            "svg:width": "16cm",
            "svg:height": "11cm",
            "svg:x": "2.5cm",
            "svg:y": "10.5cm",
        },
    )
    tb = sub(fr, "draw:text-box")
    for line in notes.split("\n"):
        sub(tb, "text:p", text=line)
    return slide


def get_notes(slide):
    return "\n".join(
        para_text(p) for p in xp(slide, 'presentation:notes/draw:frame[@presentation:class="notes"]//text:p')
    )
