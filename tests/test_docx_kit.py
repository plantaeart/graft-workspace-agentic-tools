import base64
import re
import subprocess
import zipfile
from typing import Any

import docx_kit as kit
import docx_new
import pytest
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from lxml import etree


def load() -> Any:
    """A new Document, typed loosely: these tests work on the XML."""
    return Document()


@pytest.fixture
def doc(tmp_path):
    path = docx_new.new_doc(tmp_path / "d.docx")
    return Document(str(path))


def runs_par(doc, *parts, style=None):
    """Paragraph made of (text, bold) runs."""
    p = doc.add_paragraph(style=style)
    for text, bold in parts:
        p.add_run(text).bold = bold
    return p


def sname(par):
    return par.style.name if par.style else None


def texts(par):
    return [(r.text, r.bold) for r in par.runs]


# ---------------------------------------------------------------- finding


def test_find_para_ignores_no_break_spaces_and_picks_nth(doc):
    runs_par(doc, ("Budget 1\u202f200 k€", None))
    runs_par(doc, ("Budget second", None))
    assert kit.find_para(doc, "Budget 1 200").text == "Budget 1\u202f200 k€"
    assert kit.find_para(doc, "Budget", nth=1).text == "Budget second"
    with pytest.raises(KeyError, match="Budget second"):
        kit.find_para(doc, "Budget 9")


def test_find_heading_filters_by_level_and_style(doc):
    doc.add_heading("Scope", 1)
    doc.add_heading("Scope details", 2)
    doc.add_paragraph("Scope is the body text")
    assert kit.find_heading(doc, "Scope").text == "Scope"
    assert kit.find_heading(doc, "Scope", level=2).text == "Scope details"
    with pytest.raises(KeyError):
        kit.find_heading(doc, "Scope is")


def test_paragraph_indexes_skip_tables_but_include_block_content_controls(doc):
    doc.add_paragraph("first")
    doc.add_table(1, 1).cell(0, 0).text = "in table"
    sdt = parse_xml(
        f"<w:sdt {nsdecls('w')}><w:sdtPr/><w:sdtContent><w:p><w:r><w:t>in sdt</w:t></w:r></w:p></w:sdtContent></w:sdt>"
    )
    doc.element.body.insert(len(doc.element.body) - 1, sdt)
    assert [kit.text_of(p) for p in kit.paragraphs(doc)] == ["first", "in sdt"]
    assert "in table" in [kit.text_of(p) for p in kit.paragraphs(doc, tables=True)]


# ---------------------------------------------------------------- run-level edits


def test_replace_across_runs_merges_into_first_affected_run(doc):
    p = runs_par(
        doc, ("The budget is ", None), ("1\u202f200", True), (" k€ for ", None), ("2024", True), (" only", None)
    )
    assert kit.replace(p, "1 200 k€ for 2024", "1 500 k€ for 2025") == 1
    assert texts(p) == [("The budget is ", None), ("1 500 k€ for 2025", True), (" only", None)]


def test_replace_inside_one_run_and_every_occurrence(doc):
    p = runs_par(doc, ("a-b-", True), ("c-d", None))
    assert kit.replace(p, "-", "+") == 3
    assert kit.text_of(p) == "a+b+c+d"
    assert texts(p) == [("a+b+", True), ("c+d", None)]


def test_replace_new_text_containing_old_does_not_loop(doc):
    p = runs_par(doc, ("x", None))
    assert kit.replace(p, "x", "xx") == 1
    assert kit.text_of(p) == "xx"


def test_replace_errors(doc):
    p = runs_par(doc, ("abc", None))
    with pytest.raises(KeyError):
        kit.replace(p, "zzz", "y")
    with pytest.raises(ValueError):
        kit.replace(p, "", "y")


def test_replace_stops_when_the_match_crosses_a_field_but_edits_around_it(doc):
    p = doc.add_paragraph("See ")
    kit.add_field(p, "REF intro \\h", "Introduction")
    p.add_run(" for details")
    with pytest.raises(ValueError, match="spans a field"):
        kit.replace(p, "See Introduction", "Read")
    assert kit.replace(p, "for details", "to learn more") == 1
    assert kit.text_of(p) == "See Introduction to learn more"
    assert [f.code for f in kit.iter_fields(doc.element)] == ["REF"]


