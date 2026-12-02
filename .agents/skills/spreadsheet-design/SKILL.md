---
name: spreadsheet-design
description: What makes a reliable, readable workbook - inputs/calculations/outputs separation, no constants buried in formulas, named ranges, consistent number formats and units, headers and freeze panes, no merged cells in data, charts with one message, pre-delivery checklist. Use when planning, building, extending or reviewing a spreadsheet (.xlsx or .ods).
---

# Reliable workbooks

A workbook is read by someone who must trust the numbers and change one assumption without breaking anything. It succeeds when every figure can be traced to an input in a few clicks. Plan the layers first, then build them in the workbook's own conventions.

## 1. Separate inputs, calculations, outputs

- **Inputs**: assumptions and raw data, typed once, labelled, with unit and source; on their own sheet (or a clearly marked block). Input cells look different from formula cells (e.g. light fill), consistently.
- **Calculations**: formulas only, one formula pattern per column or row, copied down; no typed numbers in the middle of a calculated range.
- **Outputs**: summary tables and charts that read from the calculations; nothing is computed in a chart or a title.
- Order the sheets in that flow (Inputs → Calculations → Outputs) unless the workbook already has its own order: keep it.
- **Extending an existing workbook**: find its layers first (inventory, render) and add to the right one; never drop a new constant into a calculation sheet.

## 2. Formulas

- **No hard-coded constants inside formulas**: `=D2*(1+VatRate)`, not `=D2*1.2`. Put the number in a labelled input cell and name it (`add_named_range` / `define_name`). 0 and 1 as structure (`+1`, `=0`) are fine; `xlsx_check` reports the rest as information.
- **Keep formulas, never paste results** where a formula belongs: the user must be able to change an input and see the outputs move.
- One consistent formula per range (same pattern top to bottom); totals with `SUM` over the whole range or a table column (`=SUM(Lines[Net])`), not over hand-picked cells.
- Prefer references over copies of values (`=Inputs!B2`), and names or table columns over bare addresses when they make the formula readable.
- Avoid volatile or opaque constructs where a plain one works (`INDIRECT`, `OFFSET`, nested `IF` chains: use a lookup table). Post-2007 functions need the `_xlfn.` prefix when written through a library (see **openpyxl**/**xlsxwriter**).
- Errors are never hidden with `IFERROR` around a whole calculation: an unexpected `#DIV/0!` is information. Handle the expected case explicitly (`=IF(B2=0,"",A2/B2)`).
- Unit and period in the label ("Net revenue, k€, 2024"), not only in the number format.

## 3. Layout and formats

- **Headers**: one header row per table, visually distinct, text unique within the table; **freeze panes** below it (and right of the key column on wide tables).
- **Excel tables** for lists with headers (filter, banding, structured references), plain ranges for layouts like a P&L.
- **No merged cells in data areas** (they break sorting, filtering, formulas and copy/paste); use "centre across selection" or a wider column for titles. Merges only in report headers above the data.
- **Number formats consistent per column and per unit**: thousands separator, fixed decimals (money 2, ratios 1-2, counts 0), percentages as `0.0%`, dates ISO or the workbook's own format; right-aligned numbers, left-aligned text; negative numbers recognisable. Never store percentages as text or numbers as text.
- Column widths set explicitly so that nothing shows `####` or truncates; wrap long header text, not data.
- Colour carries meaning, used sparingly: one fill for inputs, one for headers, one accent for highlight, red only for problems. Check contrast; do not rely on colour alone.
- Hidden sheets, rows and columns only when the user asked; say so in the hand-off.
- Print setup for sheets people will print: landscape/fit to one page wide, repeat the header row, set the print area.

## 4. Charts

- **One message per chart**, stated in the title ("Net revenue doubled in Q3"), not the topic ("Revenue").
- Pick by message: comparison → bar/column (sorted when order has no meaning); trend over time → line; part of a whole (≤ 5 parts) → one stacked bar or pie; relationship → scatter. No 3-D, no secondary axes unless unavoidable, no more than 3-4 series.
- Axis titles with units, value axis from zero for bars, light gridlines, direct labels instead of a legend when there is one series, data labels only when the exact values matter.
- Native charts reading from the workbook cells (`add_bar_chart`, `add_line_chart`, xlsxwriter charts), never pictures; colours from the palette (`theme.json`), one highlight colour.
- A chart that shows a trend without real data is labelled "illustratif / illustrative".

## 5. Pre-delivery checklist

1. Recalculated by Excel (`just loop` does it) and `xlsx_check` is clean: no error cells, no missing results, no broken names or sheet references.
2. Change one input in your head: do the outputs follow? No typed number hides inside a calculated range or a formula.
3. Look at every changed sheet render: no `####`, truncation, wrong units, dates as numbers, overlapping charts.
4. Totals reconcile with the source figures; checks (sum of parts = total) exist for important reconciliations.
5. Inputs labelled with unit and source; assumptions the user must confirm are listed in the hand-off.
6. Header rows frozen, no merged cells in data, number formats consistent, print setup where needed.
7. Named ranges and tables have meaningful names; no leftover test sheets, cells or comments.
8. The hand-off states what changed (cells and formulas), what was accepted as lost (`allow_loss`), and what was not verified.
