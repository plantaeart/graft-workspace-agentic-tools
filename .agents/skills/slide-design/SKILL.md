---
name: slide-design
description: What makes a great slide - message-first titles, choosing the visual pattern from the message, respecting the deck's template, hierarchy, density, honest data, anti-patterns and a final checklist. Use when planning, redesigning or reviewing slides (.pptx or .odp).
---

# Great slides

A slide is read in about five seconds while someone talks. It succeeds when the audience gets **one message** from it without reading every word. Plan the message, pick the pattern that shows it, then style it in the deck's own visual language.

## 1. Message first

- **The title states the conclusion**, not the topic. Topic: "Velocity". Message: "Velocity doubled once the backlog was split per module".
- **One idea per slide.** Two messages → two slides, or one message with two supporting visuals.
- Subtitle (when the layout has one): the context or the "so what", one line.
- Write the titles of the whole deck first and read them in order: they must tell the story on their own.
- A takeaway banner at the bottom is fine when it says something the visual does not; never repeat the title.

## 2. Show, don't list

Pick the pattern from the **shape of the message**. Details and layouts: [references/patterns.md](references/patterns.md).

| The message is about... | Pattern |
|---|---|
| a sequence of stages | chevron chain / numbered steps |
| what happened over time, phases with a status | timeline with coloured milestones |
| a trend without exact figures | illustrative curve, labelled as such |
| before vs after, old vs new | two columns with an arrow, "before" greyed |
| layers that build on each other | stack (foundation at the bottom) |
| a loop that feeds itself (reuse, improvement) | cycle around a central asset |
| comparing quantities | native bar chart + one big highlighted number |
| a few key figures | 3-4 KPI tiles (big number, short label) |
| who does what | matrix grouped by stage, roles as columns |
| options or criteria | comparison table, recommended option highlighted |
| a decision | decision tree |
| a part of a whole that is out of scope here | show the whole, grey the part already covered |

If none fits, a short list is acceptable, but cap it: **at most 5 bullets, one line each**, and still give the slide one visual anchor (icon, number, highlighted item).

To make slides graphical rather than boxed text (metaphors such as an iceberg or a hub, icons, recurring actors, speech bubbles, human-gate processes), new or existing, use the **slide-visual-design** skill. Its slide components (cards, flows, workflow lanes, layers, legends, KPI tiles, pyramids…) draw most of the patterns above on .pptx and .odp alike: see them with `just gallery`.

## 3. Respect the template

- Reuse the deck's palette roles, fonts, title position, margins and the patterns it already uses (read `theme.json` and the original renders). A new slide must look like it was always in the deck.
- Use the deck's layouts and placeholders for titles; do not draw a fake title.
- Colours carry meaning consistently across the deck: one colour for "highlight", one for "done/ok", one for "problem". Do not reuse a status colour as decoration.
- Do not import a generic look (gradients, stock icons, new fonts) into a corporate template.

**No template?** Choose and write down a small system before the first slide, then apply it everywhere: one dark primary, one mid secondary, one accent used only for highlights, a near-white surface, neutral greys for borders and muted text; one sans-serif family available in Office (e.g. Calibri, Arial); title 28-32 pt, body 14-16 pt, captions 10-11 pt; a 1-1.5 cm margin grid. Ask for brand colours or a template first.

## 4. Hierarchy and density

- **Three text sizes at most** per slide: title, body, caption. Body ≥ 12 pt on 16:9, captions ≥ 9 pt; match the sizes used elsewhere in the deck.
- One dominant element (the chart, the big number, the highlighted step); everything else supports it with lower contrast.
- Align to a grid: same left edge, same gaps between equal elements, equal widths for siblings.
- Breathing room: keep the deck's margins; leave empty space rather than shrinking text.
- Contrast: dark text on light fills, light text on dark fills; never light grey on white for content.
- Group with proximity and shared backgrounds, not with lines everywhere.

## 5. Honest data

- Charts are **native** (editable), with the unit and the source or measurement method in a caption.
- Start bar axes at zero; label values directly instead of relying on gridlines.
- Highlight the bar that carries the message; grey or tone down the others.
- A curve or chart that shows a trend without real data says so on the slide ("illustrative"), and its underlying numbers must not be quoted.
- Never invent a figure. Missing data → ask, or show the slide without it.
- Keep units and currency consistent across slides.

## 6. Anti-patterns

- Topic titles ("Context", "Results") on content slides.
- Walls of text, paragraphs inside shapes, bullets of three lines.
- A grid of identical cards where the message is really a sequence, a comparison or a loop.
- Every element the same size and colour: nothing dominates.
- Decoration that means nothing (random icons, colour stripes, shadows on everything).
- Text overflowing, touching edges, or words split in narrow shapes.
- Charts as pasted images; 3D charts; legends far from the data.
- Page references ("see p. 12") left stale after inserting slides.

## 7. Checklist before hand-off

- [ ] Reading the titles alone tells the story.
- [ ] Each slide: one message, one dominant element, understood in ~5 s.
- [ ] Pattern matches the shape of the message.
- [ ] Palette, fonts, title position, margins match the rest of the deck.
- [ ] ≤ 3 text sizes; body readable from the back of a room.
- [ ] No overflow, overlap or uneven gaps in the render.
- [ ] Data native, labelled, sourced; illustrative visuals marked.
- [ ] Page references and links point to the right slides.
