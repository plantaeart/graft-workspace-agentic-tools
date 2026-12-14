#!/usr/bin/env python3
"""Runtime of the scripts written by pptx_decompile.py: one call per slide element, with the values the file holds.

    from pptx_rebuild import *
    prs = template("source.pptx")             # masters, layouts, theme of the source, no slides
    s = slide(prs, "Title Only")              # layout by name
    shape(s, "rect", at=(x, y, w, h), name="Box 1", fill="1F3A5F", line=Ln("C8CDD3", 12700), text=[P("Hi", size=14)])
    finish(prs); prs.save(path)

Conventions (everything is explicit; unset arguments inherit from the layout, like in the file):
- positions are EMU: at=(x, y, w, h); rotation in degrees; flip "h" | "v" | "hv"; font sizes in points;
- colours: "1F3A5F", a theme colour "accent1", with modifiers "accent1 lumMod=75000 lumOff=25000" or
  "1F3A5F alpha=50000"; "none" is no fill; fill/line/effects/geometry/style accept raw XML strings ("<a:gradFill ...");
- text: a list of P(...) paragraphs; P("text", **run_props) or
  P([R("a", bold=True), BR(), F("slidenum", "1")], align=..);
- links: "https://..", "#3" (slide 3 of this script), "action:ppaction://hlinkshowjump?jump=nextslide";
  resolved by finish();
- grid() is a table: cells[row][col] are C(...) (None under a merged cell); chart() is a native chart (python-pptx).
"""

import copy
import re
import tempfile
import uuid
from pathlib import Path
from typing import Any

from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import (
    XL_CHART_TYPE,
    XL_LABEL_POSITION,
    XL_LEGEND_POSITION,
    XL_MARKER_STYLE,
    XL_TICK_LABEL_POSITION,
    XL_TICK_MARK,
)
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls, qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.shapes.shapetree import GroupShapes, _BaseShapes  # pyright: ignore[reportPrivateUsage]
from pptx.util import Emu
from pptx_new import new_deck

__all__ = [
    "BR",
    "C",
    "F",
    "Ln",
    "P",
    "R",
    "Ser",
    "chart",
    "connector",
    "covered",
    "finish",
    "glue",
    "grid",
    "group",
    "notes",
    "picture",
    "raw",
    "sections",
    "shape",
    "slide",
    "template",
]

# python-pptx's own p:style of an autoshape / a connector: the default of shape() / connector()
STYLE_SHAPE = (
    f'<p:style {nsdecls("a", "p")}><a:lnRef idx="1"><a:schemeClr val="accent1"/></a:lnRef>'
    '<a:fillRef idx="3"><a:schemeClr val="accent1"/></a:fillRef><a:effectRef idx="2"><a:schemeClr val="accent1"/>'
    '</a:effectRef><a:fontRef idx="minor"><a:schemeClr val="lt1"/></a:fontRef></p:style>'
)
STYLE_LINE = (
    f'<p:style {nsdecls("a", "p")}><a:lnRef idx="2"><a:schemeClr val="accent1"/></a:lnRef>'
    '<a:fillRef idx="0"><a:schemeClr val="accent1"/></a:fillRef><a:effectRef idx="1"><a:schemeClr val="accent1"/>'
    '</a:effectRef><a:fontRef idx="minor"><a:schemeClr val="tx1"/></a:fontRef></p:style>'
)
SCHEME = frozenset(
    ("bg1", "tx1", "bg2", "tx2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6")
    + ("hlink", "folHlink", "dk1", "lt1", "dk2", "lt2", "phClr")
)
SECTIONS = "{521415D9-36F7-43E2-AB2F-B90AF26B5E84}"
# child order of the XML elements we assemble (the schema is strict about it)
SPPR_ORDER = (
    "xfrm custGeom prstGeom noFill solidFill gradFill blipFill pattFill grpFill ln effectLst effectDag scene3d sp3d "
    "extLst"
)
PPR_ORDER = (
    "lnSpc spcBef spcAft buClrTx buClr buSzTx buSzPct buSzPts buFontTx buFont buNone buAutoNum buChar buBlip tabLst "
    "defRPr extLst"
)
RPR_ORDER = (
    "ln noFill solidFill gradFill blipFill pattFill grpFill effectLst effectDag highlight uLnTx uLn uFillTx uFill "
    "latin ea cs sym hlinkClick hlinkMouseOver rtl extLst"
)
TCPR_ORDER = (
    "lnL lnR lnT lnB lnTlToBr lnBlToTr cell3D noFill solidFill gradFill blipFill pattFill grpFill headers extLst"
)
FILLS = ("noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill")


# ---------------------------------------------------------------- xml building blocks


