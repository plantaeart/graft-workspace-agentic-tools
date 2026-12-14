#!/usr/bin/env python3
"""Start a workbook from scratch: an OpenDocument spreadsheet with one empty sheet, or a copy of a template (.ots or
.ods) converted to a plain workbook (its sheets, styles and names are kept, like xlsx_new does for .xltx).

Usage: python3 ods_new.py out.ods [--template corporate.ots]
"""

import argparse
import sys
from pathlib import Path

from lxml import etree

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "shared"))
from odf_core import MIME, Package, sub, xp  # noqa: E402

FONT = "Arial"
ROWS, COLS = 1048576, 1024  # LibreOffice's limits: one repeated empty row of one repeated empty cell fills a sheet


def empty_sheet(parent, name, style="ta1", col_style="co1", row_style="ro1"):
    """Append an empty table:table to parent (office:spreadsheet) and return it."""
    t = sub(parent, "table:table", {"table:name": name, "table:style-name": style})
    sub(
        t,
        "table:table-column",
        {
            "table:style-name": col_style,
            "table:number-columns-repeated": COLS,
            "table:default-cell-style-name": "Default",
        },
    )
    row = sub(t, "table:table-row", {"table:style-name": row_style, "table:number-rows-repeated": ROWS})
    sub(row, "table:table-cell", {"table:number-columns-repeated": COLS})
    return t


def new_workbook(out, template=None):
    if template:
        pkg = Package.open(template)
        if pkg.kind != "spreadsheet":
            raise ValueError(f"template is not a spreadsheet: {template}")
        pkg.set_mimetype(MIME["spreadsheet"])
    else:
        pkg = Package.new("spreadsheet")
        sub(
            xp(pkg.styles, "office:font-face-decls")[0],
            "style:font-face",
            {"style:name": FONT, "svg:font-family": FONT, "style:font-family-generic": "swiss"},
        )
        st = xp(pkg.styles, "office:styles")[0]
        d = sub(st, "style:default-style", {"style:family": "table-cell"})
        sub(d, "style:text-properties", {"style:font-name": FONT, "fo:font-size": "10pt"})
        default = sub(st, "style:style", {"style:name": "Default", "style:family": "table-cell"})
        sub(default, "style:table-cell-properties", {"style:vertical-align": "bottom"})
        auto = xp(pkg.content, "office:automatic-styles")[0]
        col = sub(auto, "style:style", {"style:name": "co1", "style:family": "table-column"})
        sub(col, "style:table-column-properties", {"fo:break-before": "auto", "style:column-width": "2.26cm"})
        row = sub(auto, "style:style", {"style:name": "ro1", "style:family": "table-row"})
        sub(
            row,
            "style:table-row-properties",
            {"fo:break-before": "auto", "style:row-height": "0.45cm", "style:use-optimal-row-height": "true"},
        )
        ta = sub(
            auto, "style:style", {"style:name": "ta1", "style:family": "table", "style:master-page-name": "Default"}
        )
        sub(ta, "style:table-properties", {"table:display": "true", "style:writing-mode": "lr-tb"})
        pl = sub(auto, "style:page-layout", {"style:name": "Mpm1"})
        sub(
            pl,
            "style:page-layout-properties",
            {
                "fo:page-width": "21cm",
                "fo:page-height": "29.7cm",
                "fo:margin-top": "1.5cm",
                "fo:margin-bottom": "1.5cm",
                "fo:margin-left": "1.5cm",
                "fo:margin-right": "1.5cm",
                "style:print-orientation": "portrait",
            },
        )
        sub(
            xp(pkg.styles, "office:master-styles")[0],
            "style:master-page",
            {"style:name": "Default", "style:page-layout-name": "Mpm1"},
        )
        empty_sheet(pkg.body, "Sheet1")
    pkg.save(out)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out")
    ap.add_argument("--template")
    args = ap.parse_args(argv)
    if args.template and not Path(args.template).is_file():
        ap.error(f"template not found: {args.template}")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    try:
        new_workbook(args.out, args.template)
    except (ValueError, etree.XMLSyntaxError) as e:
        ap.error(str(e))
    print(f"new workbook: {args.out}")


if __name__ == "__main__":
    main()
