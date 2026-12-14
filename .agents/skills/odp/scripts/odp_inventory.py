#!/usr/bin/env python3
"""Inventory of an .odp as markdown: per slide, its layout, every shape (type, position in cm, text), tables, chart
data, click links and speaker notes. Read this before planning any edit.

Usage: python3 odp_inventory.py deck.odp [-o inventory.md] [--slides 3,5-7]
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "shared"))
import odp_kit as kit  # noqa: E402
from odf_chart import read_chart  # noqa: E402
from odf_core import get, q, to_cm, xp  # noqa: E402


def parse_range(spec, n):
    """'3,5-7' -> {3, 5, 6, 7} (1-based); None -> all slides."""
    if not spec:
        return set(range(1, n + 1))
    out = set()
    for part in spec.split(","):
        a, _, b = part.partition("-")
        out.update(range(int(a), int(b or a) + 1))
    return {i for i in out if 1 <= i <= n}


def cm(node, attr):
    try:
        return f"{to_cm(get(node, attr)):.1f}"
    except ValueError, TypeError:
        return "0.0"


def one_line(s, limit=160):
    s = " | ".join(line.strip() for line in s.splitlines() if line.strip())
    return s if len(s) <= limit else s[: limit - 1] + "…"


def slide_title(slide):
    titles = xp(slide, 'draw:frame[@presentation:class="title"]')
    return one_line(kit.shape_text(titles[0]), 80) if titles else ""


def describe(prs, shape, depth=0):
    pad = "  " * depth
    kind = q("presentation:class") in shape.attrib and "placeholder" or shape.tag.split("}")[1]
    if shape.tag == q("draw:line"):
        pos = f"({cm(shape, 'svg:x1')},{cm(shape, 'svg:y1')})→({cm(shape, 'svg:x2')},{cm(shape, 'svg:y2')})"
    else:
        pos = f"@({cm(shape, 'svg:x')},{cm(shape, 'svg:y')}) {cm(shape, 'svg:width')}×{cm(shape, 'svg:height')}cm"
    head = f"{pad}- {kind} {pos}"
    if text := kit.shape_text(shape):
        head += f": {one_line(text)}"
    lines = [head]
    if shape.tag == q("draw:g"):
        for s in kit.iter_shapes(shape):
            if s.getparent() is shape:
                lines += describe(prs, s, depth + 1)
    for tbl in xp(shape, "table:table"):
        for r in xp(tbl, "table:table-row"):
            cells = [
                one_line("\n".join(kit.para_text(p) for p in xp(c, ".//text:p")), 40)
                for c in xp(r, "table:table-cell | table:covered-table-cell")
            ]
            lines.append(f"{pad}  | " + " | ".join(cells) + " |")
    if shape.tag == q("draw:frame") and (ch := read_chart(prs.pkg, shape)):
        kind_, cats, series = ch
        lines.append(f"{pad}  chart {kind_} categories={cats}")
        lines += [f"{pad}  series {n!r}: {v}" for n, v in series]
    if xp(shape, "draw:image"):
        lines.append(f"{pad}  image {get(xp(shape, 'draw:image')[0], 'xlink:href')}")
    if (target := kit.link_target(prs, shape)) is not None:
        lines.append(f"{pad}  → link to slide {prs.slides.index(target) + 1}")
    return lines


def inventory(path, only=None):
    prs = kit.open_deck(path)
    slides = prs.slides
    w, h = prs.size
    out = [
        f"# Inventory: {Path(path).name}",
        "",
        f"{len(slides)} slides · {w:.1f}×{h:.1f} cm · layouts: {', '.join(prs.layouts)}",
    ]
    for i in sorted(parse_range(only, len(slides))):
        slide = slides[i - 1]
        master = get(slide, "draw:master-page-name")
        shown = next((n for n, m in zip(prs.layouts, prs.masters, strict=True) if m == master), master)
        out += ["", f"## Slide {i}: {slide_title(slide)}", f"layout: {shown}"]
        for shape in slide:
            if shape.tag in kit.SHAPES:
                out += describe(prs, shape)
        if notes := kit.get_notes(slide).strip():
            out.append(f"notes: {one_line(notes, 400)}")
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