def E(tag, *children, **attrs) -> Any:
    """Element tag ('a:p'); attrs with a None value are left out; children that are None are skipped."""
    el = OxmlElement(tag)
    for k, v in attrs.items():
        if v is not None:
            el.set(qn("r:id") if k == "r_id" else k, str(v))
    for c in children:
        if c is not None:
            el.append(copy.deepcopy(c))
    return el


def xml(spec) -> Any:
    """Element of a raw XML string (namespaces a, p, r, c are predeclared); an element is returned as is."""
    return parse_xml(f"<x {nsdecls('a', 'p', 'r', 'c')}>{spec}</x>")[0] if isinstance(spec, str) else spec


def xmls(spec) -> list[Any]:
    """Sibling elements of a raw XML string."""
    return list(parse_xml(f"<x {nsdecls('a', 'p', 'r', 'c')}>{spec}</x>"))


def local(el):
    return etree.QName(el).localname


def sort_children(el, order) -> Any:
    rank = order.split()
    for c in sorted(el, key=lambda c: rank.index(local(c)) if local(c) in rank else len(rank)):
        el.append(c)
    return el


def color(spec) -> Any:
    """'1F3A5F' | 'accent1' | 'sys:windowText:000000' | 'prst:black', then modifiers: 'lumMod=75000 alpha=50000'."""
    head, *mods = spec.split()
    if head in SCHEME:
        el = E("a:schemeClr", val=head)
    elif head.startswith("sys:"):
        _, val, *last = head.split(":")
        el = E("a:sysClr", val=val, lastClr=last[0] if last else None)
    elif head.startswith("prst:"):
        el = E("a:prstClr", val=head[5:])
    else:
        el = E("a:srgbClr", val=head.upper())
    for m in mods:
        k, _, v = m.partition("=")
        el.append(E(f"a:{k}", val=v or None))
    return el


def fill_el(spec) -> Any:
    """a:noFill | a:solidFill | the raw fill (gradient, pattern...) of a spec."""
    if spec == "none":
        return E("a:noFill")
    return xml(spec) if spec.startswith("<") else E("a:solidFill", color(spec))


def Ln(fill=None, w=None, dash=None, cap=None, join=None, head=None, tail=None) -> Any:
    """a:ln. fill: colour spec, 'none' or raw fill; dash: 'dash' | 'sysDot'..; join: 'round' | 'bevel' | 'miter';
    head/tail (arrow ends): 'triangle' or ('triangle', 'lg', 'sm') = type, width, length."""
    ln = E("a:ln", w=w, cap=cap)
    if fill:
        ln.append(fill_el(fill))
    if dash:
        ln.append(E("a:prstDash", val=dash))
    if join:
        ln.append(E(f"a:{join}"))
    for tag, end in (("a:headEnd", head), ("a:tailEnd", tail)):
        if end:
            t, wd, ln_ = (end, "med", "med") if isinstance(end, str) else end
            ln.append(E(tag, type=t, w=wd, len=ln_))
    return ln


def _ln(spec) -> Any:
    return xml(spec) if isinstance(spec, str) and spec.startswith("<") else Ln(spec) if isinstance(spec, str) else spec


def _link(tag, spec) -> Any:
    url, tip = (spec, None) if isinstance(spec, str) else spec
    if url.startswith("action:"):
        return E(tag, r_id="", action=url[7:], tooltip=tip)
    return E(tag, r_id=url, action="ppaction://hlinksldjump" if url.startswith("#") else None, tooltip=tip)


# ---------------------------------------------------------------- text: P, R, F, BR, C


def _guid(seed):
    return "{" + str(uuid.uuid5(uuid.NAMESPACE_URL, seed)).upper() + "}"


def _b(v):
    return None if v is None else "1" if v else "0"


def _flag(v, on, off="none"):
    return None if v is None else on if v is True else off if v is False else v


def _rpr(
    tag,
    size=None,
    bold=None,
    italic=None,
    underline=None,
    strike=None,
    caps=None,
    baseline=None,
    spacing=None,
    kern=None,
    lang=None,
    color=None,
    font=None,
    ea=None,
    cs=None,
    highlight=None,
    link=None,
    attrs=None,
    extra=None,
) -> Any:
    """a:rPr | a:endParaRPr | a:defRPr. underline True | 'dbl'..; strike True | 'dblStrike'; caps 'all' | 'small'."""
    sz = None if size is None else round(size * 100)
    r = E(
        tag, sz=sz, b=_b(bold), i=_b(italic), u=_flag(underline, "sng"), strike=_flag(strike, "sngStrike", "noStrike")
    )
    for k, v in dict(cap=caps, baseline=baseline, spc=spacing, kern=kern, lang=lang, **(attrs or {})).items():
        if v is not None:
            r.set(k, str(v))
    if color:
        r.append(fill_el(color))
    if highlight:
        r.append(E("a:highlight", globals()["color"](highlight)))
    for t, face in (("a:latin", font), ("a:ea", ea), ("a:cs", cs)):
        if face:
            r.append(E(t, typeface=face))
    if link:
        r.append(_link("a:hlinkClick", link))
    for el in xmls(extra) if extra else ():
        r.append(el)
    return sort_children(r, RPR_ORDER)


