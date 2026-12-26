import difflib
import re
import runpy
import shutil
import zipfile
from pathlib import Path
from typing import Any

import docx_decompile
import docx_inventory
import docx_kit as kit
import docx_new
import docx_rebuild
import pytest
from conftest import injected_names
from docx import Document
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_BREAK
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import parse_xml
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from lxml import etree
from PIL import Image

SCRIPTS = Path(docx_decompile.__file__).resolve().parent
FOOTNOTES = (
    '<w:footnotes xmlns:w="{w}">'
    '<w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>'
    '<w:footnote w:type="continuationSeparator" w:id="0"><w:p><w:r><w:continuationSeparator/></w:r></w:p>'
    '</w:footnote><w:footnote w:id="1"><w:p><w:pPr><w:pStyle w:val="FootnoteText"/></w:pPr><w:r><w:rPr>'
    '<w:rStyle w:val="FootnoteReference"/></w:rPr><w:footnoteRef/></w:r><w:r><w:t xml:space="preserve"> The source of '
    "this claim.</w:t></w:r></w:p></w:footnote>"
    "</w:footnotes>"
).format(w=kit.NS["w"])
SDT = (
    '<w:sdt xmlns:w="{w}"><w:sdtPr><w:alias w:val="Client"/><w:tag w:val="client"/><w:text/></w:sdtPr>'
    "<w:sdtContent><w:p><w:r><w:t>ACME Corp</w:t></w:r></w:p></w:sdtContent></w:sdt>"
).format(w=kit.NS["w"])
MATH = (
    '<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"><m:r><m:t>x+1</m:t></m:r></m:oMath>'
)


def load(path) -> Any:
    return Document(str(path))


def png(path, color=(200, 60, 60)):
    Image.new("RGB", (60, 30), color).save(path)
    return path


def rich_doc(tmp_path, name="rich.docx"):
    """A document with headings, formatted runs, lists, a merged/shaded table, TOC, bookmarks, links, an image, a
    content control, a footnote, two sections, a header/footer and a comment."""
    doc = load(docx_new.new_doc(tmp_path / name))
    for style in ("Footnote Text", "Footnote Reference"):
        kind = WD_STYLE_TYPE.PARAGRAPH if style == "Footnote Text" else WD_STYLE_TYPE.CHARACTER
        doc.styles.add_style(style, kind)
    doc.styles["Footnote Reference"].font.superscript = True
    sec = doc.sections[0]
    sec.header.paragraphs[0].text = "Rich header"
    kit.add_field(sec.footer.paragraphs[0], "PAGE", "1")
    doc.add_paragraph("Rich document", style="Title")
    kit.add_toc(doc.paragraphs[-1])
    doc.add_heading("Introduction", 1)
    body = doc.add_paragraph("Plain start, ")
    for text, fmt in (
        ("bold", {"bold": True}),
        (" italic", {"italic": True}),
        (" underlined", {"underline": True}),
        (" struck", {"strike": True}),
    ):
        run = body.add_run(text)
        for key, value in fmt.items():
            setattr(run.font, key, value)
    red = body.add_run(" red 14pt Arial")
    red.font.color.rgb, red.font.size, red.font.name = RGBColor(0xC0, 0, 0), Pt(14), "Arial"
    body.add_run(" sub").font.subscript = True
    body.add_run(" sup").font.superscript = True
    body.add_run(" tab\tstop and\nline break").font.highlight_color = 7
    body.paragraph_format.alignment = 1
    body.paragraph_format.space_after = Pt(12)
    body.paragraph_format.left_indent = Pt(36)
    body.paragraph_format.first_line_indent = Pt(-18)
    body.paragraph_format.keep_with_next = True
    kit.add_hyperlink(doc, body, " site", url="https://example.com/a?b=1")
    kit.add_bookmark(doc, doc.add_paragraph("Bookmarked paragraph"), "target_para")
    ref = doc.add_paragraph("See: ")
    kit.add_ref(doc, ref, "target_para")
    kit.add_hyperlink(doc, ref, " internal", anchor="target_para")
    ref.add_run(" 1")._r.append(parse_xml(f'<w:footnoteReference xmlns:w="{kit.NS["w"]}" w:id="1"/>'))
    notes_ct = "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"
    doc.part.relate_to(
        Part(PackURI("/word/footnotes.xml"), notes_ct, FOOTNOTES.encode(), doc.part.package), RT.FOOTNOTES
    )
    doc.add_paragraph("bullet one", style="List Bullet")
    doc.add_paragraph("bullet two", style="List Bullet")
    doc.add_paragraph("numbered", style="List Number")
    doc.add_heading("Data", 1)
    cap = kit.add_caption(doc.paragraphs[-1], "Table", "Figures", where="after")
    table = kit.add_table(
        doc, [["Name", "Q1", "Q2"], ["Alpha", "1", "2"], ["Beta", "3", "4"], ["Gamma", "5", "6"]], after=cap
    )
    table.cell(0, 0).merge(table.cell(0, 1))
    table.cell(1, 2).merge(table.cell(2, 2))
    kit.shade_cell(table.cell(3, 0), "D9E2F3")
    doc.add_paragraph("")
    run = doc.add_paragraph().add_run()
    run.add_picture(str(png(tmp_path / "pic.png")), width=Cm(3))
    kit.xp(run._r, ".//wp:docPr")[0].set("descr", "A red box")
    doc.element.body.insert(len(doc.element.body) - 1, parse_xml(SDT))
    doc.add_paragraph("Equation: ")._p.append(parse_xml(MATH))
    doc.add_paragraph("Last of section one").add_run().add_break(WD_BREAK.PAGE)
    new = doc.add_section(WD_SECTION.NEW_PAGE)
    new.orientation, new.page_width, new.page_height = WD_ORIENT.LANDSCAPE, Cm(29.7), Cm(21)
    doc.add_paragraph("Landscape section")
    doc.add_comment(doc.paragraphs[-1].runs, text="Please check", author="Ann")
    doc.save(str(tmp_path / name))
    return tmp_path / name


