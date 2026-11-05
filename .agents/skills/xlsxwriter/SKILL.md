---
name: xlsxwriter
description: Reference for XlsxWriter (3.2.x) - creating a new .xlsx workbook from scratch - formats, formulas, tables, charts, conditional formatting, validation, defined names, sparklines, print setup, plus its limits (no reading, no editing). Use when a workbook is built from nothing (`just blank`), never to modify an existing file (use openpyxl).
---

# xlsxwriter

Version in this repo: **3.2.9** (Nix flake). Docs: https://xlsxwriter.readthedocs.io. Copy-paste snippets: [references/recipes.md](references/recipes.md). Skeleton: `../xlsx/templates/build_blank.py`.

**Which library**: xlsxwriter **only** to create a workbook that does not exist yet; it cannot open, read or modify a file. **openpyxl** for every edit of an existing file or template. Never feed an xlsxwriter file back into openpyxl in the same build.

## Model

```python
import xlsxwriter

wb = xlsxwriter.Workbook(
    "out.xlsx"
)  # options: {"default_date_format": "yyyy-mm-dd", "use_future_functions": True, ...}
ws = wb.add_worksheet("Data")  # name <= 31 chars, none of []:*?/\ ; duplicates raise
fmt = wb.add_format({"bold": True, "bg_color": "#1F3A5F", "font_color": "#FFFFFF", "num_format": "#,##0.00"})
ws.write("A1", "Item", fmt)  # A1 notation or (row, col) zero-based
wb.close()  # nothing is written before close()
```

- **Everything is write-only**: no `load`, no read-back of cells. Keep your data in Python and write it once.
- **Formats are objects** created with `add_format` and passed per cell/row/column; a cell takes exactly one format (combine properties in one dict: bold + number format together). Colours are `"#RRGGBB"`.
- `ws.write(cell, value)` picks the type: numbers, strings, `datetime` (only shows as a date **with a format**: without it the cell is the serial number 45293 in General, verified), strings starting with `=` become formulas, `None` writes blank only with a format. Strings are never converted to numbers (`"007"` stays text) unless `strings_to_numbers` is set.
- Writing the same cell twice: the last write wins (except `constant_memory`).
- `{"constant_memory": True}` writes row by row: **out-of-order rows are silently lost** (verified: writing row 1 then row 0 lost row 0); use only for very large, ordered data.
- Overlapping `merge_range` or `add_table` ranges raise `OverlappingRange`.
- Column width is in characters: `ws.set_column("A:A", 24)`, `ws.set_column("B:E", 12, fmt)`; rows in points: `ws.set_row(0, 30)`. `ws.autofit()` exists but only measures what was written before the call, formula results unknown: set widths explicitly or check the render.
- Freeze: `ws.freeze_panes(1, 0)` (row 1) / `("B2")`. Hide gridlines: `ws.hide_gridlines(2)`. Autofilter: `ws.autofilter("A1:D20")`. Hide a sheet: `ws.hide()`.

## Formulas

- `ws.write_formula("D2", "=B2*C2", fmt, value)`; **`value` is the cached result shown by readers that do not calculate and defaults to 0**: xlsxwriter files carry `fullCalcOnLoad`, Excel recalculates on open, anything else shows 0. After `wb.close()` run `xlsx_kit.recalc(path)` (the skeleton does) so the file holds real results.
- Syntax is the file format: US English function names, comma separators, A1 references. Functions added after Excel 2007 need the `_xlfn.` prefix (`_xlfn.XLOOKUP`, `_xlfn.IFS`...) or the workbook option `{"use_future_functions": True}`, which adds it for you (verified through Excel: `XLOOKUP`/`IFS` evaluate with the option). Without it Excel shows `#NAME?`.
- Dynamic arrays: `ws.write_dynamic_array_formula("C1:C3", "=SORT(A1:A3)")` (spills in Excel 365); legacy: `write_array_formula("B1:B2", "{=A1:A2*2}")`. A later openpyxl edit turns dynamic arrays into legacy arrays: the next `just new` on such a file stops with an at-risk notice.
- Structured references in table columns: `{"header": "Net", "formula": "=[@Qty]*[@[Unit price]]"}` (verified through Excel).
- Locale: `TEXT(x,"0.00")` depends on the user's Excel locale (French Excel returned `0.01` for `TEXT(1,"0.00")`): format cells, not strings.
- Named constants: `wb.define_name("VatRate", "=Inputs!$B$2")`, then formulas use `VatRate`.

