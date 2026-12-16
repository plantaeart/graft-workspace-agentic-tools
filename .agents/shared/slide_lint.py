#!/usr/bin/env python3
"""Geometry lint of a built deck (.pptx or .odp), without rendering: what the render review keeps catching.

    error  overflow     the text needs more height than its box (it spills out or under the next shape)
    error  word-split   a word is wider than its box: the renderer cuts it ("Développem-ent")
    warn   title-wrap   a title placeholder wraps to several lines (it then covers the subtitle)
    warn   off-slide    a shape leaves the slide
    warn   overlap      the text of two shapes overlaps (a title running into a badge, a label over a card)

Widths come from slide_components.measure (Calibri metrics, ±3 %); text whose size is unknown (inherited from a
template the lint cannot resolve) is skipped, as are shapes that auto-fit or auto-grow. Placeholders are sized by the
template, so they get title-wrap instead of overflow. Shapes inside groups are not checked.
Run by pptx_check.py and odp_check.py (so by `just check` and `just loop`): exit 1 on errors only.

Usage: python3 slide_lint.py deck.pptx|deck.odp
"""

import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from slide_components import measure  # noqa: E402

EMU_CM = 360000
GEOM_W = {"chevron": 0.7, "pentagon": 0.85, "oval": 0.72}  # usable share of the width in non-rectangular shapes


@dataclass
class TextBox:
    slide: int
    name: str
    x: float  # cm
    y: float
    w: float
    h: float
    ins: tuple = (0.25, 0.13, 0.25, 0.13)
    geom: str = "rect"
    anchor: str = "t"  # t | ctr | b
    autofit: bool = False
    paras: list = field(default_factory=list)  # (text, size_pt | None, bold, font, align l|c|r, space_after_pt)
    placeholder: str | None = None  # title | body: a template placeholder
    wrap: bool = True  # False: the text never wraps (wrap="none"), so no word split and no height check


@dataclass
class Finding:
    level: str  # error | warn
    rule: str
    slide: int
    shape: str
    message: str

    def __str__(self):
        return f"{self.level.upper():<5} slide {self.slide:>3}  {self.rule:<10} {self.shape[:40]!r}: {self.message}"


# ---------------------------------------------------------------- rules


def _avail(b):
    left, top, right, bottom = b.ins
    return max((b.w - left - right) * GEOM_W.get(b.geom, 1.0), 0.01), max(b.h - top - bottom, 0.01)


def _measurable(b):
    return b.paras and all(p[1] for p in b.paras)


def _extent(b):
    """Estimated rectangle (x0, y0, x1, y1) actually covered by the text of b."""
    aw, ah = _avail(b)
    left, top, right, bottom = b.ins
    lines = [measure.wrap(p[0], p[1], aw, p[2], p[3])[0] for p in b.paras]
    th = measure.text_height([p[:4] for p in b.paras], aw)
    if b.placeholder:  # template boxes: the template already spaces title and subtitle, title-wrap covers the rest
        th = min(th, ah)
    x0 = b.x + left + (b.w - left - right - aw) / 2
    tw = aw
    if max(lines) == 1:
        tw = min(max(measure.text_width(p[0], p[1], p[2], p[3]) for p in b.paras), aw)
        x0 += {"l": 0, "c": (aw - tw) / 2, "r": aw - tw}[b.paras[0][4]]
    y0 = {"t": b.y + top, "ctr": b.y + (b.h - th) / 2, "b": b.y + b.h - bottom - th}[b.anchor]
    return x0, y0, x0 + tw, y0 + th


def _hits(ea, eb):
    return min(ea[2], eb[2]) - max(ea[0], eb[0]) > 0.3 and min(ea[3], eb[3]) - max(ea[1], eb[1]) > 0.15