NSD = " ".join(f'xmlns:{k}="{v}"' for k, v in {**kit.NS, **docx_rebuild.XMLNS}.items())
FLOAT = (
    '<w:r><w:drawing><wp:anchor distT="0" distB="0" distL="0" distR="0" simplePos="0" relativeHeight="1" behindDoc="0" '
    'locked="0" layoutInCell="1" allowOverlap="1"><wp:simplePos x="0" y="0"/><wp:positionH relativeFrom="column">'
    '<wp:posOffset>0</wp:posOffset></wp:positionH><wp:positionV relativeFrom="paragraph"><wp:posOffset>0</wp:posOffset>'
    '</wp:positionV><wp:extent cx="720000" cy="360000"/><wp:wrapSquare wrapText="bothSides"/>'
    '<wp:docPr id="77" name="Float" descr="floating"/><a:graphic><a:graphicData '
    'uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic><pic:nvPicPr><pic:cNvPr id="77" '
    'name="f.png"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/>'
    '</a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="720000" cy="360000"/></a:xfrm>'
    '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:anchor>'
    "</w:drawing></w:r>"
)
EDGE_BODY = [
    # block content control holding a Word-style TOC whose field spans three paragraphs
    '<w:sdt><w:sdtPr><w:docPartObj><w:docPartGallery w:val="Table of Contents"/><w:docPartUnique/></w:docPartObj>'
    '</w:sdtPr><w:sdtContent><w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Contents</w:t></w:r></w:p>'
    '<w:p><w:pPr><w:pStyle w:val="TOC1"/></w:pPr><w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText '
    'xml:space="preserve"> TOC \\o "1-3" \\h </w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>'
    '<w:hyperlink w:anchor="_Toc1" w:history="1"><w:r><w:t>Chapter</w:t></w:r><w:r><w:tab/></w:r><w:r><w:fldChar '
    'w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> PAGEREF _Toc1 \\h </w:instrText></w:r><w:r>'
    '<w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>1</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r>'
    '</w:hyperlink></w:p><w:p><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p></w:sdtContent></w:sdt>',
    '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:bookmarkStart w:id="50" w:name="_Toc1"/><w:r><w:t>Chapter</w:t>'
    '</w:r><w:bookmarkEnd w:id="50"/></w:p>',
    '<w:p><w:fldSimple w:instr=" DATE \\@ &quot;d MMMM yyyy&quot; "><w:r><w:rPr><w:b/></w:rPr><w:t>1 January 2026'
    "</w:t></w:r></w:fldSimple></w:p>",
    '<w:p><w:hyperlink w:anchor="_Toc1"><w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve">bold </w:t></w:r>'
    "<w:r><w:rPr><w:i/></w:rPr><w:t>italic link</w:t></w:r></w:hyperlink></w:p>",
    '<w:p><w:r><w:t xml:space="preserve">Date: </w:t></w:r><w:sdt><w:sdtPr><w:alias w:val="When"/><w:date/></w:sdtPr>'
    "<w:sdtContent><w:r><w:t>2026-01-01</w:t></w:r></w:sdtContent></w:sdt></w:p>",
    '<w:p><w:r><w:pict><v:shape id="box" style="width:80pt;height:20pt"><v:textbox><w:txbxContent><w:p><w:r>'
    "<w:t>Boxed</w:t></w:r></w:p></w:txbxContent></v:textbox></v:shape></w:pict></w:r></w:p>",
    '<w:p><w:pPr><w:pBdr><w:bottom w:val="single" w:sz="6" w:space="1" w:color="auto"/></w:pBdr><w:shd w:val="clear" '
    'w:color="auto" w:fill="EEEEEE"/><w:tabs><w:tab w:val="left" w:pos="1440"/></w:tabs><w:spacing w:before="120" '
    'w:after="60" w:line="276" w:lineRule="auto"/><w:ind w:left="720" w:hanging="360"/></w:pPr><w:r><w:rPr>'
    '<w:rFonts w:ascii="Georgia" w:hAnsi="Georgia"/><w:caps/><w:color w:val="1F4E79" w:themeColor="accent1" '
    'w:themeShade="BF"/><w:sz w:val="23"/><w:u w:val="double"/></w:rPr><w:t>Shaded</w:t></w:r></w:p>',
    '<w:p><w:r><w:t xml:space="preserve">Caf\u00e9 \u201cquoted\u201d it\'s "dq" back\\slash\u00a0nbsp\u202fnnbsp '
    '\U0001f600 </w:t></w:r><w:r><w:noBreakHyphen/><w:t>x</w:t></w:r><w:r><w:br w:type="column"/></w:r></w:p>',
    '<w:p><w:bookmarkStart w:id="90" w:name="span"/><w:r><w:t>one</w:t></w:r></w:p>',
    '<w:p><w:r><w:t>two</w:t></w:r><w:bookmarkEnd w:id="90"/></w:p>',
]
for _ in range(3):  # runs sharing one format become a shared constant
    EDGE_BODY.append(
        '<w:p><w:r><w:rPr><w:b/><w:color w:val="C00000"/><w:sz w:val="28"/></w:rPr><w:t>red </w:t></w:r><w:r><w:rPr>'
        '<w:b/><w:color w:val="C00000"/><w:sz w:val="28"/></w:rPr><w:t>again</w:t></w:r></w:p>'
    )