def R(text, **props) -> Any:
    """Run: text and character properties (size, bold, italic, underline, strike, caps, baseline, spacing, kern,
    lang, color, font, ea, cs, highlight, link, attrs={raw attributes}, extra='<a:effectLst>..' raw children)."""
    rpr = _rpr("a:rPr", **props)
    t = E("a:t")
    t.text = text
    return E("a:r", rpr if len(rpr) or rpr.attrib else None, t)


def F(kind, text, **props) -> Any:
    """Field (slidenum, datetime1, ...) with its cached text."""
    rpr = _rpr("a:rPr", **props)
    t = E("a:t")
    t.text = text
    return E("a:fld", rpr, t, id=_guid(kind), type=kind)


def BR(**props) -> Any:
    """Line break (a vertical tab in Word terms)."""
    rpr = _rpr("a:rPr", **props)
    return E("a:br", rpr if len(rpr) or rpr.attrib else None)


def _spc(tag, v) -> Any:
    return E(
        tag, E("a:spcPct", val=round(float(v[:-1]) * 1000)) if isinstance(v, str) else E("a:spcPts", val=round(v * 100))
    )


def P(
    runs=None,
    *,
    align=None,
    level=None,
    marL=None,
    marR=None,
    indent=None,
    before=None,
    after=None,
    leading=None,
    bullet=None,
    bullet_font=None,
    bullet_color=None,
    bullet_size=None,
    rtl=None,
    pattrs=None,
    ppr=None,
    end=None,
    **run,
) -> Any:
    """Paragraph. runs: text (one run with the **run character properties), or a list of text / R / F / BR.
    align l|ctr|r|just; level 0-8; before/after/leading: points, or '90%'; bullet: 'none' | '•' | 'num:arabicPeriod';
    bullet_size in %; end: character properties of the paragraph mark; pattrs: raw a:pPr attributes;
    ppr: raw extra a:pPr children."""
    pPr = E("a:pPr", algn=align, lvl=level, marL=marL, marR=marR, indent=indent, rtl=_b(rtl), **(pattrs or {}))
    for tag, v in (("a:lnSpc", leading), ("a:spcBef", before), ("a:spcAft", after)):
        if v is not None:
            pPr.append(_spc(tag, v))
    if bullet_color:
        pPr.append(E("a:buClr", color(bullet_color)))
    if bullet_size:
        pPr.append(E("a:buSzPct", val=round(bullet_size * 1000)))
    if bullet_font:
        pPr.append(E("a:buFont", typeface=bullet_font))
    if bullet == "none":
        pPr.append(E("a:buNone"))
    elif bullet and bullet.startswith("num:"):
        _, scheme, *start = bullet.split(":")
        pPr.append(E("a:buAutoNum", type=scheme, startAt=start[0] if start else None))
    elif bullet:
        pPr.append(E("a:buChar", char=bullet))
    for el in xmls(ppr) if ppr else ():
        pPr.append(el)
    sort_children(pPr, PPR_ORDER)
    if isinstance(runs, list) and run:
        raise TypeError("P(): character properties go on the R(...) items when runs is a list")
    items = [] if runs is None else [R(runs, **run)] if isinstance(runs, str) else runs
    p = E("a:p", pPr if len(pPr) or pPr.attrib else None)
    for it in items:
        p.append(R(it) if isinstance(it, str) else copy.deepcopy(it))
    if end:
        p.append(_rpr("a:endParaRPr", **end))
    return p


def _paras(paras) -> Any:
    return [copy.deepcopy(p) if not isinstance(p, str) else P(p) for p in paras] or [E("a:p")]


BODY_DEFAULTS = {"rtlCol": "0", "anchorCtr": "0", "upright": "0", "forceAA": "0", "fromWordArt": "0"}


def _txbody(tag, paras, anchor=None, ins=None, wrap=None, autofit=None, body=None, lst=None) -> Any:
    """p:txBody. autofit 'none' | 'shape' | 'norm' | ('norm', fontScale, lnSpcReduction); ins (l, t, r, b) EMU."""
    li, ti, ri, bi = ins or (None,) * 4
    bp = E("a:bodyPr", wrap=wrap, lIns=li, tIns=ti, rIns=ri, bIns=bi, anchor=anchor, **(body or {}))
    if autofit:
        kind, *scale = (autofit,) if isinstance(autofit, str) else autofit
        tag_af = {"none": "a:noAutofit", "shape": "a:spAutoFit", "norm": "a:normAutofit"}[kind]
        bp.append(E(tag_af, fontScale=scale[0] if scale else None, lnSpcReduction=scale[1] if len(scale) > 1 else None))
    return E(tag, bp, xml(lst) if lst else E("a:lstStyle"), *_paras(paras))