def test_replace_all_covers_tables_and_headers_and_reports_the_count(doc):
    doc.add_paragraph("ACME body")
    doc.add_table(1, 1).cell(0, 0).text = "ACME cell"
    doc.sections[0].header.paragraphs[0].text = "ACME header"
    assert kit.replace_all(doc, "ACME", "Globex") == 3
    assert kit.find_para(doc, "Globex body")
    assert doc.sections[0].header.paragraphs[0].text == "Globex header"
    with pytest.raises(KeyError):
        kit.replace_all(doc, "ACME", "x")


def test_set_text_keeps_first_run_formatting_and_drops_the_other_runs(doc):
    p = runs_par(doc, ("Old ", True), ("title", None))
    kit.set_text(p, "New")
    assert texts(p) == [("New", True)]


def test_set_text_on_empty_paragraph_keeps_the_paragraph_mark_formatting(doc):
    p = doc.add_paragraph()
    p._p.get_or_add_pPr().append(parse_xml(f"<w:rPr {nsdecls('w')}><w:b/></w:rPr>"))
    kit.set_text(p, "filled")
    assert texts(p) == [("filled", True)]


def test_set_text_refuses_to_destroy_hyperlinks_and_fields(doc):
    p = doc.add_paragraph("see ")
    kit.add_hyperlink(doc, p, "site", "https://example.org")
    with pytest.raises(ValueError, match="hyperlinks"):
        kit.set_text(p, "gone")
    kit.set_text(p, "gone", force=True)
    assert kit.text_of(p) == "gone" and not p._p.xpath(".//w:hyperlink")
    q = doc.add_paragraph("page ")
    kit.add_field(q, "PAGE", "1")
    with pytest.raises(ValueError):
        kit.set_text(q, "x")


# ---------------------------------------------------------------- paragraphs


def test_insert_after_a_heading_takes_the_next_style_and_after_body_clones(doc):
    h = doc.add_heading("Intro", 1)
    body = runs_par(doc, ("Body ", True), ("text", None))
    body.paragraph_format.space_after = 0
    after_heading = kit.insert_paragraph_after(h, "first")
    assert sname(after_heading) == "Normal"
    clone = kit.insert_paragraph_after(body, "second")
    assert sname(clone) == sname(body)
    assert clone.paragraph_format.space_after == 0
    assert texts(clone) == [("second", True)]  # first run's formatting
    assert [kit.text_of(p) for p in doc.paragraphs] == ["Intro", "first", "Body text", "second"]


def test_insert_before_with_explicit_style_drops_direct_formatting(doc):
    body = runs_par(doc, ("x", True))
    body.paragraph_format.space_after = 0
    new = kit.insert_paragraph_before(body, "Heading now", style="Heading 2")
    assert sname(new) == "Heading 2" and new.paragraph_format.space_after is None
    assert texts(new) == [("Heading now", None)]
    assert doc.paragraphs[0] is not None and kit.text_of(doc.paragraphs[0]) == "Heading now"


def test_inserted_clone_has_no_section_break_bookmark_or_duplicate_ids(doc):
    p = doc.add_paragraph("model")
    kit.add_bookmark(doc, p, "mark")
    p._p.get_or_add_pPr().append(parse_xml(f"<w:sectPr {nsdecls('w')}/>"))
    p._p.set(f"{{{kit.NS['w14']}}}paraId", "ABCDEF01")
    new = kit.insert_paragraph_after(p, "copy")
    assert not new._p.xpath(".//w:sectPr") and not new._p.xpath(".//w:bookmarkStart")
    assert f"{{{kit.NS['w14']}}}paraId" not in new._p.attrib


def spanning_field(doc, instr, first_text, last_text="Two"):
    """A field starting in one paragraph and ending in the next (what a TOC looks like); returns both paragraphs."""
    first, last = doc.add_paragraph(), doc.add_paragraph()
    for el in (
        f'<w:r {nsdecls("w")}><w:fldChar w:fldCharType="begin"/></w:r>',
        f"<w:r {nsdecls('w')}><w:instrText> {instr} </w:instrText></w:r>",
        f'<w:r {nsdecls("w")}><w:fldChar w:fldCharType="separate"/></w:r>',
        f"<w:r {nsdecls('w')}><w:t>{first_text}</w:t><w:tab/><w:t>1</w:t></w:r>",
    ):
        first._p.append(parse_xml(el))
    last._p.append(parse_xml(f"<w:r {nsdecls('w')}><w:t>{last_text}</w:t></w:r>"))
    last._p.append(parse_xml(f'<w:r {nsdecls("w")}><w:fldChar w:fldCharType="end"/></w:r>'))
    return first, last


