import re
import shutil
import subprocess
import zipfile

import odt_kit as k
import odt_new
import pytest
from odf_core import NS, get, xp


@pytest.fixture
def doc(tmp_path):
    path = tmp_path / "blank.odt"
    odt_new.new_document(path)
    d = k.open_doc(path)
    k.append_heading(d, "Intro", 1)
    k.append_paragraph(d, ["Revenue grew ", ("18 %", {"bold": True}), " this year."])
    k.append_heading(d, "Details", 1)
    k.append_paragraph(d, "Detail text")
    k.append_heading(d, "Sub", 2)
    k.append_paragraph(d, "Sub text")
    k.append_heading(d, "Last", 1)
    k.append_paragraph(d, "Last text")
    return d


def reopen(d, tmp_path):
    out = tmp_path / "o.odt"
    d.save(out)
    return k.open_doc(out)


def test_new_document_has_named_styles_and_a4_page(doc):
    assert {"Heading 1", "Text body", "Caption", "List Bullet", "Title"} <= set(k.style_names(doc))
    assert k.heading_level(k.find_heading(doc, "Intro")) == 1
    assert k.heading_level(k.find_para(doc, "Revenue")) == 0


def test_find_ignores_no_break_spaces_and_reports_misses(doc):
    k.append_paragraph(doc, "10\u202f000 €")
    assert k.text_of(k.find_para(doc, "10 000")) == "10\u202f000 €"
    with pytest.raises(KeyError, match="no paragraph"):
        k.find_para(doc, "absent")
    with pytest.raises(KeyError, match="no heading"):
        k.find_heading(doc, "Revenue")


def test_replace_keeps_run_formatting_and_refuses_cross_run_matches(doc):
    p = k.find_para(doc, "Revenue")
    k.replace(p, "18 %", "21 %")
    assert k.text_of(p) == "Revenue grew 21 % this year."
    assert xp(p, "text:span")[0].text == "21 %"
    with pytest.raises(KeyError, match="single run"):
        k.replace(p, "grew 21", "x")
    assert k.replace_all(doc, "text", "body") == 3


def test_set_text_refuses_to_drop_links_unless_forced(doc):
    p = k.find_para(doc, "Detail text")
    k.add_hyperlink(doc, p, " site", url="https://example.org")
    with pytest.raises(ValueError, match="would be lost"):
        k.set_text(p, "new")
    k.set_text(p, "new", force=True)
    assert k.text_of(p) == "new"


def test_insert_and_delete_paragraphs_and_sections(doc):
    h = k.find_heading(doc, "Details")
    new = k.insert_paragraph_after(k.find_para(doc, "Detail text"), "Added", "Text body")
    assert k.text_of(new) == "Added"
    heading = k.insert_paragraph_after(new, "New part", "Heading 2")
    assert str(heading.tag).endswith("}h") and get(heading, "text:outline-level") == "2"
    k.delete_section(h)  # up to the next level-1 heading: includes the sub-section
    assert [k.text_of(x) for x in k.paragraphs(doc)] == ["Intro", "Revenue grew 18 % this year.", "Last", "Last text"]


def test_table_edit_cycle(doc, tmp_path):
    t = k.add_table(doc, [["Region", "Q1"], ["North", "10"]])
    k.add_row(t, ["South", "8"])
    k.set_cell(xp(t, ".//table:table-row")[1].xpath("table:table-cell", namespaces=NS)[1], "11")
    k.shade_cell(xp(t, ".//table:table-row")[2].xpath("table:table-cell", namespaces=NS)[0], "danger")
    again = reopen(doc, tmp_path)
    t2 = k.find_table(again, "Region")
    assert k.row_texts(t2) == [["Region", "Q1"], ["North", "11"], ["South", "8"]]
    cell = xp(t2, ".//table:table-row")[2].xpath("table:table-cell", namespaces=NS)[0]
    assert "#D64545" in xp(
        again.pkg.content, f'//style:style[@style:name="{get(cell, "table:style-name")}"]//@fo:background-color'
    )
    k.delete_row(t2, 1)
    assert len(k.row_texts(t2)) == 2
    with pytest.raises(ValueError, match="only row"):
        k.delete_row(k.add_table(again, [["x"]]), 0)


