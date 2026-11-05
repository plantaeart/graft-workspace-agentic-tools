---
name: python-docx
description: Reference for the python-docx library (1.2.x) - object model, units, styles vs direct formatting, runs, tables, sections, headers/footers, images, comments, fields/TOC/bookmarks - plus its limits and the raw-XML (lxml) workarounds. Use when writing or debugging Python that reads or modifies .docx files.
---

# python-docx

Version in this repo: **1.2.0** (from the Nix flake). Docs: https://python-docx.readthedocs.io. Ready-made helpers built on it: `../docx/scripts/docx_kit.py`. Copy-paste snippets: [references/recipes.md](references/recipes.md).

## Object model

```
Document                                   doc.element = w:document, doc.element.body = w:body
 ├─ paragraphs[] / tables[]                BODY-LEVEL only: not those inside content controls, text boxes, table cells
 │   Paragraph → runs[] (+ hyperlinks[])   formatting lives on runs; paragraph.style carries the rest
 │   Table → rows[] → cells[] → paragraphs[] / tables[]   (cell = _Cell, a container like the body)
 ├─ sections[] → header / footer / first_page_* / even_page_*   page size, margins, orientation
 ├─ styles   paragraph, character, table, numbering styles (by name: "Heading 1", "List Bullet", "Table Grid")
 ├─ inline_shapes[]                        pictures embedded in text
 ├─ comments / add_comment(runs, text, author, initials)
 ├─ settings, core_properties              odd/even headers, title/author
 └─ iter_inner_content()                   paragraphs and tables in document order
```

- **Units are EMU**: 914 400 per inch, 360 000 per cm, 12 700 per point, 635 per twip (the unit stored in XML for sizes and spacing). Use `Cm()`, `Pt()`, `Inches()`, `Twips()`; all return ints. Page size stored in twips rounds: 21 cm comes back as 7 560 310 EMU.
- Colours: `RGBColor.from_string("1F3A5F")` (no `#`); theme colours `font.color.theme_color = MSO_THEME_COLOR.ACCENT_1`.
- Every object exposes its XML element (`paragraph._p`, `run._r`, `cell._tc`, `table._tbl`, `doc.element`): use it when the API stops (see Limits). Elements support xpath with the `w:` prefix (`p._p.xpath("./w:pPr/w:numPr")`); other prefixes (`wp:`, `a:`, `r:`, `mc:`) need lxml's `namespaces=` argument (`docx_kit.xp` has them).

## Styles vs direct formatting

- A paragraph's look = its **style** (paragraph style, with its based-on chain and docDefaults) + **direct formatting** on the paragraph (`paragraph_format`) + direct formatting on runs (`run.font`). Reading `run.font.size` returns `None` when inherited: not "unset", just not local. Read the effective value through `style.font` and `style.base_style`.
- Change a look **once, on the style**: `doc.styles["Heading 1"].font.color.rgb = ...`, `.paragraph_format.space_before = Pt(18)`. Direct formatting on many paragraphs is how documents become inconsistent.
- Styles are looked up by **name**: built-in ones are normalised ("heading 1" in XML is `"Heading 1"` in python-docx). `paragraph.style = "Heading 2"` raises `KeyError` when the document has no such style (templates may lack `List Bullet`, `Caption`...). `doc.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)` creates one; set `base_style` and `next_paragraph_style`.
- List bullets/numbers come from list styles (`List Bullet`, `List Number`, level 2/3 variants) whose numbering definition lives in `numbering.xml`; there is no API to create numbering or restart it (recipe: restart numbering).
- Table styles: `table.style = "Table Grid"`; the default template has the Light/Medium/Dark grids and shadings. A style's header/banding formatting applies according to `w:tblLook` (`firstRow`, `bandRow`...).

## Text without losing formatting