## Tables, validation, conditional formatting

- `ws.add_table("A1:E5", {"name": "Lines", "style": "Table Style Medium 2", "data": rows, "columns": [{"header": "Item"}, {"header": "Net", "formula": "=[@Qty]*[@Price]", "format": money}], "total_row": True})`. The header strings in `columns` **overwrite** the header cells (verified); give every column a header; the table range must not overlap another table.
- `ws.data_validation("B2:B50", {"validate": "list", "source": ["Low", "High"]})` (inline list ≤ 255 chars) or `"source": "=Lists!$A$2:$A$9"`; also `integer`, `decimal`, `date`, `length`, `custom`.
- `ws.conditional_format("C2:C20", {"type": "cell", "criteria": ">", "value": 100, "format": red})`; also `formula`, `3_color_scale`, `data_bar`, `icon_set`, `top`, `duplicate`, `text`. The `format` is a `wb.add_format` with only colours/borders/number format (no font size).
- Sparklines: `ws.add_sparkline("F2", {"range": "Data!B2:E2", "type": "column"})`; comments: `ws.write_comment("A1", "text")`; images: `ws.insert_image("H2", "logo.png", {"object_position": 1})`; text boxes `insert_textbox`; buttons/checkboxes exist too.

## Charts

- `chart = wb.add_chart({"type": "column"})` (`bar`, `line`, `pie`, `scatter`, `area`, `doughnut`, `radar`, stock; `{"type": "column", "subtype": "stacked"}`). `chart.add_series({"name": "=Data!$D$1", "categories": "=Data!$A$2:$A$5", "values": "=Data!$D$2:$D$5", "fill": {"color": "#1F3A5F"}, "data_labels": {"value": True}})`; ranges reference sheets by name, absolute.
- `chart.set_title({"name": "Net by item"})`, `set_legend({"none": True})`, `set_x_axis({"name": "Item"})`, `set_y_axis({"name": "EUR", "num_format": "#,##0", "major_gridlines": {"visible": True, "line": {"color": "#C8CDD3"}}})`, `set_size({"width": 640, "height": 320})`, `ws.insert_chart("G2", chart)`.
- Horizontal bar charts list categories bottom-up: `chart.set_y_axis({"reverse": True})` to read top-down.
- Charts are native (editable in Excel). **Lifecycle**: a chart (or shape, sparkline, form control) written by xlsxwriter is at risk the next time an agent edits the workbook with openpyxl (`just new` + `open_workbook` stops). If the user will iterate on the file with the agent, say so up front.

## Print and page setup

`ws.set_landscape()`, `ws.fit_to_pages(1, 0)` (one page wide), `ws.set_paper(9)` (A4), `ws.repeat_rows(0)`, `ws.print_area("A1:F40")`, `ws.set_header("&CTitle")`. The reference render (`just render`) uses the page setup: define it for sheets wider than a page.

## Limits → workaround

| Not supported | Workaround |
|---|---|
| Reading or editing an existing file | openpyxl (`just new <job> file.xlsx`) |
| Computing formula results | `write_formula(..., value=)` for known values, then `xlsx_kit.recalc` through Excel |
| Python type checkers on A1 strings | the A1 overloads are decorators pyright cannot see: skeleton and tests carry `# pyright: reportArgumentType=false, reportCallIssue=false` |
| Templates (`.xltx`) | start from `just blank <job> name.xlsx template.xltx`: that edits a copy with openpyxl |
| Row/column limits | 1 048 576 rows × 16 384 columns; strings 32 767 characters |
| Excel-only features (pivot tables, slicers) | not written; create in Excel, or use openpyxl on a file that already has them (pivots kept, slicers lost) |
