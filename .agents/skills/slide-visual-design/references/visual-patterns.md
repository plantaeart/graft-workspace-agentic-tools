# Graphical patterns

Each entry: the message it carries, the layout on a 16:9 slide (25.4 × 14.3 cm, content area about 0.8 → 24.6 cm wide and 2.2 → 11.5 cm high under the title), the `pptx_kit` helpers, the traps. Coordinates are in cm (`cm()` converts to EMU). Examples use a fictional project: a QA team adopting an assistant to write test plans ("l'assistant").

Recurring pieces used below: **actor avatars** (`icon_circle`: "vous" = accent fill + `user`, "l'assistant" = primary fill + `sparkles`), **takeaway banner** (full-width rounded box, accent or primary), **caption** (10 pt, muted, at the bottom: "Exemple illustratif.").

## Iceberg (visible vs hidden work)

- **Message**: what people see is a small part; most of the effort is below (and is what the tool takes over).
- **Layout**: water = full-width rectangle in a pale tint of the secondary colour, from y ≈ 4.6 cm down to the banner; a thin secondary line on its top edge. Tip = `poly` (white fill, primary line) of 6 points above the water, ≈ 7 cm wide; body = `poly` in a stronger tint, 8 points, wider than the tip, reaching ≈ 10.5 cm. The 1-2 visible tasks as one bold label inside the tip; the hidden tasks (4-6 short lines, 12 pt) inside the body. Small labels "Ce qu'on voit" / "Sous la surface" at the left. On the right: avatar "vous" above the water ("vous gardez la partie visible"), avatar "l'assistant" below it ("il prend en charge la partie immergée").
- **Traps**: the tip must be wide enough for its label (check the render); no numbers or percentages on it.

## Objections → answers (speech bubbles)

- **Message**: name the fears out loud and answer each one.
- **Layout**: 3-4 rows. Left: `bubble` in the surface colour, muted bold text in quotes (« Il va me remplacer »), tail pointing right (`tail=(0.62, 0.15)`). Middle: arrow in the secondary colour. Right: card with an `icon_circle` at its left (one icon per answer: `user-check`, `shield-check`, `search-check`, `app-window`) and "**lead** : explanation" text. Banner in primary with both avatars at its left (text inset left ≈ 3.4 cm) stating the principle.
- **Traps**: the fear column greyed, the answer column in full colour - the eye reads the answers.

## Inputs → hub → outputs

- **Message**: one component sees everything and produces a few clear things.
- **Layout**: left column "Ce qu'il voit" with 4-6 `chip`s (icon + one word: `monitor` Préprod, `ticket` Tickets, `book-open` Wiki, `code` Code, `user` Vous - the human chip in the accent fill); centre: big avatar of the hub (≈ 3 cm) with its name below; right column "Ce qu'il fait": 3 cards with an `icon_circle` and "title / one line". Thin lines from every chip to the hub (`arrow`, w ≈ 1.25 pt), arrows from the hub to each output.
- **Traps**: lines end on the hub's edge (centre ± radius), not on its centre; keep chips at one word.

## Plugged tiles (capabilities around a core)

- **Message**: capabilities are modules plugged into one engine, grouped by audience.
- **Layout**: hub avatar at the slide centre; left column of 4 tiles for group A (primary outline, `icon_circle` in primary), right column of 4 tiles for group B (secondary); a pill above each column with the group name; plain lines (`head=False`) from each tile's inner edge to the hub's edge, coloured like the group.
- **Traps**: tiles at most one line of text; same number of tiles each side or the hub looks off-centre.

## Flow strip (who talks to what)

- **Message**: the path from the user to the systems, in one glance.
- **Layout**: one row at the top: avatar "vous" → `chip` (the interface, e.g. `square-terminal` + name + muted role) → avatar of the tool → `chip` (the systems it reaches). Arrows between them. Below the strip, the detail: cards on the left, a screenshot (natively cropped to the useful area) and its card on the right.
- **Traps**: a screenshot mostly empty reads as a black box: crop it (`pic.crop_*`) to the meaningful part.