def lint(boxes, slide_w, slide_h):
    out = []
    live = [b for b in boxes if _measurable(b) and b.wrap]
    ext = {id(b): _extent(b) for b in live}
    for b in boxes:
        if b.x < -0.05 or b.y < -0.05 or b.x + b.w > slide_w + 0.05 or b.y + b.h > slide_h + 0.05:
            out.append(Finding("warn", "off-slide", b.slide, b.name, f"box {b.x:.1f},{b.y:.1f} {b.w:.1f}x{b.h:.1f} cm"))
        if id(b) not in ext:
            continue
        aw, ah = _avail(b)
        for text, size, bold, font, *_ in b.paras:
            for word in measure.words(text):
                ww = measure.text_width(word, size, bold, font)
                if ww > aw * 1.02 + 0.03:
                    out.append(
                        Finding(
                            "error",
                            "word-split",
                            b.slide,
                            b.name,
                            f"{word!r} at {size:g} pt needs {ww:.2f} cm, the box gives {aw:.2f} cm: widen the box, "
                            "shorten the word or lower the size",
                        )
                    )
        if b.placeholder == "title":
            n = sum(measure.wrap(p[0], p[1], aw, p[2], p[3])[0] for p in b.paras if p[0].strip())
            if n > 1:
                out.append(
                    Finding(
                        "warn",
                        "title-wrap",
                        b.slide,
                        b.name,
                        f"the title takes {n} lines: shorten it, move the nuance to the subtitle",
                    )
                )
        elif not b.autofit and not b.placeholder:
            th = sum(measure.text_height([p[:4]], aw, space_after=p[5]) for p in b.paras)
            if th > ah * 1.1 + 0.1:
                e = ext[id(b)]
                hit = next((o for o in live if o is not b and o.slide == b.slide and _hits(e, ext[id(o)])), None)
                off = e[1] < 0 or e[3] > slide_h
                where = f": it runs into {hit.name[:40]!r}" if hit else (": it leaves the slide" if off else "")
                out.append(
                    Finding(
                        "error" if hit or off else "warn",
                        "overflow",
                        b.slide,
                        b.name,
                        f"text needs {th:.2f} cm of height, the box gives {ah:.2f} cm{where}",
                    )
                )
    flagged = {(f.slide, f.shape) for f in out if f.rule == "overflow"}
    for i, a in enumerate(live):
        for b in live[i + 1 :]:
            if a.slide == b.slide and (a.slide, a.name) not in flagged and _hits(ext[id(a)], ext[id(b)]):
                out.append(
                    Finding("warn", "overlap", a.slide, a.name, f"its text overlaps the text of {b.name[:40]!r}")
                )
    return out


# ---------------------------------------------------------------- pptx


def _pptx_bodies(sh):
    """bodyPr elements of a shape then of the placeholders it inherits from (layout, master): own first."""
    out = [sh.text_frame._txBody.bodyPr]
    el = sh
    while el.is_placeholder:
        try:
            el = el._base_placeholder
        except AttributeError:
            break
        if el is None:
            break
        out += el._element.xpath("./p:txBody/a:bodyPr")
    return out


def _first(bodies, attr, default) -> str:
    return next((str(v) for b in bodies if (v := b.get(attr)) is not None), str(default))


def _pptx_inherited_size(sh):
    """Font size a placeholder inherits from its layout, master placeholder or the master text styles (pt)."""
    if not sh.is_placeholder:
        return None
    el = sh
    for _ in range(2):
        try:
            el = el._base_placeholder
        except AttributeError:
            break
        if el is None:
            break
        sz = el._element.xpath("./p:txBody/a:lstStyle/a:lvl1pPr/a:defRPr/@sz | ./p:txBody/a:p/a:r/a:rPr/@sz")
        if sz:
            return int(sz[0]) / 100
    try:
        kind = str(sh.placeholder_format.type)
    except ValueError:
        return None
    master = sh.part.slide.slide_layout.slide_master._element
    style = "titleStyle" if "TITLE" in kind else "bodyStyle"
    sz = master.xpath(f"./p:txStyles/p:{style}/a:lvl1pPr/a:defRPr/@sz")
    return int(sz[0]) / 100 if sz else None


def pptx_boxes(path):
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE, PP_PLACEHOLDER
    from pptx.enum.text import PP_ALIGN
    from pptx.shapes.autoshape import Shape

    geoms: dict[object, str] = {MSO_SHAPE.CHEVRON: "chevron", MSO_SHAPE.PENTAGON: "pentagon", MSO_SHAPE.OVAL: "oval"}
    aligns: dict[object, str] = {PP_ALIGN.CENTER: "c", PP_ALIGN.RIGHT: "r"}
    prs = Presentation(str(path))
    boxes = []
    for i, slide in enumerate(prs.slides, 1):
        for sh in slide.shapes:  # autoshapes, text boxes and placeholders; groups, pictures, tables are skipped
            if not isinstance(sh, Shape) or not sh.text_frame.text.strip() or sh.width is None or sh.left is None:
                continue
            tf = sh.text_frame
            bodies = _pptx_bodies(sh)
            try:
                geom = geoms.get(sh.auto_shape_type, "rect")
            except NotImplementedError, ValueError:
                geom = "rect"
            inherited = _pptx_inherited_size(sh)
            paras = []
            for p in tf.paragraphs:
                sizes = [r.font.size.pt for r in p.runs if r.font.size]
                size = max(sizes) if sizes else (p.font.size.pt if p.font.size else inherited)
                font = next((r.font.name for r in p.runs if r.font.name), None)
                align = aligns.get(p.alignment, "l")
                sa = p.space_after.pt if p.space_after is not None else 0
                paras.append((p.text.replace("\v", "\n"), size, any(r.font.bold for r in p.runs), font, align, sa))
            ins = tuple(
                int(_first(bodies, a, d)) / EMU_CM
                for a, d in (("lIns", 91440), ("tIns", 45720), ("rIns", 91440), ("bIns", 45720))
            )
            kind = None
            if sh.is_placeholder:
                kind = (
                    "title"
                    if sh.placeholder_format.type in (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE)
                    else "body"
                )
            boxes.append(
                TextBox(
                    i,
                    sh.name + " · " + tf.text.strip().split("\n")[0],
                    sh.left / EMU_CM,
                    sh.top / EMU_CM,
                    sh.width / EMU_CM,
                    (sh.height or 0) / EMU_CM,
                    ins,
                    geom,
                    {"ctr": "ctr", "b": "b"}.get(_first(bodies, "anchor", "t"), "t"),
                    any(str(c.tag).endswith(("}normAutofit", "}spAutoFit")) for b in bodies for c in b),
                    paras,
                    kind,
                    _first(bodies, "wrap", "square") != "none",
                )
            )
    return boxes, (prs.slide_width or 0) / EMU_CM, (prs.slide_height or 0) / EMU_CM


