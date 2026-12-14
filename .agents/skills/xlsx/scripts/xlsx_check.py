#!/usr/bin/env python3
"""Check a built .xlsx: error cells (#REF!, #DIV/0!...), formulas never recalculated (no computed value),
defined names pointing at #REF!, formulas using sheets that do not exist. Informational only: formulas with
hard-coded numbers. Prints one line per problem; exit code 1 when anything is wrong (usable in `just loop`).

Usage: python3 xlsx_check.py book.xlsx
"""

import argparse
import sys
import warnings
from pathlib import Path

import openpyxl
from openpyxl.formula import Tokenizer
from openpyxl.formula.tokenizer import Token, TokenizerError
from openpyxl.worksheet.formula import ArrayFormula
from xlsx_kit import full_calc_on_load

TRIVIAL_NUMBERS = {"0", "1"}


def formula_text(cell):
    if isinstance(cell.value, ArrayFormula):
        return cell.value.text or ""
    return cell.value if cell.data_type == "f" and isinstance(cell.value, str) else None


def sheet_names_in(operand):
    """Sheet names a range operand points at ('Data'!A1, Jan:Mar!B2); [] for same-sheet and external references."""
    if "!" not in operand:
        return []
    sheet = operand.rsplit("!", 1)[0]
    if sheet.startswith("'"):
        sheet = sheet[1:-1].replace("''", "'")
    return [] if sheet.startswith("[") else sheet.split(":")  # ':' cannot occur in a sheet name: it is a 3D range


def inspect_formula(text, known_sheets):
    """(problems, hard-coded numbers) of one formula."""
    problems, numbers = [], []
    try:
        tokens = Tokenizer(text).items
    except TokenizerError:
        return ["formula cannot be parsed"], numbers
    for tok in tokens:
        if tok.type != Token.OPERAND:
            continue
        if tok.subtype == Token.NUMBER and tok.value not in TRIVIAL_NUMBERS:
            numbers.append(tok.value)
        elif "#REF!" in tok.value:
            problems.append("contains #REF! (deleted row, column or sheet)")
        elif tok.subtype == Token.RANGE:
            problems += [f"refers to missing sheet {s!r}" for s in sheet_names_in(tok.value) if s not in known_sheets]
    return problems, numbers


def check_sheet(ws, ws_values, known_sheets, stats):
    problems = []
    for row, row_values in zip(ws.iter_rows(), ws_values.iter_rows(), strict=False):
        for cell, cached in zip(row, row_values, strict=False):
            where = f"{ws.title}!{cell.coordinate}"
            text = formula_text(cell)
            if cached.data_type == "e":
                shown = f" (formula {text})" if text else ""
                problems.append(f"{where}: error value {cached.value}{shown}")
            if text is None:
                continue
            stats["formulas"] += 1
            stats["cached"] += cached.value is not None
            found, numbers = inspect_formula(text, known_sheets)
            problems += [f"{where}: {p} (formula {text})" for p in found]
            if numbers:
                stats["hardcoded"].append(f"{where} {text}")
    return problems


def check(path):
    """(problems, info lines, stats) of a workbook."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # unsupported-extension notices: xlsx_inventory reports them
        wb = openpyxl.load_workbook(path)
        wb_values = openpyxl.load_workbook(path, data_only=True)
    known = set(wb.sheetnames)
    stats = {"formulas": 0, "cached": 0, "hardcoded": []}
    problems = []
    for ws in wb.worksheets:
        problems += check_sheet(ws, wb_values[ws.title], known, stats)
    names = [(n, dn) for n, dn in wb.defined_names.items()]
    names += [(f"{ws.title}!{n}", dn) for ws in wb.worksheets for n, dn in ws.defined_names.items()]
    problems += [
        f"defined name {n} points at #REF!: {dn.attr_text}" for n, dn in names if "#REF!" in (dn.attr_text or "")
    ]
    if stats["formulas"] and (full_calc_on_load(path) or not stats["cached"]):
        problems.append(
            f"{stats['formulas']} formulas have no reliable computed value: the workbook was never recalculated "
            "(recalc(path) in build.py, needs Excel; or open and save it in Excel)"
        )
    info = []
    if stats["hardcoded"]:
        sample = "; ".join(stats["hardcoded"][:5])
        info.append(f"{len(stats['hardcoded'])} formula(s) contain hard-coded numbers besides 0 and 1, e.g. {sample}")
    return problems, info, stats


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("book")
    args = ap.parse_args(argv)
    problems, info, stats = check(args.book)
    for line in problems:
        print(f"BAD  {line}")
    for line in info:
        print(f"info {line}")
    print(f"{Path(args.book).name}: {stats['formulas']} formulas, {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