## Persona + quote (the need)

- **Message**: a real person asks for something; here is what we have and what gets in the way.
- **Layout**: persona `icon_circle` (secondary fill, `user` or `users`) at the top left with its role below (11 pt); `bubble` from it across the slide (`tail=(-0.56, 0.2)`) with the quote in 14 pt bold. Two columns below, each with a status `icon_circle` + header: "Vous avez" (green, `check`), "Mais" (orange, `triangle-alert`); rows as cards outlined in the status colour with the small icon at their left. Banner in primary: the decision taken.
- **Traps**: status colours from the deck (or a sibling deck of the brand); no red on reassurance slides.

## Process with a human gate

- **Message**: the tool does the steps, a person validates before anything is written.
- **Layout**: row of "accès" chips at the top (what the tool can read); chevron chain (`step`, 4 steps); a card under each step; a pill under each card with the human role ("✓ Vous décidez", "✓ Vous validez", last one "✓ Validation humaine"). The gate: an accent `icon_circle` with `user-check` (≈ 1.8 cm) centred on the junction of the last two chevrons, on a slightly larger white circle so it stands out. Caption explaining the yellow dot.
- **Traps**: the gate sits exactly where the write happens, not elsewhere; card text 12 pt, 5 lines max.

## Before → after (gains)

- **Message**: what changes for you, row by row.
- **Layout**: header "Sans …" in the muted fill, header "Avec …" in primary with the tool avatar at its left; 4 rows: left card in surface with muted text, arrow, right card outlined in green with a green `check` circle and "**gain** : detail". Banner: what the freed time goes to.
- **Traps**: both sides structurally parallel; the "before" texts must come from the user's material (the frictions they described), not invented.

## Who does what (enriched matrix)

- **Message**: for every activity, the tool proposes and the person decides.
- **Layout**: `kit.table` with a merged first column per group (`merge_label`); header row taller (≈ 1.2 cm) with the actor avatars drawn over the "propose" and "décide" header cells (cell `margin_left` widened to make room); the mode column as a coloured dot run + label ("● Dans la boucle" primary, "● Sur la boucle" secondary); 11 pt text. Legend panel on the right with the principle, the modes and the abbreviations.
- **Traps**: if two columns always hold the same value, merge them; 10-12 rows max.

## Chain with a status (why now)

- **Message**: one link of a chain moved ahead; the others must follow.
- **Layout**: 4 chevrons, the ones "to equip" in orange, the one already ahead in primary with `rocket`, the end of chain in secondary; an icon at the left of each chevron (`text_frame.margin_left` ≈ 0.9 cm so the label clears it); status line under each chevron. Two principle cards with `icon_circle`; a dark banner with an incident or trigger and a `zap` icon in an orange circle at its left.
- **Traps**: the icon inside the chevron must not touch the label: check the longest label on the render.

## Recap columns with icons

- **Message**: 3-5 ideas to remember.
- **Layout**: per column: dark header (≈ 2.2 cm high, icon at the top in the accent, title anchored at the bottom), accent box with the 2-3 word key, card with one sentence. Banner with both avatars at its left.

## Next steps with a feedback loop

- **Message**: how to start, and that feedback improves the tool.
- **Layout**: 4 chevrons; under each a card with an icon at the top (`download`, `folder-git-2`, `users`, `message-square`) and 2 lines anchored at the bottom; an elbow line (three `arrow` segments, the last with a head) from the last card back to an earlier one, with a white pill on it ("Vos retours font évoluer l'outil").
- **Traps**: 2 lines per card at most, or the bottom-anchored text climbs into the icon.

## Section badge (navigation without divider slides)

- **What**: a pill at the top right of every content slide ("1 · Contexte" … "6 · Démarrer"), primary fill + accent text; the section about the human role in the accent fill.
- **Traps**: it shares the top band with the title: shorten titles that reach it.

## Layers analogy (front / back / data)

