---
name: xlsx
description: Read, edit, create and check Excel workbooks (.xlsx/.xltx) with openpyxl/xlsxwriter scripts and Excel recalculation, one working folder per workbook driven by `just`. Use whenever a workbook, spreadsheet, sheet, formulas or an .xlsx file is involved, as input or output.
---

# Excel workbooks: workflow

Every workbook is worked on in its own folder `work/<job>/<doc>/` at the root of this repo (git-ignored: client content never enters git); a job groups the documents of one task (a workbook, plus the deck or Word file that uses its figures). The original file is only read, until an explicit `just publish`.

```
work/<job>/<doc>/
  doc.env             SOURCE=<absolute path of the original .xlsx> (empty for a workbook made from scratch)
  source.xlsx         untouched copy of the original (empty one-sheet workbook when made from scratch)
  build.py            ALL the changes for this workbook, re-runnable
  theme.json          style tokens (palette, fonts, header style, number formats, column widths)
  inventory.md        at-risk objects, named ranges, per sheet: structure, formulas, top rows
  out/<doc>.xlsx      build result, recalculated by Excel (stored formula results)
  render/original/    PNG per printed page of source.xlsx
  render/out/         PNG per printed page of the result
```

Drive everything through the justfile (run `just` to list recipes). `[doc]` can be left out when the job has a single document. Destructive recipes ask for confirmation: an agent runs them as `just --yes <recipe>`, and only when the user asked for it.

| Step | Command |
|---|---|
| Start from an existing workbook | `just new <job> /path/to/book.xlsx` (the doc is named after the file; `.xltx` works) |
| Start from scratch | `just blank <job> <name>.xlsx [template.xltx\|.xlsx]` |
| Edit loop | edit `work/<job>/<doc>/build.py`, then `just loop <job> [doc]` (build + recalc → render → check) |
| Re-read structure | `just inventory <job> [doc]` (`inventory-out` for the built file), `just theme <job> [doc]` |
| Recreate from an existing workbook | `just decompile <job> [doc]` → `build_from_scratch.py` (see *Reverse*) |
| Deliver | `just --yes publish <job> [doc]` (original saved as `<file>_prev.xlsx`) |
| Clean up | `just --yes delete <job> [doc]`, `just --yes delete-job <job>` (all its docs), `just --yes delete-all`; first `just delete-preview [job]` (deletes nothing, flags an edited build.py and lists generated scripts) |

## Two libraries, never on the same file

| Case | build.py skeleton | Library |
|---|---|---|
| Edit an existing workbook, or one made from a template | `templates/build.py` (`just new`, `just blank ... template`) | **openpyxl** via `xlsx_kit.open_workbook` |
| Create a workbook from scratch | `templates/build_blank.py` (`just blank <job> x.xlsx`) | **xlsxwriter**, writes straight to `out/<doc>.xlsx`, ignores `source.xlsx` |

xlsxwriter cannot read or modify a file; openpyxl rewrites what it loads and loses some objects. Never open an xlsxwriter-made file with openpyxl inside the same build to "finish" it: decide up front. Details: **openpyxl** and **xlsxwriter** skills. Excel does the final calculation (`recalc`) for both.

## 1. Understand before changing

1. `just new` (or `just blank`), then read `inventory.md`, `theme.json` and the PNGs in `render/original/`. Look at the sheets: the inventory alone misses layout and readability.
2. **Read the `## AT-RISK OBJECTS` section first.** It lists what openpyxl would drop or rewrite on save (charts, text boxes, slicers, form controls, sparklines, threaded comments, dynamic arrays, extension content...). If it is not empty and the job edits this file, `open_workbook` stops with `AtRiskError`. Do **not** add `allow_loss` on your own: tell the user what would be lost and let them choose (accept the loss for named kinds, make the change in Excel by hand, or have the objects rebuilt in build.py). Only then set `allow_loss=("charts",)` with exactly the accepted kinds.
3. Note the workbook's own conventions: which sheets are inputs / calculations / outputs, number formats and units, header style, named ranges, how totals are built. Follow them; new cells must look like they were always there.
4. `theme.json` palette is a heuristic. If a role is wrong, fix it in `theme.json` before building.
5. Plan the change with the **spreadsheet-design** skill. Ask the user when content or scope is ambiguous; never invent figures.

### Without a source workbook or template

`just blank <job> name.xlsx` gives an empty workbook and the xlsxwriter skeleton `build_blank.py`. Before building: ask for brand colours, fonts or a template (`just blank <job> name.xlsx template.xltx` then edits it with openpyxl instead); otherwise keep the neutral palette of `theme.json`, define sheets as inputs / calculations / outputs and the header style once at the top of build.py.

