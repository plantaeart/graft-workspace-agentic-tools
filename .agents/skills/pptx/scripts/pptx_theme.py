#!/usr/bin/env python3
"""Extract the style tokens of any .pptx: slide size, theme colours and fonts, colours and font sizes
actually used, content bounds, layouts. Writes theme.json with a suggested 'palette' that kit.use_theme()
loads. The palette is a heuristic: check it against the renders and edit theme.json when needed.

Usage: python3 pptx_theme.py deck.pptx [-o theme.json]
"""

import argparse
import colorsys
import json
import sys
from collections import Counter
from pathlib import Path

from lxml import etree
from pptx import Presentation

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
DEFAULTS = {"surface": "F4F7FA", "border": "C8CDD3", "text": "1F2A37", "muted": "8A94A6"}


def hsl(h):
    """(hue 0-360, saturation 0-1, lightness 0-1) of a 6-hex colour."""
    r, g, b = (int(h[i : i + 2], 16) / 255 for i in (0, 2, 4))
    hue, light, sat = colorsys.rgb_to_hls(r, g, b)
    return hue * 360, sat, light


def theme_colors_fonts(prs):
    """Colour scheme (dk1, lt1, accent1..6, ...) and major/minor latin fonts of the first master's theme."""
    colors, fonts = {}, {}
    rel = next((r for r in prs.slide_masters[0].part.rels.values() if r.reltype.endswith("/theme")), None)
    if rel is None:
        return colors, fonts
    root = etree.fromstring(rel.target_part.blob)
    scheme = root.find(f".//{A}clrScheme")
    for el in scheme if scheme is not None else []:
        srgb, sysc = el.find(f"{A}srgbClr"), el.find(f"{A}sysClr")
        value = srgb.get("val") if srgb is not None else sysc.get("lastClr") if sysc is not None else None
        if value:
            colors[etree.QName(el).localname] = value.upper()
    for kind in ("majorFont", "minorFont"):
        latin = root.find(f".//{A}{kind}/{A}latin")
        if latin is not None:
            fonts[kind] = latin.get("typeface")
    return colors, fonts


def usage(prs):
    """Count explicit sRGB colours used as shape/cell fills, lines and text, plus font sizes, on all slides."""
    fills, lines, texts, sizes = Counter(), Counter(), Counter(), Counter()
    for slide in prs.slides:
        for el in slide._element.iter(f"{A}srgbClr", f"{A}rPr", f"{A}defRPr"):
            if el.tag == f"{A}srgbClr":
                parent = el.getparent()
                grand = parent.getparent()
                if etree.QName(parent).localname != "solidFill" or grand is None:
                    continue
                where = etree.QName(grand).localname
                value = el.get("val").upper()
                if where in ("spPr", "tcPr"):
                    fills[value] += 1
                elif where == "ln":
                    lines[value] += 1
                elif where in ("rPr", "defRPr", "endParaRPr"):
                    texts[value] += 1
            elif el.get("sz"):
                sizes[int(el.get("sz")) / 100] += 1
    return fills, lines, texts, sizes


def content_bounds(prs):
    """5th/95th percentile edges of non-placeholder shapes: the deck's real content margins (EMU)."""
    xs, ys, rs, bs = [], [], [], []
    for slide in prs.slides:
        for sh in slide.shapes:
            if sh.is_placeholder or None in (sh.left, sh.top, sh.width, sh.height):
                continue
            if sh.width >= prs.slide_width * 0.95 or sh.height >= prs.slide_height * 0.95:
                continue  # full-bleed backgrounds say nothing about margins
            xs.append(sh.left)
            ys.append(sh.top)
            rs.append(sh.left + sh.width)
            bs.append(sh.top + sh.height)
    if not xs:
        return None

    def pct(values, q):
        values = sorted(values)
        return values[min(len(values) - 1, int(q * len(values)))]

    return {"left": pct(xs, 0.05), "top": pct(ys, 0.05), "right": pct(rs, 0.95), "bottom": pct(bs, 0.95)}


def hue_gap(a, b):
    d = abs(hsl(a)[0] - hsl(b)[0])
    return min(d, 360 - d)


def suggest_palette(theme_colors, fills, lines, texts):
    """Map used colours to kit roles; fall back to theme colours, then neutral defaults."""

    def first(counter, pred):
        return next((c for c, _ in counter.most_common() if pred(c)), None)

    primary = first(fills, lambda c: hsl(c)[2] < 0.35) or theme_colors.get("dk2") or theme_colors.get("accent1")
    secondary = first(
        fills, lambda c: c != primary and hsl(c)[1] > 0.35 and 0.3 < hsl(c)[2] < 0.75
    ) or theme_colors.get("accent1")
    accent = first(
        fills,
        lambda c: (
            c not in (primary, secondary) and hsl(c)[1] > 0.5 and (secondary is None or hue_gap(c, secondary) > 40)
        ),
    ) or theme_colors.get("accent2")
    palette = {
        "primary": primary,
        "secondary": secondary,
        "accent": accent,
        "surface": first(fills, lambda c: c != "FFFFFF" and hsl(c)[2] > 0.9),
        "border": first(lines, lambda c: hsl(c)[2] > 0.6),
        "text": first(texts, lambda c: hsl(c)[2] < 0.35) or theme_colors.get("dk1"),
        "muted": first(texts, lambda c: hsl(c)[1] < 0.2 and 0.4 < hsl(c)[2] < 0.75),
        "white": "FFFFFF",
    }
    return {k: v or DEFAULTS.get(k) for k, v in palette.items()}


def extract(path):
    prs = Presentation(str(path))
    width, height = prs.slide_width, prs.slide_height
    assert width is not None and height is not None, "presentation has no slide size"
    theme_colors, fonts = theme_colors_fonts(prs)
    fills, lines, texts, sizes = usage(prs)
    return {
        "source": Path(path).name,
        "slide_size_emu": [width, height],
        "slide_size_cm": [round(width / 360000, 2), round(height / 360000, 2)],
        "slides": len(prs.slides),
        "theme_colors": theme_colors,
        "fonts": fonts,
        "palette": suggest_palette(theme_colors, fills, lines, texts),
        "used_fills": dict(fills.most_common(10)),
        "used_lines": dict(lines.most_common(6)),
        "used_text_colors": dict(texts.most_common(8)),
        "font_sizes_pt": dict(sorted(sizes.most_common(10))),
        "content_bounds_emu": content_bounds(prs),
        "layouts": [lay.name for lay in prs.slide_layouts],
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("deck")
    ap.add_argument("-o", "--out")
    args = ap.parse_args(argv)
    data = extract(args.deck)
    out = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        Path(args.out).write_text(out, encoding="utf-8")
        print(f"theme: {args.out}  palette={data['palette']}")
    else:
        sys.stdout.write(out)


if __name__ == "__main__":
    main()