def notes(s, paras):
    """Speaker notes of slide s (creates the notes slide)."""
    body = s.notes_slide.notes_text_frame._txBody  # pyright: ignore[reportPrivateUsage]
    for p in body.findall(qn("a:p")):
        body.remove(p)
    for p in _paras(paras):
        body.append(p)


# ---------------------------------------------------------------- deck and slides


def template(path):
    """The deck of `path` (.pptx/.potx) with its slides removed: size, masters, layouts, theme, styles stay.
    Sections and custom shows name the dropped slides: sections() rewrites the former."""
    with tempfile.TemporaryDirectory() as tmp:
        prs = Presentation(str(new_deck(Path(tmp) / "t.pptx", path)))
    pres = prs.part._element  # pyright: ignore[reportPrivateUsage]
    for stale in pres.xpath(f"p:extLst/p:ext[@uri='{SECTIONS}'] | p:custShowLst"):
        stale.getparent().remove(stale)
    return prs


def slide(prs, layout, *, master=0, name=None, hidden=False, bg=None):
    """New slide on a layout of slide master number `master`, with no shape: placeholders are added by shape().
    bg: background colour spec or raw '<p:bg>' XML."""
    lays = prs.slide_masters[master].slide_layouts
    lay = next((lay for lay in lays if lay.name == layout), None)
    if lay is None:
        raise KeyError(f"no layout {layout!r}; available: {[lay.name for lay in lays]}")
    s = prs.slides.add_slide(lay)
    for sh in list(s.shapes):
        sh._element.getparent().remove(sh._element)  # pyright: ignore[reportPrivateUsage]
    cSld = s._element.cSld  # pyright: ignore[reportPrivateUsage]
    if name:
        cSld.set("name", name)
    if hidden:
        s._element.set("show", "0")  # pyright: ignore[reportPrivateUsage]
    if bg:
        cSld.insert(0, xml(bg) if bg.startswith("<") else E("p:bg", E("p:bgPr", fill_el(bg), E("a:effectLst"))))
    return s


def sections(prs, spec):
    """Slide sections: [("Intro", [1, 2]), ("Body", [3, 4, 5])] with 1-based slide numbers."""
    ids = [s.slide_id for s in prs.slides]
    ns = "http://schemas.microsoft.com/office/powerpoint/2010/main"
    lst = etree.Element(f"{{{ns}}}sectionLst", nsmap={"p14": ns})
    for sec_name, nums in spec:
        sec = etree.SubElement(lst, f"{{{ns}}}section", name=sec_name, id=_guid(sec_name))
        ids_el = etree.SubElement(sec, f"{{{ns}}}sldIdLst")
        for n in nums:
            etree.SubElement(ids_el, f"{{{ns}}}sldId", id=str(ids[n - 1]))
    pres = prs.part._element  # pyright: ignore[reportPrivateUsage]
    ext_lst = pres.find(qn("p:extLst"))
    if ext_lst is None:
        ext_lst = etree.SubElement(pres, qn("p:extLst"))
    ext = etree.SubElement(ext_lst, qn("p:ext"), uri=SECTIONS)
    ext.append(lst)


def finish(prs):
    """Turn the link specs of text and shapes ('#3', URLs) into relationships: call once, before saving."""
    slides = list(prs.slides)
    for s in slides:
        for part, root in (
            (s.part, s._element),
            *(((s.notes_slide.part, s.notes_slide._element),) if s.has_notes_slide else ()),
        ):  # pyright: ignore[reportPrivateUsage]
            for h in root.iter(qn("a:hlinkClick"), qn("a:hlinkHover")):
                rid = h.get(qn("r:id"))
                if rid and not re.fullmatch(r"rId\d+", rid):
                    h.set(
                        qn("r:id"),
                        part.relate_to(slides[int(rid[1:]) - 1].part, RT.SLIDE)
                        if rid.startswith("#")
                        else part.relate_to(rid, RT.HYPERLINK, is_external=True),
                    )


# ---------------------------------------------------------------- shapes


def _xfrm(at, rot=None, flip=None, child=None, tag="a:xfrm") -> Any:
    x = E(
        tag,
        rot=None if rot is None else round(rot * 60000),
        flipH="1" if flip and "h" in flip else None,
        flipV="1" if flip and "v" in flip else None,
    )
    if at:
        x.append(E("a:off", x=at[0], y=at[1]))
        x.append(E("a:ext", cx=at[2], cy=at[3]))
    if child:
        x.append(E("a:chOff", x=child[0], y=child[1]))
        x.append(E("a:chExt", cx=child[2], cy=child[3]))
    return x


def _geom(geom, adj) -> Any:
    if geom is None:
        return None
    if geom.startswith("<"):
        return xml(geom)
    gds = [E("a:gd", name=k, fmla=f"val {v}" if isinstance(v, int | float) else v) for k, v in (adj or {}).items()]
    return E("a:prstGeom", E("a:avLst", *gds), prst=geom)