def edge_doc(tmp_path, name="edge.docx"):
    """A document with the awkward cases: a TOC spanning paragraphs inside a content control, fldSimple, bookmarks
    across paragraphs, raw-XML formatting, a nested table, a floating and a cropped picture, an endnote."""
    doc = load(docx_new.new_doc(tmp_path / name))
    rid, _ = doc.part.get_or_add_image(str(png(tmp_path / "f.png", (60, 160, 60))))
    sect = doc.element.body[-1]
    for xml in EDGE_BODY:
        sect.addprevious(parse_xml(_ns(xml)))
    doc.add_paragraph("Floating: ")._p.append(parse_xml(_ns(FLOAT.format(rid=rid))))
    vml = f'<w:r><w:pict><v:shape id="vml" style="width:20pt;height:20pt"><v:imagedata r:id="{rid}"/></v:shape></w:pict></w:r>'
    doc.add_paragraph("Legacy: ")._p.append(parse_xml(_ns(vml)))
    run = doc.add_paragraph("Cropped: ").add_run()
    run.add_picture(str(png(tmp_path / "c.png")), width=Cm(2))
    kit.xp(run._r, ".//a:blip")[0].addnext(parse_xml(f'<a:srcRect xmlns:a="{kit.NS["a"]}" l="10000"/>'))
    kit.xp(run._r, ".//wp:docPr")[0].set("descr", "cropped")
    outer = doc.add_table(rows=1, cols=2)
    outer.style = "Table Grid"
    outer.cell(0, 0).text = "outer"
    outer.cell(0, 1).add_table(rows=2, cols=2).cell(1, 1).text = "inner"
    doc.add_paragraph("after table")
    endnotes = FOOTNOTES.replace("footnote", "endnote").replace("FootnoteText", "Normal")
    ct = "application/vnd.openxmlformats-officedocument.wordprocessingml.endnotes+xml"
    doc.part.relate_to(Part(PackURI("/word/endnotes.xml"), ct, endnotes.encode(), doc.part.package), RT.ENDNOTES)
    doc.add_paragraph("End")._p.append(parse_xml(_ns('<w:r><w:endnoteReference w:id="1"/></w:r>')))
    doc.save(str(tmp_path / name))
    return tmp_path / name