- `paragraph.text = "..."` and `cell.text = "..."` **clear everything** (runs, hyperlinks, bookmarks, fields, comment anchors) and write one unformatted run (verified). Fine for a fresh paragraph, destructive on an existing one.
- To keep style: set `paragraph.runs[0].text` and remove the other runs; to change a few words, edit the run that holds them; when a phrase spans runs (Word splits runs at every format, spell-check and edit-session boundary) merge into the first run (`docx_kit.replace` does this and refuses to cross fields or images).
- `paragraph.runs` returns only **direct** `w:r` children: runs inside a hyperlink, smart tag or inline content control are missing, while `paragraph.text` includes hyperlink text. Field results sit in ordinary runs between `fldChar` runs; the instruction is in `w:instrText`, which `run.text` does not return.
- `run.text` maps `\t` to `w:tab` and `\n` to `w:br`; reading it returns them back. Page and column breaks read as `""`.
- Searching: real documents contain U+00A0 and U+202F (no-break spaces in French numbers). Normalise before comparing.
- Clone a paragraph with `copy.deepcopy(p._p)` + `addnext`; then strip what must stay unique (bookmarks, comment anchors, `w14:paraId`) and any `w:sectPr` inside `pPr`.
- An empty paragraph carries its formatting in the paragraph mark (`pPr/rPr`); a run added to it does not inherit that.

## Tables

- `doc.add_table(rows, cols)` appends at the **end** of the body; move `table._tbl` with `addnext`. Columns share the text width; set `cell.width` per cell (Word honours cell widths, not column widths) and `table.autofit = False` for fixed layouts.
- `row.cells` repeats a merged cell once per grid column: dedupe by `cell._tc` or iterate `row._tr.tc_lst`. `cell.merge(other)` merges the rectangle and concatenates the paragraphs; horizontal spans are `gridSpan`, vertical ones `vMerge` (`restart` on the first, empty on the rest): deleting a row inside a vertical merge corrupts it.
- Header row: `trPr/w:tblHeader` repeats it on each page. `w:cantSplit` keeps a row on one page.
- **No API for cell borders, shading, margins, text direction**: raw XML in `w:tcPr` (order matters: `tcW, gridSpan, vMerge, tcBorders, shd, noWrap, tcMar, textDirection, tcFitText, vAlign, hideMark`; use `tcPr.insert_element_before(el, *later_tags)`).
- Two tables with no paragraph between them are one table in Word.
- A cell must end with a paragraph; a nested table needs a paragraph after it.

## Sections, headers, footers

- `doc.add_section(WD_SECTION.NEW_PAGE)` appends a section break **at the end**; the new section copies the previous one's page setup. Orientation needs `orientation` **and** swapped `page_width`/`page_height`.
- A section's properties are in the `w:sectPr` of its **last paragraph** (the final section's in `w:body`): the paragraph holding it must not be deleted.
- `section.header` / `.footer` are "linked to previous" until you touch `is_linked_to_previous = False` or edit them: reading `.paragraphs` on a linked header returns the **previous section's** content, and editing it edits both. `different_first_page_header_footer = True` activates `first_page_*`; even pages need `doc.settings.odd_and_even_pages_header_footer = True`.
- Page numbers are fields (`PAGE`, `NUMPAGES`): no API, see recipes. The Header/Footer styles carry tab stops sized for the template's page: re-set them when the page size changes (`docx_kit.set_footer_tabs`).

## Images

- `doc.add_picture(path, width=Cm(12))` and `run.add_picture(...)` embed PNG/JPEG/GIF/BMP/TIFF **inline**; giving only the width keeps the aspect ratio. Without a width the picture uses its native size and can exceed the page.
- Alt text has no API: `inline.docPr.set("descr", "...")` (`docx_kit.add_image` does it).
- No API for floating (anchored) pictures, text wrapping, cropping, SVG/EMF: raw XML or leave the existing ones untouched.

## Comments, footnotes, fields