def _sppr(at, geom, adj, rot, flip, fill, line, effects, extra, tag="p:spPr") -> Any:
    sp = E(tag)
    if at or rot is not None or flip:
        sp.append(_xfrm(at, rot, flip))
    sp.append(_geom(geom, adj)) if geom else None
    if fill:
        sp.append(fill_el(fill))
    if line is not None:
        sp.append(_ln(line))
    if effects:
        sp.append(E("a:effectLst") if effects == "none" else xml(effects))
    for el in xmls(extra) if extra else ():
        sp.append(el)
    return sort_children(sp, SPPR_ORDER)


def _cnv(tag, sid, name, descr, hidden, link) -> Any:
    el = E(tag, id=sid, name=name, descr=descr, hidden="1" if hidden else None)
    if link:
        el.append(_link("a:hlinkClick", link))
    return el


def _add(parent, el) -> Any:
    shapes = parent if isinstance(parent, _BaseShapes) else parent.shapes
    shapes._spTree.insert_element_before(el, "p:extLst")  # pyright: ignore[reportPrivateUsage]
    return shapes._shape_factory(el)  # pyright: ignore[reportPrivateUsage]


def _shapes(parent) -> Any:
    return parent if isinstance(parent, _BaseShapes) else parent.shapes


def shape(
    parent,
    geom="rect",
    at=None,
    *,
    name,
    ph=None,
    txbox=False,
    adj=None,
    rot=None,
    flip=None,
    fill=None,
    line=None,
    effects=None,
    sppr=None,
    style="default",
    text=None,
    anchor=None,
    ins=None,
    wrap=None,
    autofit=None,
    body=None,
    lst=None,
    descr=None,
    hidden=False,
    link=None,
):
    """Autoshape (geom = preset name such as 'rect', 'roundRect', 'chevron'; or raw '<a:custGeom>' XML), text box
    (txbox=True) or placeholder (ph=dict(type='title', idx=0): geom/at None inherit the layout's).
    adj: {'adj': 8000}; style: 'default' = python-pptx's theme style for shapes (none for text boxes and
    placeholders), None = no p:style, or raw '<p:style>' XML; effects: 'none' or raw '<a:effectLst>';
    text: [P(..)] ([] = one empty paragraph, None = no text body); sppr: raw extra a:spPr children."""
    sid = _shapes(parent)._next_shape_id  # pyright: ignore[reportPrivateUsage]
    st = (
        xml(STYLE_SHAPE)
        if style == "default" and not (txbox or ph)
        else xml(style)
        if style and style != "default"
        else None
    )
    cnv_sp = E("p:cNvSpPr", E("a:spLocks", noGrp="1") if ph else None, txBox="1" if txbox else None)
    nv = E(
        "p:nvSpPr",
        _cnv("p:cNvPr", sid, name, descr, hidden, link),
        cnv_sp,
        E("p:nvPr", E("p:ph", **ph) if ph else None),
    )
    sp = E("p:sp", nv, _sppr(at, geom, adj, rot, flip, fill, line, effects, sppr), st)
    if text is not None:
        sp.append(_txbody("p:txBody", text, anchor, ins, wrap, autofit, body, lst))
    return _add(parent, sp)


def connector(
    parent,
    geom="line",
    at=None,
    *,
    name,
    adj=None,
    rot=None,
    flip=None,
    line=None,
    effects=None,
    sppr=None,
    style="default",
    descr=None,
    hidden=False,
    link=None,
):
    """Connector or line (geom 'line', 'straightConnector1', 'bentConnector3', 'curvedConnector3'...)."""
    sid = _shapes(parent)._next_shape_id  # pyright: ignore[reportPrivateUsage]
    st = xml(STYLE_LINE) if style == "default" else xml(style) if style else None
    nv = E("p:nvCxnSpPr", _cnv("p:cNvPr", sid, name, descr, hidden, link), E("p:cNvCxnSpPr"), E("p:nvPr"))
    return _add(parent, E("p:cxnSp", nv, _sppr(at, geom, adj, rot, flip, None, line, effects, sppr), st))


def glue(cxn, begin=None, end=None):
    """Attach a connector to shapes (of the same slide) without moving it: begin / end = (shape, connection site)."""
    cnv = cxn._element.xpath("./p:nvCxnSpPr/p:cNvCxnSpPr")[0]  # pyright: ignore[reportPrivateUsage]
    for tag, ref in (("a:stCxn", begin), ("a:endCxn", end)):
        if ref:
            cnv.append(E(tag, id=ref[0].shape_id, idx=ref[1]))