## 2. Edit through build.py

`build.py` starts from `source.xlsx` each run, so it is safe to re-run and every change is reviewable in one file. Helpers live in `scripts/xlsx_kit.py` (read its docstrings); library details and raw-XML workarounds are in the **openpyxl** skill.

Rules:
- **Formulas stay formulas.** Write `"=B2*C2"`, never the computed number; `set_value` refuses to overwrite a formula with a constant. Formula syntax is the file format: English function names, comma separators, `_xlfn.` prefix for post-2007 functions (`=_xlfn.XLOOKUP(...)`; without it Excel shows `#NAME?`). No `TEXT(x,"0.00")`-style locale format codes: use cell number formats.
- **Structure first**: create, rename, reorder sheets, then insert/delete rows. openpyxl's `insert_rows`/`delete_rows` do **not** adjust formulas, merged ranges, tables, conditional formats or validations: avoid them in sheets that have any; append instead, or rewrite the affected formulas.
- **Find cells by label, not address**: `find_cell(ws, "Total net")`, `value_right_of`, `below`. It normalises no-break spaces (French numbers use U+202F).
- **Edit values, keep style**: `set_value` keeps the cell's formatting; copy a neighbour's look with `copy_style`. Never rebuild existing ranges from scratch.
- **Reuse the workbook's styling**: `use_theme("theme.json")`, palette keys (`"primary"`, `"surface"`...) rather than hex.
- **Constants in cells, not in formulas**: assumptions in labelled input cells, named with `add_named_range`; formulas use the name. `xlsx_check` reports hard-coded numbers inside formulas as information.
- **Tables are Excel tables** (`add_excel_table`) when the data is a list with headers; charts are native (`add_bar_chart`, `add_line_chart`), never pictures.
- **Illustrative visuals are labelled** "illustratif / illustrative" in the chart title when they show a trend without real data.
- Do not merge cells inside data areas; freeze header rows; give columns explicit widths (`autofit_columns` is approximate: check the render).

## 3. QA loop (required)

`just loop <doc>` builds, **recalculates through Excel COM** (stored formula results: without them every reader that does not calculate sees empty cells), renders to `render/out/`, then runs `xlsx_check` (exit 1 on error cells `#REF! #DIV/0! #VALUE! #NAME? #N/A #NULL! #NUM!`, workbooks never recalculated, defined names at `#REF!`, formulas on missing sheets). Then **look at every changed or new sheet PNG**:
- `####` (column too narrow), truncated text, wrong number formats or units, dates shown as numbers
- header rows not frozen or not distinguishable, merged cells in data, inconsistent decimals
- charts: overlapping titles/labels, wrong series, missing axis titles, unreadable legends
- leftover template text, empty sheets, stray test values

Fix in `build.py`, re-run `just loop`, repeat until clean. Rendering: Excel (COM, from WSL) is the reference; LibreOffice (`RENDERER=libreoffice`) is the fallback with substituted fonts. **PNG naming**: `sheet-NN.png` is the NN-th *printed page* of the workbook in sheet order, not the NN-th sheet: a sheet wider or longer than a page continues on the next numbers, hidden and empty sheets print nothing; default page setups are scaled to one page wide for the render only. If `recalc` warns "skipped" (no Excel), the file has no results: the check fails by design; tell the user the workbook must be opened and saved in Excel once.

## 4. Hand-off

Report: sheets changed or added, formulas added or changed (by cell), assumptions the user must confirm, objects accepted as lost (`allow_loss`), anything not verified (e.g. Excel unavailable, LibreOffice render only). Publish only when the user asks: `just --yes publish <doc>`; it fails if the original is open in Excel. Delete the working folder only on request.

## Reverse: from an existing file to a script

`just decompile <job> [doc]` writes `work/<job>/<doc>/build_from_scratch.py` (+ `assets/` with the pictures) from the untouched `source.xlsx`: a readable xlsxwriter script that **recreates** the workbook from nothing instead of editing it, so you can change it and rebuild (`python3 build_from_scratch.py`, then `just render|check|publish`: it writes the same `out/<doc>.xlsx` as `build.py`). Use it when openpyxl cannot carry the workbook (the `## AT-RISK OBJECTS` list blocks the edit and the user accepts losing what xlsxwriter cannot rebuild), when most of a sheet has to be regenerated from data, or to learn how a workbook is built. Prefer `build.py` (edit in place) when the workbook is only lightly changed: it loses less.

