---
name: document-design
description: What makes a Word document readable and maintainable - heading hierarchy and numbering, styles instead of manual formatting, table conventions, captions and cross-references, lists, page layout, honest data, pre-delivery checklist. Use when planning, writing, extending or reviewing a report, letter, contract or any .docx or .odt.
---

# Documents people can navigate and update

A reader scans first: headings, tables, figures. The author later edits: styles and fields must still work. Plan the structure, then build it with the document's own styles.

## 1. Structure and headings

- One title, then Heading 1 > 2 > 3 with **no level skipped** (`docx_check` warns). A heading names its content ("Q3 revenue grew 12 %") rather than the topic where the document argues something; at most 3 levels for most documents.
- Every section starts with what the reader needs (conclusion, purpose), then detail. One idea per paragraph; paragraphs of 3-6 lines.
- Numbered headings (1, 1.1) come from the style's multilevel list, never typed. If the document numbers headings, new ones use the same heading styles so numbers follow; if it does not, do not add numbers.
- **Extending an existing document**: read the outline, find where the content belongs, copy the neighbours' style, wording level and conventions (capitalisation, "we"/impersonal, units, date format, number formatting incl. no-break spaces).

## 2. Styles, not manual formatting

- Look = paragraph style (Normal, Heading n, List Bullet, Caption, Quote, Table text...) plus character style for emphasis. No per-paragraph fonts, sizes, colours, blank lines for spacing or tab/space alignment: spacing is style-defined (`space_before/after`), page breaks via `page_break_before` on the style or a section.
- A look change is made once on the style (`doc.styles[...]`), so every paragraph follows. If no style fits, create one named for its role ("Callout"), not its look ("Blue italic").
- Direct formatting only for a one-off exception (a highlighted word); colours come from the document's palette (`theme.json` roles), at most one accent.
- Fonts: one family for body, one for headings at most; body 10-12 pt, line spacing 1.1-1.3, left-aligned (justify only when the document already does).

## 3. Tables

- A table is for comparing values, not for layout. Header row distinct (bold or fill) and **repeated across pages** (`tblHeader`); rows not split across pages (`cantSplit`).
- Numbers right-aligned with the same decimals and the unit in the header ("Revenue (k€)"); text left-aligned; totals row visibly different and last. Use the document's existing table style; light horizontal rules beat full grids.
- Keep tables narrower than the text width, set column widths so nothing wraps awkwardly; never split one logical table into two or merge cells inside data.
- Always a paragraph between two tables and after a table at the end of a cell/section.
- A table is introduced in the text and has a caption when the document captions its tables.

## 4. Captions, figures, cross-references

- Captions use the Caption style and a SEQ field: "Table 3: ..." **above** tables, "Figure 2: ..." **below** figures. Never type the number.
- Refer to a table or section with a REF/PAGEREF field to a bookmark ("see Table 3"), never a typed number or "see above": numbers change when content moves. Refresh fields after any structural edit.
- Figures: one message each, alt text always, resolution ≥ 200 dpi, width within the margins, palette from the document. Native charts cannot be made here: use a PNG made from the data and label it.
- A table of contents is a TOC field over the heading styles (levels 1-3), updated at the end; list of tables/figures only when the document has captions throughout.

## 5. Lists

- Real list styles (List Bullet / List Number), never typed "-" or "1.". Parallel wording, same punctuation, 2-7 items; more means a table or subheadings.
- Numbers restart per list (numbering override), nesting at most 2 levels.
- Steps in order: numbered; unordered options: bullets.

## 6. Page layout

- Page size and margins per the document (A4 in Europe, Letter in the US), body width 15-17 cm on A4 for readable lines. Margins consistent across sections; landscape only for wide tables, in its own section with matching header/footer.
- Header/footer: document short title, date/version, page "x of y" fields; first-page header off for covers. Headers linked to previous unless the section needs another.
- Page breaks: before a major section only if the document already does (via style), never empty paragraphs; headings keep with next; no heading or caption stranded at a page bottom, no one-line widow.
- A cover/title block and the TOC come first; appendices after, with their own heading style or numbering.

## 7. Honest data

- Figures, names, dates and quotes come from the user or a source; never from memory. Quoting an xlsx: read its recalculated values in build.py, do not retype them.
- Mark illustrative content as such ("example", "illustrative") and keep placeholders out of the delivered file: `{{ }}`, TODO, Lorem, XXX, `[insert...]`.
- Units and periods stated; rounding consistent between text, tables and figures; totals reconcile.
- Contracts and legal text: change only what the user named; do not reword neighbouring clauses; with tracked changes in the source, stop (see **docx**).

## 8. Pre-delivery checklist

1. `just loop` clean: fields refreshed, no checker errors; warnings read and justified.
2. Looked at every changed page and its neighbours: no stranded headings, split rows, overflow, empty pages.
3. Outline reads as a story; heading levels continuous; TOC and cross-references match.
4. Only styles of the document used; fonts and spacing identical to untouched content.
5. Tables: repeated header, units, aligned numbers, captions numbered by field.
6. Numbers traceable to a source; illustrative parts labelled; no placeholders left.
7. Document properties (title, author) sensible; no stray comments or hidden text unless asked.
8. Hand-off lists changed sections, what is illustrative, and what was not verified.