def group(parent, at, child=None, *, name, rot=None, flip=None, descr=None, hidden=False, link=None):
    """Group at (x, y, w, h) whose children live in the coordinates child=(x, y, w, h) (default: same as at).
    Returns the container of its children: shape(g, ...)."""
    sid = _shapes(parent)._next_shape_id  # pyright: ignore[reportPrivateUsage]
    nv = E("p:nvGrpSpPr", _cnv("p:cNvPr", sid, name, descr, hidden, link), E("p:cNvGrpSpPr"), E("p:nvPr"))
    grp = E("p:grpSp", nv, E("p:grpSpPr", _xfrm(at, rot, flip, child or at)))
    return _Children(grp, _shapes(parent), _add(parent, grp))


class _Children(GroupShapes):
    """Children of a group: python-pptx would recompute the group's own and child coordinates after each addition."""

    def __init__(self, grpSp, parent, proxy):
        super().__init__(grpSp, parent)
        self.shape = proxy

    def _recalculate_extents(self):  # pyright: ignore[reportIncompatibleMethodOverride]
        pass


def raw(parent, spec):
    """Element copied as is into the shape tree (only for XML without relationships)."""
    return _add(parent, xml(spec))


def picture(
    parent,
    path,
    at,
    *,
    name,
    ph=None,
    descr=None,
    crop=None,
    geom="rect",
    adj=None,
    rot=None,
    flip=None,
    line=None,
    effects=None,
    sppr=None,
    hidden=False,
    link=None,
):
    """Picture file (png, jpg, gif, emf...), also in a picture placeholder (ph=dict(type='pic', idx=13), at=None).
    crop: (left, top, right, bottom) in percent of the picture."""
    pic = _shapes(parent).add_picture(str(path), *(Emu(v) for v in at or (0, 0, 1, 1)))
    el = pic._element  # pyright: ignore[reportPrivateUsage]
    nv = el.nvPicPr
    nv.replace(nv.cNvPr, _cnv("p:cNvPr", nv.cNvPr.id, name, descr, hidden, link))
    if ph:
        nv.nvPr.append(E("p:ph", **ph))
    if crop:
        pic.crop_left, pic.crop_top, pic.crop_right, pic.crop_bottom = (v / 100 for v in crop)
    el.replace(el.spPr, _sppr(at, geom, adj, rot, flip, None, line, effects, sppr))
    return pic


# ---------------------------------------------------------------- tables


def C(
    text=None, *, fill=None, anchor=None, ins=None, vert=None, border=None, span=None, merge=None, attrs=None, tcpr=None
) -> Any:
    """Table cell. text: str | P | [P..]; ins (l, t, r, b) EMU; border {'L': Ln(..), 'R', 'T', 'B', 'TlToBr',
    'BlToTr'}; span (rows, cols) of a merged cell, merge 'h' | 'v' | 'hv' for the cells it covers (None in grid());
    attrs: raw a:tcPr attributes; tcpr: raw extra a:tcPr children."""
    paras = [] if text is None else [text] if isinstance(text, str) or not isinstance(text, list) else text
    li, ti, ri, bi = ins or (None,) * 4
    pr = E("a:tcPr", marL=li, marT=ti, marR=ri, marB=bi, vert=vert, anchor=anchor, **(attrs or {}))
    for k, ln in (border or {}).items():
        b = E(f"a:ln{k}", *_ln(ln), **_ln(ln).attrib)
        pr.append(b)
    if fill:
        pr.append(fill_el(fill))
    for el in xmls(tcpr) if tcpr else ():
        pr.append(el)
    sort_children(pr, TCPR_ORDER)
    rs, cs = span or (1, 1)
    return E(
        "a:tc",
        _txbody("a:txBody", paras),
        pr if len(pr) or pr.attrib else None,
        rowSpan=rs if rs > 1 else None,
        gridSpan=cs if cs > 1 else None,
        hMerge="1" if merge and "h" in merge else None,
        vMerge="1" if merge and "v" in merge else None,
    )


def covered(spans):
    """Cells hidden under merged cells: {(row, col): 'h' | 'v' | 'hv'} from {(row, col): (rowSpan, gridSpan)}."""
    return {
        (r + i, c + j): ("h" if j else "") + ("v" if i else "")
        for (r, c), (rs, cs) in spans.items()
        for i in range(rs)
        for j in range(cs)
        if i or j
    }


def _name_frame(gf, name, descr, link, ph):
    """Name (and placeholder) of the p:graphicFrame python-pptx made for a table or a chart."""
    nv = gf._element.nvGraphicFramePr  # pyright: ignore[reportPrivateUsage]
    nv.replace(nv.cNvPr, _cnv("p:cNvPr", gf.shape_id, name, descr, False, link))
    if ph:
        nv.nvPr.append(E("p:ph", **ph))


