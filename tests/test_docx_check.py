from typing import Any

import docx_check as check
import docx_kit as kit
import docx_new
import pytest
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from PIL import Image


@pytest.fixture
def doc(tmp_path) -> Any:
    return Document(str(docx_new.new_doc(tmp_path / "d.docx")))


def run_check(doc, tmp_path):
    path = tmp_path / "checked.docx"
    doc.save(str(path))
    return check.check(path)


def levels(found, level, containing=""):
    return [msg for lv, msg in found if lv == level and containing in msg]


def toc(doc, entries, switches='\\o "1-3" \\h'):
    """A TOC field whose cached result has one paragraph per 'text<TAB>page' entry."""
    ns = nsdecls("w")
    paras = [doc.add_paragraph() for _ in entries]
    first, last = paras[0], paras[-1]
    for el in (
        f'<w:r {ns}><w:fldChar w:fldCharType="begin"/></w:r>',
        f"<w:r {ns}><w:instrText> TOC {switches} </w:instrText></w:r>",
        f'<w:r {ns}><w:fldChar w:fldCharType="separate"/></w:r>',
    ):
        first._p.append(parse_xml(el))
    for p, entry in zip(paras, entries, strict=True):
        text, _, page = entry.partition("\t")
        p._p.append(parse_xml(f"<w:r {ns}><w:t>{text}</w:t><w:tab/><w:t>{page}</w:t></w:r>"))
    last._p.append(parse_xml(f'<w:r {ns}><w:fldChar w:fldCharType="end"/></w:r>'))


def test_clean_document_has_no_findings(doc, tmp_path):
    doc.add_heading("Intro", 1)
    doc.add_paragraph("All good.")
    assert run_check(doc, tmp_path) == []


def test_ref_to_a_missing_bookmark_is_an_error_and_to_an_existing_one_is_not(doc, tmp_path):
    kit.add_bookmark(doc, doc.add_heading("Results", 1), "results")
    kit.add_ref(doc, doc.add_paragraph("good: "), "results")
    kit.add_field(doc.add_paragraph("bad: "), "REF gone \\h", "Gone")
    kit.add_field(doc.add_paragraph("page: "), 'PAGEREF "also gone" \\h', "3")
    kit.add_field(doc.add_paragraph("link: "), 'HYPERLINK \\l "results"', "ok")
    kit.add_field(doc.add_paragraph("link: "), "HYPERLINK \\l lost", "no")
    found = run_check(doc, tmp_path)
    errors = levels(found, "ERROR", "missing bookmark")
    assert len(errors) == 3
    assert any("REF gone" in e and "para 2" in e for e in errors)
    assert any("also gone" in e for e in errors) and any("lost" in e for e in errors)


def test_internal_hyperlink_element_to_a_missing_anchor_is_an_error(doc, tmp_path):
    p = doc.add_paragraph("see ")
    p._p.append(
        parse_xml(f'<w:hyperlink {nsdecls("w")} w:anchor="nowhere"><w:r><w:t>there</w:t></w:r></w:hyperlink>')  # pyright: ignore[reportArgumentType]
    )
    assert levels(run_check(doc, tmp_path), "ERROR", "'nowhere'")


@pytest.mark.parametrize(
    "text", ["Dear {{client}},", "[TODO] write this", "Lorem ipsum dolor", "revenue XXX k€", "TODO: fix"]
)
def test_placeholder_leftovers_are_errors(doc, tmp_path, text):
    doc.add_paragraph(text)
    assert levels(run_check(doc, tmp_path), "ERROR", "leftover")


def test_placeholders_are_found_in_headers_and_tables_and_not_in_ordinary_words(doc, tmp_path):
    doc.sections[0].header.paragraphs[0].text = "{{company}} confidential"
    doc.add_table(1, 1).cell(0, 0).text = "Lorem ipsum"
    doc.add_paragraph("A todo list, the Xxx brand and lorem without ipsum")
    errors = levels(run_check(doc, tmp_path), "ERROR", "leftover")
    assert len(errors) == 2
    assert any("header1.xml" in e for e in errors) and any("table 0" in e for e in errors)


