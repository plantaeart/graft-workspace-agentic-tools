"""Build script of this workbook. Every change lives here and is re-applied from source.xlsx on each
`just build <job> <doc>`: never edit source.xlsx or out/*.xlsx by hand. (Workbook made from scratch: see
build_blank.py, which uses xlsxwriter; never mix both libraries on one file.)

Order inside the script:
  1. structure: create / rename / reorder sheets, insert rows or columns (openpyxl does not shift formulas)
  2. find cells by label (find_cell) and set values (set_value), formulas as "=..." strings
  3. new content: write_table, add_excel_table, number formats, validation, conditional fills, charts
  4. named ranges, freeze panes, widths: the finishing touches; then save and recalc
"""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, os.environ.get("XLSX_KIT", str(HERE.parents[2] / ".agents/skills/xlsx/scripts")))

from xlsx_kit import *  # noqa: E402

# Raises AtRiskError when the workbook holds objects openpyxl would lose (charts, shapes, slicers...).
# Only after the user agreed to the loss: open_workbook(..., allow_loss=("charts",)).
wb = open_workbook(HERE / "source.xlsx")
if (HERE / "theme.json").exists():
    use_theme(HERE / "theme.json")

# --- 1. structure --------------------------------------------------------------------------

# --- 2. edits ------------------------------------------------------------------------------

# --- 3. new content ------------------------------------------------------------------------

# --- 4. finishing ----------------------------------------------------------------------------

out = HERE / "out" / f"{HERE.name}.xlsx"
out.parent.mkdir(exist_ok=True)
wb.save(out)
recalc(out)  # openpyxl stores no computed values: Excel fills them (warns and skips without Excel)
print(f"built {out} ({len(wb.sheetnames)} sheets)")
