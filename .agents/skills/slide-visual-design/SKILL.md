---
name: slide-visual-design
description: Turn text-heavy slides into graphical ones, or build new graphical slides, in the deck's own palette - diagnose, agree on metaphors with the user, set a visual grammar (icons, recurring actors, status colours, section badge), draw with the shared slide components (cards, flows, workflow lanes, layers, legends, KPI tiles, pyramids...) and native shapes, check with the geometry lint and contact sheets, and add new components for the next deck. Use when asked to make slides "more visual", "more designed", "more graphical", "more engaging", in .pptx or .odp, to create slides that must persuade, not just inform, or to add or improve a slide component.
---

# Graphical slides in the deck's own language

A graphical slide is one where the **shape carries the message**: an iceberg says "most of the work is hidden", a hub says "everything flows through this", a gate says "nothing passes without you". Boxes of text with a header bar are not graphical, even with colours. This skill sits on top of:
- **slide-design**: one message per slide, title states the conclusion, pattern chosen from the message;
- **pptx**: working folder, `build.py`, `just loop`, `pptx_kit.py` helpers.

Read both first. Graphical patterns with layout recipes: [references/visual-patterns.md](references/visual-patterns.md). Ready-made components, the lint and how to add a component: [references/components.md](references/components.md).

## 1. Two entry points, one workflow

| Situation | Start with | Palette comes from |
|---|---|---|
| **Improve** an existing deck | `just new <job> deck.pptx` | the deck itself: `theme.json` + colours already used in its slides |
| **Create** slides for a brand | `just blank <job> name.pptx template.pptx` or `just new` on a sibling deck of the same brand | the template / sibling decks |
| Create with no template | `just blank <job> name.pptx` | ask the user for brand colours; else the restrained system of **slide-design** §3 |

Then the same steps: palette → diagnose → agree → grammar → build → review.

## 2. Palette: use what is already there

1. Read `theme.json`: `palette` (roles), `used_fills`, `used_text_colors`, `used_lines`, `fonts`, `font_sizes_pt`, `content_bounds_emu`. The roles are a guess: fix them (e.g. the yellow is the `accent`, not `secondary`) before building.
2. Look for **status colours already used** (green / orange / red fills, often few occurrences in `used_fills`). Several decks of the same brand? `just new` them into the same job and read each `theme.json`: reuse their status colours rather than inventing.
3. Allowed additions: **tints** of an existing colour (a pale version of the blue for "water", a zone, a background). Never a new hue.
4. Give every colour one meaning for the whole deck and write it down at the top of `build.py`: primary = structure and "the tool", accent = highlight and "the human", green = gained / ok, orange = friction / to improve. Avoid red on slides that must reassure.
5. Run colours in `pptx_kit` paragraph specs are hex: keep hex constants (`N, B, Y = "...", ...`) next to the palette keys.

## 3. Diagnose (improving a deck)

Render, then review the whole deck at once: `just sheet <job> [doc]` writes `render/sheet-N.png` (4 slides per image); `just sheet <job> <doc> 3-6,9` for a subset. Build one table and show it to the user:

| Slide | Today | Problem | Proposal |
|---|---|---|---|
| 3 | 2 lists of 4 rows | a list, no image | iceberg: value above, repetitive below |
| 9 | chevrons + cards | good | keep, add a validation gate |

Typical "weak" signs: header bar + rows of text; a 2×2 or 3-card grid where the message is a flow, a contrast or a hierarchy; a table where 2 columns always hold the same value; a slide whose message only lives in the banner.

Keep what already works (chevron chains, summary, recap columns): retouch them with icons only.

## 4. Agree before drawing

Ask with the question tool (or the **grilling** skill), whole frontier per round, recommended option first, an ASCII sketch in the option preview when the choice is visual:
- **Scope**: which slides get a redesign, which a retouch, which stay.
- **Icons**: Lucide SVG (recommended), shapes only, or none. Fallback limit (see §6).
- **Recurring actors**: one avatar per actor of the story (e.g. "you" = accent circle + `user`, "the tool" = primary circle + `sparkles`), on every diagram.
- **Metaphor per weak slide**: 2-3 options each (iceberg vs illustrative bar vs keep).
- **Status colours**, **navigation** (section badge vs divider slides), **animations** (default none: the render cannot check them).
- Then show the full plan and get a "go".

Never invent figures to make a slide visual: no numbers on illustrative shapes, label them "illustratif".

## 5. Build: grammar first, then slides

**Components first.** `C = bind(pptx_kit)` (or `odp_kit`; the build.py skeleton already does it) gives `C.card`, `C.tile`, `C.flow`, `C.lanes`, `C.layers`, `C.legend`, `C.status`, `C.padlock`, `C.kpi_tile`, `C.fraction`, `C.stacked_bar`, `C.pyramid`, `C.callouts`, `C.code_block`: the same calls on pptx and odp, with the layout traps already handled. Look at them drawn with `just gallery` (or `just gallery odp`). Draw by hand only what no component covers; when that drawing repeats, make it a component (§8).

At the top of `build.py`, after `use_theme`:

