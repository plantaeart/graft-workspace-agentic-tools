#!/usr/bin/env python3
"""Extract the style tokens of any .docx: theme colours and fonts, default font, page setup per section, and for
the styles that matter (Normal, Title, headings, lists, caption) and every style the document uses: font, size,
colour, bold, spacing. Writes theme.json with a suggested 'palette' and 'fonts' that docx_kit.use_theme() loads.
The palette is a heuristic: check it against the renders and edit theme.json when needed.

Usage: python3 docx_theme.py doc.docx [-o theme.json]
"""

import argparse
import colorsys
import json
import sys
from collections import Counter
from pathlib import Path

from docx.oxml.ns import qn
from docx_kit import heading_level, open_doc, paragraphs, style_chain, tables, xp
from lxml import etree

DEFAULTS = {"surface": "F4F7FA", "border": "C8CDD3", "text": "1F2A37", "muted": "8A94A6"}
ALWAYS = ["Normal", "Title", "Subtitle", "Heading 1", "Heading 2", "Heading 3", "Heading 4"]
ALWAYS += ["List Bullet", "List Number", "Caption"]
# w:themeColor values to theme1.xml colour-scheme slots
SLOT = {"text1": "dk1", "background1": "lt1", "text2": "dk2", "background2": "lt2", "dark1": "dk1", "light1": "lt1"}


def hsl(h):
    """(hue 0-360, saturation 0-1, lightness 0-1) of a 6-hex colour."""
    r, g, b = (int(h[i : i + 2], 16) / 255 for i in (0, 2, 4))
    hue, light, sat = colorsys.rgb_to_hls(r, g, b)
    return hue * 360, sat, light


def hue_gap(a, b):
    d = abs(hsl(a)[0] - hsl(b)[0])
    return min(d, 360 - d)


def theme_colors_fonts(doc):
    """Colour scheme (dk1, lt1, accent1..6, ...) and major/minor latin fonts of theme1.xml."""
    part = next((p for p in doc.part.package.iter_parts() if str(p.partname) == "/word/theme/theme1.xml"), None)
    if part is None:
        return {}, {}
    root = etree.fromstring(part.blob)
    ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
    colors = {}
    for el in root.xpath("//a:clrScheme/*", namespaces=ns):
        child = el[0]
        colors[etree.QName(el).localname] = (
            child.get("val") if etree.QName(child).localname == "srgbClr" else child.get("lastClr")
        ) or ""
    fonts = {
        k: root.xpath(f"string(//a:fontScheme/a:{k}Font/a:latin/@typeface)", namespaces=ns) for k in ("major", "minor")
    }
    return {k: v for k, v in colors.items() if v}, fonts


def describe_style(style, defaults, colors, fonts):
    """Resolved font, size, colour, bold and spacing of a style (inherited values included)."""

    def find(kind, tag):
        """First `tag` element in the style's own or inherited w:rPr / w:pPr, then in the document defaults."""
        for st in style_chain(style):
            if found := xp(st.element, f"./w:{kind}/{tag}"):
                return found[0]
        found = xp(defaults, f"./w:{kind}Default/w:{kind}/{tag}") if defaults is not None else []
        return found[0] if found else None

    def attr(kind, tag, name):
        el = find(kind, tag)
        return el.get(qn(name)) if el is not None else None

    face = attr("rPr", "w:rFonts", "w:ascii")
    if not face and (slot := attr("rPr", "w:rFonts", "w:asciiTheme")):
        face = fonts.get("major" if slot.startswith("major") else "minor")
    color = attr("rPr", "w:color", "w:val")
    if color in (None, "auto"):
        theme = attr("rPr", "w:color", "w:themeColor") or ""
        color = colors.get(SLOT.get(theme, theme))  # tint and shade are ignored
    size, line = attr("rPr", "w:sz", "w:val"), attr("pPr", "w:spacing", "w:line")
    bold = find("rPr", "w:b")
    auto_line = attr("pPr", "w:spacing", "w:lineRule") in (None, "auto")
    out = {
        "font": face,
        "size_pt": int(size) / 2 if size else None,
        "color": color,
        "bold": bold is not None and bold.get(qn("w:val")) not in ("0", "false"),
        "space_before_pt": int(attr("pPr", "w:spacing", "w:before") or 0) / 20,
        "space_after_pt": int(attr("pPr", "w:spacing", "w:after") or 0) / 20,
        "line_spacing": round(int(line) / 240, 2) if line and auto_line else None,
        "based_on": style.base_style.name if style.base_style else None,
    }
    return {k: v for k, v in out.items() if v is not None}


