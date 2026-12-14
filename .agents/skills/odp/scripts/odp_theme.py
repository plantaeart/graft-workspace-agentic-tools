#!/usr/bin/env python3
"""Extract the style tokens of any .odp: slide size, fonts, colours and font sizes actually used, content bounds,
layouts. Writes theme.json with a suggested 'palette' that odp_kit.use_theme() loads. The palette is a heuristic:
check it against the renders and edit theme.json when needed.

Usage: python3 odp_theme.py deck.odp [-o theme.json]
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "shared"))
import odp_kit as kit  # noqa: E402
from odf_core import xp  # noqa: E402
from odf_theme import lengths_cm, style_tokens  # noqa: E402


def content_bounds(prs):
    """5th/95th percentile edges (cm) of non-placeholder shapes: the deck's real content margins."""
    w, h = prs.size
    xs, ys, rs, bs = [], [], [], []
    for slide in prs.slides:
        for sh in kit.iter_shapes(slide):
            if xp(sh, "@presentation:class") or sh.getparent() is not slide:
                continue
            vals = lengths_cm(sh, "svg:x", "svg:y", "svg:width", "svg:height")
            if len(vals) < 4 or vals[2] >= w * 0.95 or vals[3] >= h * 0.95:
                continue
            xs.append(vals[0])
            ys.append(vals[1])
            rs.append(vals[0] + vals[2])
            bs.append(vals[1] + vals[3])
    if not xs:
        return None

    def pct(values, q):
        values = sorted(values)
        return round(values[min(len(values) - 1, int(q * len(values)))], 2)

    return {"left": pct(xs, 0.05), "top": pct(ys, 0.05), "right": pct(rs, 0.95), "bottom": pct(bs, 0.95)}


def extract(path):
    prs = kit.open_deck(path)
    w, h = prs.size
    data = {"source": Path(path).name, "slide_size_cm": [round(w, 2), round(h, 2)], "slides": len(prs.slides)}
    data.update(style_tokens(prs.pkg))
    data["content_bounds_cm"] = content_bounds(prs)
    data["layouts"] = prs.layouts
    return data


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
