# python-docx 1.2.0 recipes

Each snippet was run against python-docx 1.2.0. They assume:

```python
import copy
from docx import Document
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor

doc = Document("source.docx")
```

Prefer `docx_kit` (`../../docx/scripts/docx_kit.py`) when it has the helper: find, replace, tables, images, bookmarks, fields, sdt, headers, `refresh_fields`.

## Styles

```python
h1 = doc.styles["Heading 1"]
h1.font.name, h1.font.size = "Calibri", Pt(20)
h1.font.color.rgb = RGBColor.from_string("1F3A5F")
h1.paragraph_format.space_before, h1.paragraph_format.space_after = Pt(18), Pt(6)
h1.paragraph_format.keep_with_next = True

body = doc.styles["Normal"]
body.paragraph_format.line_spacing = 1.15  # float = multiple; Pt() = exact

st = doc.styles.add_style("Note", WD_STYLE_TYPE.PARAGRAPH)  # KeyError-safe way to get a missing style
st.base_style = doc.styles["Normal"]
st.font.italic = True
st.paragraph_format.left_indent = Cm(1)

# East Asian / complex-script font names are separate attributes of w:rFonts
h1.element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")


# effective size: walk the based-on chain
def eff_size(style):
    while style is not None and style.font.size is None:
        style = style.base_style
    return style.font.size.pt if style is not None else None
```

## Paragraphs and runs

```python
# new paragraph after an existing one (add_paragraph only appends at the end)
def insert_after(par, text="", style=None):
    new = copy.deepcopy(par._p)
    for child in list(new):
        if child.tag != qn("w:pPr"):
            new.remove(child)
    par._p.addnext(new)
    from docx.text.paragraph import Paragraph

    p = Paragraph(new, par._parent)
    if text:
        p.add_run(text)
    if style:
        p.style = style
    return p


# move a paragraph (moving an lxml element detaches it from its old place)
target._p.addnext(par._p)

# delete (never one holding w:sectPr in pPr: it carries a section's page setup)
par._p.getparent().remove(par._p)

# run formatting (direct: use only where no style fits)
r = par.add_run("note")
r.bold = True
r.font.color.rgb = RGBColor(0xC0, 0, 0)

# breaks
par.add_run().add_break(WD_BREAK.PAGE)
par.paragraph_format.page_break_before = True  # better: Heading style with page_break_before

# keep a heading with its table / paragraph together
par.paragraph_format.keep_with_next = True
```

Change one word without losing formatting: edit `run.text` of the run holding it; phrases that span runs: `docx_kit.replace`.

## Lists

`List Bullet` / `List Number` (and `... 2`, `... 3`) exist in the default template only; check `doc.styles` names first.

```python
doc.add_paragraph("first", style="List Number")
```

Restart numbering at 1 for a new list (no API): add a `w:num` pointing at the same abstract list with a start override.

```python
def restart_numbering(par):
    numbering = doc.part.numbering_part.numbering_definitions._numbering
    ppr = par._p.pPr
    if ppr is not None and ppr.numPr is not None:
        num_id = ppr.numPr.numId.val
    else:  # numbering comes from the paragraph style or its base styles
        style = par.style
        while style.element.pPr is None or style.element.pPr.numPr is None:
            style = style.base_style
        num_id = style.element.pPr.numPr.numId.val
    abstract = numbering.num_having_numId(num_id).abstractNumId.val
    new = numbering.add_num(abstract)
    new.add_lvlOverride(ilvl=0).add_startOverride(1)
    par._p.get_or_add_pPr().get_or_add_numPr().get_or_add_numId().val = new.numId
    par._p.pPr.numPr.get_or_add_ilvl().val = 0
```

Apply it to the first paragraph of the new list and to the ones after it (same `numId`): copy `numPr` from the first.

## Tables

```python
t = doc.add_table(rows=1, cols=3)
t.style = "Table Grid"
t.autofit = False
for c, w in zip(t.rows[0].cells, (Cm(6), Cm(3), Cm(3))):
    c.width = w  # Word reads cell widths, not column widths
doc.paragraphs[4]._p.addnext(t._tbl)  # add_table appends at the end: move it
row = t.add_row()  # new empty row (copies the grid, not the format)

# repeat the header row on every page, keep a row on one page
tr_pr = t.rows[0]._tr.get_or_add_trPr()
tr_pr.append(OxmlElement("w:tblHeader"))
t.rows[1]._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))

# cell shading (tcPr child order: tcW, gridSpan, vMerge, tcBorders, shd, ...)
tc_pr = t.rows[0].cells[0]._tc.get_or_add_tcPr()
tc_pr.append(parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="D9E2F3"/>'))

# cell borders: bottom only
tc_pr.insert(
    len([c for c in tc_pr if c.tag in (qn("w:tcW"), qn("w:gridSpan"), qn("w:vMerge"))]),
    parse_xml(f'<w:tcBorders {nsdecls("w")}><w:bottom w:val="single" w:sz="8" w:color="1F3A5F"/></w:tcBorders>'),
)

# right-align numbers, vertical centre
cell = t.rows[0].cells[1]
cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT

cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER

# merge horizontally (concatenates the text of the merged cells)
a = t.rows[0].cells[0].merge(t.rows[0].cells[1])
```

## Sections, headers, footers

