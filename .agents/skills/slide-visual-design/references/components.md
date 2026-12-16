# Slide components

Ready-made graphical blocks for `.pptx` and `.odp`, in `.agents/shared/slide_components/` (one file per component). They draw with the primitives both kits share, so the same call works with `pptx_kit` and `odp_kit`. See them all, drawn: `just gallery` (pptx) or `just gallery odp`, then open `work/gallery-<fmt>/gallery/render/sheet-*.png`.

**Use a component before drawing by hand.** Each one already handles what the render review kept catching: headers flush with their card, labels sized so no word is split, legends that draw each code, values that stay readable on thin bars.

## Setup in build.py

```python
sys.path.insert(0, str(HERE.parents[2] / ".agents/shared"))
import pptx_kit  # or odp_kit; `from pptx_kit import *` can stay for the primitives
from slide_components import bind

C = bind(pptx_kit)  # C.card(...), C.flow(...); C.k = the kit with unit helpers; C.measure
```

Positions and sizes are in the kit's units, like the rest of the script (`cm(…)`). Colours are palette keys (`"primary"`, `"success"`…) or hex. Text runs inside components get hex colours from the palette, so they follow `use_theme("theme.json")`.

## Catalogue

| Component | Message it carries | Call |
|---|---|---|
| card | a titled block of content | `card(slide, x, y, w, h, title, body=(), color="primary", tag=None)` → body area |
| tile | one idea + its mini-diagram, in a grid | `tile(slide, x, y, w, h, n, title, caption=None, color="secondary")` → drawing area |
| flow | a sequence, each arrow an action | `flow(slide, x, y, w, h, steps, labels=())`, step `(title, body, fill)` |
| lanes | workflows step by step, where the tool helps | `lanes(slide, x, y, w, rows)`, row `(title, [step or None, ...])`, step `(label, "agent"\|"plain"\|"later"[, cap])` → y under the rows |
| layers | an architecture or an analogy with one | `layers(slide, x, y, w, h, layers, links=())`, layer `(name, sub, color, chips[, tag])` |
| legend | what each visual code means | `legend(slide, x, y, items)`, item `(label, fill, line[, "dash"\|"pill"])` → x after the last item |
| status | done / blocked / to check / later | `status(slide, cx, cy, d, kind="ok"\|"ko"\|"warn"\|"todo")` |
| padlock | a prerequisite not available yet | `padlock(slide, cx, cy, d, fill="warning", ink="primary")` |
| kpi_tile | a key figure | `kpi_tile(slide, x, y, w, h, value, label, sub=None, color="primary")` |
| fraction | a formula | `fraction(slide, x, y, w, num, den, lhs=None, size=12)` → height |
| stacked_bar | parts of a total, compared on one scale | `stacked_bar(slide, x, y, w, h, segments, max_value)`, segment `(value, color)` → bar end x |
| pyramid | levels from foundation to goal | `pyramid(slide, x, y, w, h, levels, notes=())`, level `(label, color)`, note `(title, body)` |
| callouts | numbered markers on a screenshot | `callouts(slide, x, y, w, h, points)`, point `(fx, fy[, label])` in fractions of the picture |
| code_block | code or commands, today vs target | `code_block(slide, x, y, w, h, lines, title=None, dark=True, highlight=())` |

## Traps each component handles, and those it leaves to you