```python
import pptx_kit as kit

ICONS = HERE.parent / "assets/icons"  # `just icons <job> user sparkles shield-check ...`


def icon(s, name, cx, cy, size, color=N):
    return kit.icon(s, ICONS / f"{name}.svg", cx, cy, size, color)


def you(s, cx, cy, d=504000):
    kit.icon_circle(s, ICONS / "user.svg", cx, cy, d, fill=Y, color=N)


def tool(s, cx, cy, d=504000):
    kit.icon_circle(s, ICONS / "sparkles.svg", cx, cy, d, fill=N, color=Y)


def r(t, size=13, bold=False, color=N, align="l"):
    return (nbsp_fr(t), size, bold, color, align)  # French text


SECTIONS = ["1 · Contexte", "2 · Solution", "3 · Exemple", "4 · Démarrer"]


def section(s, k):  # badge top-right, clear of the title
    pill(s, XR - 1296000, 216000, 1296000, 288000, SECTIONS[k - 1], fill=N, line=None, size=10, color=Y)
```

Helpers (`pptx_kit.py`, read the docstrings):

| Need | Helper |
|---|---|
| Card, numbered tile, flow with action arrows, workflow lanes, layers, legend, status dot, padlock, KPI tile, formula, stacked bar, pyramid, screenshot markers, code panel | `C.<component>(...)`, see [references/components.md](references/components.md) |
| A label that must fit a narrow shape | `C.k.fit(text, w, h, max_size)` (largest size without a split word), `C.k.width(text, size)` |
| Icon, recoloured, native SVG | `icon(slide, svg, cx, cy, size, color)` |
| Avatar / status dot / step marker | `icon_circle(slide, svg, cx, cy, d, fill, color)` |
| Card with a leading icon | `chip(slide, x, y, w, h, svg, paras, ...)` |
| Speech bubble with a tail | `bubble(slide, x, y, w, h, paras, tail=(dx, dy))` |
| Drawn shape (iceberg, mountain, zone) | `poly(slide, pts, fill, line)` |
| Arrows, connectors, fan-in / fan-out lines | `arrow(...)`, `head=False` for plain lines |
| Chevrons, pills, circles, cards, tables | `step`, `pill`, `circle`, `box`, `table`, `merge_label` |
| French no-break spaces (« », :, ;, ?, !) | `nbsp_fr(text)` |
| Screenshot cropped to its useful part | `add_picture(...)` then `pic.crop_left/right/top/bottom` (undoable in PowerPoint) |

Tools: `just icons <job> <names...>` (Lucide pinned, ISC licence, names at lucide.dev/icons; unknown name → exit 1), `just sheet <job> [doc] [pages]`, `just loop <job> [doc]`.

Rules while drawing:
- **One dominant shape per slide**; text goes inside or beside it, short (labels, not sentences).
- Same icon family, same stroke, one icon per idea; icons on dark circles in the accent or white, on light cards in the primary.
- **Recurring actors** in every diagram where they act; the human avatar appears where a decision or validation happens.
- Keep the deck grid: margins, title zone, takeaway banner, caption line. Diagram slides still have a conclusion title.
- Prefer a slide **kept from the source** to a redraw when it holds what the generator cannot reproduce (picture fills on covers): keep it, delete the others with `delete_slide`, rebuild on the deck's content layout.

## 6. Review loop (required)

`just loop` (its check runs the geometry lint: split words and overflow into other text fail it; title wraps, overlaps and off-slide shapes are warnings to read), then `just sheet`, then open every changed slide **at full size** (`render/out/slide-NN.png`) for the details. The lint does not see pictures, colours or meaning: the render review stays required. Fix and repeat until clean:
- **Titles on one line**: a wrapped title covers the subtitle. Shorten the title (move nuance to the subtitle); a deck's caps title fits roughly 35-40 characters - measure on the render, not by count.
- **Section badge** clear of the longest title.
- **Icons inside text shapes** (chevrons, cards): give the text a left inset (`text_frame.margin_left`) so a centred label does not run over the icon.
- **Text that grows** toward an icon (bottom-anchored text with an icon on top): 2 lines max, or a taller card.
- **Fan lines** start and end on shape edges, not inside text.
- Speech-bubble tails point at their speaker or answer; arrows go one way per slide.
- Quotes and colons never start a line (`nbsp_fr`).
- Contrast: white text only on dark fills; navy text on yellow or orange.

## 7. Hand-off

Report: slides redesigned vs retouched, any decision that changed during the build (and why), new wording you wrote (e.g. "before" texts for a before/after) for the user to check, and the **icon limit**: the SVG has a transparent PNG fallback, so icons show in PowerPoint 2016+ only (not LibreOffice, Google Slides, old Office). If the deck must open elsewhere, say so before building: a real fallback needs an SVG rasteriser (e.g. librsvg) added to the Nix shell.

## 8. Grow the component set

When a deck needed a drawing that no component covers and it is likely to come back (a second deck, a second slide), or when a review found a trap a helper could prevent, add a component: one file `.agents/shared/slide_components/<name>.py` with the function and its example, a row in [references/components.md](references/components.md), then `just test`, `just gallery` and `just gallery odp`. The full procedure and the rules (shared primitives only, sizes through `k.fit`) are in "Adding a component" of that file. Improve an existing component the same way: change its file, keep its call signature compatible, re-run the tests and look at its gallery slide in both formats.