```python
sec = doc.sections[-1]
sec.page_width, sec.page_height = Cm(21), Cm(29.7)
sec.left_margin = sec.right_margin = Cm(2.5)

# landscape section in the middle: add_section appends at the END, so insert the content first
new = doc.add_section(WD_SECTION.NEW_PAGE)
new.orientation = WD_ORIENT.LANDSCAPE
new.page_width, new.page_height = new.page_height, new.page_width

sec.footer.is_linked_to_previous = False  # editing a linked footer edits the previous section's
sec.different_first_page_header_footer = True  # title page without header
sec.first_page_header.paragraphs[0].text = ""
```

Page number "Page X of Y" in the footer:

```python
def field(par, instr, cached="1"):
    def fld(kind):
        r = OxmlElement("w:r")
        f = OxmlElement("w:fldChar")
        f.set(qn("w:fldCharType"), kind)
        r.append(f)
        return r

    code = OxmlElement("w:r")
    it = OxmlElement("w:instrText")
    it.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    it.text = f" {instr} "
    code.append(it)
    res = OxmlElement("w:r")
    t = OxmlElement("w:t")
    t.text = cached
    res.append(t)
    par._p.extend([fld("begin"), code, fld("separate"), res, fld("end")])


fp = sec.footer.paragraphs[0]
fp.add_run("Page ")
field(fp, "PAGE")
fp.add_run(" of ")
field(fp, "NUMPAGES", "1")
```

(`docx_kit.add_field` is this function.) `w:fldSimple` is the compact form: `<w:fldSimple w:instr=" PAGE "><w:r><w:t>1</w:t></w:r></w:fldSimple>`.

## TOC, bookmarks, cross-references

```python
# TOC: the field is all you write; Word fills the entries (docx_kit.add_toc + refresh_fields)
field(par, 'TOC \\o "1-3" \\h \\z \\u', "Update the field to build the table of contents")

# bookmark around a paragraph's content (ids unique; names: letter first, [A-Za-z0-9_], max 40)
start = OxmlElement("w:bookmarkStart")
start.set(qn("w:id"), "10")
start.set(qn("w:name"), "sec_results")
end = OxmlElement("w:bookmarkEnd")
end.set(qn("w:id"), "10")
heading._p.insert(1 if heading._p.pPr is not None else 0, start)
heading._p.append(end)

field(other_par, "REF sec_results \\h", "Results")  # text of the bookmark, clickable
field(other_par, "PAGEREF sec_results \\h", "3")  # its page

# caption with automatic number: style Caption + SEQ field
cap = doc.add_paragraph("Table ", style="Caption")
field(cap, "SEQ Table \\* ARABIC", "1")
cap.add_run(": Sales by region")


# internal / external hyperlink
def hyperlink(par, text, url):
    rid = par.part.relate_to(
        url, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True
    )
    h = OxmlElement("w:hyperlink")
    h.set(qn("r:id"), rid)
    r = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    rs = OxmlElement("w:rStyle")
    rs.set(qn("w:val"), "Hyperlink")
    rpr.append(rs)
    r.append(rpr)
    t = OxmlElement("w:t")
    t.text = text
    r.append(t)
    h.append(r)
    par._p.append(h)
```

The `Hyperlink` character style is missing from the default template; `docx_kit.add_hyperlink` creates it. Read hyperlinks: `par.hyperlinks[i].url`, `.text`.

Fields hold stale cached results until Word updates them: `docx_kit.refresh_fields(path)`.

## Images

```python
pic = doc.add_picture("chart.png", width=Cm(14))  # appended; the picture's paragraph is doc.paragraphs[-1]
pic_par = doc.paragraphs[-1]
pic_par.alignment = WD_ALIGN_PARAGRAPH.CENTER
doc.inline_shapes[-1]._inline.docPr.set("descr", "Bar chart of sales by region")  # alt text
anchor._p.addnext(pic_par._p)  # move after another paragraph
```

## Comments (new in 1.2)

```python
c = doc.add_comment(par.runs[0], text="Check this figure", author="Claude", initials="C")
c.add_paragraph("Second paragraph of the comment")
doc.add_comment(runs=[par.runs[0], par.runs[-1]], text="Spans the paragraph", author="Claude")
for c in doc.comments:
    print(c.comment_id, c.author, c.timestamp, c.text)
```

No delete, no reply, no resolve.

## Footnotes (read only), properties, content controls

```python
part = next(p for p in doc.part.package.iter_parts() if str(p.partname) == "/word/footnotes.xml")
from lxml import etree

notes = etree.fromstring(part.blob).xpath(
    "//w:footnote[@w:id>0]/w:p//w:t/text()",
    namespaces={"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"},
)

doc.core_properties.title = "Quarterly report"
doc.core_properties.author = "Team"

# content controls inside the body (not seen by doc.paragraphs)
for sdt in doc.element.body.xpath(".//w:sdt"):
    tag = sdt.xpath("string(./w:sdtPr/w:tag/@w:val)")
    text = "".join(sdt.xpath(".//w:t/text()"))
```

## Templates

```python
doc = Document(
    "template.dotx"
)  # works for reading, but saving writes a .dotx content type: use docx_kit.open_doc / save_doc
# empty the body, keep styles/headers/footers and the final sectPr
body = doc.element.body
for el in list(body):
    if el.tag != qn("w:sectPr"):
        body.remove(el)
```
