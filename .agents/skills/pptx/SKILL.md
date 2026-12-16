---
name: pptx
description: Read, edit, create and visually check PowerPoint decks (.pptx/.potx) with python-pptx scripts, one working folder per deck driven by `just`. Use whenever a deck, slides or a .pptx file is involved, as input or output.
---

# PowerPoint decks: workflow

Every deck is worked on in its own folder `work/<job>/<doc>/` at the root of this repo (git-ignored: client content never enters git); a job groups the documents of one task (a deck, plus a workbook or a Word file it depends on). The original file is only read, until an explicit `just publish`.

```
work/<job>/<doc>/
  doc.env             SOURCE=<absolute path of the original .pptx> (empty for a deck made from scratch)
  source.pptx         untouched copy of the original: every build starts from it
  build.py            ALL the changes for this deck, re-runnable
  theme.json          style tokens of the deck (palette, fonts, sizes, margins, layouts)
  inventory.md        every slide, shape, text, table, chart, link, note
  out/<doc>.pptx      build result
  render/original/    PNG per slide of source.pptx
  render/out/         PNG per slide of the result
```

Drive everything through the justfile (run `just` to list recipes). `[doc]` can be left out when the job has a single document. Destructive recipes ask for confirmation: an agent runs them as `just --yes <recipe>`, and only when the user asked for it.

| Step | Command |
|---|---|
| Start from an existing deck | `just new <job> /path/to/deck.pptx` (the doc is named after the file) |
| Start from scratch | `just blank <job> <name>.pptx [template.pptx\|.potx]` |
| Edit loop | edit `work/<job>/<doc>/build.py`, then `just loop <job> [doc]` (build → render → check) |
| Review the whole deck | `just sheet <job> [doc] [pages]` → `render/sheet-N.png`, 4 slides per image (`pages` like `3-6,9`) |
| Icons | `just icons <job> <names...>` → `work/<job>/assets/icons/*.svg` (Lucide, pinned), drawn with `icon()` |
| Graphical components | `C = bind(pptx_kit)` then `C.card`, `C.flow`, `C.lanes`, `C.legend`… (shared with odp); catalogue: `just gallery`, see **slide-visual-design** `references/components.md` |
| Re-read structure | `just inventory <job> [doc]` (`inventory-out` for the built file), `just theme <job> [doc]` |
| Recreate from an existing deck | `just decompile <job> [doc]` → `build_from_scratch.py` (see *Reverse*) |
| Deliver | `just --yes publish <job> [doc]` (original saved as `<file>_prev.pptx`) |
| Clean up | `just --yes delete <job> [doc]`, `just --yes delete-job <job>` (all its docs), `just --yes delete-all`; first `just delete-preview [job]` (deletes nothing, flags an edited build.py and lists generated scripts) |

## 1. Understand before changing

1. `just new <job> <file>` (or `just blank <job> <name>.pptx`), then read `inventory.md`, `theme.json` and the PNGs in `render/original/`. Look at the slides: the inventory alone misses visual hierarchy.
2. Note the deck's own visual language: palette roles, font sizes for title/body/captions, margins (`content_bounds_emu`), recurring patterns (cards, chevrons, timelines, tables). New slides must look like they were always there.
3. `theme.json` palette is a heuristic. If a role is wrong (e.g. `accent` picked a status colour), fix it in `theme.json` before building.
4. Plan the change with the **slide-design** skill: message per slide, pattern per message. To make slides graphical (diagrams, icons, metaphors) or redesign text-heavy ones, also use **slide-visual-design**. Ask the user when content or scope is ambiguous; never invent figures.

### Without a source deck or template

`just blank <job> <name>.pptx` gives a 16:9 deck on python-pptx's plain master; `theme.json` then holds kit's neutral palette. Before building:
- ask the user for brand colours, fonts or a template file; with a template, run `just blank <job> <name>.pptx template.potx` instead;
- otherwise keep the neutral palette, or set `palette` in `theme.json` to a restrained one (one dark primary, one mid secondary, one accent, light surface);
- define the grid once at the top of `build.py` (margins, content width, title zone) and use it on every slide.

## 2. Edit through build.py

`build.py` starts from `source.pptx` each run, so it is safe to re-run and every change is reviewable in one file. Helpers live in `scripts/pptx_kit.py` (read its docstrings); library details and raw-XML workarounds are in the **python-pptx** skill.

Rules:
- **Structure first**: insert, duplicate, delete, move slides before any content edit. Keep `S = list(prs.slides)` (original order) and insert from the end of the deck towards the start so earlier `S[i]` positions stay meaningful.
- **Find shapes by text, not by name**: names repeat inside a slide. `find(slide, "start of text", nth=)`; it normalises no-break spaces (French number formatting uses U+202F).
- **Never assign `text_frame.text`** on existing shapes: it drops formatting. Use `set_paras`, `add_para`, `replace` (run-level).
- **Reuse the deck's styling**: `use_theme("theme.json")`, palette keys (`"primary"`, `"surface"`...) rather than hex; clone an existing shape (`clone_shape`) when its style is hard to reproduce.
- **New slides on the deck's own layouts** (`layout_named`), titles in the layout's placeholders.
- **Charts are native** (`bar_chart` or python-pptx chart API), never images: the user can edit the data.
- **Page references and links last**: once the order is final, update every "p. N" text and set `link_to` targets. Links point to slide objects, so they survive reordering; texts do not.
- **Illustrative visuals are labelled** "illustratif / illustrative" on the slide when they show a trend without real data.