def test_delete_paragraph_and_its_guards(doc):
    a, b = doc.add_paragraph("a"), doc.add_paragraph("b")
    kit.delete_paragraph(a)
    assert [kit.text_of(p) for p in doc.paragraphs] == ["b"]
    b._p.get_or_add_pPr().append(parse_xml(f"<w:sectPr {nsdecls('w')}/>"))
    with pytest.raises(ValueError, match="section break"):
        kit.delete_paragraph(b)
    first, _ = spanning_field(doc, "TOC \\o", "One")
    with pytest.raises(ValueError, match="field"):
        kit.delete_paragraph(first)
    cell = doc.add_table(1, 1).cell(0, 0)
    with pytest.raises(ValueError, match="cell"):
        kit.delete_paragraph(cell.paragraphs[0])


def test_delete_section_removes_heading_and_content_until_the_next_peer(doc):
    doc.add_heading("A", 1)
    doc.add_paragraph("a body")
    doc.add_heading("A.1", 2)
    doc.add_table(1, 1)
    doc.add_heading("B", 1)
    doc.add_paragraph("b body")
    assert kit.delete_section(kit.find_heading(doc, "A")) == 4
    assert [kit.text_of(p) for p in doc.paragraphs] == ["B", "b body"]
    assert not doc.tables


# ---------------------------------------------------------------- tables


def table(doc, rows):
    t = doc.add_table(len(rows), len(rows[0]))
    for i, row in enumerate(rows):
        for j, v in enumerate(row):
            t.cell(i, j).text = v
    return t


def test_find_table_by_header_text(doc):
    table(doc, [["Item", "Cost"], ["a", "1"]])
    table(doc, [["Name", "Role"], ["b", "2"]])
    assert kit.row_texts(kit.find_table(doc, "Role"))[1] == ["b", "2"]
    with pytest.raises(KeyError, match="Item | Cost"):
        kit.find_table(doc, "Missing")


def test_set_cell_keeps_run_formatting_and_multi_paragraph_cells_are_protected(doc):
    t = table(doc, [["h", "h"], ["x", "y"]])
    cell = t.cell(1, 0)
    cell.paragraphs[0].runs[0].bold = True
    kit.set_cell(cell, "new")
    assert texts(cell.paragraphs[0]) == [("new", True)]
    kit.set_cell(cell, ["one", "two"])
    assert [p.text for p in cell.paragraphs] == ["one", "two"]
    with pytest.raises(ValueError, match="2 paragraphs"):
        kit.set_cell(cell, "flat")
    kit.set_cell(cell, ["only"])
    assert [p.text for p in cell.paragraphs] == ["only"]


def test_set_cell_refuses_nested_tables(doc):
    t = table(doc, [["a"]])
    t.cell(0, 0).add_table(1, 1)
    with pytest.raises(ValueError, match="nested"):
        kit.set_cell(t.cell(0, 0), "x")


def test_add_row_clones_the_model_row_after_it_without_header_flag_or_ids(doc):
    t = table(doc, [["Item", "Cost"], ["a", "1"], ["Total", "1"]])
    t.rows[0]._tr.get_or_add_trPr().append(parse_xml(f"<w:tblHeader {nsdecls('w')}/>"))
    t.cell(1, 1).paragraphs[0].runs[0].bold = True
    kit.add_row(t, ["b", "2"], like=1)
    assert kit.row_texts(t) == [["Item", "Cost"], ["a", "1"], ["b", "2"], ["Total", "1"]]
    assert t.cell(2, 1).paragraphs[0].runs[0].bold is True
    kit.add_row(t, ["h2", "x"], like=0)
    assert not t.rows[1]._tr.xpath("./w:trPr/w:tblHeader")
    with pytest.raises(ValueError, match="2 cells"):
        kit.add_row(t, ["only one"])


