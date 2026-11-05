---
name: openpyxl
description: Reference for openpyxl (3.1.x) - editing existing .xlsx/.xltx workbooks - object model, styles, formulas, tables, validation, conditional formatting, charts, named ranges, plus exactly what it loses on save and how to work around it. Use when writing or debugging Python that reads or modifies .xlsx files; use xlsxwriter instead to create a workbook from scratch.
---

# openpyxl

Version in this repo: **3.1.5** (Nix flake). Docs: https://openpyxl.readthedocs.io. Ready-made helpers built on it: `../xlsx/scripts/xlsx_kit.py`. Copy-paste snippets: [references/recipes.md](references/recipes.md).

**Which library**: openpyxl to read or edit any existing file; **xlsxwriter** (own skill) only to create a new workbook from scratch. Never both on one file: xlsxwriter cannot open files, and re-loading its output with openpyxl just to add things costs fidelity (see below).

## Object model

```
Workbook (load_workbook)
 ├─ sheetnames / worksheets / chartsheets        wb["Name"], wb.active
 ├─ defined_names                                dict-like: wb.defined_names["Rate"] = DefinedName(...)
 ├─ calculation                                  CalcProperties (fullCalcOnLoad defaults to True)
 ├─ loaded_theme                                 raw theme XML bytes, kept on save
 └─ Worksheet
     ├─ cell("B2") / ws["B2"] / ws["B2:C9"]      Cell: value, data_type, number_format, font, fill, border, alignment, comment, hyperlink
     ├─ dimensions, max_row, max_column, iter_rows(values_only=)
     ├─ column_dimensions["A"].width, row_dimensions[3].height, .hidden
     ├─ merged_cells.ranges, freeze_panes, auto_filter.ref, print_area, sheet_state
     ├─ tables, data_validations, conditional_formatting, defined_names (sheet scope)
     └─ _charts, _images, _pivots                (private lists; kept objects, see below)
```

- **Cells have no computed value.** `load_workbook(path)` gives formulas as `"=SUM(A1:A3)"`; `load_workbook(path, data_only=True)` gives the results Excel stored (`None` when never calculated). **Never save a `data_only` workbook**: every formula becomes its value (observed: formulas are gone on reload). Edit with the default load, read results from a second `data_only` load.
- **openpyxl never calculates and does not keep stored results**: after `wb.save()` every formula cell has no cached value and the file asks Excel to recalculate on open. Run `xlsx_kit.recalc(path)` (Excel COM) to store results; otherwise `data_only` readers, previewers and `xlsx_check` see nothing.
- Rows and columns are **1-based** in `ws.cell(row, column)`; ranges are A1 strings; `openpyxl.utils`: `get_column_letter`, `column_index_from_string`, `range_boundaries` (returns `None` parts for whole-column ranges).
- Dates: assign `datetime.date/datetime`; openpyxl sets a date number format (`yyyy-mm-dd`) when the cell has none. Reading returns `datetime` only when the number format is a date format.
- Merged ranges: only the top-left cell holds data; the others are read-only `MergedCell` objects (writing raises `AttributeError`).
- Saved sheet titles: invalid characters (`/ \ ? * [ ] :`) raise `ValueError`; the 31-character limit is **not** enforced (observed) but Excel's is: keep titles ≤ 31.
- Formulas are stored as typed: English function names, comma separators. Functions added after Excel 2007 need the `_xlfn.` prefix in the file (`=_xlfn.XLOOKUP(...)`, `_xlfn.IFS`, `_xlfn.CONCAT`, dynamic-array functions `_xlfn._xlws.SORT`, `_xlfn.UNIQUE`...); written without it Excel evaluates `#NAME?` (verified through Excel: `XLOOKUP` unprefixed → `#NAME?`, `_xlfn.XLOOKUP` → value). A formula Excel cannot parse (e.g. `;` separators) makes the whole file fail to open.
- Locale: Excel evaluates in the user's locale for text functions: `TEXT(1,"0.00")` returned `0.01` on a French Excel. Use cell number formats instead of format strings inside `TEXT`.
- Array formulas: `from openpyxl.worksheet.formula import ArrayFormula; ws["E2"] = ArrayFormula("E2:E5", "=A2:A5*B2:B5")` (legacy CSE array).

## Styles