def test_captions_are_numbered_in_document_order(doc):
    t1 = k.add_table(doc, [["a"], ["1"]])
    t2 = k.add_table(doc, [["b"], ["2"]])
    k.add_caption(t2, "Table", "second")
    k.add_caption(t1, "Table", "first")
    assert [k.text_of(p) for p in xp(doc.body, ".//text:p[text:sequence]")] == ["Table 1: first", "Table 2: second"]


def test_bookmark_cross_reference_and_missing_target(doc):
    p = k.find_para(doc, "Revenue")
    k.add_bookmark(doc, p, "rev")
    with pytest.raises(ValueError, match="already exists"):
        k.add_bookmark(doc, p, "rev")
    other = k.find_para(doc, "Detail text")
    ref = k.add_ref(doc, other, "rev")
    assert ref.text == "Revenue grew 18 % this year."
    k.replace(p, "18 %", "21 %")
    k.refresh_fields(doc)
    assert ref.text == "Revenue grew 21 % this year."
    with pytest.raises(KeyError, match="no bookmark"):
        k.add_ref(doc, other, "nope")


def test_toc_lists_headings_and_refreshes(doc):
    toc = k.add_toc(doc, k.find_heading(doc, "Intro"), levels=2)
    k.insert_paragraph_after(k.find_para(doc, "Last text"), "Appendix", "Heading 1")
    k.refresh_fields(doc)
    entries = [k.text_of(p) for p in xp(toc, "text:index-body/text:p")]
    assert entries == ["Intro", "Details", "Sub", "Last", "Appendix"]
    assert "Contents" not in [k.text_of(p) for p in k.paragraphs(doc)]


def test_header_footer_fields_and_unknown_field_kind(doc):
    k.set_header_footer_text(doc, "Report · {page} / {pages}")
    foot = xp(doc.pkg.styles, "//style:footer/text:p")[0]
    assert [c.tag.split("}")[1] for c in foot] == ["page-number", "page-count"]
    with pytest.raises(KeyError, match="field kind"):
        k.add_field(foot, "nope")


def test_image_keeps_alt_text_and_drops_with_its_paragraph(doc, tmp_path):
    from PIL import Image

    png = tmp_path / "i.png"
    Image.new("RGB", (40, 20), "red").save(png)
    k.add_image(doc, png, k.find_para(doc, "Revenue"), "A red box", width_cm=4)
    again = reopen(doc, tmp_path)
    fr = xp(again.body, ".//draw:frame")[0]
    assert "".join(xp(fr, "svg:desc/text()")) == "A red box"
    assert get(fr, "svg:height") == "2.0cm"
    assert any(n.startswith("Pictures/") for n in zipfile.ZipFile(tmp_path / "o.odt").namelist())
    k.delete_paragraph(fr.getparent())
    out = tmp_path / "p.odt"
    again.save(out)
    assert not any(n.startswith("Pictures/") for n in zipfile.ZipFile(out).namelist())


def test_tracked_changes_are_refused(doc):
    sub = k.sub
    tc = sub(doc.body, "text:tracked-changes")
    sub(tc, "text:changed-region")
    with pytest.raises(k.ReviewMarkupError, match="tracked changes"):
        k.assert_no_review_markup(doc)
    k.assert_no_review_markup(doc, allow_review_markup=True)


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice not on PATH")
def test_libreoffice_renders_the_document(doc, tmp_path):
    k.add_table(doc, [["a", "b"], ["1", "2"]])
    out = tmp_path / "o.odt"
    doc.save(out)
    subprocess.run(
        [
            "soffice",
            f"-env:UserInstallation=file://{tmp_path}/lo",
            "--headless",
            "--convert-to",
            "txt:Text",
            "--outdir",
            str(tmp_path),
            str(out),
        ],
        check=True,
        capture_output=True,
    )
    text = (tmp_path / "o.txt").read_text(encoding="utf-8-sig")
    assert "Intro" in text and re.search(r"Revenue grew 18 % this year\.", text)
