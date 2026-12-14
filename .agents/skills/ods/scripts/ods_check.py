#!/usr/bin/env python3
"""Check a built .ods: error cells (#REF!, #DIV/0!, Err:5xx), formulas never calculated (no cached value: run
recalc), named ranges pointing at #REF!, formulas using sheets that do not exist. Informational only: formulas with
hard-coded numbers. Prints one line per problem; exit code 1 when anything is wrong (usable in `just loop`).

Usage: python3 ods_check.py book.ods
"""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "shared"))
import ods_kit as kit  # noqa: E402
from odf_core import get, xp  # noqa: E402

TRIVIAL_NUMBERS = {"0", "1"}
ERROR = re.compile(r"^(#(REF!|DIV/0!|VALUE!|NAME\?|N/A|NUM!|NULL!)|Err:\d+)")
SHEET_REF = re.compile(r"\[\$?(?:'([^']+)'|([^.\]:']*))\.")
STRING = re.compile(r'"[^"]*"')
REFERENCE = re.compile(r"\[[^\]]*\]")
NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?![\w.])")


def check(path):
    """Return (errors, infos): lists of strings."""
    wb = kit.open_workbook(path)
    sheets = set(wb.sheetnames)
    errors, infos = [], []
    for ws in wb.sheets:
        name = kit.sheet_name(ws)
        for c in kit.iter_cells(ws):
            el = c.element()
            formula = get(el, "table:formula")
            shown = "".join(el.itertext()).strip()
            if get(el, "calcext:value-type") == "error" or (formula and ERROR.match(shown)):
                errors.append(f"{name}!{c.coordinate}: error value {shown!r}" + (f" in {c.formula}" if formula else ""))
            elif formula and get(el, "office:value-type") is None:
                errors.append(f"{name}!{c.coordinate}: formula {c.formula} has no calculated value (run recalc)")
            if formula:
                for m in SHEET_REF.finditer(formula):
                    ref = m.group(1) or m.group(2)
                    if ref and ref not in sheets:
                        errors.append(f"{name}!{c.coordinate}: {c.formula} uses missing sheet {ref!r}")
                bare = REFERENCE.sub("", STRING.sub("", formula))
                if nums := [n for n in NUMBER.findall(bare) if n not in TRIVIAL_NUMBERS]:
                    infos.append(f"{name}!{c.coordinate}: formula with hard-coded number(s) {nums}")
    for n in xp(wb.pkg.body, ".//table:named-range"):
        if "#REF" in (get(n, "table:cell-range-address") or "") or "#REF" in (get(n, "table:base-cell-address") or ""):
            errors.append(f"named range {get(n, 'table:name')!r} points at #REF!")
    for n in xp(wb.pkg.body, ".//table:named-expression"):
        if "#REF" in (get(n, "table:expression") or ""):
            errors.append(f"named expression {get(n, 'table:name')!r} points at #REF!")
    return errors, infos


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("book")
    args = ap.parse_args(argv)
    errors, infos = check(args.book)
    for msg in errors:
        print(f"ERROR {msg}")
    for msg in infos:
        print(f"INFO  {msg}")
    print(f"{len(errors)} problem(s), {len(infos)} note(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