def grid(parent, at, cols, rows, cells, *, name, ph=None, style=None, flags=(), descr=None, link=None):
    """Table at (x, y, w, h): column widths, row heights (EMU), cells[row][col] = C(..) or None under a merged cell.
    style: table style GUID or None; flags: 'firstRow' 'lastRow' 'firstCol' 'lastCol' 'bandRow' 'bandCol'."""
    gf = _shapes(parent).add_table(len(rows), len(cols), *(Emu(v) for v in at))
    el = gf._element  # pyright: ignore[reportPrivateUsage]
    _name_frame(gf, name, descr, link, ph)
    tbl = E(
        "a:tbl",
        E("a:tblPr", E("a:tableStyleId") if style else None, **{f: "1" for f in flags}),
        E("a:tblGrid", *(E("a:gridCol", w=w) for w in cols)),
    )
    if style:
        tbl[0][0].text = style
    spans = {
        (r, c): (int(x.get("rowSpan", 1)), int(x.get("gridSpan", 1)))
        for r, row in enumerate(cells)
        for c, x in enumerate(row)
        if x is not None
    }
    hidden = covered(spans)
    for r, row in enumerate(cells):
        cells_xml = (cell if cell is not None else C(merge=hidden[r, c]) for c, cell in enumerate(row))
        tbl.append(E("a:tr", *cells_xml, h=rows[r]))
    gd = el.xpath(".//a:graphicData")[0]
    gd.replace(gd[0], tbl)
    return gf


# ---------------------------------------------------------------- charts


class Ser:
    """Chart series: name, values, then formatting (fill/line: specs; points: {index: fill}; labels: see chart();
    marker: dict(symbol='circle', size=7, fill=.., line=..); smooth; invert; fmt: number format of the values)."""

    def __init__(
        self,
        name,
        values,
        fill=None,
        line=None,
        points=None,
        labels=None,
        marker=None,
        smooth=None,
        invert=None,
        fmt=None,
    ):
        self.name, self.values, self.fill, self.line, self.points = name, values, fill, line, points
        self.labels, self.marker, self.smooth, self.invert, self.fmt = labels, marker, smooth, invert, fmt


def _put(sppr, el):
    """Insert el into a spPr, replacing the element of its kind (all fills are one kind)."""
    kind = FILLS if local(el) in FILLS else (local(el),)
    for old in [c for c in sppr if local(c) in kind]:
        sppr.remove(old)
    sppr.append(copy.deepcopy(el))
    sort_children(sppr, SPPR_ORDER)


def _format(owner, fill=None, line=None):
    """Fill and line of a chart element that has a c:spPr (series, data point, axis, marker...)."""
    if fill is None and line is None:
        return
    sp = owner.get_or_add_spPr()
    if fill:
        _put(sp, fill_el(fill))
    if line is not None:
        _put(sp, _ln(line))


def _font(owner, font):
    """Character properties of a chart element's c:txPr: font=dict(size=.., bold=.., color=..)."""
    old = owner.get_or_add_txPr()
    owner.replace(old, E("c:txPr", E("a:bodyPr"), E("a:lstStyle"), E("a:p", E("a:pPr", _rpr("a:defRPr", **font)))))


def _labels(dl, spec):
    """Data labels: dict(val=True, cat, ser, pct, key, fmt='0%', pos='outEnd', font=dict(..))."""
    for key, attr in (
        ("val", "show_value"),
        ("cat", "show_category_name"),
        ("ser", "show_series_name"),
        ("pct", "show_percentage"),
        ("key", "show_legend_key"),
    ):
        setattr(dl, attr, spec.get(key, False))
    if "fmt" in spec:
        dl.number_format, dl.number_format_is_linked = spec["fmt"], False
    if "pos" in spec:
        dl.position = XL_LABEL_POSITION.from_xml(spec["pos"])
    if "font" in spec:
        _font(dl._element, spec["font"])  # pyright: ignore[reportPrivateUsage]


def _axis(ax, spec):
    """Axis: visible, grid (True | colour spec | Ln), minor_grid, fmt, min, max, major, minor, reverse, title ([P..]),
    font=dict(..) of the tick labels, line (Ln), ticks / minor_ticks ('out' 'in' 'cross' 'none'), label_pos."""
    for key, attr in (("visible", "visible"), ("minor_grid", "has_minor_gridlines"), ("reverse", "reverse_order")):
        if key in spec:
            setattr(ax, attr, spec[key])
    if "grid" in spec:
        ax.has_major_gridlines = spec["grid"] is not False
        if spec["grid"] is not True and spec["grid"] is not False:
            _format(ax._element.majorGridlines, line=spec["grid"])  # pyright: ignore[reportPrivateUsage]
    if "fmt" in spec:
        ax.tick_labels.number_format, ax.tick_labels.number_format_is_linked = spec["fmt"], False
    for key, attr in (
        ("min", "minimum_scale"),
        ("max", "maximum_scale"),
        ("major", "major_unit"),
        ("minor", "minor_unit"),
    ):
        if key in spec:
            setattr(ax, attr, spec[key])
    if "title" in spec:
        ax.has_title = True
        tx = ax._element.title.get_or_add_tx_rich()  # pyright: ignore[reportPrivateUsage]
        for p in tx.findall(qn("a:p")):
            tx.remove(p)
        for p in _paras(spec["title"]):
            tx.append(p)
    if "font" in spec:
        _font(ax._element, spec["font"])  # pyright: ignore[reportPrivateUsage]
    if "line" in spec:
        _format(ax._element, line=spec["line"])  # pyright: ignore[reportPrivateUsage]
    for key, attr, enum in (
        ("ticks", "major_tick_mark", XL_TICK_MARK),
        ("minor_ticks", "minor_tick_mark", XL_TICK_MARK),
        ("label_pos", "tick_label_position", XL_TICK_LABEL_POSITION),
    ):
        if key in spec:
            setattr(ax, attr, enum.from_xml(spec[key]))


