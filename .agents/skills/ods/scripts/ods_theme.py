#!/usr/bin/env python3
"""Extract the style tokens of any .ods: fonts, fills, text colours and font sizes actually used, the number formats
in use, default column widths and a suggested 'palette' that ods_kit.use_theme() loads. The palette is a heuristic:
check it against the renders and edit theme.json when needed.

Usage: python3 ods_theme.py book.ods [-o theme.json]
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "shared"))
import ods_kit as kit  # noqa: E402
from odf_theme import style_tokens  # noqa: E402


def extract(path):
    wb = kit.open_workbook(path)
    data = {"source": Path(path).name, "sheets": wb.sheetnames}
    data.update(style_tokens(wb.pkg))
    fmts = Counter()
    for ws in wb.sheets:
        for c in kit.iter_cells(ws):
            if f := kit.cell_format(c):
                fmts[f] += 1
    data["number_formats"] = dict(fmts.most_common(10))
    return data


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