def test_delete_row_by_index_or_text_and_guards(doc):
    t = table(doc, [["h", "h"], ["a", "1"], ["b", "2"]])
    kit.delete_row(t, "b")
    kit.delete_row(t, 1)
    assert kit.row_texts(t) == [["h", "h"]]
    with pytest.raises(ValueError, match="only row"):
        kit.delete_row(t, 0)
    with pytest.raises(KeyError):
        kit.delete_row(t, "zzz")
    m = table(doc, [["a", "b"], ["c", "d"]])
    m.cell(0, 0).merge(m.cell(1, 0))
    with pytest.raises(ValueError, match="merged"):
        kit.delete_row(m, 1)


def test_add_table_places_it_after_the_paragraph_with_a_repeating_shaded_header(doc):
    anchor = doc.add_paragraph("anchor")
    doc.add_paragraph("tail")
    t = kit.add_table(doc, [["A", "B"], ["1", "2"]], after=anchor, header_fill="primary")
    body = doc.element.body
    assert body.index(t._tbl) == body.index(anchor._p) + 1
    assert t.rows[0]._tr.xpath("./w:trPr/w:tblHeader")
    shd = t.cell(0, 0)._tc.xpath("./w:tcPr/w:shd/@w:fill")
    assert shd == [kit.T["primary"]]
    assert str(t.cell(0, 0).paragraphs[0].runs[0].font.color.rgb) == kit.T["white"]


def test_add_table_rejects_ragged_rows_and_adjacent_tables(doc):
    with pytest.raises(ValueError):
        kit.add_table(doc, [["a", "b"], ["c"]])
    t = kit.add_table(doc, [["a"]])
    with pytest.raises(ValueError, match="adjacent"):
        kit.add_table(doc, [["b"]], after=t)


def test_shade_cell_keeps_schema_order_before_valign(doc):
    t = table(doc, [["a"]])
    tcpr = t.cell(0, 0)._tc.get_or_add_tcPr()
    tcpr.append(parse_xml(f'<w:vAlign {nsdecls("w")} w:val="center"/>'))
    kit.shade_cell(t.cell(0, 0), "D9E2F3")
    kit.shade_cell(t.cell(0, 0), "surface")  # replaces, does not stack
    names = [etree.QName(c).localname for c in tcpr]
    assert names.index("shd") < names.index("vAlign") and names.count("shd") == 1


# ---------------------------------------------------------------- fields, bookmarks, links, images


def test_bookmark_roundtrip_and_validation(doc):
    h = doc.add_heading("Results", 1)
    kit.add_bookmark(doc, h, "results")
    assert kit.bookmark_text(doc, "results") == "Results"
    ids = h._p.xpath(".//w:bookmarkStart/@w:id | .//w:bookmarkEnd/@w:id")
    assert len(ids) == 2 and ids[0] == ids[1]
    with pytest.raises(ValueError, match="already"):
        kit.add_bookmark(doc, h, "results")
    with pytest.raises(ValueError):
        kit.add_bookmark(doc, h, "1 bad name")
    with pytest.raises(KeyError, match="results"):
        kit.bookmark_text(doc, "nope")


def test_add_ref_caches_the_bookmark_text_and_iter_fields_reads_it_back(doc):
    kit.add_bookmark(doc, doc.add_heading("Results", 1), "results")
    p = doc.add_paragraph("See ")
    kit.add_ref(doc, p, "results")
    (f,) = kit.iter_fields(doc.element)
    assert (f.code, f.instr.strip(), f.result, f.has_result) == ("REF", "REF results \\h", "Results", True)
    assert kit.text_of(p) == "See Results"


def test_iter_fields_handles_nesting_multi_paragraph_results_and_simple_fields(doc):
    p = doc.add_paragraph()
    kit.add_field(p, "PAGE")
    body = parse_xml(
        f'<w:p {nsdecls("w")}><w:fldSimple w:instr=" DATE "><w:r><w:t>today</w:t></w:r></w:fldSimple></w:p>'
    )
    doc.element.body.insert(len(doc.element.body) - 1, body)
    spanning_field(doc, "TOC \\o", "One")
    page, date, toc_field = kit.iter_fields(doc.element)
    assert (page.code, page.has_result) == ("PAGE", False)
    assert (date.code, date.result) == ("DATE", "today")
    assert toc_field.lines == ["One\t1", "Two"]


