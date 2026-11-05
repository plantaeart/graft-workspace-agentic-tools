# python-pptx recipes

Common imports:

```python
import copy
from pptx import Presentation
from pptx.util import Cm, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR, MSO_SHAPE_TYPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.oxml.ns import qn
```

## Replace text keeping the style

```python
def set_text(paragraph, text):
    runs = paragraph.runs
    runs[0].text = text
    for r in runs[1:]:
        r._r.getparent().remove(r._r)
```

## Add a paragraph styled like the last one

```python
last = shape.text_frame.paragraphs[-1]._p
last.addnext(copy.deepcopy(last))
set_text(shape.text_frame.paragraphs[-1], "New bullet")
```

## Several styles in one paragraph

```python
p = tf.paragraphs[0]
for text, bold, color in [("Label: ", True, "2E86C1"), ("value", False, "1F2A37")]:
    r = p.add_run()
    r.text = text
    r.font.bold, r.font.size = bold, Pt(12)
    r.font.color.rgb = RGBColor.from_string(color)
```

## Plain styled box (no theme shadow / accent)

```python
s = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Cm(2), Cm(4), Cm(8), Cm(3))
s.adjustments[0] = 0.08
s.shadow.inherit = False
s.fill.solid()
s.fill.fore_color.rgb = RGBColor.from_string("F4F7FA")
s.line.color.rgb = RGBColor.from_string("C8CDD3")
s.line.width = Pt(1)
tf = s.text_frame
tf.word_wrap = True
tf.vertical_anchor = MSO_ANCHOR.MIDDLE
tf.margin_left = tf.margin_right = Cm(0.3)
```

## Arrow (connector with head)

```python
c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, x1, y1, x2, y2)
c.line.width = Pt(1.5)
ln = c.line._get_or_add_ln()
ln.append(ln.makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"}))
```

## Smooth curve

```python
import math

pts = [(int(x0 + t / 40 * (x1 - x0)), int(y0 - h / (1 + math.exp(-9 * (t / 40 - 0.5))))) for t in range(41)]
fb = slide.shapes.build_freeform(*pts[0], scale=1.0)
fb.add_line_segments(pts[1:], close=False)
curve = fb.convert_to_shape()
curve.fill.background()
```

## Move, insert, delete slides

```python
def move_slide(prs, slide, index):
    lst = prs.slides._sldIdLst
    el = next(e for e in lst if e.id == slide.slide_id)
    lst.remove(el)
    lst.insert(index, el)


def delete_slide(prs, slide):
    lst = prs.slides._sldIdLst
    el = next(e for e in lst if e.id == slide.slide_id)
    prs.part.drop_rel(el.rId)
    lst.remove(el)


new = prs.slides.add_slide(prs.slide_layouts[5])  # appended
move_slide(prs, new, 3)  # now 4th
```

Insert several slides from the **end** towards the start, so indexes of the original list still match.

## Internal link and its page reference

```python
button.click_action.target_slide = target_slide  # follows the slide if it moves
# the visible "p. 12" text does not: rewrite it after the final order is known
n = list(prs.slides).index(target_slide) + 1
```

## Table without the built-in style

```python
tbl = slide.shapes.add_table(4, 3, x, y, w, h).table
tblPr = tbl._tbl.tblPr
tblPr.set("firstRow", "0")
tblPr.set("bandRow", "0")
sid = tblPr.find(qn("a:tableStyleId"))
if sid is not None:
    tblPr.remove(sid)
```

## Cell borders and vertical text

```python
def borders(cell, color="C8CDD3", w=9525):
    tcPr = cell._tc.get_or_add_tcPr()
    for i, tag in enumerate(("lnL", "lnR", "lnT", "lnB")):
        ln = tcPr.makeelement(qn(f"a:{tag}"), {"w": str(w)})
        fill = ln.makeelement(qn("a:solidFill"), {})
        fill.append(fill.makeelement(qn("a:srgbClr"), {"val": color}))
        ln.append(fill)
        tcPr.insert(i, ln)  # borders before the cell fill


cell.merge(tbl.cell(3, 0))
cell._tc.get_or_add_tcPr().set("vert", "vert270")
```

## Native bar chart, coloured bars, labels

```python
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION

data = CategoryChartData()
data.categories = ["Lot 1", "Lot 2", "Lot 3"]
data.add_series("Écrans", (42, 58, 121))
chart = slide.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, x, y, w, h, data).chart
chart.has_legend = False
plot = chart.plots[0]
plot.vary_by_categories = False
plot.series[0].points[2].format.fill.solid()
plot.series[0].points[2].format.fill.fore_color.rgb = RGBColor.from_string("2E86C1")
plot.has_data_labels = True
plot.data_labels.number_format, plot.data_labels.number_format_is_linked = "#,##0", False
plot.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
chart.category_axis.reverse_order = True  # horizontal bars read top-down
chart.value_axis.visible = False
```

## Read every text of a deck

```python
def walk(shapes):
    for sh in shapes:
        if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from walk(sh.shapes)
        else:
            yield sh


for i, slide in enumerate(prs.slides, 1):
    for sh in walk(slide.shapes):
        if sh.has_text_frame and sh.text_frame.text.strip():
            print(i, sh.name, sh.text_frame.text)
        if getattr(sh, "has_table", False) and sh.has_table:
            for row in sh.table.rows:
                print(i, [c.text for c in row.cells])
```

## Speaker notes

```python
slide.notes_slide.notes_text_frame.text = "Points to say..."  # creates the notes slide if missing
```