- Style objects are immutable value objects: build `Font(bold=True, color="FFFFFF")`, `PatternFill("solid", start_color="1F3A5F", end_color="1F3A5F")`, `Border(bottom=Side(style="thin", color="C8CDD3"))`, `Alignment(horizontal="center", vertical="center", wrap_text=True)` and **assign** them to `cell.font` etc. `cell.font.bold = True` raises `AttributeError: Style objects are immutable`: build a new `Font` with the attributes you need (read the current ones from `cell.font`) and reassign.
- Colours are `RRGGBB` (or `AARRGGBB`); theme colours are `Color(theme=4, tint=0.4)`: read with the theme list in `xlsx_theme.py`.
- `cell.number_format = "#,##0.00"`, `"0.0%"`, `"yyyy-mm-dd"`, `'#,##0 "k€"'`; formats are stored per cell, formula results follow them.
- Named styles: `wb.named_styles`, `NamedStyle(name=...)`; assign with `cell.style = "name"` (changes the whole look: only for styles that exist in the workbook).
- Cell styles are shared by index, so styling a whole column of cells one by one is cheap; styling ranges is a loop (no range style object).
- Column width is in characters (default 8.43, openpyxl reports 13 for unset dimensions); `ws.column_dimensions["A"].width = 24`. No autofit: estimate from text length (`xlsx_kit.autofit_columns`) or read the render.

## Tables, validation, conditional formatting, names

- Excel table: `Table(displayName="Sales", ref="A1:D20")` + `TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)`, `ws.add_table(t)`. Header cells must be unique **text**; display names unique in the workbook; no merged cells inside. Formulas inside use ordinary A1 references or structured references typed as strings (`=Sales[@Qty]*2`).
- Validation: `DataValidation(type="list", formula1='"Low,High"')` (≤ 255 chars, no commas in items) or `formula1="=Lists!$A$2:$A$9"`; `ws.add_data_validation(dv); dv.add("B2:B50")`.
- Conditional formatting: `ws.conditional_formatting.add(ref, FormulaRule(formula=["$C2>100"], fill=PatternFill("solid", start_color=c, end_color=c)))`; also `CellIsRule`, `ColorScaleRule`, `DataBarRule`, `IconSetRule`. The formula is relative to the top-left cell of `ref`.
- Defined names: `wb.defined_names["Rate"] = DefinedName("Rate", attr_text="'Inputs'!$B$2")`; sheet scope: `ws.defined_names[...]`. Names must not look like cell addresses (`Q1`, `R1C1`).
- Comments: `ws["A1"].comment = Comment("text", "author")`; hyperlinks: `ws["A1"].hyperlink = "https://..."`.

## Charts

- `from openpyxl.chart import BarChart, LineChart, PieChart, ScatterChart, Reference, Series`. `chart.add_data(Reference(ws, min_col, min_row, max_col, max_row), titles_from_data=True)` (first row = series names), `chart.set_categories(Reference(...))`, `ws.add_chart(chart, "H2")`; `chart.width/height` in cm.
- openpyxl 3.1 charts need `chart.x_axis.delete = False; chart.y_axis.delete = False` or Excel shows no axes; set `chart.title.overlay = False` or the title is drawn over the plot; data labels show series and category names unless `showSerName=False, showCatName=False, showLegendKey=False` are explicit. `xlsx_kit.add_bar_chart/add_line_chart` do all of this.
- Colours: `series.graphicalProperties.solidFill = "1F3A5F"` (bars), `.line.solidFill` (lines).
- **Existing charts are re-serialised** (see next section): to change one, rebuild it.

## What openpyxl keeps and loses (observed on 3.1.5)

Verified by creating workbooks with xlsxwriter and Excel itself (charts, shapes, pivot table, slicer, form controls, sparklines, threaded comment, dynamic array, rich text, comments, validation, conditional formats, external link), loading and saving with openpyxl, and diffing the package parts; confirmed against `openpyxl/reader/excel.py`, `worksheet/_reader.py`, `reader/drawings.py`, `workbook/_writer.py`.

**Kept** (read and written back): cell values, formulas (not their stored results), styles and number formats, theme, column widths and row heights, merged cells, freeze panes, autofilter, tables, data validations (classic), classic conditional formatting (colour scales, data bars, icon sets, formula and cell rules), defined names, hyperlinks, comments (text; box size reset to 144×79 px, verified), images (position, size, alt text, link), pivot tables and caches (not refreshed), external links (`keep_links=True`, default), document properties and custom properties, print settings, sheet protection, workbook protection, hidden sheets/rows/columns, row/column breaks, scenarios.