def _ns(xml):
    """XML with every namespace the fixtures use declared on the root element."""
    return re.sub(r"^<([\w:]+)", rf"<\1 {NSD}", xml, count=1)


# ---------------------------------------------------------------- helpers


def decompile(tmp_path, src, capsys=None):
    """Work folder tmp/work/job/doc with source.<ext> and the script generated from it; returns (script, source)."""
    folder = tmp_path / "work" / "job" / "doc"
    folder.mkdir(parents=True, exist_ok=True)
    source = folder / f"source{Path(src).suffix}"
    shutil.copy(src, source)
    docx_decompile.main([str(source), "-o", str(folder / "build_from_scratch.py")])
    return folder / "build_from_scratch.py", source


def run_script(script, monkeypatch):
    """Run a generated script as `python3 build_from_scratch.py` would, minus the Word round trip."""
    monkeypatch.setenv("DOCX_KIT", str(SCRIPTS))
    monkeypatch.setattr(kit, "refresh_fields", lambda path: True)
    runpy.run_path(str(script), run_name="__main__")
    return next((script.parent / "out").glob("doc.*"))


def normalised_inventory(path):
    """Inventory without its title line and without run counts (identical-format runs are merged on purpose)."""
    md = docx_inventory.inventory(path).split("\n", 1)[1]
    return re.sub(r", \d+ runs⟩", "⟩", re.sub(r" ⟨\d+ runs⟩", "", md))


def differences(a, b):
    """The lines that differ between two inventories, as '-old' / '+new'."""
    lines = difflib.unified_diff(a.splitlines(), b.splitlines(), lineterm="", n=0)
    return [x for x in lines if x[0] in "+-" and not x.startswith(("---", "+++"))]


def signature(doc):
    """Style, paragraph format and direct run formatting of every body paragraph (equal neighbours merged)."""
    out = []
    for p in kit.paragraphs(doc):
        f = p.paragraph_format
        fmt = (f.alignment, f.space_before, f.space_after, f.left_indent, f.first_line_indent, f.keep_with_next)
        runs = []
        for r in p.runs:
            look = (r.bold, r.italic, r.underline, r.font.strike, r.font.color.rgb, r.font.size, r.font.name)
            if r.text and runs and runs[-1][1:] == look:
                runs[-1] = (runs[-1][0] + r.text, *look)
            elif r.text:
                runs.append((r.text, *look))
        out.append((p.style.name if p.style else None, fmt, runs))
    return out


def table_properties(doc):
    """Canonical XML of every table, row and cell property container."""
    sel = ".//w:tblPr | .//w:trPr | .//w:tcPr | .//w:tblGrid"
    return [etree.tostring(el, method="c14n") for t in kit.tables(doc) for el in kit.xp(t._tbl, sel)]


# ---------------------------------------------------------------- round trips


