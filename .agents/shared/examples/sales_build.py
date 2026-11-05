# pyright: reportArgumentType=false, reportCallIssue=false
"""Demo build (used by `just demo-report`): a fictional sales workbook created from scratch with xlsxwriter.
Totals are formulas; Excel computes them in recalc(), and report_build.py reads the results."""

import os
import sys
from pathlib import Path

import xlsxwriter

HERE = Path(__file__).resolve().parent
sys.path.insert(0, os.environ.get("XLSX_KIT", str(HERE.parents[2] / ".agents/skills/xlsx/scripts")))

from xlsx_kit import T, recalc, use_theme  # noqa: E402

use_theme(HERE / "theme.json")
out = HERE / "out" / f"{HERE.name}.xlsx"
out.parent.mkdir(exist_ok=True)
wb = xlsxwriter.Workbook(str(out))
head = wb.add_format({"bold": True, "font_color": f"#{T['white']}", "bg_color": f"#{T['primary']}"})
money = wb.add_format({"num_format": "#,##0"})

ws = wb.add_worksheet("Sales")
ws.freeze_panes(1, 0)
ws.set_column("A:A", 14)
ws.set_column("B:D", 12)
ws.write_row(0, 0, ["Region", "Q1", "Q2", "Total"], head)
for r, (region, q1, q2) in enumerate(
    [("North", 120_000, 135_000), ("South", 98_000, 91_000), ("West", 143_000, 160_000)], 1
):
    ws.write(r, 0, region)
    ws.write_number(r, 1, q1, money)
    ws.write_number(r, 2, q2, money)
    ws.write_formula(r, 3, f"=B{r + 1}+C{r + 1}", money)
ws.write(4, 0, "All regions", head)
for c, col in enumerate("BCD", 1):
    ws.write_formula(4, c, f"=SUM({col}2:{col}4)", money)

wb.close()
recalc(out)
print(f"built {out}")