The script is organised by sheet (`# sheet 2: "Budget"`), defines every cell format once at the top (`F1 = wb.add_format({...})`, a comment says where it is first used), then writes one call per element: `write_row`/`write` for consecutive constants of one format, `write_formula`, `merge_range`, `add_table`, `data_validation`, `conditional_format`, `write_comment`, `write_url`, `insert_image`, charts, named ranges, print setup. To make it the build of the document: `cp build_from_scratch.py build.py`. Re-running is idempotent (it rewrites `out/` and the `assets/` it created). It ends with `recalc(out)` like `build_blank.py`, so formula results come from Excel.

An existing `build_from_scratch.py` is never overwritten (it may hold your edits): `just decompile` then writes `build_from_scratch.new.py` next to it. Compare the two, or delete the old one first to start over.

- **Reproduced**: sheets (order, hidden, tab colour, zoom, gridlines, active), values (numbers, text, booleans, dates, rich text), formulas (array formulas too), formats (font, fill, border, number format, alignment), column widths, row heights, hidden/grouped rows and columns, merges, freeze panes, autofilter range, tables (style, totals row, calculated columns), named ranges, data validation, conditional formatting (cell value, formula, text, top/bottom, average, duplicates, blanks, errors, time periods, colour scales, data bars, icon sets), notes, hyperlinks, pictures, bar/column/line/area/pie/doughnut/scatter/radar charts and chart sheets (series, titles, axes, legend, data labels, colours), print setup, document properties.
- **Not reproduced** is printed by the generator as `NOT REPRODUCED: ...`, listed in a comment block at the top of the script and marked `# NOT REPRODUCED:` where it belongs; read that list first and tell the user. It contains the at-risk objects (shapes, text boxes, slicers, form controls, sparklines, pivot tables, threaded comments, dynamic arrays written as legacy arrays, extensions...), every chart (only series, title, axes, legend, labels and colours are rebuilt: gradients, trendlines, error bars, secondary axes, combined plots and fonts are not), gradient fills, filter criteria, protection, error constants (written as formulas), very hidden sheets and whatever else the generator could not map.
- **Always different**: theme colours become fixed RGB, named cell styles become direct formats, the workbook theme is xlsxwriter's default, comment sizes/visibility, row heights that Excel had computed become fixed, and data bar / colour-scale details xlsxwriter writes in its own way. Compare `just inventory` of the source with `just inventory-out` and look at both renders before delivering.


## Multi-document jobs

The tool is standalone: it never reads or writes another document. A job may hold a workbook and a deck or Word file; **you** decide the order of work. Typical: finish and recalculate the workbook first (`just loop`), then read its values from `out/` with `xlsx_kit.read_values("work/<job>/<doc>/out/<doc>.xlsx", "Sheet")` (rows of Excel's computed values) or `openpyxl.load_workbook(path, data_only=True)`, and write them into the other document with that format's tool. When the user changes an input, rebuild the workbook, re-read, update the dependents. Never type a figure into the deck or document that is not read from the recalculated workbook.

## Scope limits

- `.xlsx` and `.xltx` only. Legacy `.xls`, binary `.xlsb`, `.csv` and macro files (`.xlsm`, `.xltm`) are refused with a clear error: ask the user to convert (Excel: Save As .xlsx; macros are lost by that, say so).
- Objects openpyxl cannot round-trip stop the edit (see step 1); the exact list and behaviour are in the **openpyxl** skill.
- Pivot tables, images, comments, tables, validations and classic conditional formats are kept by openpyxl, but pivot caches are not refreshed: tell the user to refresh in Excel after changing source data.
- Recalculation and the reference render need Excel on the Windows side (COM from WSL).

## Scripts

All run in the repo's Nix shell (`python3` with openpyxl, xlsxwriter, lxml, pillow).

| Script | Purpose |
|---|---|
| `scripts/xlsx_inventory.py book.xlsx [-o md] [--sheets A,B] [--rows N]` | Markdown inventory with the at-risk section |
| `scripts/xlsx_theme.py book.xlsx [-o json]` | Style tokens + suggested palette |
| `scripts/xlsx_decompile.py book.xlsx -o script.py` | Script that recreates the workbook from scratch with xlsxwriter (`just decompile`), see *Reverse* |
| `scripts/xlsx_kit.py` | Import in build.py: `open_workbook` guard, find/set cells, tables, validation, conditional fills, charts, named ranges, `recalc`, `read_values` |
| `scripts/xlsx_check.py book.xlsx` | Error cells, missing recalculation, broken names and sheet references |
| `scripts/xlsx_new.py out.xlsx [--template t.xltx]` | Empty workbook (xlsxwriter) or template copy converted to .xlsx |
| `../../shared/render.sh book.xlsx out-dir [width]` | PNG per printed page (via `just render`) |
| `templates/build.py` | openpyxl skeleton (edit) copied into each workbook folder |
| `templates/build_blank.py` | xlsxwriter skeleton (from scratch) |
