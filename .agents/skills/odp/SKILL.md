---
name: odp
description: Read, edit, create and visually check OpenDocument presentations (.odp/.otp, LibreOffice Impress) as raw ODF XML, one working folder per deck driven by `just`. Use whenever the user wants an OpenDocument / LibreOffice deck, slides or an .odp file, as input or output. The Microsoft counterpart is the pptx skill.
---

# OpenDocument decks (.odp): workflow

Counterpart of the **pptx** skill: same folders, same `just` recipes, same `build.py` shape, same helper names (`box`, `step`, `arrow`, `table`, `bar_chart`, `find`, `set_paras`, `new_slide`, `link_to`...). Only the format and the units differ. Ask the user for the family first (see `AGENTS.md`): use this skill for OpenDocument, `pptx` for PowerPoint. Never convert between the two unless asked.

Every deck is worked on in its own folder `work/<job>/<doc>/` (git-ignored). The original is only read, until an explicit `just publish`.

```
work/<job>/<doc>/
  doc.env             SOURCE=<absolute path of the original .odp> (empty for a deck made from scratch)
  source.odp          untouched copy of the original: every build starts from it
  build.py            ALL the changes for this deck, re-runnable
  theme.json          style tokens (palette, fonts, sizes, content bounds, layouts)
  inventory.md        every slide, shape, text, table, chart, link, note
  out/<doc>.odp       build result
  render/original/    PNG per slide of source.odp
  render/out/         PNG per slide of the result
```

| Step | Command |
|---|---|
| Start from an existing deck | `just new <job> /path/to/deck.odp` (`.otp` works too) |
| Start from scratch | `just blank <job> <name>.odp [template.otp\|.odp]` |
| Edit loop | edit `work/<job>/<doc>/build.py`, then `just loop <job> [doc]` (build → render → check) |
| Review the whole deck | `just sheet <job> [doc] [pages]` |
| Icons | `just icons <job> <names...>` (Lucide SVG), drawn with `icon()` |
| Graphical components | `C = bind(odp_kit)` then `C.card`, `C.flow`, `C.lanes`, `C.legend`… (shared with pptx); catalogue: `just gallery odp`, see **slide-visual-design** `references/components.md` |
| Re-read structure | `just inventory <job> [doc]` (`inventory-out` for the built file), `just theme <job> [doc]` |
| Recreate from an existing deck | `just decompile <job> [doc]` → `build_from_scratch.py` (see *Reverse*) |
| Deliver | `just --yes publish <job> [doc]` (original saved as `<file>_prev.odp`) |
| Demo | `just demo-odp` |

## 1. Understand before changing

Same as the pptx skill: read `inventory.md`, `theme.json` and the PNGs of `render/original/`; note the deck's visual language; fix a wrong palette role in `theme.json`; plan with **slide-design** (and **slide-visual-design** to make slides graphical). Never invent figures.

