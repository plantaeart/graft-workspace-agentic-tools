"""Demo build (used by `just demo-report`): a Word report whose figures come from the sibling workbook
`../sales/out/sales.xlsx` (job `demo-report`). Each tool stands alone: this script just reads the values."""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for kit in ("DOCX_KIT", "XLSX_KIT"):
    fmt = kit[:4].lower()
    sys.path.insert(0, os.environ.get(kit, str(HERE.parents[2] / f".agents/skills/{fmt}/scripts")))

from docx_kit import add_table, insert_paragraph_after, open_doc, refresh_fields, save_doc  # noqa: E402
from xlsx_kit import read_values  # noqa: E402

rows = [r for r in read_values(HERE.parent / "sales" / "out" / "sales.xlsx", "Sales") if r[0]]
header, *regions, total = rows
best = max(regions, key=lambda r: r[3])

doc = open_doc(next(HERE.glob("source.*")))
title = doc.add_heading("Half-year sales", level=1)
intro = insert_paragraph_after(
    title, f"Sales reached {total[3]:,.0f} over the half-year; {best[0]} led with {best[3]:,.0f}."
)
add_table(
    doc, [[str(c) for c in header], *[[r[0], *(f"{v:,.0f}" for v in r[1:])] for r in (*regions, total)]], after=intro
)

out = HERE / "out" / f"{HERE.name}.docx"
out.parent.mkdir(exist_ok=True)
save_doc(doc, out)
refresh_fields(out)
print(f"built {out}")