def test_add_hyperlink_creates_the_style_and_the_relationship(doc):
    p = doc.add_paragraph("go ")
    kit.add_hyperlink(doc, p, "there", "https://example.org/x")
    assert "Hyperlink" in doc.styles
    (h,) = p._p.xpath("./w:hyperlink")
    assert doc.part.rels[h.get(qn("r:id"))].target_ref == "https://example.org/x"
    assert kit.text_of(p) == "go there"
    kit.add_hyperlink(doc, p, "top", anchor="results")
    assert p._p.xpath("string(./w:hyperlink[2]/@w:anchor)") == "results"
    with pytest.raises(ValueError, match="either"):
        kit.add_hyperlink(doc, p, "x")


def test_add_caption_numbers_by_position_and_add_toc_uses_normal(doc):
    first = doc.add_paragraph("pic one")
    cap1 = kit.add_caption(first, "Figure", "One")
    second = doc.add_paragraph("pic two")
    cap2 = kit.add_caption(second, "Figure", "Two")
    cap0 = kit.add_caption(first, "Figure", "Zero", where="before")
    assert (kit.text_of(cap1), kit.text_of(cap2)) == (
        "Figure 1: One",
        "Figure 2: Two",
    )  # now stale: refresh_fields fixes
    assert kit.text_of(cap0) == "Figure 1: Zero"
    assert sname(cap1) == "Caption"
    toc = kit.add_toc(first)
    assert sname(toc) == "Normal" and kit.iter_fields(toc._p)[0].code == "TOC"


def test_add_image_after_a_paragraph_with_alt_text_and_width_limit(doc, tmp_path):
    from PIL import Image

    Image.new("RGB", (4000, 100), "red").save(tmp_path / "wide.png")
    anchor = doc.add_paragraph("anchor")
    doc.add_paragraph("tail")
    par = kit.add_image(doc, tmp_path / "wide.png", anchor, alt="A wide bar")
    assert par._p.getprevious() is anchor._p
    shape = doc.inline_shapes[0]
    sec = doc.sections[0]
    assert shape.width <= sec.page_width - sec.left_margin - sec.right_margin
    assert par._p.xpath("string(.//wp:docPr/@descr)") == "A wide bar"


# ---------------------------------------------------------------- content controls and headers


def sdt(doc, kind="<w:text/>", extra="", content="Click here", placeholder=True):
    el = parse_xml(
        f'<w:sdt {nsdecls("w")}><w:sdtPr><w:alias w:val="Client"/><w:tag w:val="client"/>'
        f"{'<w:showingPlcHdr/>' if placeholder else ''}{kind}{extra}</w:sdtPr><w:sdtContent>"
        f'<w:r><w:rPr><w:rStyle w:val="PlaceholderText"/><w:b/></w:rPr><w:t>{content}</w:t></w:r>'
        "</w:sdtContent></w:sdt>"
    )
    p = doc.add_paragraph("Client: ")
    p._p.append(el)
    return p


def test_fill_sdt_by_tag_or_alias_keeps_formatting_and_clears_the_placeholder_state(doc):
    p = sdt(doc)
    assert kit.fill_sdt(doc, "Client", "Globex") == 1
    assert kit.fill_sdt(doc, "client", "Initech") == 1
    run = p._p.xpath(".//w:sdtContent/w:r")[0]
    assert "".join(run.xpath(".//w:t/text()")) == "Initech"
    assert run.xpath("./w:rPr/w:b") and not run.xpath("./w:rPr/w:rStyle")
    assert not p._p.xpath(".//w:showingPlcHdr")
    with pytest.raises(KeyError, match="client"):
        kit.fill_sdt(doc, "other", "x")


def test_fill_sdt_stops_on_bound_dropdown_and_checkbox_controls(doc):
    sdt(doc, extra='<w:dataBinding w:xpath="/x" w:storeItemID="{1}"/>')
    with pytest.raises(ValueError, match="bound"):
        kit.fill_sdt(doc, "client", "x")
    dd = load()
    p = sdt(dd, kind='<w:dropDownList><w:listItem w:displayText="Gold" w:value="g"/></w:dropDownList>')
    with pytest.raises(ValueError, match="dropdown"):
        kit.fill_sdt(dd, "client", "Bronze")
    assert kit.fill_sdt(dd, "client", "Gold") == 1 and "Gold" in p._p.xpath("string(.)")
    cb = load()
    sdt(cb, kind="<w14:checkbox xmlns:w14='http://schemas.microsoft.com/office/word/2010/wordml'/>")
    with pytest.raises(ValueError, match="checkbox"):
        kit.fill_sdt(cb, "client", "x")