**Rewritten, with loss**: charts. Read into openpyxl's chart model and written again: in the Excel-made test file the chart part shrank from 3 683 to 2 170 bytes (styling, chart style and colour parts, extension elements it does not model, user shapes inside the chart are gone); chartex charts (waterfall, funnel...) are dropped (verified: a workbook with a waterfall and a column chart came back with one chart).

**Silently lost** (no warning unless noted):

| Object | Observed behaviour |
|---|---|
| Shapes, text boxes, connectors, groups, SmartArt in drawings | dropped (a warning only when the drawing XML cannot be parsed) |
| Form controls (buttons, check boxes, drop-downs: `ctrlProps`, VML, ActiveX) | dropped; only comment VML is regenerated |
| Slicers, timelines (`slicers`, `slicerCaches`, sheet and workbook `extLst`) | dropped; warning "Slicer List extension is not supported" |
| Sparklines | dropped; warning "Sparkline Group extension..." |
| x14 conditional formats (data bar options, custom icon sets), x14 data validations (lists from other sheets), ignored errors in `extLst` | dropped; warning "...extension is not supported and will be removed" |
| Threaded comments (`threadedComments`, `persons`) | thread dropped; the legacy note with the "[Threaded comment]" text stays |
| Dynamic arrays (`metadata.xml`, `cm=` cells) | become legacy `{=...}` array formulas, spill range fixed; stored result gone |
| Rich text inside cells | lost with the default load; **kept with `load_workbook(rich_text=True)`** (values become `CellRichText`) — `open_workbook` does this |
| Sheet elements: `ignoredErrors`, `protectedRanges`, `sortState`, `customSheetViews`, `smartTags`, `cellWatches`, `oleObjects`, `webPublishItems`, `dataConsolidate`, `sheetCalcPr`, `picture` (background), `phoneticPr` | dropped (verified by injection) |
| Workbook elements: `fileSharing`, `oleSize`, `customWorkbookViews`, `functionGroups`, `extLst` (x15 settings, Data Model reference) | dropped |
| Data Model, connections, query tables, in-cell pictures (`richData`), embedded objects, `customXml`, printer settings, `calcChain`, VBA (unless `keep_vba=True`) | dropped (calcChain, printer settings, `fileVersion` are harmless) |
| Stored formula results | dropped on every save: recalculate with Excel |
| `insert_rows/delete_rows/insert_cols` | move cells only: formulas, merged ranges, tables, validations, conditional formats are **not** adjusted (verified: `=SUM(A1:A2)` stays after rows move) |
| `copy_worksheet` | copies cells, styles, dimensions, merged cells; not tables (verified), charts, images |

`xlsx_kit.at_risk(path)` detects these by inspecting the zip parts and `open_workbook` refuses to continue (`AtRiskError`) for the ones that matter, unless the kind is named in `allow_loss` after the user agreed. Kinds: `charts shapes form-controls slicers sparklines extensions threaded-comments dynamic-arrays macros data-model embedded-objects sheet-settings workbook-settings`.

### Workarounds

- Edit without openpyxl (change one cell in a workbook full of shapes): unzip, edit the `xl/worksheets/sheetN.xml` text with lxml, re-zip — and still run Excel to recalculate. Only for tiny edits; never round-trip parts through `xml.etree`.
- Move rows safely: `ws.move_range("A5:F20", rows=1, translate=True)` translates the formulas **inside** the moved cells only; fix references that point to them from elsewhere.
- Preserve macros: `load_workbook(path, keep_vba=True)` keeps the project but macro files are out of scope in this repo.
- Make a chart-free copy of the work, or have the user accept a rebuilt chart: rebuild with `add_bar_chart` matching the old one (series, colours, titles from the original render).

## Limits → workaround

| Not supported | Workaround |
|---|---|
| Calculating, stored results | `xlsx_kit.recalc(path)` through Excel; `read_values` afterwards |
| `.xls`, `.xlsb`, `.csv`, `.xlsm` in this repo | ask the user to convert; macro files out of scope |
| Autofit column widths | estimate (`autofit_columns`), check the render |
| Rendering | none: `just render` (Excel COM / LibreOffice) and look |
| Shifting formulas on insert/delete | rewrite formulas yourself; prefer appending |
| Pivot refresh, slicers | user refreshes in Excel |

## Raw XML safely

- `lxml` only; no `xml.etree.ElementTree` round trip (namespace prefixes change and Excel may repair the file).
- openpyxl re-opening a file proves nothing about Excel accepting it: render and recalculate with Excel.