## 3. QA loop (required)

`just loop <job> [doc]` builds, renders to `render/out/`, then runs `pptx_check`: page references and links, then the geometry lint (split words, overflow into other text: errors; title wraps, overlaps, off-slide: warnings). Exit 1 on any error. Review the whole deck with `just sheet <job> [doc]`, then **look at every changed or new slide PNG** at full size:
- text overflowing or touching its box, words split across lines in narrow shapes (chevrons, pills)
- overlaps, uneven gaps, elements off the content bounds of the deck
- low contrast (light text on light fill), inconsistent sizes with neighbouring slides
- leftover template text, empty placeholders

Fix in `build.py`, re-run `just loop`, repeat until clean. Rendering: PowerPoint (COM, from WSL) is the reference; LibreOffice (`RENDERER=libreoffice`) substitutes fonts, so its text-fit is approximate.

## 4. Hand-off

Report: slides changed (by number, final order), slides added, what is illustrative, anything not verified. Publish only when the user asks: `just --yes publish <job> [doc]`; it fails if the original is open in PowerPoint. Delete the working folder only on request.

## Reverse: from an existing deck to a script

`just decompile <job> [doc]` writes `work/<job>/<doc>/build_from_scratch.py` (+ `assets/` with the pictures) from the untouched `source.pptx`: a readable script that **recreates** the deck instead of editing it, so the deck can be changed by editing values and re-running (`python3 build_from_scratch.py`, then `just render|check|publish`: it writes the same `out/<doc>.pptx` as `build.py`). Use it when someone hands you a finished deck and the work is to regenerate or heavily rework it, or to learn how a deck is built. Prefer `build.py` (edit in place) for a light change: it keeps everything the generator cannot see.

The script uses `source.pptx` as a **template** (slide size, masters, layouts, theme, notes master) with its slides removed, and re-creates every slide with one call per shape, in z-order (`shape(...)`, `text(...)`, tables, native charts, pictures, groups, notes, links), with repeated paragraph/line styles factored once at the top. To make it the build of the deck: `cp build_from_scratch.py build.py`, then `just loop`. Re-running is idempotent.

An existing `build_from_scratch.py` is never overwritten (it may hold your edits): `just decompile` then writes `build_from_scratch.new.py` next to it. Compare the two, or delete the old one first to start over.

- **Not reproduced** is printed by the generator as `NOT REPRODUCED: ...`, listed in the script docstring and marked `# NOT REPRODUCED:` where it belongs (or the docstring says "Nothing was left out."). Read it first and tell the user.
- Round trip checked in PowerPoint on the `just demo` deck and on the test fixture (placeholders, pictures, groups, table, chart, notes): every rebuilt slide renders pixel-identical, and editing a text in the script shows up after `just loop`. Still compare `just inventory` with `just inventory-out` and look at both renders before delivering.

## Multi-document jobs

A job can hold other documents the deck depends on (a workbook with the figures, a Word report to summarise). Each tool stands alone: pick the order yourself. To feed a chart or table from a workbook, read its values with openpyxl (`data_only=True`) from the sibling's `out/<doc>.xlsx` (see the **xlsx** skill), never retype numbers; to use text from a Word file read it with python-docx (see the **docx** skill).

## Scripts

All run in the repo's Nix shell (`python3` with python-pptx, lxml, pillow). Rendering is shared: `.agents/shared/render.sh` (via `just render`).

| Script | Purpose |
|---|---|
| `scripts/pptx_inventory.py deck.pptx [-o md] [--slides 2,4-6]` | Markdown inventory |
| `scripts/pptx_theme.py deck.pptx [-o json]` | Style tokens + suggested palette |
| `scripts/pptx_kit.py` | Import in build.py: text edits, shapes, steps, arrows, curves, icons (SVG), bubbles, freeforms, charts, tables, slides, links |
| `scripts/pptx_icons.py --dir DIR name...` | Fetch Lucide SVG icons, pinned version (`just icons`) |
| `scripts/pptx_check.py deck.pptx [--no-lint]` | Page references vs slides and link targets, then `.agents/shared/slide_lint.py` |
| `scripts/pptx_new.py out.pptx [--template t.potx]` | Empty deck: 16:9 blank or template without its slides |
| `scripts/pptx_decompile.py deck.pptx -o script.py` | Script that recreates the deck (`just decompile`), see *Reverse*; runtime helpers in `pptx_rebuild.py` |
| `templates/build.py` | Skeleton copied into each deck folder |
| `examples/demo_build.py` | Worked example (`just demo`) |
