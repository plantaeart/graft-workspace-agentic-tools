#!/usr/bin/env python3
"""Inventory of an .xlsx as markdown: the objects openpyxl would lose (read this first), named ranges, and per
sheet its used range, freeze panes, merged cells, tables, validations, conditional formats, column widths,
formula counts and a bounded dump of the top rows (value, formula, number format). Read this before any edit.

Usage: python3 xlsx_inventory.py book.xlsx [-o inventory.md] [--sheets Data,Summary] [--rows 25]
"""

import argparse
import sys
import warnings
from pathlib import Path

import openpyxl
from xlsx_check import formula_text
from xlsx_kit import KINDS, at_risk, full_calc_on_load

MAX_CELLS_PER_ROW = 14


def one_line(v, limit=40):
    s = " ".join(str(v).split())
    return repr(s if len(s) <= limit else s[: limit - 1] + "…")


def describe_cell(cell, cached):
    """'B2 3 [0.00]' for a constant, 'D2 =B2*C2 → 7.5' for a formula."""
    text = formula_text(cell)
    if text is not None:
        shown = text if text.startswith("=") else f"={text}"
        value = f"{shown} → {one_line(cached.value) if isinstance(cached.value, str) else cached.value}"
    else:
        value = one_line(cell.value) if isinstance(cell.value, str) else str(cell.value)
    fmt = "" if cell.number_format == "General" else f" [{cell.number_format}]"
    return f"{cell.coordinate} {value}{fmt}"


def sheet_lines(ws, ws_values, max_rows):
    out = [f"used range {ws.dimensions} · state {ws.sheet_state}"]
    if ws.freeze_panes:
        out.append(f"freeze panes: {ws.freeze_panes}")
    if ws.auto_filter.ref:
        out.append(f"autofilter: {ws.auto_filter.ref}")
    if ws.print_area:
        out.append(f"print area: {ws.print_area}")
    if ws.merged_cells.ranges:
        out.append("merged: " + ", ".join(str(r) for r in ws.merged_cells.ranges))
    for t in ws.tables.values():
        out.append(f"table `{t.displayName}` {t.ref} (style {t.tableStyleInfo.name if t.tableStyleInfo else 'none'})")
    for dv in ws.data_validations.dataValidation:
        out.append(f"validation {dv.sqref}: {dv.type} {dv.formula1 or ''} {dv.operator or ''}".rstrip())
    rules = sum(len(rng.rules) for rng in ws.conditional_formatting)
    if rules:
        areas = ", ".join(str(rng.sqref) for rng in ws.conditional_formatting)
        out.append(f"conditional formats: {rules} rule(s) on {areas}")
    widths = [
        f"{k}={d.width:.1f}{' hidden' if d.hidden else ''}" for k, d in sorted(ws.column_dimensions.items()) if d.width
    ]
    if widths:
        out.append("column widths: " + ", ".join(widths))
    hidden_rows = [str(r) for r, d in ws.row_dimensions.items() if d.hidden]
    if hidden_rows:
        out.append(f"hidden rows: {', '.join(hidden_rows[:20])}")
    out.append(f"charts: {len(ws._charts)} · images: {len(ws._images)} · pivot tables: {len(ws._pivots)}")

    formulas = cached = comments = 0
    for row, row_values in zip(ws.iter_rows(), ws_values.iter_rows(), strict=False):
        for cell, value in zip(row, row_values, strict=False):
            if formula_text(cell) is not None:
                formulas += 1
                cached += value.value is not None
            comments += cell.comment is not None
    out.append(f"formulas: {formulas} ({cached} with a stored value) · cells with comments: {comments}")

    out += ["", f"first {max_rows} rows:"]
    for row, row_values in zip(ws.iter_rows(max_row=max_rows), ws_values.iter_rows(max_row=max_rows), strict=False):
        filled = [(c, v) for c, v in zip(row, row_values, strict=False) if c.value is not None]
        if not filled:
            continue
        shown = " · ".join(describe_cell(c, v) for c, v in filled[:MAX_CELLS_PER_ROW])
        more = f" · … +{len(filled) - MAX_CELLS_PER_ROW} more" if len(filled) > MAX_CELLS_PER_ROW else ""
        out.append(f"- {row[0].row}: {shown}{more}")
    return out


def inventory(path, only=None, max_rows=25):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # the at-risk section below says what openpyxl cannot read
        wb = openpyxl.load_workbook(path)
        wb_values = openpyxl.load_workbook(path, data_only=True)
    selected = set(only.split(",")) if only else None
    stale = " · formula results STALE or missing: never recalculated" if full_calc_on_load(path) else ""
    out = [
        f"# Inventory: {Path(path).name}",
        "",
        f"{len(wb.sheetnames)} sheets: {', '.join(wb.sheetnames)}{stale}",
        "",
        "## AT-RISK OBJECTS",
    ]
    found = at_risk(path)
    if not found:
        out.append(
            "none: openpyxl round-trips this workbook (formatting, formulas, tables, validation, images, pivot tables)."
        )
    else:
        out.append(
            "openpyxl would LOSE or rewrite these on save: `open_workbook` stops with AtRiskError unless the user "
            "accepted the loss (`allow_loss=`)."
        )
        for kind, items in found.items():
            out += ["", f"**{kind}**: {KINDS[kind]}"] + [f"- {item}" for item in items]
    if wb.defined_names or any(ws.defined_names for ws in wb.worksheets):
        out += ["", "## Named ranges"]
        out += [f"- `{n}` = {dn.attr_text}" for n, dn in wb.defined_names.items()]
        out += [f"- `{ws.title}!{n}` = {dn.attr_text}" for ws in wb.worksheets for n, dn in ws.defined_names.items()]
    for ws in wb.worksheets:
        if selected and ws.title not in selected:
            continue
        out += ["", f"## Sheet: {ws.title}"] + sheet_lines(ws, wb_values[ws.title], max_rows)
    for cs in wb.chartsheets:
        out += ["", f"## Chart sheet: {cs.title}"]
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("book")
    ap.add_argument("-o", "--out")
    ap.add_argument("--sheets", help="comma-separated sheet names (default: all)")
    ap.add_argument("--rows", type=int, default=25, help="rows dumped per sheet (default 25)")
    args = ap.parse_args(argv)
    md = inventory(args.book, args.sheets, args.rows)
    if args.out:
        Path(args.out).write_text(md, encoding="utf-8")
        print(f"inventory: {args.out}")
    else:
        sys.stdout.write(md)


if __name__ == "__main__":
    main()