- **Comments (new in 1.2)**: `doc.add_comment(runs, text="", author="", initials="")` anchors a comment on a run or a first/last run pair and returns a `Comment` (`comment_id`, `author`, `initials`, `timestamp`, `text`, `paragraphs`, `add_paragraph`). `doc.comments` iterates, `doc.comments.get(id)`. No delete, no replies, no resolve.
- **Footnotes/endnotes: no API in 1.2.0.** The part exists in the package (`/word/footnotes.xml`) as an opaque `Part` with `.blob`; read it with lxml, edit by rewriting the blob only if you must.
- **Fields have no API**: complex fields are `fldChar begin` / `instrText` / `fldChar separate` / result runs / `fldChar end`; `w:fldSimple` is the one-element form. python-docx never recomputes a field: cached results stay stale until Word updates them (`docx_kit.refresh_fields`). `w:updateFields` in settings makes Word ask on open: avoid.
- **TOC** is a field whose result is paragraphs in `TOC N` styles; `\o "1-3"` picks heading levels, `\u` outline levels, `\h` links. Page numbers exist only after Word lays the document out.
- **Bookmarks**: `w:bookmarkStart w:id w:name` ... `w:bookmarkEnd w:id`; names ≤ 40 chars, letters/digits/underscore, start with a letter (underscore-prefixed names are hidden). `REF name \h` shows the bookmarked text, `PAGEREF name` its page.
- **Content controls** (`w:sdt`): inline or block; `w:sdtPr` holds `alias` (title), `tag`, type (`w:text`, `w:dropDownList`, `w14:checkbox`, `w:date`...), `showingPlcHdr` while the placeholder text is displayed; `w:dataBinding` ties it to a custom XML part (Word restores the bound value on open).

## Limits → workaround

| Not supported | Workaround |
|---|---|
| `.dotx` templates | rewrite the content type in `[Content_Types].xml` (`docx_kit.dotx_to_docx`, `save_doc`) |
| `.doc` (binary), `.docm` | convert first in Word (`.doc`→`.docx`); macros are out of scope |
| Tracked changes | detect only: `w:ins`, `w:del`, `w:moveFrom/To`, `*PrChange`; accept/reject in Word |
| Fields, TOC, cross-references | XML builders in docx_kit; refresh through Word COM |
| Numbering restart, multilevel lists | `numbering.xml` `w:num` + `lvlOverride/startOverride` (recipe) |
| Cell borders / shading, table width and alignment details | `w:tcPr` / `w:tblPr` children |
| Floating pictures, text boxes, shapes, charts, SmartArt, equations | keep untouched; text boxes are `w:txbxContent` paragraphs |
| Footnotes, endnotes | lxml on the part blob (read); not editable by the kit |
| Page count, pagination, text measuring | none: render and look (`.agents/shared/render.sh`, via `just render`) |
| Reading/editing nested content in `w:sdt`, text boxes | `docx_kit.paragraphs(doc, tables=True)`, or xpath on `doc.element.body` |

## Raw XML safely

- Use lxml on the live element (`p._p`), create children with `docx.oxml.OxmlElement("w:tag")` + `el.set(qn("w:val"), ...)`, and insert at the schema position (order matters in OOXML: a misplaced child makes Word "repair" the file or silently ignore it). `BaseOxmlElement.insert_element_before(el, *successor_tags)` places it correctly when you know what may follow.
- `from docx.oxml.ns import qn, nsdecls`; `from docx.oxml import parse_xml` for literal snippets (`parse_xml(f'<w:shd {nsdecls("w")} w:fill="D9E2F3"/>')`). Prefixes: `w:` WordprocessingML, `r:` relationships, `wp:`/`a:`/`pic:` drawing, `w14:` Word 2010 extensions, `mc:` markup compatibility.
- Never round-trip parts through `xml.etree.ElementTree`: it rewrites namespace prefixes and corrupts the package.
- Text boxes and shapes appear twice (`mc:Choice` and `mc:Fallback`): select with `not(ancestor::mc:Fallback)` or you edit and count everything twice.
- After raw edits, open the result in Word (render): python-docx re-opening a file proves nothing about Word accepting it.