# ---------------------------------------------------------------- odp


def _pt(v):
    return float(v[:-2]) if v and v.endswith("pt") else None


def odp_boxes(path):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/odp/scripts"))
    import odp_kit as kit
    from odf_core import get, q, style_props, to_cm, xp

    d = kit.open_deck(path)
    pkg = d.pkg
    geoms = {"chevron": "chevron", "pentagon-right": "pentagon", "ellipse": "oval"}
    boxes = []
    for i, slide in enumerate(d.slides, 1):
        for el in slide:
            if el.tag not in kit.SHAPES or el.tag == q("draw:g") or xp(el, ".//table:table"):
                continue
            text = kit.shape_text(el)
            dims = [get(el, f"svg:{a}") for a in ("x", "y", "width", "height")]
            if not text.strip() or None in dims:
                continue
            frame = el.tag == q("draw:frame")
            gname = get(el, "draw:style-name") or get(el, "presentation:style-name")
            gp = style_props(pkg, gname, "graphic") if gname else {}
            pres = (
                style_props(pkg, get(el, "presentation:style-name"), "text")
                if get(el, "presentation:style-name")
                else {}
            )
            pad = {"left": "0.25cm", "top": "0.125cm", "right": "0.25cm", "bottom": "0.125cm"}
            ins = tuple(to_cm(gp.get(f"padding-{s}", v)) for s, v in pad.items())
            grow = gp.get("auto-grow-height", "true" if frame else "false") == "true"
            fit = gp.get("fit-to-size", "false") != "false" or gp.get("shrink-to-fit") == "true"
            geo = xp(el, "draw:enhanced-geometry")
            paras = []
            for p in xp(el, ".//text:p | .//text:h"):
                pst = get(p, "text:style-name")
                pp = style_props(pkg, pst, "paragraph") if pst else {}
                pt_ = style_props(pkg, pst, "text") if pst else {}
                spans = [
                    style_props(pkg, get(s, "text:style-name"), "text")
                    for s in xp(p, ".//text:span")
                    if get(s, "text:style-name")
                ]
                sizes = [v for v in (_pt(s.get("font-size")) for s in spans) if v]
                size = max(sizes) if sizes else _pt(pt_.get("font-size")) or _pt(pres.get("font-size"))
                bold = any(s.get("font-weight") == "bold" for s in spans) or pt_.get("font-weight") == "bold"
                font = next((s["font-family"] for s in spans if s.get("font-family")), None)
                align = {"center": "c", "end": "r", "right": "r"}.get(pp.get("text-align", "start"), "l")
                sa = to_cm(pp["margin-bottom"]) / measure.PT_CM if pp.get("margin-bottom", "").endswith("cm") else 0
                paras.append((kit.para_text(p), size, bold, font, align, sa))
            x, y, w, h = (to_cm(v) for v in dims)
            boxes.append(
                TextBox(
                    i,
                    (get(el, "draw:name") or el.tag.split("}")[1]) + " · " + text.strip().split("\n")[0],
                    x,
                    y,
                    w,
                    h,
                    ins,
                    geoms.get(get(geo[0], "draw:type"), "rect") if geo else "rect",
                    {"middle": "ctr", "bottom": "b"}.get(gp.get("textarea-vertical-align", "top"), "t"),
                    grow or fit,
                    paras,
                    {"title": "title", None: None}.get(get(el, "presentation:class"), "body"),
                )
            )
    w, h = d.size
    return boxes, w, h


# ---------------------------------------------------------------- entry points


def lint_file(path):
    """Findings for a .pptx/.potx or .odp/.otp file."""
    ext = Path(path).suffix.lower()
    boxes, w, h = pptx_boxes(path) if ext in (".pptx", ".potx") else odp_boxes(path)
    return lint(boxes, w, h)


def report(findings):
    """Print findings; return the number of errors."""
    for f in findings:
        print(f)
    errors = sum(f.level == "error" for f in findings)
    print(f"lint: {errors} error(s), {len(findings) - errors} warning(s)")
    return errors


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        sys.exit(__doc__)
    return 1 if report(lint_file(argv[0])) else 0


if __name__ == "__main__":
    sys.exit(main())
