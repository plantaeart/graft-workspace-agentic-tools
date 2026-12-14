#!/usr/bin/env python3
"""Start a workbook from scratch: an empty workbook with one sheet (xlsxwriter), or a copy of a template
(.xltx or .xlsx) converted to a plain workbook.

Usage: python3 xlsx_new.py out.xlsx [--template corporate.xltx]
"""

import argparse
import shutil
import zipfile
from pathlib import Path

import xlsxwriter

XLTX_CT = "application/vnd.openxmlformats-officedocument.spreadsheetml.template.main+xml"
XLSX_CT = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"


def xltx_to_xlsx(src, dst):
    """Rewrite the main part's content type: openpyxl and Excel treat the result as a workbook, not a template."""
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "[Content_Types].xml":
                data = data.replace(XLTX_CT.encode(), XLSX_CT.encode())
            zout.writestr(item, data)


def new_workbook(out, template=None):
    if template is None:
        wb = xlsxwriter.Workbook(str(out))
        wb.add_worksheet()
        wb.close()
    elif Path(template).suffix.lower() == ".xltx":
        xltx_to_xlsx(template, out)
    elif Path(template).suffix.lower() == ".xlsx":
        shutil.copy(template, out)
    else:
        raise ValueError(f"template must be .xltx or .xlsx: {template}")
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
    except ValueError as e:
        ap.error(str(e))
    print(f"new workbook: {args.out}")


if __name__ == "__main__":
    main()