def test_rich_document_round_trips_and_only_the_reported_comment_is_lost(tmp_path, monkeypatch, capsys):
    src = rich_doc(tmp_path)
    script, source = decompile(tmp_path, src)
    assert "NOT REPRODUCED: comment by Ann: 'Please check' (para 17)" in capsys.readouterr().out
    text = script.read_text()
    assert "NOT REPRODUCED:\n  - comment by Ann" in text.split('"""')[1]
    assert "# NOT REPRODUCED: comment by Ann" in text
    rebuilt = run_script(script, monkeypatch)
    assert differences(normalised_inventory(source), normalised_inventory(rebuilt)) == [
        "-- para 17 #0 Ann: Please check",
        "+none",
    ]
    a, b = load(source), load(rebuilt)
    assert signature(a) == signature(b)
    assert table_properties(a) == table_properties(b)
    assert [s.page_width for s in a.sections] == [s.page_width for s in b.sections]
    assert [s.orientation for s in a.sections] == [s.orientation for s in b.sections]
    assert b.sections[0].header.paragraphs[0].text == "Rich header"


def test_generated_script_is_a_readable_one_call_per_element_build_script(tmp_path):
    src = rich_doc(tmp_path)
    script, _ = decompile(tmp_path, src)
    text = script.read_text()
    compile(text, str(script), "exec")
    assert text.startswith('r"""') and "TEMPLATE" in text.split('"""')[1]
    for line in (
        "HERE = Path(__file__).resolve().parent",
        'os.environ.get("DOCX_KIT", str(HERE.parents[2] / ".agents/skills/docx/scripts"))',
        "from docx_kit import *  # noqa: E402",
        "from docx_rebuild import *  # noqa: E402",
        "doc = open_template(source)",
        'out = HERE / "out" / f"{HERE.name}{source.suffix}"',
        "refresh_fields(out)",
        "# --- Heading 1: Introduction",
        'para(doc, "Introduction", style="Heading 1")',
        'run(p, " red 14pt Arial", font="Arial", color="C00000", size=14)',
        'link(p, " site", url="https://example.com/a?b=1", style="Hyperlink")',
        'link(p, " internal", anchor="target_para", style="Hyperlink")',
        'bookmark(p, "target_para")',
        'field(p, "REF target_para \\\\h", "Bookmarked paragraph")',
        "# table 0: 4 rows x 3 cols",
        'cell(r, "Gamma", width=151.2, fill="D9E2F3")',
        "c = cell(r, width=302.4, span=2)",
        'vmerge="restart"',
        'with note(p, "footnote") as n:',
        "with content_control(doc, xml=",
        "section_break(p, ",
    ):
        assert line in text, line
    assert 'print(f"built {out}' in text
    assert (script.parent / "assets" / "image1.png").read_bytes() == (
        script.parent / "assets" / "image1.png"
    ).read_bytes()


def test_pictures_are_written_next_to_the_script_and_keep_size_and_alt_text(tmp_path, monkeypatch):
    script, source = decompile(tmp_path, rich_doc(tmp_path))
    asset = script.parent / "assets" / "image1.png"
    assert asset.read_bytes() == (tmp_path / "pic.png").read_bytes()
    rebuilt = load(run_script(script, monkeypatch))
    (shape,) = rebuilt.inline_shapes
    assert (shape.width, shape.height) == (Cm(3), Cm(1.5)) and "A red box" in rebuilt.element.xml