def test_content_control_still_showing_its_placeholder_is_an_error(doc, tmp_path):
    doc.add_paragraph("Client: ")._p.append(
        parse_xml(
            f'<w:sdt {nsdecls("w")}><w:sdtPr><w:alias w:val="Client"/><w:showingPlcHdr/></w:sdtPr>'
            "<w:sdtContent><w:r><w:t>Click here</w:t></w:r></w:sdtContent></w:sdt>"
        )
    )
    assert levels(run_check(doc, tmp_path), "ERROR", "'Client' still shows")


def test_empty_headings_are_errors_and_level_jumps_are_only_warnings(doc, tmp_path):
    doc.add_heading("One", 1)
    doc.add_heading("   ", 2)
    doc.add_heading("Deep", 4)
    doc.add_heading("Title restart", 0)
    found = run_check(doc, tmp_path)
    assert levels(found, "ERROR", "empty heading")
    assert levels(found, "WARN", "H1 -> H4")
    assert not levels(found, "WARN", "Title")


def test_exit_code_is_1_for_errors_and_0_for_warnings_only(doc, tmp_path, capsys):
    path = tmp_path / "w.docx"
    doc.add_heading("One", 1)
    doc.add_heading("Three", 3)
    doc.save(str(path))
    assert check.main([str(path)]) == 0
    assert "WARN" in capsys.readouterr().out
    doc.add_paragraph("TODO")
    doc.save(str(path))
    assert check.main([str(path)]) == 1
    assert "1 error(s), 1 warning(s)" in capsys.readouterr().out


def test_toc_matching_the_headings_passes_and_stale_entries_fail(doc, tmp_path):
    doc.add_heading("Introduction", 1)
    doc.add_heading("Scope", 2)
    doc.add_heading("Closing", 1)
    toc(doc, ["Introduction\t1", "Scope\t2", "Closing\t3"])
    assert not levels(run_check(doc, tmp_path), "ERROR")
    doc.add_heading("Added later", 1)
    doc.add_heading("Level four", 4)  # outside the TOC's 1-3 range: not expected
    found = run_check(doc, tmp_path)
    (error,) = levels(found, "ERROR")
    assert "missing headings ['Added later']" in error


def test_toc_with_numbered_entries_and_removed_headings(doc, tmp_path):
    doc.add_heading("Alpha", 1)
    toc(doc, ["1\tAlpha\t1", "2\tBeta (deleted)\t2"])
    errors = levels(run_check(doc, tmp_path), "ERROR")
    assert errors == ["TOC is out of date: entries without a heading ['2 Beta (deleted)']"]


def test_fields_without_a_cached_result_are_errors_except_layout_fields_and_index_entries(doc, tmp_path):
    kit.add_field(doc.add_paragraph("a"), "DATE")
    kit.add_field(doc.add_paragraph("b"), "PAGE")
    kit.add_field(doc.add_paragraph("c"), 'XE "term"')
    kit.add_field(doc.add_paragraph("d"), "TITLE", "Report")
    kit.add_toc(doc.paragraphs[0])
    errors = levels(run_check(doc, tmp_path), "ERROR", "no cached result")
    assert sorted(e.split("`")[1].split()[0] for e in errors) == ["DATE", "TOC"]


def test_images_without_alt_text_and_runs_of_empty_paragraphs_warn(doc, tmp_path):
    Image.new("RGB", (10, 10)).save(tmp_path / "i.png")
    anchor = doc.add_paragraph("anchor")
    kit.add_image(doc, tmp_path / "i.png", anchor, alt="")
    doc.add_paragraph("")
    doc.add_paragraph("")
    doc.add_paragraph("end")
    found = run_check(doc, tmp_path)
    assert levels(found, "WARN", "no alt text") and levels(found, "WARN", "consecutive empty")
    assert not levels(found, "ERROR")


def test_tracked_changes_and_comments_are_reported_as_info_only(doc, tmp_path):
    p = doc.add_paragraph("a")
    p._p.append(parse_xml(f'<w:ins {nsdecls("w")} w:id="1" w:author="Zed"><w:r><w:t>x</w:t></w:r></w:ins>'))  # pyright: ignore[reportArgumentType]
    doc.add_comment(p.runs[0], text="note", author="Zed")
    found = run_check(doc, tmp_path)
    assert levels(found, "INFO", "1 tracked change") and levels(found, "INFO", "1 comment")
    assert not levels(found, "ERROR") and not levels(found, "WARN")