def used_styles(doc):
    """Counter of paragraph, character and table style names used in the body."""
    names = Counter()
    for p in paragraphs(doc, tables=True):
        names[p.style.name if p.style else "Normal"] += 1
        names.update(r.style.name for r in p.runs if r.style is not None and r.style.name != "Default Paragraph Font")
    names.update(t.style.name for t in tables(doc) if t.style)
    return names


def usage(doc):
    """Explicit sRGB colours in the body: text, cell fills, borders."""
    root = doc.element.body
    texts = Counter(c.upper() for c in xp(root, ".//w:rPr/w:color/@w:val") if c != "auto")
    fills = Counter(c.upper() for c in xp(root, ".//w:shd/@w:fill") if c != "auto")
    lines = Counter(
        c.upper() for c in xp(root, ".//w:tblBorders/*/@w:color | .//w:tcBorders/*/@w:color") if c != "auto"
    )
    return fills, lines, texts


def suggest_palette(theme_colors, styles, fills, lines, texts):
    """Map used colours to kit roles; fall back to heading and theme colours, then neutral defaults."""
    heads = [styles[n]["color"] for n in ("Heading 1", "Heading 2", "Title") if styles.get(n, {}).get("color")]
    fills = fills + Counter(h.upper() for h in heads)

    def first(counter, pred):
        return next((c for c, _ in counter.most_common() if pred(c)), None)

    primary = first(fills, lambda c: hsl(c)[2] < 0.4) or theme_colors.get("dk2") or theme_colors.get("accent1")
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
        "text": styles.get("Normal", {}).get("color")
        or first(texts, lambda c: hsl(c)[2] < 0.35)
        or theme_colors.get("dk1"),
        "muted": first(texts, lambda c: hsl(c)[1] < 0.2 and 0.4 < hsl(c)[2] < 0.75),
        "white": "FFFFFF",
    }
    return {k: v or DEFAULTS.get(k) for k, v in palette.items()}


def extract(path):
    doc = open_doc(path)
    colors, fonts = theme_colors_fonts(doc)
    defaults = (xp(doc.styles.element, "./w:docDefaults") or [None])[0]
    uses = used_styles(doc)
    wanted = [n for n in ALWAYS if n in doc.styles] + [n for n, _ in uses.most_common() if n not in ALWAYS]
    styles = {n: describe_style(doc.styles[n], defaults, colors, fonts) for n in wanted if n in doc.styles}
    for n in styles:
        styles[n]["uses"] = uses.get(n, 0)
    fills, lines, texts = usage(doc)
    heading_font = next((styles[n]["font"] for n in ("Heading 1", "Title") if styles.get(n, {}).get("font")), None)
    return {
        "source": Path(path).name,
        "pages": [
            {
                "size_cm": [round((s.page_width or 0) / 360000, 2), round((s.page_height or 0) / 360000, 2)],
                "orientation": s.orientation.name.lower(),
                "margins_cm": {
                    k: round((getattr(s, f"{k}_margin") or 0) / 360000, 2) for k in ("top", "right", "bottom", "left")
                },
            }
            for s in doc.sections
        ],
        "theme_colors": colors,
        "theme_fonts": fonts,
        "fonts": {
            "heading": heading_font or fonts.get("major"),
            "body": styles["Normal"].get("font") or fonts.get("minor"),
        },
        "palette": suggest_palette(colors, styles, fills, lines, texts),
        "styles": styles,
        "heading_styles": [n for n in styles if heading_level(n) is not None],
        "table_styles": sorted({str(t.style.name) for t in tables(doc) if t.style}),
        "used_text_colors": dict(texts.most_common(8)),
        "used_fills": dict(fills.most_common(8)),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("doc")
    ap.add_argument("-o", "--out")
    args = ap.parse_args(argv)
    data = extract(args.doc)
    out = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        Path(args.out).write_text(out, encoding="utf-8")
        print(f"theme: {args.out}  palette={data['palette']}")
    else:
        sys.stdout.write(out)


if __name__ == "__main__":
    main()
