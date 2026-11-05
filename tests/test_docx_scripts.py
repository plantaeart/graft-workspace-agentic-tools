import json
import zipfile
from typing import Any

import docx_inventory as inventory
import docx_kit as kit
import docx_new as new_doc
import docx_theme as theme
import pytest
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from docx.shared import Cm, RGBColor
from PIL import Image


def load(path) -> Any:
    """A new Document (path None) or the file at path; typed loosely: these tests work on the XML."""
    return Document() if path is None else Document(str(path))


@pytest.fixture
def blank(tmp_path):
    return new_doc.new_doc(tmp_path / "blank.docx")


# ---------------------------------------------------------------- docx_new


def test_blank_document_is_a_4_page_with_2_5_cm_margins_and_fitting_footer_tabs(blank):
    doc = load(blank)
    sec = doc.sections[0]
    assert (round(sec.page_width / 360000, 1), round(sec.page_height / 360000, 1)) == (21.0, 29.7)  # twips round
    assert {round(m / 360000, 2) for m in (sec.left_margin, sec.right_margin, sec.top_margin, sec.bottom_margin)} == {
        2.5
    }
    assert not doc.paragraphs and not doc.tables
    stops = [(t.position, t.alignment.name) for t in doc.styles["Footer"].paragraph_format.tab_stops]
    width = sec.page_width - sec.left_margin - sec.right_margin
    assert stops == [(width // 2, "CENTER"), (width, "RIGHT")]  # centre and right edge of the text area
    assert '"15"' in doc.settings.element.xml and doc.core_properties.author == ""


def with_template_content(tmp_path, name="tpl.docx"):
    """Template with styled content, a header, a picture, a hyperlink and a comment."""
    Image.new("RGB", (10, 10), "red").save(tmp_path / "p.png")
    doc = load(None)
    doc.styles["Heading 1"].font.color.rgb = RGBColor(0xAA, 0x00, 0x00)
    doc.sections[0].header.paragraphs[0].text = "Corporate header"
    doc.sections[0].page_width = Cm(25)
    doc.add_heading("Template heading", 1)
    par = doc.add_paragraph("Body with picture")
    par.add_run().add_picture(str(tmp_path / "p.png"))
    kit.add_hyperlink(doc, par, "link", "https://example.org")
    doc.add_comment(par.runs[0], text="remove me", author="A")
    path = tmp_path / name
    doc.save(str(path))
    return path


def test_template_content_is_removed_but_styles_headers_and_page_setup_stay(tmp_path):
    out = new_doc.new_doc(tmp_path / "out.docx", with_template_content(tmp_path))
    doc = load(out)
    assert not doc.paragraphs and not doc.element.body.xpath(".//w:drawing")
    assert doc.sections[0].header.paragraphs[0].text == "Corporate header"
    assert round(doc.sections[0].page_width / 360000) == 25
    assert str(doc.styles["Heading 1"].font.color.rgb) == "AA0000"
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
    assert not any(n.startswith("word/media") or "comments" in n for n in names)  # orphans of the removed content
    assert not [r for r in doc.part.rels.values() if r.is_external]


def test_template_keeps_content_on_request_and_a_dotx_is_converted(tmp_path):
    tpl = with_template_content(tmp_path)
    kept = load(new_doc.new_doc(tmp_path / "kept.docx", tpl, keep_content=True))
    assert kept.paragraphs[0].text == "Template heading"
    dotx = tmp_path / "tpl.dotx"
    with zipfile.ZipFile(tpl) as zin, zipfile.ZipFile(dotx, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "[Content_Types].xml":
                data = data.replace(kit.DOCX_CT.encode(), kit.DOTX_CT.encode())
            zout.writestr(item, data)
    out = new_doc.new_doc(tmp_path / "from_dotx.docx", dotx)
    with zipfile.ZipFile(out) as z:
        assert kit.DOTX_CT not in z.read("[Content_Types].xml").decode()
    assert load(out).sections[0].header.paragraphs[0].text == "Corporate header"


def test_new_cli_reports_a_missing_template(tmp_path):
    with pytest.raises(SystemExit):
        new_doc.main([str(tmp_path / "x.docx"), "--template", str(tmp_path / "nope.dotx")])


# ---------------------------------------------------------------- docx_inventory


def report(tmp_path):
    doc = load(new_doc.new_doc(tmp_path / "r.docx"))
    doc.add_heading("Annual report", 0)
    doc.add_heading("Introduction", 1)
    par = doc.add_paragraph()
    par.add_run("The budget is ")
    par.add_run("1\u202f200 k€").bold = True
    doc.add_paragraph("first bullet", style="List Bullet")
    kit.add_bookmark(doc, doc.add_heading("Details", 1), "details")
    kit.add_ref(doc, doc.add_paragraph("See "), "details")
    table = doc.add_table(3, 2)
    for i, row in enumerate([("Item", "Cost"), ("Servers", "10"), ("Total", "10")]):
        for j, v in enumerate(row):
            table.cell(i, j).text = v
    table.cell(2, 0).merge(table.cell(2, 1))
    doc.add_paragraph("x" * 400)
    doc.sections[0].footer.paragraphs[0].text = "Page "
    kit.add_field(doc.sections[0].footer.paragraphs[0], "PAGE", "1")
    kit.add_toc(doc.paragraphs[0])
    Image.new("RGB", (40, 20), "blue").save(tmp_path / "i.png")
    kit.add_image(doc, tmp_path / "i.png", doc.paragraphs[-1], alt="")
    doc.add_comment(doc.paragraphs[2].runs[0], text="check the figure", author="Dana")
    doc.add_paragraph("Client: ")._p.append(
        parse_xml(
            f'<w:sdt {nsdecls("w")}><w:sdtPr><w:alias w:val="Client"/><w:tag w:val="client"/>'
            "<w:showingPlcHdr/><w:text/></w:sdtPr><w:sdtContent><w:r><w:t>Click</w:t></w:r></w:sdtContent></w:sdt>"
        )
    )
    path = tmp_path / "report.docx"
    doc.save(str(path))
    return path


def test_inventory_lists_what_a_planner_needs(tmp_path):
    md = inventory.inventory(report(tmp_path))
    assert "## REVIEW MARKUP\n\nnone" in md
    assert "| 0 | new_page | 21.0 × 29.7 | portrait | 2.5 / 2.5 / 2.5 / 2.5 |" in md
    assert "- H1 [" in md and "- Title [0] Annual report" in md
    assert "[2] Normal | The budget is 1\u202f200 k€ ⟨2 runs⟩" not in md  # index follows the TOC field paragraph
    assert "| The budget is 1\u202f200 k€ ⟨2 runs⟩" in md
    assert "List Bullet | first bullet ⟨list⟩" in md
    assert "⟨bookmark details⟩" in md and "field REF" in md
    assert "…" in md and "x" * 400 not in md  # long text is truncated
    assert "### Table 0: 3 rows × 2 cols" in md and "merged cells: yes" in md
    assert "header: Item | Cost" in md and "- row 1: Servers | 10" in md
    assert "footer: Page 1 ⟨fields: PAGE⟩" in md
    assert "alt: MISSING" in md
    assert "`REF details \\h` cached: Details" in md
    assert "`TOC" in md and "NO CACHED RESULT" in md
    assert "Dana: check the figure" in md
    assert "tag=client title=Client [plain text] PLACEHOLDER" in md


def test_inventory_review_markup_section_is_prominent_and_counts_per_part(tmp_path):
    doc = load(None)
    p = doc.add_paragraph("a")
    p._p.append(parse_xml(f'<w:ins {nsdecls("w")} w:id="1" w:author="Zed"><w:r><w:t>x</w:t></w:r></w:ins>'))  # pyright: ignore[reportArgumentType]
    doc.sections[0].footer.paragraphs[0]._p.append(
        parse_xml(f'<w:del {nsdecls("w")} w:id="2" w:author="Zed"><w:r><w:delText>y</w:delText></w:r></w:del>')  # pyright: ignore[reportArgumentType]
    )
    path = tmp_path / "t.docx"
    doc.save(str(path))
    md = inventory.inventory(path)
    assert md.index("## REVIEW MARKUP") < md.index("## Page setup")
    assert "**STOP" in md and "- document: 1 ins" in md and "- footer1.xml: 1 del" in md and "authors: Zed" in md


def test_inventory_range_limits_body_and_tables_but_not_the_other_sections(tmp_path):
    path = report(tmp_path)
    full = inventory.inventory(path)
    part = inventory.inventory(path, "0-1")
    assert "Annual report" in part and "first bullet" not in part and "first bullet" in full
    assert "### Table 0" not in part and "## Fields" in part
    assert inventory.parse_range("2,4-5,9", 6) == {2, 4, 5}
    assert inventory.parse_range(None, 3) == {0, 1, 2}


def test_inventory_cli_writes_the_file(tmp_path):
    out = tmp_path / "inventory.md"
    inventory.main([str(report(tmp_path)), "-o", str(out)])
    assert out.read_text().startswith("# Inventory: report.docx")


# ---------------------------------------------------------------- docx_theme


def test_theme_resolves_theme_fonts_colours_and_inheritance(blank):
    data = theme.extract(blank)
    assert data["theme_fonts"] == {"major": "Calibri", "minor": "Cambria"}
    styles = data["styles"]
    assert styles["Normal"]["font"] == "Cambria" and styles["Normal"]["size_pt"] == 11
    assert styles["Normal"]["line_spacing"] == 1.15 and styles["Normal"]["space_after_pt"] == 10
    h1 = styles["Heading 1"]
    assert (h1["font"], h1["size_pt"], h1["bold"], h1["color"]) == (
        "Calibri",
        14,
        True,
        "365F91",
    )  # color falls back to theme
    assert styles["Heading 2"]["based_on"] == "Normal"
    assert data["pages"][0]["margins_cm"] == {"top": 2.5, "right": 2.5, "bottom": 2.5, "left": 2.5}
    assert data["fonts"] == {"heading": "Calibri", "body": "Cambria"}


def test_theme_lists_used_styles_with_counts_and_suggests_the_palette_from_explicit_colours(tmp_path):
    doc = load(new_doc.new_doc(tmp_path / "t.docx"))
    doc.styles["Heading 1"].font.color.rgb = RGBColor(0x0A, 0x23, 0x42)
    doc.add_heading("One", 1)
    doc.add_paragraph("a", style="List Number")
    doc.add_paragraph("b", style="List Number")
    for _ in range(2):
        cell = doc.add_table(1, 1).cell(0, 0)
        cell._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:fill="3FA7B8"/>'))
    doc.add_paragraph().add_run("grey").font.color.rgb = RGBColor(0x88, 0x88, 0x88)
    path = tmp_path / "t.docx"
    doc.save(str(path))
    data = theme.extract(path)
    assert data["styles"]["List Number"]["uses"] == 2
    assert data["palette"]["primary"] == "0A2342" and data["palette"]["secondary"] == "3FA7B8"
    assert data["used_fills"] == {"3FA7B8": 2} and data["table_styles"]


def test_theme_cli_json_feeds_use_theme(tmp_path, blank):
    out = tmp_path / "theme.json"
    theme.main([str(blank), "-o", str(out)])
    saved = dict(kit.T), dict(kit.FONTS)
    try:
        kit.use_theme(out)
        assert kit.T["primary"] == json.loads(out.read_text())["palette"]["primary"]
        assert kit.FONTS == {"heading": "Calibri", "body": "Cambria"}
    finally:
        kit.T.clear()
        kit.T.update(saved[0])
        kit.FONTS.clear()
        kit.FONTS.update(saved[1])
