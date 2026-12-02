"""Demo build: a fictional sales workbook created from scratch. Inputs, formulas, totals, number formats, a named
rate, a drop-down, a conditional fill, a table, frozen header and a native chart linked to the cells.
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
ws = wb["Sheet1"]
wb.rename_sheet(ws, "Sales")

write_table(
    ws,
    "A1",
    [
        ["Region", "Q1", "Q2", "Total", "Growth"],
        ["North", 120_000, 135_000, "=B2+C2", "=C2/B2-1"],
        ["South", 98_000, 91_000, "=B3+C3", "=C3/B3-1"],
        ["West", 143_000, 160_000, "=B4+C4", "=C4/B4-1"],
    ],
)
cell(ws, "A5").value = "All regions"
for col in "BCD":
    cell(ws, f"{col}5").value = f"=SUM({col}2:{col}4)"
cell(ws, "E5").value = "=C5/B5-1"
style_range(ws, "A5:E5", bold=True, fill="surface")
set_number_format(ws, "B2:D5", "#,##0")
set_number_format(ws, "E2:E5", "0.0%")

cell(ws, "G1").value = "Target growth"
cell(ws, "H1").value = 0.1
set_number_format(ws, "H1", "0%")
add_named_range(ws, "Target", "H1")
cell(ws, "F1").value = "On target?"
style_header(ws, "F1")
for r in (2, 3, 4):
    cell(ws, f"F{r}").value = f'=IF(E{r}>=Target,"yes","no")'
add_validation_list(ws, "F2:F4", ["yes", "no"], prompt="yes or no")
add_conditional_fill(ws, "E2:E4", "E2<0", "danger")

add_excel_table(ws, "A1:E4", "Sales2026")
freeze(ws, "A2")
autofit_columns(ws)
add_bar_chart(ws, "A8", "A2:A4", "B1:C4", title="Revenue by region", y_title="Revenue", labels=True)

out = HERE / "out" / f"{HERE.name}.ods"
out.parent.mkdir(exist_ok=True)
wb.save(out)
recalc(out)
print(f"built {out}")
