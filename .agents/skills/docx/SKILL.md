---
name: docx
description: Read, edit, create and visually check Word documents (.docx/.dotx) with python-docx scripts, one working folder per document driven by `just`. Use whenever a Word document, report, letter, contract, template or .docx file is involved, as input or output.
---

# Word documents: workflow

Every document is worked on in `work/<job>/<doc>/` at the root of this repo (git-ignored: client content never enters git). The original file is only read, until an explicit `just publish`. A job groups the documents of one task (a .docx and the .xlsx it quotes, for instance).

```
work/<job>/<doc>/
  doc.env             SOURCE=<absolute path of the original file> (empty for a document made from scratch)
  source.docx         untouched copy of the original: every build starts from it
  build.py            ALL the changes for this document, re-runnable
  theme.json          style tokens: theme fonts and colours, styles in use, page margins, suggested palette
  inventory.md        review markup, page setup, outline, every paragraph, tables, headers, fields, comments...
  out/<doc>.docx      build result
  render/original/    PNG per page of source.docx
  render/out/         PNG per page of the result
```

Drive everything through the justfile (run `just` to list recipes). Destructive recipes ask for confirmation: an agent runs them as `just --yes <recipe>`, and only when the user asked for it. `[doc]` can be omitted when the job has a single document.

| Step | Command |
|---|---|
| Start from an existing document | `just new <job> /path/to/file.docx` |
| Start from scratch | `just blank <job> <name>.docx [template.dotx\|.docx]` |
| Edit loop | edit `work/<job>/<doc>/build.py`, then `just loop <job> [doc]` (build → render → check) |
| Re-read structure | `just inventory <job> [doc]` (`inventory-out` for the built file), `just theme <job> [doc]` |
| Recreate from an existing document | `just decompile <job> [doc]` → `build_from_scratch.py` (see *Reverse*) |
| Deliver | `just --yes publish <job> [doc]` (original saved as `<file>_prev.docx`) |
| Clean up | `just --yes delete <job> [doc]`, `just --yes delete-job <job>` (all its docs), `just --yes delete-all`; first `just delete-preview [job]` (deletes nothing, flags an edited build.py and lists generated scripts) |

## 1. Understand before changing

1. `just new` (or `just blank`), then read `inventory.md`, `theme.json` and the PNGs in `render/original/`. Look at the pages: the inventory alone misses layout, spacing and visual hierarchy.
2. **Read the REVIEW MARKUP section first.** Tracked changes are not supported (see Scope): if the document has any, stop and ask the user to accept or reject them in Word, or to agree to untracked edits.
3. Note the document's own conventions: the styles it uses (`theme.json` → `styles`, with usage counts), heading numbering, table styles, caption wording, list styles, header/footer content, page setup per section. New content must look like it was always there.
4. `theme.json` palette is a heuristic. If a role is wrong, fix it in `theme.json` before building.
5. Plan the change with the **document-design** skill. Ask the user when content or scope is ambiguous; never invent figures, names or dates.

### Without a source document or template

`just blank <job> name.docx` gives an A4 page with 2.5 cm margins on python-docx's plain default styles (Cambria body, Calibri headings, blue headings). Before building:
- ask the user for a template (`.dotx`/`.docx`), brand colours or fonts; with a template run `just blank <job> name.docx template.dotx`: its body is emptied, its styles, headers, footers and last section's page setup stay;
- otherwise adapt the styles themselves in build.py (`doc.styles["Heading 1"].font...`, see the **python-docx** skill), never colour or resize individual paragraphs;
- only the template's last section survives (the break paragraphs of earlier sections go with the content): re-create extra sections if the template had several.

## 2. Edit through build.py

`build.py` starts from `source.docx` each run, so it is safe to re-run and every change is reviewable in one file. Helpers live in `scripts/docx_kit.py` (read its docstrings); library details and raw-XML workarounds are in the **python-docx** skill.

