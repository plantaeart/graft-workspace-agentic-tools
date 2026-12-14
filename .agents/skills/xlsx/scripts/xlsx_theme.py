#!/usr/bin/env python3
"""Extract the style tokens of any .xlsx: theme colours and fonts, fonts, fills, text and border colours
actually used (first 2000 rows per sheet), header style, common number formats, typical column widths. Writes
theme.json with a suggested 'palette' that xlsx_kit.use_theme() loads. The palette is a heuristic: check it
against the renders and edit theme.json when needed.

Usage: python3 xlsx_theme.py book.xlsx [-o theme.json]
"""

import argparse
import colorsys
import json
import sys
import warnings
from collections import Counter
from pathlib import Path

import openpyxl
from lxml import etree
from openpyxl.styles.colors import COLOR_INDEX

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
SCAN_ROWS = 2000
DEFAULTS = {"surface": "F4F7FA", "border": "C8CDD3", "text": "1F2A37", "muted": "8A94A6"}
THEME_ORDER = ["lt1", "dk1", "lt2", "dk2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6"]


def hsl(h):
    """(hue 0-360, saturation 0-1, lightness 0-1) of a 6-hex colour."""
    r, g, b = (int(h[i : i + 2], 16) / 255 for i in (0, 2, 4))
    hue, light, sat = colorsys.rgb_to_hls(r, g, b)
    return hue * 360, sat, light


def hue_gap(a, b):
    d = abs(hsl(a)[0] - hsl(b)[0])
    return min(d, 360 - d)


def theme_colors_fonts(wb):
    """Colour scheme (dk1, lt1, accent1..6, ...) and major/minor latin fonts of the workbook theme."""
    colors, fonts = {}, {}
    if not wb.loaded_theme:
        return colors, fonts
    root = etree.fromstring(wb.loaded_theme)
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


def with_tint(h, tint):
    hue, light, sat = colorsys.rgb_to_hls(*(int(h[i : i + 2], 16) / 255 for i in (0, 2, 4)))
    light = light * (1 + tint) if tint < 0 else light * (1 - tint) + tint
    return "".join(f"{round(c * 255):02X}" for c in colorsys.hls_to_rgb(hue, light, sat))


def resolve(color, theme):
    """6-hex of an openpyxl Color (rgb, theme + tint or indexed), or None."""
    if color is None:
        return None
    if color.type == "rgb" and isinstance(color.rgb, str):
        return color.rgb[-6:].upper()
    if color.type == "theme" and color.theme is not None and color.theme < len(THEME_ORDER):
        base = theme.get(THEME_ORDER[color.theme])
        return with_tint(base, color.tint or 0) if base else None
    if color.type == "indexed" and isinstance(color.indexed, int) and color.indexed < len(COLOR_INDEX):
        return COLOR_INDEX[color.indexed][-6:]
    return None


def usage(wb, theme):
    """Counters of fills, text colours, border colours, fonts, number formats, column widths and header styles."""
    fills, texts, borders, fonts, formats, widths, headers = (Counter() for _ in range(7))
    for ws in wb.worksheets:
        first_row = True
        for row in ws.iter_rows(max_row=SCAN_ROWS):
            filled = [c for c in row if c.value is not None]
            if first_row and filled:
                first_row = False
                c = filled[0]
                fill = resolve(c.fill.fgColor, theme) if c.fill.fill_type == "solid" else None
                if c.font.b or fill:
                    headers[(bool(c.font.b), fill, resolve(c.font.color, theme))] += 1
            for c in row:
                if c.fill.fill_type == "solid" and (rgb := resolve(c.fill.fgColor, theme)):
                    fills[rgb] += 1
                if c.value is None:
                    continue
                if rgb := resolve(c.font.color, theme):
                    texts[rgb] += 1
                if c.border.bottom and c.border.bottom.style and (rgb := resolve(c.border.bottom.color, theme)):
                    borders[rgb] += 1
                fonts[f"{c.font.name} {c.font.sz or 0:g}{' bold' if c.font.b else ''}"] += 1
                if c.number_format != "General":
                    formats[c.number_format] += 1
        widths.update(round(d.width) for d in ws.column_dimensions.values() if d.width)
    return fills, texts, borders, fonts, formats, widths, headers


def suggest_palette(theme, fills, texts, borders):
    """Map used colours to kit roles; fall back to theme colours, then neutral defaults."""

    def first(counter, pred):
        return next((c for c, _ in counter.most_common() if pred(c)), None)

    primary = first(fills, lambda c: hsl(c)[2] < 0.35) or theme.get("dk2") or theme.get("accent1")
    secondary = first(fills, lambda c: c != primary and hsl(c)[1] > 0.35 and 0.3 < hsl(c)[2] < 0.75) or theme.get(
        "accent1"
    )
    accent = first(
        fills,
        lambda c: (
            c not in (primary, secondary) and hsl(c)[1] > 0.5 and (secondary is None or hue_gap(c, secondary) > 40)
        ),
    ) or theme.get("accent2")
    palette = {
        "primary": primary,
        "secondary": secondary,
        "accent": accent,
        "surface": first(fills, lambda c: c != "FFFFFF" and hsl(c)[2] > 0.9),
        "border": first(borders, lambda c: hsl(c)[2] > 0.5),
        "text": first(texts, lambda c: hsl(c)[2] < 0.35) or theme.get("dk1"),
        "muted": first(texts, lambda c: hsl(c)[1] < 0.2 and 0.4 < hsl(c)[2] < 0.75),
        "white": "FFFFFF",
    }
    return {k: v or DEFAULTS.get(k) for k, v in palette.items()}


def extract(path):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = openpyxl.load_workbook(path)
    theme, theme_fonts = theme_colors_fonts(wb)
    fills, texts, borders, fonts, formats, widths, headers = usage(wb, theme)
    header = headers.most_common(1)[0][0] if headers else None
    return {
        "source": Path(path).name,
        "sheets": wb.sheetnames,
        "theme_colors": theme,
        "fonts": {**theme_fonts, "used": dict(fonts.most_common(6))},
        "palette": suggest_palette(theme, fills, texts, borders),
        "header_style": {"bold": bool(header[0]), "fill": header[1], "font_color": header[2]} if header else None,
        "used_fills": dict(fills.most_common(10)),
        "used_text_colors": dict(texts.most_common(8)),
        "used_border_colors": dict(borders.most_common(5)),
        "number_formats": dict(formats.most_common(8)),
        "column_widths": dict(widths.most_common(6)),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("book")
    ap.add_argument("-o", "--out")
    args = ap.parse_args(argv)
    data = extract(args.book)
    out = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        Path(args.out).write_text(out, encoding="utf-8")
        print(f"theme: {args.out}  palette={data['palette']}")
    else:
        sys.stdout.write(out)


if __name__ == "__main__":
    main()