- **card**: square corners on purpose (a rounded outline leaves the header corners sticking out). Body text longer than the card overflows: give fewer, shorter lines, or draw in the returned body area.
- **tile**: keep the mini-diagram to 3-6 elements with 1-2 word labels; a sentence inside a tile means the idea needs its own slide.
- **flow**: arrow labels are verbs ("génère", "déposer"); one size for every title, so a long title shrinks them all: shorten it rather than accept 9 pt.
- **lanes**: the same step sits in the same column in every row; use `None` to leave a gap. The capability goes *inside* the card as a band. Put a `legend()` right under the returned y.
- **layers**: tags state a property of the whole layer ("interchangeable"), chips name its parts (one or two words).
- **legend**: one line, every sample drawn exactly like the slide draws the code. Never a coloured word alone ("Vert : …").
- **status**: always next to a label; keep one meaning per colour for the whole deck; avoid red on slides meant to reassure.
- **kpi_tile**: the value is fitted to the tile; numbers must be real (or labelled "hypothèse" / "cible" in `sub`).
- **stacked_bar**: give every bar of a comparison the same `max_value`. Drawn shapes: for data the audience may reuse, use the kit's native `bar_chart`.
- **callouts**: place markers beside what they designate, never on the text they explain; repeat the numbers in a list next to the picture.
- **code_block**: lines are not wrapped by meaning: keep them shorter than the panel (the lint flags a word that cannot fit).

## Text measurement

`C.measure` (or `C.k.fit` / `C.k.width` in kit units) estimates text from Calibri metrics, within ±3 % of PowerPoint on the calibration deck:

- `C.k.fit(text, w, h, max_size, min_size=7, bold=False)`: the largest size that fits a box without splitting a word. Use it for any label in a narrow shape.
- `C.k.width(text, size, bold=False)`: width of one line, to size a pill or a column.
- `C.measure.wrap(text, size, width_cm)` → `(lines, widest_word_cm)`.

## The lint

`just check` and `just loop` run `.agents/shared/slide_lint.py` after the page-reference check, on `.pptx` and `.odp`:

| Level | Rule | Meaning |
|---|---|---|
| error | word-split | a word is wider than its box: the renderer cuts it |
| error | overflow | the text spills out of its box and runs into other text, or off the slide (alone: warning) |
| warn | title-wrap | a title placeholder takes two lines and covers the subtitle |
| warn | overlap | the text of two shapes overlaps |
| warn | off-slide | a shape leaves the slide |

Errors make the check exit 1. It does not replace looking at the render: it does not see pictures, colours, alignment or meaning. `pptx_check.py deck.pptx --no-lint` skips it.

## Adding a component

A component is worth adding when the same drawing appears in two decks, or when a render review found a trap that a helper can prevent.

1. **Create `.agents/shared/slide_components/<name>.py`**, one component per file, the file named after the function (the registry refuses anything else):

   ```python
   from . import component, example


   @component
   def ribbon(k, slide, x, y, w, h, label, color="accent"):
       """First sentence: the message this component carries (shown in the gallery). Then the traps it handles
       and what the caller must still watch. Returns what a caller needs next (a rect, an end x...)."""
       size = k.fit(label, w - k.c(0.4), h, 14, 8, bold=True)
       k.box(slide, x, y, w, h, [[(label, size, True, None, "c")]], fill=color, line=None, radius=0.5)


   @example("ribbon")
   def _(C, s, x, y, w, h):
       C.ribbon(s, x, y, w * 0.5, C.k.c(0.9), "Un exemple réaliste, court")
   ```

2. **Draw only with the shared primitives** through `k`: `k.box`, `k.text`, `k.pill`, `k.circle`, `k.arrow`, `k.poly`, `k.curve`. Sizes in kit units via `k.c(cm)`, line widths via `k.pt(pt)`, box shapes by name (`shape="rect"|"round"|"oval"|"chevron"|"pentagon"`), run colours via `k.hex("primary")` (pptx needs hex in runs), pale zones via `k.tint(color, 0.85)`, paragraph lists via `k.paras(...)`. Size text with `k.fit` wherever a label can be long. A format-specific call (python-pptx or ODF XML) breaks the other format: add the primitive to both kits first.
3. **Write the example** with realistic content (French labels of the length a real deck uses), inside the area it receives.
4. **Document it** in the catalogue above (the row with its `` `name(...)` `` call) and in its traps list; add a pattern to [visual-patterns.md](visual-patterns.md) when it carries a new kind of message.
5. **Check**: `just test` (every example is drawn on pptx and odp and must pass the lint; the catalogue must mention it), then `just gallery` and `just gallery odp` and look at its slide in both renders.