def test_set_header_footer_text_keeps_format_and_stops_on_fields(doc):
    sec = doc.sections[0]
    sec.footer.paragraphs[0].add_run("Old footer").bold = True
    kit.set_header_footer_text(doc, "New footer")
    assert texts(sec.footer.paragraphs[0]) == [("New footer", True)]
    kit.set_header_footer_text(doc, "First page header", where="header", kind="first")
    assert sec.different_first_page_header_footer and sec.first_page_header.paragraphs[0].text == "First page header"
    kit.add_field(sec.footer.paragraphs[0], "PAGE", "1")
    with pytest.raises(ValueError):
        kit.set_header_footer_text(doc, "x")
    assert kit.replace(sec.footer.paragraphs[0], "New", "Newer") == 1


# ---------------------------------------------------------------- guards, theme, Word


def with_tracked(tmp_path):
    path = tmp_path / "tracked.docx"
    d = load()
    d.add_paragraph("plain")
    p = d.add_paragraph()
    stamp = 'w:id="1" w:author="Alice" w:date="2024-01-01T00:00:00Z"'
    ins = parse_xml(f"<w:ins {nsdecls('w')} {stamp}><w:r><w:t>added</w:t></w:r></w:ins>")
    gone = parse_xml(f'<w:del {nsdecls("w")} w:id="2" w:author="Bob" w:date="2024-01-01T00:00:00Z"/>')
    gone.append(parse_xml(f"<w:r {nsdecls('w')}><w:delText>gone</w:delText></w:r>"))
    p._p.append(ins)  # pyright: ignore[reportArgumentType]
    p._p.append(gone)  # pyright: ignore[reportArgumentType]
    d.save(str(path))
    return path


def test_review_markup_guard_stops_with_counts_and_authors_and_can_be_overridden(tmp_path, capsys):
    doc = kit.open_doc(with_tracked(tmp_path))
    assert kit.review_markup(doc) == {"document": {"ins": 1, "del": 1}}
    with pytest.raises(kit.ReviewMarkupError, match=r"1 ins, 1 del.*Alice, Bob.*ask the user"):
        kit.assert_no_review_markup(doc)
    assert kit.assert_no_review_markup(doc, allow_review_markup=True)
    assert "untracked" in capsys.readouterr().err


def test_review_markup_guard_passes_on_a_clean_document(doc):
    doc.add_paragraph("clean")
    assert kit.assert_no_review_markup(doc) == {}


def test_open_doc_refuses_legacy_and_macro_formats_and_reads_templates(tmp_path, doc):
    for name in ("a.doc", "a.docm", "a.dotm"):
        (tmp_path / name).write_bytes(b"x")
        with pytest.raises(ValueError, match="out of scope"):
            kit.open_doc(tmp_path / name)
    doc.add_paragraph("template text")
    dotx = tmp_path / "t.dotx"
    kit.save_doc(doc, dotx)
    with zipfile.ZipFile(dotx) as z:
        assert kit.DOTX_CT in z.read("[Content_Types].xml").decode()
    assert kit.open_doc(dotx).paragraphs[0].text == "template text"


def test_use_theme_overrides_tokens_and_style_run_applies_them(tmp_path, doc):
    theme = tmp_path / "theme.json"
    theme.write_text('{"palette": {"primary": "AA0000", "accent": null}, "fonts": {"heading": "Arial"}}')
    saved = dict(kit.T), dict(kit.FONTS)
    try:
        kit.use_theme(theme)
        assert kit.T["primary"] == "AA0000" and kit.T["accent"] == saved[0]["accent"]
        run = doc.add_paragraph().add_run("x")
        kit.style_run(run, color="primary", font="heading", size=14, bold=True)
        assert (str(run.font.color.rgb), run.font.name, run.font.size.pt, run.bold) == ("AA0000", "Arial", 14, True)
        assert kit.ink("primary") == kit.T["white"] and kit.ink("FFFFFF") == kit.T["text"]
    finally:
        kit.T.clear()
        kit.T.update(saved[0])
        kit.FONTS.clear()
        kit.FONTS.update(saved[1])


