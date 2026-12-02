"""Build script of this workbook. Every change lives here and is re-applied from source.ods on each
`just build <job> <doc>`: never edit source.ods or out/*.ods by hand. A workbook made from scratch starts from an
empty source.ods: this same script builds it.

Order inside the script:
  1. structure: create / rename / remove sheets (rename_sheet rewrites the formulas that point at it)
  2. find cells by label (find_cell) and set values (set_value), formulas as "=..." strings
  3. new content: write_table, add_excel_table, number formats, validation, conditional fills, charts
  4. named ranges, freeze panes, widths: the finishing touches; then save and recalc
"""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, os.environ.get("ODS_KIT", str(HERE.parents[2] / ".agents/skills/ods/scripts")))

from ods_kit import *  # noqa: E402

wb = open_workbook(HERE / "source.ods")
if (HERE / "theme.json").exists():
    use_theme(HERE / "theme.json")

# --- 1. structure --------------------------------------------------------------------------

# --- 2. edits ------------------------------------------------------------------------------

# --- 3. new content ------------------------------------------------------------------------

# --- 4. finishing --------------------------------------------------------------------------

out = HERE / "out" / f"{HERE.name}.ods"
out.parent.mkdir(exist_ok=True)
wb.save(out)
recalc(out)  # the file stores no computed values until LibreOffice has calculated it
print(f"built {out} ({len(wb.sheetnames)} sheets)")