def test_awkward_cases_round_trip_and_the_unsupported_ones_are_reported(tmp_path, monkeypatch, capsys):
    script, source = decompile(tmp_path, edge_doc(tmp_path))
    out = capsys.readouterr().out
    legacy = "NOT REPRODUCED: run content with relationships to other parts (chart, SmartArt, object...) (para 16)"
    assert legacy in out
    text = script.read_text()
    assert text.count("# NOT REPRODUCED:") == 1 and "anchor='<wp:anchor" in text and "crop=(10, 0, 0, 0)" in text
    assert "field_open(p1, 'TOC \\\\o \"1-3\" \\\\h')" in text and "field_close(p1)" in text
    assert 'bookmark_start(p, "span")' in text and 'bookmark_end(p, "span")' in text
    assert 'R1 = dict(bold=True, color="C00000", size=14)' in text and text.count("fmt=R1") == 3 and "R2" not in text
    assert 'para(doc, "Shaded", ' in text and 'fmt=dict(font="Georgia", caps=True' in text
    assert "simple=True, bold=True" in text and "raw(p, '<w:r><w:pict>" in text
    rebuilt = run_script(script, monkeypatch)
    assert differences(normalised_inventory(source), normalised_inventory(rebuilt)) == [
        "-[16] Normal | Legacy: ⟨image⟩",
        "+[16] Normal | Legacy:",
    ]
    a, b = load(source), load(rebuilt)
    assert kit.xp(b.element, "//wp:anchor/wp:wrapSquare") and kit.xp(b.element, "//a:srcRect[@l='10000']")
    assert [p.text for p in kit.paragraphs(a)] == [p.text for p in kit.paragraphs(b)]
    assert signature(a) == signature(b)
    assert table_properties(a) == table_properties(b)
    assert len(kit.xp(b.element, "//w:tbl//w:tbl")) == 1 and kit.xp(b.element, "//w:sdt//w:sdt") == []
    assert [f.instr.strip() for f in kit.iter_fields(b.element)] == [
        f.instr.strip() for f in kit.iter_fields(a.element)
    ]
    assert kit.bookmark_text(b, "span") == "one\ntwo" and kit.xp(b.element, "//w:noBreakHyphen")
    assert kit.xp(b.element, "//w:endnoteReference") and b"The source of this claim" in endnotes(rebuilt)
    assert kit.xp(b.element, "//w:br[@w:type='column']") and kit.xp(b.element, "//w:pBdr")


def endnotes(path):
    with zipfile.ZipFile(path) as z:
        return z.read("word/endnotes.xml")


def test_rebuilding_twice_gives_the_same_document(tmp_path, monkeypatch):
    script, _ = decompile(tmp_path, rich_doc(tmp_path))

    def body():
        with zipfile.ZipFile(run_script(script, monkeypatch)) as z:
            return z.read("word/document.xml"), z.read("word/footnotes.xml")

    assert body() == body()


def test_a_dotx_template_is_rebuilt_as_a_dotx(tmp_path, monkeypatch):
    src = tmp_path / "t.dotx"
    kit.save_doc(load(rich_doc(tmp_path)), src)
    script, _ = decompile(tmp_path, src)
    rebuilt = run_script(script, monkeypatch)
    assert rebuilt.suffix == ".dotx" and b"wordprocessingml.template.main+xml" in zipfile.ZipFile(rebuilt).read(
        "[Content_Types].xml"
    )
    assert kit.paragraphs(kit.open_doc(rebuilt))[0].text == "Rich document"


def test_tracked_changes_stop_the_generator_with_the_kits_message(tmp_path):
    doc = load(docx_new.new_doc(tmp_path / "t.docx"))
    doc.add_paragraph("kept").add_run("x")
    doc.paragraphs[0]._p.append(parse_xml(_ns('<w:ins w:id="1" w:author="Zed"><w:r><w:t>new</w:t></w:r></w:ins>')))
    doc.save(str(tmp_path / "t.docx"))
    with pytest.raises(SystemExit, match=r"tracked changes.*Zed.*STOP and ask the user"):
        docx_decompile.main([str(tmp_path / "t.docx"), "-o", str(tmp_path / "out" / "s.py")])
    assert not (tmp_path / "out" / "s.py").exists()


def test_decompiling_again_overwrites_the_script_and_drops_stale_assets(tmp_path):
    script, source = decompile(tmp_path, rich_doc(tmp_path))
    (script.parent / "assets" / "stale.png").write_bytes(b"x")
    script.write_text("# edited")
    docx_decompile.main([str(source), "-o", str(script)])
    assert script.read_text().startswith('r"""') and not (script.parent / "assets" / "stale.png").exists()
    assert (script.parent / "assets" / "image1.png").exists()


def test_a_document_without_pictures_gets_no_assets_folder_and_says_nothing_was_lost(tmp_path, capsys):
    path = docx_new.new_doc(tmp_path / "plain.docx")
    doc = load(path)
    doc.add_paragraph("hello")
    doc.save(str(path))
    script, _ = decompile(tmp_path, path)
    assert "NOT REPRODUCED" not in capsys.readouterr().out
    assert not (script.parent / "assets").exists() and "nothing: every element" in script.read_text()


