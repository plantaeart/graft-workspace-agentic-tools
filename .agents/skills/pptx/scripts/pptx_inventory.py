#!/usr/bin/env python3
"""Inventory of a .pptx as markdown: per slide, its layout, every shape (type, name, position in cm,
text), tables, chart data, click links and speaker notes. Read this before planning any edit.

Usage: python3 pptx_inventory.py deck.pptx [-o inventory.md] [--slides 3,5-7]
"""

import argparse
import sys
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

EMU_CM = 360000


def parse_range(spec, n):
    """'3,5-7' -> {3, 5, 6, 7} (1-based); None -> all slides."""
    if not spec:
        return set(range(1, n + 1))
    out = set()
    for part in spec.split(","):
        a, _, b = part.partition("-")
        out.update(range(int(a), int(b or a) + 1))
    return {i for i in out if 1 <= i <= n}


def cm(v):
    return f"{(v or 0) / EMU_CM:.1f}"


def one_line(s, limit=160):
    s = " | ".join(line.strip() for line in s.splitlines() if line.strip())
    return s if len(s) <= limit else s[: limit - 1] + "…"


def slide_title(slide):
    phs = sorted(
        (p for p in slide.placeholders if p.has_text_frame and p.text_frame.text.strip()), key=lambda p: p.top or 0
    )
    return one_line(phs[0].text_frame.text, 80) if phs else ""


def describe(shape, slides, depth=0):
    """Markdown lines for one shape (recursing into groups)."""
    pad = "  " * depth
    kind = "placeholder" if shape.is_placeholder else str(shape.shape_type).split(".")[-1].split(" ")[0].lower()
    head = f"{pad}- `{shape.name}` {kind} @({cm(shape.left)},{cm(shape.top)}) {cm(shape.width)}×{cm(shape.height)}cm"
    lines = []
    if shape.has_text_frame and shape.text_frame.text.strip():
        head += f": {one_line(shape.text_frame.text)}"
    lines.append(head)
    if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
        for sub in shape.shapes:
            lines += describe(sub, slides, depth + 1)
    if getattr(shape, "has_table", False) and shape.has_table:
        for row in shape.table.rows:
            lines.append(f"{pad}  | " + " | ".join(one_line(c.text, 40) for c in row.cells) + " |")
    if getattr(shape, "has_chart", False) and shape.has_chart:
        chart = shape.chart
        cats = list(chart.plots[0].categories) if chart.plots else []
        lines.append(f"{pad}  chart {str(chart.chart_type).split(' ')[0]} categories={cats}")
        for s in chart.series:
            lines.append(f"{pad}  series {s.name!r}: {list(s.values)}")
    if shape.shape_type != MSO_SHAPE_TYPE.GROUP:
        action = shape.click_action
        if action.target_slide is not None:
            lines.append(f"{pad}  → link to slide {slides.index(action.target_slide) + 1}")
        elif action.hyperlink.address:
            lines.append(f"{pad}  → link to {action.hyperlink.address}")
    return lines


def inventory(path, only=None):
    prs = Presentation(path)
    slides = list(prs.slides)
    out = [
        f"# Inventory: {Path(path).name}",
        "",
        f"{len(slides)} slides · {cm(prs.slide_width)}×{cm(prs.slide_height)} cm · "
        f"layouts: {', '.join(lay.name for lay in prs.slide_layouts)}",
    ]
    for i in sorted(parse_range(only, len(slides))):
        slide = slides[i - 1]
        out += ["", f"## Slide {i}: {slide_title(slide)}", f"layout: {slide.slide_layout.name}"]
        for shape in slide.shapes:
            out += describe(shape, slides)
        notes = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
        if notes is not None and notes.text.strip():
            out.append(f"notes: {one_line(notes.text, 400)}")
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("deck")
    ap.add_argument("-o", "--out")
    ap.add_argument("--slides", help="1-based list/ranges, e.g. 3,5-7")
    args = ap.parse_args(argv)
    md = inventory(args.deck, args.slides)
    if args.out:
        Path(args.out).write_text(md, encoding="utf-8")
        print(f"inventory: {args.out}")
    else:
        sys.stdout.write(md)


if __name__ == "__main__":
    main()