def flat_opc(docx_path):
    """Word's flat OPC export (Document.WordOpenXML) built from a docx for the converter test."""
    pkg = "http://schemas.microsoft.com/office/2006/xmlPackage"
    parts = []
    with zipfile.ZipFile(docx_path) as z:
        types = z.read("[Content_Types].xml").decode()
        for name in z.namelist():
            if name == "[Content_Types].xml":
                continue
            data = z.read(name)
            if name.endswith((".xml", ".rels")):
                ct = (
                    "application/vnd.openxmlformats-package.relationships+xml"
                    if name.endswith(".rels")
                    else next(
                        (
                            c
                            for p, c in re.findall(r'PartName="([^"]+)" ContentType="([^"]+)"', types)
                            if p == "/" + name
                        ),
                        "application/xml",
                    )
                )
                body = f"<pkg:xmlData>{data.decode().split('?>', 1)[-1]}</pkg:xmlData>"
            else:
                ct = "image/png"
                body = f"<pkg:binaryData>{base64.b64encode(data).decode()}</pkg:binaryData>"
            parts.append(f'<pkg:part pkg:name="/{name}" pkg:contentType="{ct}">{body}</pkg:part>')
    return (
        f'<?xml version="1.0" standalone="yes"?><pkg:package xmlns:pkg="{pkg}">{"".join(parts)}</pkg:package>'.encode()
    )


def test_flat_opc_to_docx_rebuilds_a_package_python_docx_opens(tmp_path, doc):
    doc.add_heading("Flat", 1)
    doc.add_paragraph("body")
    src = tmp_path / "src.docx"
    doc.save(str(src))
    out = tmp_path / "out.docx"
    kit.flat_opc_to_docx(flat_opc(src), out)
    assert [p.text for p in Document(str(out)).paragraphs] == ["Flat", "body"]


def test_flat_opc_to_docx_keeps_a_root_element_that_follows_a_processing_instruction(tmp_path):
    # Word exports SharePoint customXml parts as <?mso-contentType?> then the root element
    pkg = "http://schemas.microsoft.com/office/2006/xmlPackage"
    flat = (
        f'<pkg:package xmlns:pkg="{pkg}"><pkg:part pkg:name="/customXml/item1.xml" pkg:contentType="application/xml">'
        '<pkg:xmlData><?mso-contentType?><FormTemplates xmlns="urn:x"><Display>Doc</Display></FormTemplates>'
        "</pkg:xmlData></pkg:part></pkg:package>"
    ).encode()
    out = tmp_path / "out.docx"
    kit.flat_opc_to_docx(flat, out)
    root = etree.fromstring(zipfile.ZipFile(out).read("customXml/item1.xml"))
    pi = root.getprevious()
    assert isinstance(pi, etree._ProcessingInstruction)
    assert (root.tag, pi.target) == ("{urn:x}FormTemplates", "mso-contentType")


def test_refresh_fields_warns_and_keeps_the_file_when_word_is_unavailable(tmp_path, doc, monkeypatch, capsys):
    path = tmp_path / "f.docx"
    doc.save(str(path))
    before = path.read_bytes()

    def no_powershell(*args, **kwargs):
        raise FileNotFoundError("powershell.exe")

    monkeypatch.setattr(kit.subprocess, "run", no_powershell)
    assert kit.refresh_fields(path) is False
    assert path.read_bytes() == before
    assert "NOT refreshed" in capsys.readouterr().err


def test_powershell_is_retried_while_wsl_interop_times_out(monkeypatch):
    calls = []

    def flaky(cmd, **_kwargs):
        calls.append(cmd)
        timed_out = len(calls) < 3
        return subprocess.CompletedProcess(
            cmd, 1 if timed_out else 0, "" if timed_out else "ok", "WSL ERROR: accept4 failed 110" if timed_out else ""
        )

    monkeypatch.setattr(kit.subprocess, "run", flaky)
    monkeypatch.setattr(kit.time, "sleep", lambda _s: None)
    assert kit._powershell("1").stdout == "ok"
    assert len(calls) == 3
