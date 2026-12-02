---
name: ods
description: Read, edit, create and visually check OpenDocument spreadsheets (.ods/.ots, LibreOffice Calc) as raw ODF XML, one working folder per workbook driven by `just`. Use whenever the user wants an OpenDocument / LibreOffice workbook, spreadsheet, calc file or an .ods file, as input or output. The Microsoft counterpart is the xlsx skill.
---

# OpenDocument workbooks (.ods): workflow

Counterpart of the **xlsx** skill: same folders, same `just` recipes, same `build.py` shape, same helper names (`find_cell`, `set_value`, `write_table`, `set_number_format`, `style_header`, `add_excel_table`, `add_named_range`, `add_validation_list`, `add_conditional_fill`, `add_bar_chart`, `add_line_chart`, `freeze`, `autofit_columns`, `recalc`, `read_values`). One kit serves both new and existing files (no openpyxl/xlsxwriter split, and nothing is lost on a round trip: untouched parts are copied as they are). Ask the user for the family first (see `AGENTS.md`): this skill for OpenDocument, `xlsx` for Excel. Never convert between the two unless asked. Plan the workbook with **spreadsheet-design**.

```
work/<job>/<doc>/
  doc.env  source.ods  build.py  theme.json  inventory.md
  out/<doc>.ods        build result (formulas carry cached values after recalc)
  render/original/ render/out/   PNG per printed page of each sheet
```

| Step | Command |
|---|---|
| Start from an existing workbook | `just new <job> /path/to/book.ods` (`.ots` works too) |
| Start from scratch | `just blank <job> <name>.ods [template.ots\|.ods]` (one empty `Sheet1`) |
| Edit loop | edit `build.py`, then `just loop <job> [doc]` (build → render → check) |
| Review | `just inventory <job> [doc]` (`inventory-out` for the result), `just theme`, `just sheet` |
| Recreate from a workbook | `just decompile <job> [doc]` → `build_from_scratch.py` |
| Deliver | `just --yes publish <job> [doc]` (original kept as `<file>_prev.ods`) |
| Demo | `just demo-ods` |

## Workflow

1. **Understand**: `just new`, read `inventory.md` (named ranges, tables, per sheet used range, freeze panes, merged cells, conditional formats, charts, column widths, top rows with formulas and formats), `theme.json`, and the renders.
2. **Edit through build.py** (`scripts/ods_kit.py`, read its docstrings). A sheet is its `table:table` element, `wb[name]`; a `Cell` handle is `cell(ws, "B2")` (`.value`, `.formula`, `.text`, `.coordinate`, `.offset()`), or `find_cell(ws, "label")` (the label is the stable key, not the address), `right_of`, `below`, `value_right_of`, `value_below`.
   - **Formulas stay formulas**: write `"=B2*C2"` (A1 syntax). `set_value` refuses to overwrite a formula with a constant and to write into a merged range.
   - Styling: `restyle(cell, fill=, color_=, bold=, italic=, size=, align=, valign=, wrap=, fmt=, border=)` merges into the cell's style; `style_range`, `style_header`, `set_number_format(ws, ref, "#,##0")`, `copy_style`. Number formats are Excel-style codes: `#,##0`, `0.00 €`, `0.0%`, `yyyy-mm-dd`, `dd/mm/yyyy hh:mm`; anything else raises.
   - Structure: `wb.create_sheet`, `wb.rename_sheet(ws, new)` (rewrites formulas), `wb.remove_sheet`, `merge_cells`, `set_column_width`, `autofit_columns`, `freeze(ws, "B2")`.
   - Names and tables: `add_named_range(ws, "Rate", "B5")` (use the name in formulas, not a magic number), `add_excel_table` (a database range with filter buttons), `add_validation_list`, `add_conditional_fill(ws, "C2:C20", "$C2>100", "danger")`.
   - Charts are native and **linked to the cells**: `add_bar_chart(ws, "E2", "A2:A6", "B1:C6", title=, y_title=, horizontal=, stacked=, labels=)`, `add_line_chart(...)`; categories range, then value columns including their header row.
   - **Finish with `wb.save(out)` then `recalc(out)`**: the file stores no computed values until LibreOffice has calculated it (`recalc` writes them into the formula cells in place and leaves the rest untouched). `read_values(path, sheet)` returns the cached values: this is how a Word or Calc report reads figures from a sibling workbook, never retyped.
3. **QA loop** (required): `just loop` renders with LibreOffice and runs `ods_check` (exit 1 on error cells, formulas without a calculated value, names pointing at `#REF!`, formulas using missing sheets; notes on hard-coded numbers in formulas). Look at every sheet PNG: widths, `#####`, truncated labels, chart overlap with cells.
4. **Hand-off**: sheets changed, formulas added, what could not be verified. Publish only when asked.

### ODF facts worth knowing

- `.ods` is a zip: `content.xml` (one `table:table` per sheet with `table:table-column`, `table:table-row`, `table:table-cell`), `styles.xml`, `settings.xml` (freeze panes live there), `Object N/` (charts). Shared code: `.agents/shared/odf_core.py`, charts in `odf_chart.py`.
- **Repeats**: a run of identical rows or cells is stored once with `number-rows-repeated` / `number-columns-repeated` (a fresh sheet is one row repeated 1,048,576 times). The kit splits a repeat only where it writes, so writing `C1000000` stays cheap; never expand repeats by hand.
- Formulas are stored as `of:=SUM([.B2:.B4])`; the kit converts to and from A1 syntax (`a1_to_odf` / `odf_to_a1`).
- Conditional formats are `calcext:conditional-format` entries that point at a **named** cell style by its display name (LibreOffice ignores automatic styles there).
- A chart keeps a cached copy of its data: it reflects the cells as they were when the chart was added (formula cells: 0 until recalculated); LibreOffice redraws from the cells when the file is opened.
- Known limits: `add_excel_table` has no banded style (the style argument is ignored); `autofit_columns` is an estimate; page-break and print-range helpers are not provided.

## Reverse: from an existing workbook to a script

`just decompile <job> [doc]` writes `build_from_scratch.py`: `blank_workbook()` then `set_values`, `style_range`, widths, merges, freeze, names, inline drop-downs, conditional fills, tables, charts. Lossy by design and says so in its docstring (`Not reproduced: ...`): chart colours and axes, validations other than inline lists, conditional formats other than a formula with a fill, dates (written as ISO text). Prefer `build.py` (in place) for a light change. An existing script is never overwritten.

## Scripts

| Script | Purpose |
|---|---|
| `scripts/ods_inventory.py book.ods [-o md] [--sheets A,B] [--rows 25]` | Markdown inventory |
| `scripts/ods_theme.py book.ods [-o json]` | Fonts, palette, number formats in use |
| `scripts/ods_kit.py` | Import in build.py |
| `scripts/ods_check.py book.ods` | Error cells, uncalculated formulas, bad names |
| `scripts/ods_new.py out.ods [--template t.ots]` | One empty sheet, or a template converted to a plain workbook |
| `scripts/ods_decompile.py book.ods -o script.py` | Script that recreates the workbook |
| `templates/build.py`, `examples/demo_build.py` | Skeleton and worked example |