# ---------------------------------------------------------------- the runtime


def test_runtime_writes_text_breaks_hyphens_and_rejects_unknown_properties(tmp_path):
    doc = docx_rebuild.open_template(docx_new.new_doc(tmp_path / "b.docx"))
    p = docx_rebuild.para(doc, align="right", keep_next=False, space_before=6)
    docx_rebuild.run(p, "a\tb\nc\fd\ve\u2011f\u00adg", bold=False, size=10.5)
    xml = p._p.xml
    for part in (
        '<w:jc w:val="right"/>',
        'w:before="120"',
        '<w:keepNext w:val="0"/>',
        "<w:tab/>",
        'w:type="page"',
        'w:type="column"',
        "<w:noBreakHyphen/>",
        "<w:softHyphen/>",
        '<w:sz w:val="21"/>',
        '<w:b w:val="0"/>',
    ):
        assert part in xml, part
    with pytest.raises(TypeError, match="unknown property 'bogus'"):
        docx_rebuild.para(doc, bogus=1)
    with pytest.raises(KeyError):
        docx_rebuild.para(doc, "x", style="No such style")


def test_runtime_orders_properties_by_schema_and_appends_before_the_last_section(tmp_path):
    doc = docx_rebuild.open_template(docx_new.new_doc(tmp_path / "b.docx"))
    p = docx_rebuild.para(
        doc,
        "x",
        indent_left=10,
        align="center",
        num_level=1,
        num_id=3,
        keep_next=True,
        xml='<w:shd w:val="clear" w:fill="EEEEEE"/>',
    )
    order = [kit.localname(c) for c in kit.xp(p._p, "./w:pPr/*")]
    assert order == ["keepNext", "numPr", "shd", "ind", "jc"]
    assert [kit.localname(c) for c in kit.xp(p._p, "./w:pPr/w:numPr/*")] == ["ilvl", "numId"]
    assert kit.localname(doc.element.body[-1]) == "sectPr" and doc.element.body[-2] is p._p


def test_runtime_stops_on_tracked_changes(tmp_path):
    doc = load(docx_new.new_doc(tmp_path / "t.docx"))
    doc.add_paragraph("")._p.append(
        parse_xml(_ns('<w:del w:id="1" w:author="A"><w:r><w:delText>x</w:delText></w:r></w:del>'))
    )
    doc.save(str(tmp_path / "t.docx"))
    with pytest.raises(kit.ReviewMarkupError):
        docx_rebuild.open_template(tmp_path / "t.docx")


NASTY = 'say """hi""" \'q\' \\n {x} back\\slash \\" tail\\'


def test_hostile_text_and_a_hostile_comment_give_a_script_that_runs(tmp_path, monkeypatch):
    src = tmp_path / "nasty.docx"
    docx_new.new_doc(src)
    d = Document(str(src))
    d.add_paragraph(NASTY)
    d.add_comment(d.paragraphs[-1].runs, text=NASTY + "\nsecond line", author='A"""b')
    d.save(str(src))
    script, _ = decompile(tmp_path, src)
    compile(script.read_text(), str(script), "exec")  # the NOT REPRODUCED list sits in the docstring
    rebuilt = Document(str(run_script(script, monkeypatch)))
    assert [p.text for p in rebuilt.paragraphs if p.text] == [NASTY]


def test_heading_text_and_header_type_cannot_become_code(tmp_path):
    src = tmp_path / "hostile.docx"
    docx_new.new_doc(src)
    d = Document(str(src))
    heading = d.add_heading("x", 1)
    heading._p.xpath(".//w:t")[0].text = "x\nINJECTED_heading() #"
    d.sections[0].header.is_linked_to_previous = False
    d.add_section()  # the first section's properties move into a paragraph, which the script re-creates
    d.element.xpath(".//w:headerReference")[0].set(qn("w:type"), "default=1, x=INJECTED_type(), y")
    d.save(str(src))
    script, _ = decompile(tmp_path, src)
    assert injected_names(script) == []