def chart(
    parent,
    kind,
    at,
    cats,
    series,
    *,
    name,
    ph=None,
    title=None,
    legend=None,
    font=None,
    gap=None,
    overlap=None,
    vary=None,
    labels=None,
    cat_axis=None,
    val_axis=None,
    xml=None,
    descr=None,
    link=None,
):
    """Native chart; kind = python-pptx XL_CHART_TYPE name ('COLUMN_CLUSTERED', 'BAR_STACKED', 'LINE_MARKERS', 'PIE',
    'AREA'...). cats: categories; series: [Ser(..)]. title: False | [P(..)]; legend: False |
    dict(pos='b', overlay=False, font=..); font: dict of the chart's default text; labels: data labels of the plot
    (see _labels); cat_axis / val_axis: see _axis. xml: raw c:chartSpace formatting (series data left out) that
    replaces all of the above."""
    cd = CategoryChartData()
    cd.categories = cats
    for s in series:
        cd.add_series(s.name, s.values, s.fmt)
    gf = _shapes(parent).add_chart(getattr(XL_CHART_TYPE, kind), Emu(at[0]), Emu(at[1]), Emu(at[2]), Emu(at[3]), cd)
    _name_frame(gf, name, descr, link, ph)
    ch = gf.chart
    if xml:
        cs, ext = ch._chartSpace, ch._chartSpace.find(qn("c:externalData"))  # pyright: ignore[reportPrivateUsage]
        for k in list(cs):
            cs.remove(k)
        for k in parse_xml(xml):
            cs.append(k)
        cs.insert_element_before(ext, "c:printSettings", "c:userShapes", "c:extLst")
        ch.replace_data(cd)
        return gf
    if title is False:
        ch.has_title = False
    elif title:
        ch.has_title = True
        tx = ch._chartSpace.chart.title.get_or_add_tx_rich()  # pyright: ignore[reportPrivateUsage]
        for p in tx.findall(qn("a:p")):
            tx.remove(p)
        for p in _paras(title):
            tx.append(p)
    if legend is False:
        ch.has_legend = False
    elif legend is not None:
        ch.has_legend = True
        if "pos" in legend:
            ch.legend.position = XL_LEGEND_POSITION.from_xml(legend["pos"])
        if "overlay" in legend:
            ch.legend.include_in_layout = legend["overlay"]
        if "font" in legend:
            _font(ch.legend._element, legend["font"])  # pyright: ignore[reportPrivateUsage]
    if font:
        _font(ch._chartSpace, font)  # pyright: ignore[reportPrivateUsage]
    plot = ch.plots[0]
    if gap is not None:
        plot.gap_width = gap
    if overlap is not None:
        plot.overlap = overlap
    if vary is not None:
        plot.vary_by_categories = vary
    if labels:
        plot.has_data_labels = True
        _labels(plot.data_labels, labels)
    for s, ser in zip(series, plot.series, strict=True):
        _format(ser._element, s.fill, s.line)  # pyright: ignore[reportPrivateUsage]
        for i, f in (s.points or {}).items():
            _format(
                ser._element.get_or_add_dPt_for_point(i),
                f if not isinstance(f, tuple) else f[0],
                None if not isinstance(f, tuple) else f[1],
            )  # pyright: ignore[reportPrivateUsage]
        if s.labels:
            _labels(ser.data_labels, s.labels)
        if s.marker:
            m = ser.marker
            if "symbol" in s.marker:
                m.style = XL_MARKER_STYLE.from_xml(s.marker["symbol"])
            if "size" in s.marker:
                m.size = s.marker["size"]
            _format(ser._element.get_or_add_marker(), s.marker.get("fill"), s.marker.get("line"))  # pyright: ignore[reportPrivateUsage]
        if s.smooth is not None:
            ser.smooth = s.smooth
        if s.invert is not None:
            ser.invert_if_negative = s.invert
    if cat_axis:
        _axis(ch.category_axis, cat_axis)
    if val_axis:
        _axis(ch.value_axis, val_axis)
    return gf
