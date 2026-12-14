#!/usr/bin/env python3
"""Extract the style tokens of any .odt: page size and margins, fonts, colours and font sizes actually used, the
named paragraph styles with their size and colour, and a suggested 'palette' that odt_kit.use_theme() loads.
The palette is a heuristic: check it against the renders and edit theme.json when needed.

Usage: python3 odt_theme.py doc.odt [-o theme.json]
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "shared"))
import odt_kit as kit  # noqa: E402
from odf_core import get, xp  # noqa: E402
from odf_theme import style_tokens  # noqa: E402


def named_styles(doc):
    out = {}
    for st in xp(doc.pkg.styles, "//office:styles/style:style[@style:family='paragraph']"):
        tp = xp(st, "style:text-properties")
        props = tp[0] if tp else None
        out[get(st, "style:display-name") or get(st, "style:name")] = {
            "parent": get(st, "style:parent-style-name"),
            "outline_level": get(st, "style:default-outline-level"),
            "font_size": get(props, "fo:font-size") if props is not None else None,
            "bold": props is not None and get(props, "fo:font-weight") == "bold",
            "color": get(props, "fo:color") if props is not None else None,
        }
    return out


def extract(path):
    doc = kit.open_doc(path)
    m = xp(doc.pkg.styles, "//style:page-layout/style:page-layout-properties")
    page = (
        {
            k: get(m[0], f"fo:{k}")
            for k in ("page-width", "page-height", "margin-top", "margin-bottom", "margin-left", "margin-right")
        }
        if m
        else {}
    )
    data = {"source": Path(path).name, "page": page}
    data.update(style_tokens(doc.pkg))
    data["styles"] = named_styles(doc)
    return data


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
