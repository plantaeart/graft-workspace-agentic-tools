---
name: python-pptx
description: Reference for the python-pptx library (1.0.x) - object model, units, text, shapes, tables, charts, slides, links - plus its limits and the raw-XML (lxml) workarounds. Use when writing or debugging Python that reads or modifies .pptx files.
---

# python-pptx

Version in this repo: **1.0.2** (from the Nix flake). Docs: https://python-pptx.readthedocs.io. Ready-made helpers built on it: `../pptx/scripts/pptx_kit.py`. Copy-paste snippets: [references/recipes.md](references/recipes.md).

## Object model

```
Presentation
 ├─ slide_width / slide_height            EMU
 ├─ slide_masters[i] → slide_layouts[j]   layouts carry placeholders (title, body, ...)
 └─ slides[k]
     ├─ slide_layout
     ├─ shapes            Shape | Picture | GraphicFrame (table, chart) | GroupShape | Connector
     │   └─ text_frame → paragraphs[] → runs[]   (formatting lives on runs)
     ├─ placeholders      shapes inherited from the layout, by idx
     └─ notes_slide.notes_text_frame
```

- **Units are EMU**: 914 400 per inch, 360 000 per cm, 12 700 per point. Use `Cm()`, `Inches()`, `Pt()`, `Emu()`; all are ints.
- Colours: `RGBColor.from_string("1F3A5F")` (no `#`). Theme colours: `font.color.theme_color = MSO_THEME_COLOR.ACCENT_1`.
- Every object exposes its XML element (`shape._element`, `run._r`, `paragraph._p`, `cell._tc`, `slide._element`): use it when the API stops (see Limits).

## Text without losing formatting

- `text_frame.text = "..."` and `shape.text = "..."` **collapse all paragraphs and runs into one unstyled run**. Fine for a fresh shape, destructive on an existing one.
- To keep style: set `paragraph.runs[0].text` and delete the other runs; clone a paragraph (`copy.deepcopy(p._p)` + `addnext`) to add one with identical bullets/spacing.
- A run inherits size/colour/font from paragraph → shape list style → layout → master. Reading `run.font.size` returns `None` when inherited: not "unset", just not local.
- An **empty paragraph** still takes the default size (often 18 pt): set `paragraph.font.size` on blank lines used as spacers, or use `space_after`.
- Searching text: real decks contain U+00A0 and U+202F (no-break spaces in French numbers "1 100 €"). Normalise before comparing.
- Text with leading/trailing spaces is preserved by python-pptx (it sets `xml:space` itself).
- `text_frame.word_wrap = True`, `auto_size = MSO_AUTO_SIZE.NONE` to keep box size fixed; `margin_left/top/right/bottom` are the insets.

## Shapes

- `slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h)`; `shape.adjustments[0]` = corner radius / chevron depth (0-1).
- Autoshapes get the theme's default style (shadow, accent fill, white text): set `fill.solid()`, `line`, `shadow.inherit = False` explicitly.
- **Chevron / pentagon text area is narrower than the shape**: use zero insets and check wrapping in the render.
- Connectors: `add_connector(MSO_CONNECTOR.STRAIGHT, x1, y1, x2, y2)`; arrowheads have no API (raw XML `a:tailEnd`, see recipes).
- Freeforms: `build_freeform(x, y, scale=1.0)` + `add_line_segments(points, close=False)` for curves/polylines.
- Groups: `shape.shape_type == MSO_SHAPE_TYPE.GROUP`, children in `shape.shapes`; recurse when searching.
- Z-order = order in `slide.shapes._spTree`; move an element to change stacking.

## Tables

- `add_table(rows, cols, x, y, w, h).table`; set `columns[j].width`, `rows[i].height`.
- New tables get a built-in table style (banded, coloured header). Remove `a:tableStyleId` and set `tblPr` `firstRow`/`bandRow` to `"0"` to style cells yourself.
- `cell.merge(other)`; then `is_merge_origin` / `is_spanned`. Write only into the origin cell.
- **No API for cell borders or vertical text**: raw XML (`a:lnL/R/T/B` must be the first children of `a:tcPr`, before the fill; `tcPr.set("vert", "vert270")`).

## Charts

- `CategoryChartData()` + `add_series(name, values)`; `add_chart(XL_CHART_TYPE.BAR_CLUSTERED, x, y, w, h, data).chart`.
- Charts are native and editable in PowerPoint ("Edit data" opens the embedded workbook written by python-pptx).
- Per-bar colours: `plot.vary_by_categories = False`, then `series.points[i].format.fill`.
- Horizontal bar charts draw categories bottom-up: `category_axis.reverse_order = True` to read top-down.
- Data labels: `plot.has_data_labels`, `data_labels.number_format`, `number_format_is_linked = False`, `position`.
- Update an existing chart's data: `chart.replace_data(new_chart_data)` (keeps formatting).

## Slides

- `prs.slides.add_slide(layout)` always appends; **reorder** by moving the `p:sldId` element in `prs.slides._sldIdLst`.
- **No duplicate API.** Copy the shape tree and re-create relationships (images, links); charts/OLE/SmartArt parts would be shared, so rebuild those instead (`kit.duplicate_slide` refuses them).
- **Delete**: `prs.part.drop_rel(sldId.rId)` then remove the `sldId` element.
- Placeholders: `slide.placeholders[idx]`; their position comes from the layout unless you set `left/top/width/height`.
- Changing `slide_width/height` does **not** move anything: master and layout shapes stay where they were (rescale them, see `pptx_new.resize`).
- Internal links: `shape.click_action.target_slide = other_slide` (survives reordering). Copying a shape that has a link copies an `r:id` that belongs to the source slide: strip `a:hlinkClick` before re-linking.

## Limits → workaround

| Not supported | Workaround |
|---|---|
| `.potx` templates | rewrite the content type in `[Content_Types].xml` (`pptx_new.potx_to_pptx`) |
| `.ppt` (binary) | convert first: `soffice --headless --convert-to pptx file.ppt` |
| Duplicate / delete / reorder slides | XML on `_sldIdLst` + relationships (kit) |
| Arrowheads, dash styles on connectors | `a:tailEnd`; `line.dash_style` works |
| Table borders, vertical cell text | `a:tcPr` children / attributes |
| SVG / EMF pictures | `add_picture` raises: rasterise to PNG first, or reuse a slide that already has the image |
| Animations, transitions, SmartArt editing | not supported: keep existing ones untouched, do not try to edit |
| Rendering / measuring text | none: render to PNG and look (`.agents/shared/render.sh`, via `just render`) |

## Raw XML safely

- Use `lxml` on the live element (`shape._element`), create children with `el.makeelement(qn("a:tag"), attrs)`, insert at the schema position (order matters in OOXML: a misplaced child makes PowerPoint "repair" the file).
- `from pptx.oxml.ns import qn`; prefixes: `a:` DrawingML, `p:` PresentationML, `r:` relationships, `c:` charts.
- Never round-trip parts through `xml.etree.ElementTree`: it rewrites namespace prefixes and corrupts the package.
- After raw edits, open the result in PowerPoint (render) - python-pptx re-opening a file proves nothing about PowerPoint accepting it.
