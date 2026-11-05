"""Contact sheets of rendered pages: several slide/page PNGs per image, to review a whole deck in a few looks.

    python3 contact_sheet.py render/out -o render/sheet [--pages 3-6,9] [--per 4] [--cols 2] [--width 1200]

Writes <out>-1.png, <out>-2.png... (old sheets with that prefix are removed first) and prints their paths.
Each thumbnail is width px wide; per=4 at width=1200 keeps text readable enough to spot overlaps and overflow.
"""

import argparse
import re
from pathlib import Path

from PIL import Image


def pages_filter(spec):
    """'3-6,9' -> {3, 4, 5, 6, 9}; empty -> None (all pages)."""
    if not spec:
        return None
    keep = set()
    for part in spec.split(","):
        a, _, b = part.partition("-")
        keep.update(range(int(a), int(b or a) + 1))
    return keep


def sheets(render_dir, out, pages="", per=4, cols=2, width=1200):
    keep = pages_filter(pages)
    files = sorted(
        (int(m.group(1)), p)
        for p in Path(render_dir).glob("*.png")
        if (m := re.search(r"-(\d+)\.png$", p.name)) and (keep is None or int(m.group(1)) in keep)
    )
    if not files:
        raise SystemExit(f"no rendered pages in {render_dir}: run the render first")
    out = Path(out)
    for old in out.parent.glob(f"{out.name}-*.png"):
        old.unlink()
    written = []
    for k in range(0, len(files), per):
        chunk = [Image.open(p).convert("RGB") for _, p in files[k : k + per]]
        h = round(width * chunk[0].height / chunk[0].width)
        rows = -(-len(chunk) // cols)
        sheet = Image.new("RGB", (cols * width, rows * h), "white")
        for i, im in enumerate(chunk):
            sheet.paste(im.resize((width, h)), ((i % cols) * width, (i // cols) * h))
        path = out.parent / f"{out.name}-{k // per + 1}.png"
        sheet.save(path)
        written.append(path)
        print(f"{path}  pages {', '.join(str(n) for n, _ in files[k : k + per])}")
    return written


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("render_dir")
    ap.add_argument("-o", "--out", required=True, help="output prefix, e.g. render/sheet")
    ap.add_argument("--pages", default="", help="e.g. 3-6,9 (default: all)")
    ap.add_argument("--per", type=int, default=4)
    ap.add_argument("--cols", type=int, default=2)
    ap.add_argument("--width", type=int, default=1200)
    a = ap.parse_args(argv)
    sheets(a.render_dir, a.out, a.pages, a.per, a.cols, a.width)


if __name__ == "__main__":
    main()
