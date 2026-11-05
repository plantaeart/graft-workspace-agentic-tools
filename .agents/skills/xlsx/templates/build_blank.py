# pyright: reportArgumentType=false, reportCallIssue=false
# (xlsxwriter accepts A1 strings through decorators that type checkers cannot see)
"""Build script of this workbook, created from scratch with xlsxwriter: the file is written straight to
out/<doc>.xlsx and ignores the empty source.xlsx. Re-run it freely: it rebuilds everything. xlsxwriter cannot
open existing files; to edit one, start from `just new` (openpyxl, build.py). Never mix both libraries on one file.

Structure: inputs (assumptions) on their own sheet or block, calculations as formulas, outputs (tables, charts)
last. Formulas are strings ("=B2*C2"), never computed numbers; constants live in named cells (define_name).
"""

import os
import sys
from pathlib import Path

import xlsxwriter

HERE = Path(__file__).resolve().parent
sys.path.insert(0, os.environ.get("XLSX_KIT", str(HERE.parents[2] / ".agents/skills/xlsx/scripts")))

from xlsx_kit import T, recalc, use_theme  # noqa: E402

if (HERE / "theme.json").exists():
    use_theme(HERE / "theme.json")

out = HERE / "out" / f"{HERE.name}.xlsx"
out.parent.mkdir(exist_ok=True)
wb = xlsxwriter.Workbook(str(out))
head = wb.add_format(
    {"bold": True, "font_color": f"#{T['white']}", "bg_color": f"#{T['primary']}", "valign": "vcenter"}
)
money = wb.add_format({"num_format": "#,##0.00"})

ws = wb.add_worksheet("Data")
ws.freeze_panes(1, 0)
ws.set_column("A:A", 24)

# ... write cells, formulas (ws.write_formula), tables (ws.add_table), charts (wb.add_chart + ws.insert_chart) ...

wb.close()
recalc(out)  # xlsxwriter stores 0 for formulas: Excel fills the real results (warns and skips without Excel)
print(f"built {out} ({len(wb.worksheets())} sheets)")
