---
name: pptx
description: Read, edit, create and visually check PowerPoint decks (.pptx/.potx) with python-pptx scripts, one working folder per deck driven by `just`. Use whenever a deck, slides or a .pptx file is involved, as input or output.
---

# PowerPoint decks: workflow

Every deck is worked on in its own folder `decks/<name>/` at the root of this repo (git-ignored: client content never enters git). The original file is only read, until an explicit `just publish`.

```
decks/<name>/
  deck.env            SOURCE=<absolute path of the original .pptx> (empty for a deck made from scratch)
  source.pptx         untouched copy of the original: every build starts from it
  build.py            ALL the changes for this deck, re-runnable
  theme.json          style tokens of the deck (palette, fonts, sizes, margins, layouts)
  inventory.md        every slide, shape, text, table, chart, link, note
  out/<name>.pptx     build result
  render/original/    PNG per slide of source.pptx
  render/out/         PNG per slide of the result
```

Drive everything through the justfile (run `just` to list recipes). Destructive recipes ask for confirmation: an agent runs them as `just --yes <recipe>`, and only when the user asked for it.

| Step | Command |
|---|---|
| Start from an existing deck | `just new <name> /path/to/deck.pptx` |
| Start from scratch | `just blank <name> [template.pptx\|.potx]` |
| Edit loop | edit `decks/<name>/build.py`, then `just loop <name>` (build → render → check) |
| Re-read structure | `just inventory <name> [out]`, `just theme <name>` |
| Deliver | `just --yes publish <name>` (original saved as `<file>_prev.pptx`) |
| Clean up | `just --yes delete <name>`, `just --yes delete-all` |

## 1. Understand before changing

1. `just new` (or `just blank`), then read `inventory.md`, `theme.json` and the PNGs in `render/original/`. Look at the slides: the inventory alone misses visual hierarchy.
2. Note the deck's own visual language: palette roles, font sizes for title/body/captions, margins (`content_bounds_emu`), recurring patterns (cards, chevrons, timelines, tables). New slides must look like they were always there.
3. `theme.json` palette is a heuristic. If a role is wrong (e.g. `accent` picked a status colour), fix it in `theme.json` before building.
4. Plan the change with the **slide-design** skill: message per slide, pattern per message. Ask the user when content or scope is ambiguous; never invent figures.

### Without a source deck or template

`just blank <name>` gives a 16:9 deck on python-pptx's plain master; `theme.json` then holds kit's neutral palette. Before building:
- ask the user for brand colours, fonts or a template file; with a template, run `just blank <name> template.potx` instead;
- otherwise keep the neutral palette, or set `palette` in `theme.json` to a restrained one (one dark primary, one mid secondary, one accent, light surface);
- define the grid once at the top of `build.py` (margins, content width, title zone) and use it on every slide.

## 2. Edit through build.py

`build.py` starts from `source.pptx` each run, so it is safe to re-run and every change is reviewable in one file. Helpers live in `scripts/kit.py` (read its docstrings); library details and raw-XML workarounds are in the **python-pptx** skill.

Rules:
- **Structure first**: insert, duplicate, delete, move slides before any content edit. Keep `S = list(prs.slides)` (original order) and insert from the end of the deck towards the start so earlier `S[i]` positions stay meaningful.
- **Find shapes by text, not by name**: names repeat inside a slide. `kit.find(slide, "start of text", nth=)`; it normalises no-break spaces (French number formatting uses U+202F).
- **Never assign `text_frame.text`** on existing shapes: it drops formatting. Use `set_paras`, `add_para`, `replace` (run-level).
- **Reuse the deck's styling**: `use_theme("theme.json")`, palette keys (`"primary"`, `"surface"`...) rather than hex; clone an existing shape (`clone_shape`) when its style is hard to reproduce.
- **New slides on the deck's own layouts** (`layout_named`), titles in the layout's placeholders.
- **Charts are native** (`bar_chart` or python-pptx chart API), never images: the user can edit the data.
- **Page references and links last**: once the order is final, update every "p. N" text and set `link_to` targets. Links point to slide objects, so they survive reordering; texts do not.
- **Illustrative visuals are labelled** "illustratif / illustrative" on the slide when they show a trend without real data.

## 3. QA loop (required)

`just loop <name>` builds, renders to `render/out/`, then runs `check_refs` (exit 1 on any wrong page reference or link). Then **look at every changed or new slide PNG**:
- text overflowing or touching its box, words split across lines in narrow shapes (chevrons, pills)
- overlaps, uneven gaps, elements off the content bounds of the deck
- low contrast (light text on light fill), inconsistent sizes with neighbouring slides
- leftover template text, empty placeholders

Fix in `build.py`, re-run `just loop`, repeat until clean. Rendering: PowerPoint (COM, from WSL) is the reference; LibreOffice (`RENDERER=libreoffice`) substitutes fonts, so its text-fit is approximate.

## 4. Hand-off

Report: slides changed (by number, final order), slides added, what is illustrative, anything not verified. Publish only when the user asks: `just --yes publish <name>`; it fails if the original is open in PowerPoint. Delete the working folder only on request.

## Scripts

All run in the repo's Nix shell (`python3` with python-pptx, lxml, pillow).

| Script | Purpose |
|---|---|
| `scripts/inventory.py deck.pptx [-o md] [--slides 2,4-6]` | Markdown inventory |
| `scripts/theme.py deck.pptx [-o json]` | Style tokens + suggested palette |
| `scripts/kit.py` | Import in build.py: text edits, shapes, steps, arrows, curves, charts, tables, slides, links |
| `scripts/check_refs.py deck.pptx` | Page references vs slides and link targets |
| `scripts/render.sh deck.pptx out-dir [width]` | PNG per slide |
| `scripts/new_deck.py out.pptx [--template t.potx]` | Empty deck: 16:9 blank or template without its slides |
| `templates/build.py` | Skeleton copied into each deck folder |
| `examples/demo_build.py` | Worked example (`just demo`) |
