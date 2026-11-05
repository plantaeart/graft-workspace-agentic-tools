# openpyxl recipes

Common imports:

```python
import datetime
from copy import copy
import openpyxl
from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, LineChart, PieChart, ScatterChart, Reference
from openpyxl.formatting.rule import CellIsRule, ColorScaleRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter, column_index_from_string, range_boundaries
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table, TableStyleInfo
```

In a build script prefer `xlsx_kit` (`open_workbook`, `find_cell`, `set_value`, `write_table`, ...); these snippets are what it does underneath.

## Load, inspect, save (and get results)

```python
wb = load_workbook("book.xlsx", rich_text=True)  # xlsx_kit.open_workbook also runs the at-risk guard
ws = wb["Data"]  # wb.active, wb.sheetnames
print(ws.dimensions, ws.max_row, ws.max_column, ws.freeze_panes)
wb.save("out.xlsx")  # formulas kept, stored results dropped
# results: a SECOND load, never saved
values = load_workbook("out.xlsx", data_only=True)["Data"]["D7"].value  # None until Excel recalculated it
```

## Read a table by its header

```python
header = {c.value: c.column for c in ws[1] if c.value}  # {"Item": 1, "Qty": 2, ...}
rows = [
    {name: ws.cell(r, col).value for name, col in header.items()}
    for r in range(2, ws.max_row + 1)
    if ws.cell(r, header["Item"]).value is not None
]
```

## Edit a value keeping its style, add a formula

```python
cell = ws["B4"]
cell.value = 12.5  # style stays
ws["E4"] = "=B4*(1+VatRate)"  # a named input, not 0.2
ws["F4"] = "=_xlfn.XLOOKUP(A4,Lists!A:A,Lists!B:B)"  # post-2007 function: _xlfn. prefix
```

## Look like the neighbour

```python
def copy_style(src, dst):
    for attr in ("font", "fill", "border", "alignment", "number_format", "protection"):
        setattr(dst, attr, copy(getattr(src, attr)))


copy_style(ws["B4"], ws["B5"])
```

## Header row look, borders, number formats, widths

```python
fill = PatternFill("solid", start_color="1F3A5F", end_color="1F3A5F")
for c in ws[1]:
    c.font = Font(bold=True, color="FFFFFF")
    c.fill = fill
    c.alignment = Alignment(vertical="center", wrap_text=True)
    c.border = Border(bottom=Side(style="thin", color="C8CDD3"))
for row in ws["C2:C20"]:
    for c in row:
        c.number_format = "#,##0.00"  # "0.0%", "yyyy-mm-dd", '#,##0 "k€"'
ws.column_dimensions["A"].width = 28  # characters
ws.row_dimensions[1].height = 30  # points
ws.freeze_panes = "B2"  # row 1 and column A stay visible
ws.sheet_view.showGridLines = False
```

## Append rows (safe) instead of inserting (formulas do not move)

```python
r = ws.max_row + 1
ws.append(["Gizmo", 7, 5.25, f"=B{r}*C{r}"])
# if you must insert: openpyxl moves cells only. Fix formulas, merged ranges, tables, validations yourself.
ws.insert_rows(3)
ws.move_range("J1:J5", rows=2, cols=1, translate=True)  # translates formulas INSIDE the moved cells
```

## New sheet, copy a sheet, reorder, hide

```python
new = wb.create_sheet("Summary", index=0)  # titles: no / \ ? * [ ] :, keep <= 31 characters
dup = wb.copy_worksheet(ws)  # cells, styles, widths, merges; NOT tables, charts, images
dup.title = "Data (2)"
wb.move_sheet("Summary", offset=2)
ws.sheet_state = "hidden"  # "visible" | "hidden" | "veryHidden"
```

## Excel table (ListObject)

```python
for i, h in enumerate(["Item", "Qty", "Price"], start=1):
    ws.cell(1, i, h)  # headers: unique, text
t = Table(displayName="Lines", ref="A1:C20")  # name unique in the workbook, no spaces
t.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
ws.add_table(t)
```

## Named range, then use it

```python
wb.defined_names["VatRate"] = DefinedName("VatRate", attr_text="'Inputs'!$B$2")  # workbook scope
ws.defined_names["Local"] = DefinedName("Local", attr_text="'Data'!$C$3")  # sheet scope
ws["E4"] = "=D4*VatRate"
```

## Drop-down validation, input message

```python
dv = DataValidation(type="list", formula1='"Low,Medium,High"', allow_blank=True, showErrorMessage=True)
dv.prompt, dv.showInputMessage = "Pick a level", True
ws.add_data_validation(dv)
dv.add("D2:D50")
ws.add_data_validation(DataValidation(type="whole", operator="between", formula1="0", formula2="100"))
```

## Conditional formatting

```python
red = PatternFill("solid", start_color="D64545", end_color="D64545")
ws.conditional_formatting.add("C2:C20", CellIsRule(operator="greaterThan", formula=["100"], fill=red))
ws.conditional_formatting.add("A2:D20", FormulaRule(formula=["$C2>100"], fill=red))  # whole row, relative to A2
ws.conditional_formatting.add(
    "E2:E20", ColorScaleRule(start_type="min", start_color="FFFFFF", end_type="max", end_color="2E86C1")
)
```

## Charts

```python
ch = BarChart()
ch.type = "col"  # "bar" = horizontal
ch.add_data(Reference(ws, min_col=2, min_row=1, max_col=3, max_row=6), titles_from_data=True)  # row 1 = names
ch.set_categories(Reference(ws, min_col=1, min_row=2, max_row=6))
ch.title = "Net per item"
ch.title.overlay = False
ch.x_axis.delete = ch.y_axis.delete = False  # otherwise no axes in Excel
ch.y_axis.title = "EUR"
ch.series[0].graphicalProperties.solidFill = "1F3A5F"
ch.width, ch.height = 16, 8  # cm
ws.add_chart(ch, "H2")

line = LineChart()
line.add_data(Reference(ws, min_col=2, min_row=1, max_row=6), titles_from_data=True)
line.set_categories(Reference(ws, min_col=1, min_row=2, max_row=6))
line.series[0].graphicalProperties.line.solidFill = "2E86C1"
line.series[0].smooth = False
ws.add_chart(line, "H20")
```

## Find a cell by its label (no-break spaces)

```python
def norm(s):
    return " ".join(str(s).replace("\u00a0", " ").replace("\u202f", " ").split())


label = next(
    c for row in ws.iter_rows() for c in row if isinstance(c.value, str) and norm(c.value).startswith("Total net")
)
total_cell = label.offset(column=1)
```

## Comments, hyperlinks, dates

```python
from openpyxl.comments import Comment

ws["A1"].comment = Comment("Source: ERP export 2024-03", "analyst")
ws["A2"].hyperlink = "https://example.com"
ws["A2"].style = "Hyperlink"
ws["B2"] = datetime.date(2024, 3, 5)  # number format yyyy-mm-dd is set when none is
```

## Rich text in a cell (kept with `rich_text=True`)

```python
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont

ws["A3"] = CellRichText("plain ", TextBlock(InlineFont(b=True), "bold"), " tail")
```

## Print setup

```python
ws.print_area = "A1:F40"
ws.page_setup.orientation = "landscape"
ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
ws.sheet_properties.pageSetUpPr.fitToPage = True
ws.print_title_rows = "1:1"
```