Rules:
- **Structure first**, then text, then new content, then references and fields (the skeleton has these sections). Find things by text or heading, not by index: `find_para(doc, "start of text", nth=)`, `find_heading(doc, "Intro", level=2)`, `find_table(doc, "header cell text")`. They normalise no-break spaces (French number formatting uses U+202F).
- **Never assign `paragraph.text` or `cell.text` on existing content**: it drops run formatting, bookmarks, hyperlinks and fields. Use `replace(par, old, new)` (run level, also across runs: the first affected run's formatting wins), `set_text`, `set_cell`. They stop with `ValueError` when a field, hyperlink, image or footnote mark is in the way: edit around it, or pass `force=True` only after deciding the content may go.
- **Styles, not direct formatting.** New paragraphs: `insert_paragraph_after(par, text, style="List Bullet")` (clones the model; after a heading it takes the heading's next style, Normal). Use style names listed in `theme.json`. Direct formatting (`style_run`, `shade_cell`) only for what no style carries, with palette roles (`"primary"`...) from `use_theme("theme.json")` rather than hex.
- **Tables**: `add_row(table, values, like=<body row>)` clones a row (a total row is not a model), `delete_row`, `add_table(doc, rows, style, after=par, header_fill="primary")`, `set_cell(cell, text)` (a list of strings for multi-paragraph cells). Keep a paragraph between two tables or Word merges them. Merged cells: edit by hand, the kit stops on vertical merges.
- **Sections**: `delete_section(find_heading(...))` removes a heading with everything under it (`section_blocks` returns those elements, to move them with lxml `addnext`). Never delete a paragraph that carries a section break (kit refuses): it holds the page setup and headers of the section before it.
- **Forms**: `fill_sdt(doc, "tag or title", text)` fills content controls and keeps formatting; it stops on bound, checkbox, picture and multi-paragraph controls.
- **Headers and footers**: `set_header_footer_text(doc, text, where=, section=, kind=)`; it stops on paragraphs holding a PAGE field: edit those with `replace`. A header "linked to previous" is shared by every section.
- **Images**: `add_image(doc, path, after=par, alt="...", width_cm=)` (alt text required). Charts: render with matplotlib to PNG at 200 dpi, or ask the user for the native chart: Word charts cannot be created here.
- **References last**: `add_bookmark`, `add_ref` (cross-reference), `add_caption` (SEQ numbering), `add_toc`, `add_hyperlink`. Cached results are written, but only Word makes them right: `build.py` ends with `refresh_fields(out)` which updates every field, TOC and table of figures through Word. Without Word COM it prints a warning and the cached values stay: tell the user to press Ctrl+A, F9.
- **Illustrative content is labelled** as such; numbers come from the user or a source document, never from memory.

## 3. QA loop (required)

`just loop <job> [doc]` builds (fields refreshed), renders `render/out/page-NN.png`, then runs `docx_check.py` (exit 1 on any error). Then **look at every changed or new page PNG** and its neighbours (content moves):
- headings stranded at the bottom of a page, a table split mid-row or its header not repeated, widows, empty pages
- text, tables or pictures crossing the margins, columns too narrow, words broken
- TOC entries and page numbers matching the headings, caption numbers in order, cross-references reading well
- inconsistent fonts, sizes, spacing or list styles next to untouched content; leftover template text

Fix in `build.py`, re-run `just loop`, repeat until clean. Checker levels: **ERROR** (broken REF/PAGEREF/links, `{{ }}`/TODO/Lorem/XXX leftovers, unfilled content controls, empty headings, stale TOC, fields without cached result) fails the loop; **WARN** (heading level jumps, runs of empty paragraphs, images without alt text) does not, but read them; **INFO** counts tracked changes and comments still in the file.

Rendering: Word (COM, from WSL) is the reference: it exports a PDF which is turned into PNGs. LibreOffice (`RENDERER=libreoffice`) substitutes fonts, so its line and page breaks are approximate.

## 4. Hand-off

Report: sections changed (by heading, final order), added or removed, fields and TOC refreshed or not, checker warnings left, what is illustrative, anything not verified (page breaks in Word vs the user's printer, fonts the user's machine may lack). Publish only when the user asks: `just --yes publish <job> [doc]`; it fails if the original is open in Word. Delete the working folder only on request.

## Reverse: from an existing document to a script

`just decompile <job> [doc]` writes `work/<job>/<doc>/build_from_scratch.py` (+ `assets/` with the pictures) from the untouched `source.docx`: a readable script that **recreates** the document instead of editing it, so it can be changed by editing values and re-running (`python3 build_from_scratch.py`, then `just render|check|publish`: it writes the same `out/<doc>.docx` as `build.py`, and refreshes fields through Word). Use it when the work is to regenerate or heavily rework a finished document, or to learn how it is built. Prefer `build.py` (edit in place) for a light change: it keeps everything the generator cannot see.

The script uses `source.docx` as a **template** with its body removed (styles, numbering, theme, headers, footers and the last section's page setup are kept) and re-creates the body in order, one call per paragraph, table, image, field or section break. To make it the build of the document: `cp build_from_scratch.py build.py`, then `just loop`. Re-running is idempotent. Tracked changes stop the generator, as they stop `build.py`.

An existing `build_from_scratch.py` is never overwritten (it may hold your edits): `just decompile` then writes `build_from_scratch.new.py` next to it. Compare the two, or delete the old one first to start over.

- **Not reproduced** is printed by the generator as `NOT REPRODUCED: ...`, listed in the script docstring and marked `# NOT REPRODUCED:` where it belongs: comments, floating or cropped pictures, charts, SmartArt, embedded objects. Read it first and tell the user. Runs with identical formatting are merged, so run counts in the inventory differ.
- Round trip checked in Word on the `just demo-report` report and on the test fixture (styles, lists, TOC and REF fields, image, table with merges, footnote, header/footer, text with quotes and backslashes): pixel-identical once the source's fields are refreshed too (a source saved without a TOC result shows an empty TOC, the rebuild a filled one).

## Multi-document jobs

One job can hold several documents (`just new <job> a.docx`, `just new <job> b.xlsx`, ...). Each has its own folder, build.py and loop; the agent decides the order. When one document quotes data from another, build the **source of the data first**, then read its `out/` file from the dependent build.py:

```python
from openpyxl import load_workbook

# data_only: values cached by Excel, not formulas
wb = load_workbook(HERE.parent / "sales" / "out" / "sales.xlsx", data_only=True)
total = wb["Summary"]["B12"].value
replace(find_para(doc, "Total revenue"), "{{total}}", f"{total:,.0f}".replace(",", "\u202f"))
```

`data_only=True` returns the values cached in the file: they are right when the sibling's build refreshed them through Excel (see the **xlsx** skill), `None` when nobody calculated them. Never edit the sibling's file from here, and never copy numbers by hand: read them in the build so a re-run stays consistent.

## Scope and limits

- **Tracked changes are not supported.** Edits are written untracked. `assert_no_review_markup(doc)` at the top of build.py stops the build when the source has any (ins, del, move, formatting changes). Only after the user agreed to untracked edits next to them, pass `allow_review_markup=True`. There is no tracked-change writer: if the user wants changes shown, say so and propose a comment (`doc.add_comment`) or a separate summary.
- Out of scope with a clear error: legacy `.doc` (convert to .docx in Word), macro files `.docm`/`.dotm`.
- Footnotes and endnotes are listed in the inventory but not editable by the kit; text boxes, SmartArt, charts, equations and fields keep their content untouched (`replace_all` reaches text boxes, headers and footers).
- Comments: python-docx 1.2 can add and read them, not delete or reply.
- `refresh_fields` needs Word on Windows (COM from WSL). It never saves through Word: Word only reads a copy, and the file is rewritten from Word's own XML export, so it also works with view-only (unlicensed) Office.
- A template's earlier sections are dropped when its content is removed (`just blank ... template`).

## Scripts

All run in the repo's Nix shell (`python3` with python-docx, openpyxl, lxml, pillow). `just` calls them; direct use is for debugging.

| Script | Purpose |
|---|---|
| `scripts/docx_inventory.py doc.docx [-o md] [--range 10-40]` | Markdown inventory (see Step 1) |
| `scripts/docx_theme.py doc.docx [-o json]` | Style tokens + suggested palette |
| `scripts/docx_kit.py` | Import in build.py: find, replace, paragraphs, tables, images, bookmarks, fields, content controls, headers, `refresh_fields` |
| `scripts/docx_check.py doc.docx` | Findings; exit 1 on errors |
| `scripts/docx_new.py out.docx [--template t.dotx] [--keep-content]` | Empty document: A4 blank or template without its content |
| `scripts/docx_decompile.py doc.docx -o script.py` | Script that recreates the document (`just decompile`), see *Reverse*; runtime helpers in `docx_rebuild.py` |
| `../../shared/render.sh doc.docx out-dir [width]` | PNG per page |
| `templates/build.py` | Skeleton copied into each document folder |