- **Message**: a system explained through an architecture the audience already knows: what changes freely, what stays.
- **Layout**: `C.layers` over the content width, 3 bands (front = accent, back = primary, data = secondary): name + one-word role in the label block, the parts as chips, a property as the tag ("interchangeable", "agnostique"); `links` say what flows between bands ("l'agent du front charge le back"). Facts about one front go in a column on the right: `C.card` per option with `C.status` rows (✗ today, ✓ target).
- **Traps**: chips are names, not sentences; the same colour means the same layer on every slide of the deck.

## Chain with external prerequisites (padlocks)

- **Message**: the path works, but one step needs things someone else must provide.
- **Layout**: `C.flow` across the top, every arrow labelled with the action ("lancer en local", "génère l'agent", "déposer l'artefact"); under it a dashed frame (`box(..., fill=None, dash=True)`) titled "N éléments obligatoires" holding one card per prerequisite with `C.padlock` at its left and one purpose line; one thick arrow from the frame up into the step that needs them, labelled with who provides them.
- **Traps**: one arrow into one step (not one per prerequisite); the padlock disc in the warning colour, never red.

## Value grid of mini-diagrams

- **Message**: N benefits, each understood from a drawing rather than a sentence.
- **Layout**: 4 + 3 `C.tile`s (two rows, the second row wider tiles), numbered, one colour per family of benefit (time = secondary, reliability = success, openness = warning); inside each tile a drawing of 3-6 elements: fan-out arrows (one interface → several tools), one input → N outputs with checks (batch), id → Gherkin → test (traceability), several dots → one box (single source), hub with projects around (agnostic), stacked bands → "prêt" (fast deployment), one box → dashed options (harness agnostic). One-line caption per tile.
- **Traps**: a tile that needs a paragraph is a slide of its own; keep drawings at the same scale across tiles.

## KPI definition cards with a drawn formula

- **Message**: how a figure will be measured, precisely enough to be trusted.
- **Layout**: two `C.card`s side by side (blue = time, green = quality) with a tag pill ("gain de temps", "qualité"); inside, rows "Ce qu'il mesure / Calcul / Résultat / Précisions" separated by thin rules, the calculation as `C.fraction` on a pale accent box, definitions that must not be confused (minor retouch vs rework) as two small coloured boxes. One context line above the cards (sample size, scope).
- **Traps**: every word of the definition comes from the user; the formula uses the names defined in "Ce qu'il mesure".

## Workflow lanes with in-card capabilities

- **Message**: where, in the client's own workflows, the tool helps.
- **Layout**: `C.lanes` with one row per workflow (2-3 rows), columns aligned across rows, steps where the tool acts as `"agent"` cards with the capability as an inner green band, later steps `"later"` (dashed); `C.legend` on one line under the rows drawing each code.
- **Traps**: the workflows are the client's, step names unchanged; no second row of pills under the cards, no coloured word legend.

## Screenshot with numbered callouts

- **Message**: this is real, and here is what to look at in it.
- **Layout**: the picture cropped to its useful part, `C.callouts` with fractional positions beside each point, the same numbers in a list on the right (circle + bold short title + one line). Two pictures (Jira, Confluence) side by side with numbers continuing from one to the other.
- **Traps**: a marker never covers the text it points at; crop before placing markers, then place by fractions so a resize keeps them right.

## Before / after code

- **Message**: the same task, today and with the change, in the audience's own language.
- **Layout**: two `C.code_block`s: "Aujourd'hui" light on the left, "Demain" dark on the right with the changed lines highlighted; an arrow between them; one sentence under each panel saying what changes. A third column can hold an error message the same way.
- **Traps**: code identical on both sides except what changes; lines shorter than the panel.

## Pyramid with side annotations

- **Message**: levels that build on each other, each with its own purpose.
- **Layout**: `C.pyramid` on the left half (foundation at the bottom, darkest), notes on the right aligned with each level (bold title in primary + one line), joined by thin leader lines; a small source caption at the bottom right.
- **Traps**: 3-5 levels; labels inside levels short enough for the narrowest (top) level.