From scratch, `just blank <job> <name>.odp` gives a 16:9 deck (33.867 × 19.05 cm, the pptx kit's size, so coordinates carry over) with four layouts: *Title Slide*, *Title Only*, *Title and Content*, *Blank*, and the neutral palette. Ask for brand colours, fonts or a template (`.otp`) before building.

## 2. Edit through build.py

`build.py` starts from `source.odp` each run. Helpers live in `scripts/odp_kit.py` (read its docstrings). Differences from the pptx kit:

- **Units**: positions and sizes are **cm floats** (`cm(1.2)` is `1.2`, `inch(1)` is `2.54`); line widths and font sizes are **pt** (`arrow(w=1.5)`, `curve(w=2.25)`, `box(line_w=1.0)`).
- **Deck**: `prs = open_deck(path)`; `prs.slides` are `draw:page` elements, `prs.layouts` the layout names, `prs.size` / `.width` / `.height` in cm. `template(path)` gives a deck with the masters of a file and no slides. Save with `prs.save(path)`.
- **Shapes are lxml elements** (`draw:custom-shape`, `draw:frame`...). `shape_text(sh)`, `para_text(p)`, `placeholder(slide, "title"|"subtitle"|"outline")`.
- **Layouts are master pages**: `layout_named(prs, "Title Only")`. Titles live in the master's placeholders; style them in the master, not per slide.
- **Tables**: `table()` returns the `table:table`; reach cells with `cell(tbl, row, col)`; `style_cell`, `merge_label(tbl, col, r0, r1, label)` as in pptx.
- **Charts** are native ODF chart objects (`bar_chart`, or `chart(slide, x, y, w, h, kind, cats, series)` with kind bar|column|line|area|pie); `duplicate_slide` copies them, it never shares one.
- **Extras**: `picture()`, `set_notes()` / `get_notes()`, `link_target()`.
- **Shapes** are `box(shape=...)`: `round`, `rect`, `oval`, `chevron`, `pentagon`.

Rules (as in pptx): structure first and insert from the end; find shapes by text (`find(slide, "start", nth=)`), never assign text wholesale (`set_paras`, `add_para`, `replace` keep run formatting); reuse the deck's palette (`use_theme`) and layouts; charts native; page references and links last; label illustrative visuals.

### ODF facts worth knowing

- A `.odp` is a zip: `content.xml` (slides, automatic styles), `styles.xml` (named styles, master pages = layouts, page layout), `Pictures/`, `Object N/` (charts, each a mini ODF document with its own data table). The kit writes through `.agents/shared/odf_core.py`; parts it does not touch are copied byte for byte.
- LibreOffice finds the placeholder formatting of a master page by **style name**: `<master>-title`, `<master>-subtitle`, `<master>-outline1`, with spaces written `_20_` and a `style:display-name`. Miss that and titles fall back to 44 pt black.
- `draw:rect` / `draw:ellipse` do not wrap their text in LibreOffice; the kit therefore draws every `box` as `draw:custom-shape`.
- Slide links are `presentation:event-listener` entries (`action="show"`, `xlink:href="#<page name>"`) inside `office:event-listeners`.
- Known limit: `vertical=True` in `style_cell` / `merge_label` (rotated cell text) is accepted but LibreOffice Impress shows it horizontal.

## 3. QA loop (required)

`just loop <job> [doc]` builds, renders with LibreOffice (the only renderer for ODF; fonts may be substituted, so text fit is approximate) and runs `odp_check`: page references and links, then the geometry lint (split words, overflow into other text: errors; title wraps, overlaps, off-slide: warnings). Exit 1 on any error. Review with `just sheet`, then look at every changed or new slide PNG at full size: overflow, split words in chevrons or pills, overlaps, contrast, leftover placeholders. Fix in `build.py`, re-run.

## 4. Hand-off

As in pptx: slides changed (final numbers), slides added, what is illustrative, anything not verified. Publish only when asked. If the file was opened in LibreOffice during publish, close it first.

## Reverse: from an existing deck to a script

`just decompile <job> [doc]` writes `build_from_scratch.py` (+ `assets/`) from `source.odp`: a script of kit calls that recreates the deck on its masters (`template()`), one call per shape. It is lossy and says so in its docstring (`Not reproduced: ...`): groups are flattened, chart colours reset, unknown geometries drawn as rectangles, click links re-created only between slides. Prefer `build.py` (in place) for a light change. An existing script is never overwritten (`build_from_scratch.new.py`).

## Scripts

All run in the repo's Nix shell. Shared code is in `.agents/shared/` (`odf_core.py` package I/O and styles, `odf_chart.py` charts, `odf_theme.py` palette).

| Script | Purpose |
|---|---|
| `scripts/odp_inventory.py deck.odp [-o md] [--slides 2,4-6]` | Markdown inventory |
| `scripts/odp_theme.py deck.odp [-o json]` | Style tokens + suggested palette |
| `scripts/odp_kit.py` | Import in build.py |
| `scripts/odp_check.py deck.odp [--no-lint]` | Page references vs slides and link targets, then `.agents/shared/slide_lint.py` |
| `scripts/odp_new.py out.odp [--template t.otp]` | Empty deck: 16:9 blank or template without its slides |
| `scripts/odp_decompile.py deck.odp -o script.py` | Script that recreates the deck |
| `templates/build.py` | Skeleton copied into each deck folder |
| `examples/demo_build.py` | Worked example (`just demo-odp`) |
