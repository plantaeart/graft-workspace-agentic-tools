# Visual patterns

Each entry: when to use it, how to lay it out on a 16:9 slide, which `pptx_kit.py` helpers build it, and the traps. Examples use a fictional project ("Migration du SI de facturation").

Positions below assume the content area starts under the title and spans the deck's content bounds (`theme.json` → `content_bounds_emu`).

## Chevron chain (sequence)

- **When**: 3-6 ordered stages ("Audit → Cadrage → Migration → Recette → Bascule").
- **Layout**: one row of chevrons (`kit.step`, `first=True` for the first), equal widths via `kit.cols(n, x, width, gap)`; under each, a card with one or two lines of detail; optional banner with the takeaway.
- **Highlight** the current or key stage with a different fill; grey and dash a stage that is out of scope (`dash=True`).
- **Traps**: chevron text area is narrow - keep labels to one word or shorten; check wrapping in the render.

## Timeline with milestones

- **When**: phases over time, each with a status (problem / to improve / done).
- **Layout**: horizontal axis (`kit.arrow`, light colour, thick), milestone dots (`kit.circle`) numbered and coloured by status, label above each dot; details or tags (`kit.pill`) below. A dashed vertical line marks a turning point.
- **Traps**: status colours must match their use elsewhere in the deck; keep labels short.

## Illustrative curve

- **When**: a trend matters more than exact values (maturity, adoption, effort).
- **Layout**: `kit.curve(kit.s_curve(...))` over the timeline; label "illustrative curve" next to it in the muted colour.
- **Traps**: never add an axis with numbers; never quote values read from it.

## Before / after

- **When**: a change of way of working, of architecture, of process.
- **Layout**: two rows or columns; "before" in muted colours (white fill, grey border and text), "after" in the deck's colours; arrows between elements of each flow; a dashed element for something that moved to a secondary role.
- **Traps**: keep both sides structurally parallel so the difference is the only thing that changes.

## Stack (layers)

- **When**: a foundation that the rest relies on (environment → shared assets → tool).
- **Layout**: 3-4 full-width bands, foundation at the bottom, each band "name + one-line role"; consumers on the right as pills with arrows; a dashed pill for a planned consumer.
- **Traps**: order bottom-up consistently; do not put more than 4 layers.

## Cycle

- **When**: something improves or accumulates with each iteration (capitalisation, feedback loop).
- **Layout**: 4 nodes around a central circle (top, right, bottom, left), arrows between nodes going clockwise; central circle names the asset that grows.
- **Traps**: the cycle must have a real "next turn" meaning; keep node text to a title and one line.

## KPI tiles + chart

- **When**: a few key figures, one of which is explained by a comparison.
- **Layout**: a row of 3-4 tiles (big number 24-44 pt, short label) on top; below, a native bar chart (`kit.bar_chart`) on the left and one large callout on the right with the number that carries the message.
- **Traps**: same unit across tiles; caption with the measurement method; highlight one bar only.

## Grouped matrix (who does what)

- **When**: responsibilities per activity (propose / decide / validate), RACI-like content.
- **Layout**: `kit.table` with a first narrow column merged per stage (`kit.merge_label`, vertical text, one colour per stage); status as coloured text rather than filled cells; a side panel with the takeaway and the legend (modes, role abbreviations).
- **Traps**: 12-15 rows maximum at 9-10 pt; abbreviations explained on the slide.

## Comparison table

- **When**: options against criteria.
- **Layout**: options as columns, criteria as rows, the recommended option highlighted (header fill + bold); ✓ / ✕ or short words, not sentences.
- **Traps**: no more than 4 options and 6 criteria; put the recommendation in the title.

## Decision tree

- **When**: "which case are you in?" with 2-3 yes/no questions.
- **Layout**: questions as rounded boxes left to right, yes/no labels on the connectors, outcomes as large coloured cards on the right; outcomes link to their detail slides (`kit.link_to`).
- **Traps**: every path ends on an outcome; keep the questions closed (yes/no).

## Whole with a greyed part

- **When**: the slide adds what is new around something already covered.
- **Layout**: the full chain or map, the covered part greyed and dashed with a "covered earlier" tag, the new parts in full colour.
- **Traps**: the greyed part must still be readable, just quieter.
