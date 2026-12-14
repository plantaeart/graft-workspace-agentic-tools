#!/usr/bin/env python3
"""Inventory of an .ods as markdown: named ranges and tables, then per sheet its used range, freeze panes, merged
cells, validations, conditional formats, charts, column widths, formula counts and a bounded dump of the top rows
(value, formula, number format). Read this before any edit.

Usage: python3 ods_inventory.py book.ods [-o inventory.md] [--sheets Data,Summary] [--rows 25]
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "shared"))
import ods_kit as kit  # noqa: E402
from odf_core import col_letter, get, xp  # noqa: E402

MAX_CELLS_PER_ROW = 14


def one_line(v, limit=40):
    s = " ".join(str(v).split())
    return repr(s if len(s) <= limit else s[: limit - 1] + "…")


def describe_cell(c):
    el = c.element()
    formula = c.formula
    fmt = kit.cell_format(c)
    shown = c.value
    if formula:
        cached = kit._cached(el)
        text = f"{c.coordinate}={formula}" + (f" → {one_line(cached)}" if cached is not None else " (not calculated)")
    else:
        text = f"{c.coordinate}={one_line(shown)}"
    return text + (f" [{fmt}]" if fmt else "")


def sheet_lines(wb, ws, rows):
    last_r, last_c = kit.dimensions(ws)
    cells = list(kit.iter_cells(ws))
    nform = sum(1 for c in cells if c.formula)
    out = [
        f"\n## Sheet {kit.sheet_name(ws)!r}",
        f"used range: A1:{col_letter(max(last_c, 1))}{max(last_r, 1)} · {len(cells)} cells · {nform} formulas",
    ]
    if frozen := kit.frozen_cell(ws):
        out.append(f"freeze panes: {frozen}")
    merged = []
    for c in cells:
        el = c.element()
        if get(el, "table:number-columns-spanned") or get(el, "table:number-rows-spanned"):
            c2 = c.col + int(get(el, "table:number-columns-spanned", "1")) - 1
            r2 = c.row + int(get(el, "table:number-rows-spanned", "1")) - 1
            merged.append(f"{c.coordinate}:{col_letter(c2)}{r2}")
    if merged:
        out.append("merged: " + ", ".join(merged))
    if checks := [
        get(c.element(), "table:content-validation-name")
        for c in cells
        if get(c.element(), "table:content-validation-name")
    ]:
        out.append(f"validated cells: {len(checks)}")
    for cf in xp(ws, "calcext:conditional-formats/calcext:conditional-format"):
        cond = xp(cf, "calcext:condition")[0]
        out.append(f"conditional format {get(cf, 'calcext:target-range-address')}: {get(cond, 'calcext:value')}")
    for _, kind, cats, series in kit.charts(ws):
        out.append(f"chart {kind}: categories={cats} " + "; ".join(f"{n}={v}" for n, v in series))
    widths = {col_letter(i): round(kit.column_width(ws, i), 2) for i in range(1, max(last_c, 1) + 1)}
    out.append("column widths (cm): " + ", ".join(f"{k}={v}" for k, v in widths.items()))
    out.append(f"top {rows} rows:")
    by_row = {}
    for c in cells:
        if c.row <= rows:
            by_row.setdefault(c.row, []).append(c)
    for r in sorted(by_row):
        items = by_row[r][:MAX_CELLS_PER_ROW]
        more = f" … +{len(by_row[r]) - len(items)}" if len(by_row[r]) > len(items) else ""
        out.append("  " + "  ".join(describe_cell(c) for c in items) + more)
    return out


def inventory(path, only=None, rows=25):
    wb = kit.open_workbook(path)
    out = [f"# Inventory: {Path(path).name}", "", f"sheets: {', '.join(wb.sheetnames)}"]
    names = xp(wb.pkg.body, "table:named-expressions/table:named-range")
    if names:
        out += ["", "## Named ranges"]
        out += [f"- {get(n, 'table:name')}: {get(n, 'table:cell-range-address')}" for n in names]
    dbs = xp(wb.pkg.body, "table:database-ranges/table:database-range")
    if dbs:
        out += ["", "## Tables (database ranges)"]
        out += [f"- {get(d, 'table:name')}: {get(d, 'table:target-range-address')}" for d in dbs]
    wanted = set(only.split(",")) if only else None
    for ws in wb.sheets:
        if wanted is None or kit.sheet_name(ws) in wanted:
            out += sheet_lines(wb, ws, rows)
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("book")
    ap.add_argument("-o", "--out")
    ap.add_argument("--sheets")
    ap.add_argument("--rows", type=int, default=25)
    args = ap.parse_args(argv)
    md = inventory(args.book, args.sheets, args.rows)
    if args.out:
        Path(args.out).write_text(md, encoding="utf-8")
        print(f"inventory: {args.out}")
    else:
        sys.stdout.write(md)


if __name__ == "__main__":
    main()
