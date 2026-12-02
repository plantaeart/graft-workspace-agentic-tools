---
name: odt
description: Read, edit, create and visually check OpenDocument text documents (.odt/.ott, LibreOffice Writer) as raw ODF XML, one working folder per document driven by `just`. Use whenever the user wants an OpenDocument / LibreOffice report, letter, contract or an .odt file, as input or output. The Microsoft counterpart is the docx skill.
---

# OpenDocument text documents (.odt): workflow

Counterpart of the **docx** skill: same folders, same `just` recipes, same `build.py` shape, same helper names (`find_para`, `find_heading`, `replace`, `set_text`, `insert_paragraph_after`, `delete_section`, `find_table`, `set_cell`, `add_row`, `add_table`, `add_image`, `add_hyperlink`, `add_caption`, `add_toc`, `add_bookmark`, `add_ref`, `set_header_footer_text`, `refresh_fields`). Ask the user for the family first (see `AGENTS.md`): this skill for OpenDocument, `docx` for Word. Never convert between the two unless asked. Plan content and structure with **document-design**.

```
work/<job>/<doc>/
  doc.env  source.odt  build.py  theme.json  inventory.md
  out/<doc>.odt        build result
  render/original/ render/out/   PNG per page
```

| Step | Command |
|---|---|
| Start from an existing document | `just new <job> /path/to/report.odt` (`.ott` works too) |
| Start from scratch | `just blank <job> <name>.odt [template.ott\|.odt]` |
| Edit loop | edit `build.py`, then `just loop <job> [doc]` (build → render → check) |
| Review | `just sheet <job> [doc] [pages]`; `just inventory <job> [doc]` (`inventory-out` for the result), `just theme` |
| Recreate from a document | `just decompile <job> [doc]` → `build_from_scratch.py` |
| Deliver | `just --yes publish <job> [doc]` (original kept as `<file>_prev.odt`) |
| Demo | `just demo-odt` |

## Workflow

1. **Understand**: `just new`, then read `inventory.md` (blocks in order with style names, tables, links, fields, bookmarks, header/footer), `theme.json` and the PNGs. Never invent data; ask for brand colours and a template (`.ott`) when starting from scratch.
2. **Edit through build.py** (`scripts/odt_kit.py`, read its docstrings). Paragraphs, tables and cells are lxml elements; styles are named by **display name** (`"Heading 1"`, `"Text body"`, `"Caption"`; `style_names(doc)` lists them).
   - Find by text, never by index: `find_para(doc, "start")`, `find_heading`, `find_table(doc, "header cell")`; no-break spaces are normalised.
   - Edit at run level: `replace(par, old, new)` (raises when `old` spans runs), `set_text` (refuses to drop links, fields, notes, images unless `force=True`), `set_cell`.
   - Structure: `insert_paragraph_after/before(par, text, style)` (text may be runs `[str | (text, {bold, italic, color, size, font, href})]`), `delete_paragraph` (refuses when it holds a referenced bookmark), `delete_section(heading)`.
   - From scratch: `append_paragraph`, `append_heading`, `append_list`, `add_table`, `add_image`, `page_break`.
   - Fields and references: `add_field(par, "page-number")`, `add_bookmark`, `add_ref`, `add_hyperlink(url=|anchor=)`, `add_caption(block, "Table", text)` (all captions renumbered), `add_toc`. **Finish with `refresh_fields(doc)`**: it recomputes caption numbers, TOC entries and cached cross-reference text.
   - Tracked changes are not supported: `assert_no_review_markup(doc)` stops the build.
3. **QA loop** (required): `just loop` renders with LibreOffice (the only ODF renderer; fonts may be substituted) and runs `odt_check` (exit 1 on missing bookmark targets, placeholder leftovers, empty headings, a TOC that omits headings, references without cached text; warnings for heading jumps, runs of empty paragraphs, images without alt). Look at every changed page at full size.
4. **Hand-off**: what changed, what could not be verified. Publish only when asked.

### ODF facts worth knowing

- `.odt` is a zip: `content.xml` (body, automatic styles), `styles.xml` (named styles, page layout, master page with header/footer), `Pictures/`. Parts the kit does not touch are copied byte for byte. Shared code: `.agents/shared/odf_core.py`.
- Named styles are `style:style` elements whose internal name encodes spaces as `_20_` (`Heading_20_1`, display name `Heading 1`); a heading is `text:h` with `text:outline-level`.
- A table of contents and caption numbers are stored as text: the kit writes them, but **page numbers in a TOC are not computed** (LibreOffice: Tools › Update › All Indexes). Page-number and page-count fields in headers/footers are live.
- Merged table cells and sections are read and kept, but the kit has no helper to create them.

## Reverse: from an existing document to a script

`just decompile <job> [doc]` writes `build_from_scratch.py` (+ `assets/`): kit calls that recreate the document on its styles and page layout (`template()`), block by block. Lossy by design and says so in its docstring (`Not reproduced: ...`): fields other than caption numbers and page numbers become their cached text, merged cells and unknown blocks are dropped. Prefer `build.py` (in place) for a light change. An existing script is never overwritten.

## Scripts

| Script | Purpose |
|---|---|
| `scripts/odt_inventory.py doc.odt [-o md]` | Markdown inventory |
| `scripts/odt_theme.py doc.odt [-o json]` | Page setup, named styles, palette |
| `scripts/odt_kit.py` | Import in build.py |
| `scripts/odt_check.py doc.odt` | Problems a reader would see |
| `scripts/odt_new.py out.odt [--template t.ott]` | A4 blank with standard styles, or template with its body emptied |
| `scripts/odt_decompile.py doc.odt -o script.py` | Script that recreates the document |
| `templates/build.py`, `examples/demo_build.py` | Skeleton and worked example |
