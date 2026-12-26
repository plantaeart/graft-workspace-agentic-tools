# pyright: reportOptionalMemberAccess=false, reportOptionalIterable=false, reportOptionalSubscript=false, reportArgumentType=false, reportAttributeAccessIssue=false, reportCallIssue=false, reportRedeclaration=false, reportOperatorIssue=false, reportIndexIssue=false
# (generators walk untyped lxml/openpyxl trees; None and union types are exercised by the round-trip tests)
"""pptx_decompile: deck -> script -> deck. The rebuilt deck must say the same as the original, except what is reported."""

import ast
import io
import os
import subprocess
import sys
import zipfile
from collections import Counter
from pathlib import Path

import pptx_decompile as dec
import pptx_inventory as inventory
import pptx_kit as kit
import pptx_new
import pptx_rebuild as rb
import pytest
from conftest import injected_names
from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls, qn
from pptx.util import Emu, Pt

SCRIPTS = Path(dec.__file__).parent
BOOKKEEPING = {"dirty", "err", "smtClean"}  # editor state the script does not carry
SCHEMA_DEFAULTS = {"rtlCol", "firstRow", "lastRow", "firstCol", "lastCol", "bandRow", "bandCol"}  # "0" = absent


def png(w=120, h=80):
    im = Image.new("RGB", (w, h), (200, 60, 60))
    im.paste((60, 90, 200), (0, 0, w, h // 2))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def make_deck(path):
    """A deck with every kind of element the script supports (and python-pptx can make)."""
    pptx_new.new_deck(path)
    prs = Presentation(str(path))
    lay = {lay.name: lay for lay in prs.slide_layouts}
    # 1: placeholders, run formatting, links, bullets levels, line break, notes
    s1 = prs.slides.add_slide(lay["Title and Content"])
    title = s1.shapes.title
    assert title is not None
    title.text_frame.text = "Roadmap 2026"
    p = title.text_frame.paragraphs[0]
    p.runs[0].font.bold, p.runs[0].font.size = True, Pt(36)
    p.runs[0].font.color.rgb = RGBColor(0x1F, 0x3A, 0x5F)
    r = p.add_run()
    r.text = " (draft)"
    r.font.italic, r.font.name = True, "Georgia"
    r.hyperlink.address = "https://example.com/roadmap"
    body = s1.placeholders[1].text_frame
    body.text = "First point with a link"
    body.paragraphs[0].runs[0].hyperlink.address = "https://example.com"
    for lvl, t in ((1, "Nested point"), (2, "Third level")):
        q = body.add_paragraph()
        q.text, q.level = t, lvl
    q = body.add_paragraph()
    q.add_run().text = "Line one"
    q._p.append(parse_xml(f"<a:br {nsdecls('a')}/>"))
    r2 = q.add_run()
    r2.text = "Line two"
    r2.font.underline, r2.font.size = True, Pt(14)
    q.alignment, q.space_before, q.line_spacing = PP_ALIGN.RIGHT, Pt(6), 1.2
    s1.notes_slide.notes_text_frame.text = "Speaker notes: mention the budget.\nSecond line."  # type: ignore[union-attr]
    # 2: shapes, theme colour, gradient, connector glued to two shapes, freeform, text box, slide link
    s2 = prs.slides.add_slide(lay["Title Only"])
    assert s2.shapes.title is not None
    s2.shapes.title.text_frame.text = "Shapes and connectors"
    a = kit.box(s2, 500000, 1500000, 2500000, 900000, [[("Alpha", 14, True, None, "c")]], fill="primary")
    a.rotation = 12
    b = kit.step(s2, 4000000, 1500000, 2200000, 700000, "Beta chevron")
    g = s2.shapes.add_shape(MSO_SHAPE.RECTANGLE, Emu(7000000), Emu(1500000), Emu(2000000), Emu(900000))
    g.name = "Gradient box"
    g.fill.gradient()
    g.fill.gradient_angle = 45
    g.fill.gradient_stops[0].color.rgb = RGBColor(0xFF, 0, 0)
    g.fill.gradient_stops[1].color.rgb = RGBColor(0, 0, 0xFF)
    g.text_frame.text = "Gradient"
    ov = s2.shapes.add_shape(MSO_SHAPE.OVAL, Emu(500000), Emu(3000000), Emu(1500000), Emu(1500000))
    ov.name = "Theme oval"
    ov.fill.solid()
    ov.fill.fore_color.theme_color = 6  # accent2
    ov.fill.fore_color.brightness = -0.25  # lumMod 75000
    ov.line.width = Pt(3)
    ov.line.dash_style = 4
    c1 = s2.shapes.add_connector(MSO_CONNECTOR.ELBOW, Emu(3000000), Emu(1950000), Emu(4000000), Emu(1850000))
    c1.begin_connect(a, 3)
    c1.end_connect(b, 1)
    c1.line.width = Pt(2)
    c1.line.color.rgb = RGBColor(0x55, 0x55, 0x55)
    kit.arrow(s2, 500000, 5000000, 4500000, 5000000, color="danger", w=38100, dash=True)
    kit.curve(s2, kit.s_curve(5500000, 4800000, 9500000, 3000000, n=20), w=34925)
    tb = s2.shapes.add_textbox(Emu(500000), Emu(5400000), Emu(4000000), Emu(500000))
    tb.name = "Footnote"
    tb.text_frame.text = "Source: internal \u2013 1\u202f100 \u20ac"
    tb.text_frame.vertical_anchor = MSO_ANCHOR.BOTTOM
    kit.link_to(g, s1)
    # 3: picture with crop and alt text; nested groups with a picture inside, group with its own child space
    s3 = prs.slides.add_slide(lay["Title Only"])
    assert s3.shapes.title is not None
    s3.shapes.title.text_frame.text = "Pictures and groups"
    pic = s3.shapes.add_picture(io.BytesIO(png()), Emu(500000), Emu(1500000), Emu(2400000), Emu(1600000))
    pic.name, pic.crop_left, pic.crop_bottom = "Logo", 0.1, 0.25
    pic._element.nvPicPr.cNvPr.set("descr", "A red and blue test picture")
    grp = s3.shapes.add_group_shape()
    grp.name = "Outer group"
    grp.shapes.add_shape(MSO_SHAPE.RECTANGLE, Emu(4000000), Emu(1500000), Emu(1500000), Emu(800000)).name = "In group 1"
    inner = grp.shapes.add_group_shape()
    inner.name = "Inner group"
    oval = inner.shapes.add_shape(MSO_SHAPE.OVAL, Emu(5800000), Emu(1600000), Emu(900000), Emu(900000))
    oval.name = "In inner"
    oval.text_frame.text = "in"
    inner.shapes.add_picture(io.BytesIO(png(40, 40)), Emu(6800000), Emu(1600000), Emu(600000), Emu(600000))
    ext = grp._element.grpSpPr.find(qn("a:xfrm")).find(qn("a:ext"))  # type: ignore[union-attr]
    ext.set("cx", str(int(ext.get("cx")) * 3 // 2))  # children are scaled: child space != group space
    # 4: table (merges, fills, borders), three charts, notes
    s4 = prs.slides.add_slide(lay["Title Only"])
    assert s4.shapes.title is not None
    s4.shapes.title.text_frame.text = "Table and charts"
    gf = s4.shapes.add_table(4, 4, Emu(500000), Emu(1400000), Emu(5600000), Emu(1600000))
    gf.name = "Plan"
    t = gf.table
    for i, w in enumerate((1200000, 1600000, 1400000, 1400000)):
        t.columns[i].width = Emu(w)
    for i in range(4):
        t.rows[i].height = Emu(400000)
        for j in range(4):
            t.cell(i, j).text = f"r{i}c{j}"
    t.cell(0, 0).merge(t.cell(0, 1))
    t.cell(0, 0).text = "Header spanning two"
    t.cell(1, 3).merge(t.cell(2, 3))
    t.cell(1, 3).text = "Tall"
    t.cell(3, 0).fill.solid()
    t.cell(3, 0).fill.fore_color.rgb = RGBColor(0xDD, 0xEE, 0xFF)
    t.cell(3, 1).text_frame.paragraphs[0].runs[0].font.bold = True
    kit.cell_borders(t.cell(2, 1), "FF0000", 19050)
    t.cell(2, 2).vertical_anchor = MSO_ANCHOR.MIDDLE
    cd = CategoryChartData()
    cd.categories = ["Q1", "Q2", "Q3"]
    cd.add_series("Plan", (10, 14, 9))
    cd.add_series("Actual", (8, 15, 11))
    ch = s4.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED, Emu(6400000), Emu(1400000), Emu(5000000), Emu(2800000), cd
    ).chart
    ch.has_title, ch.has_legend = True, True
    ch.chart_title.text_frame.text = "Plan vs actual"
    ch.legend.position, ch.legend.include_in_layout = XL_LEGEND_POSITION.BOTTOM, False
    plot = ch.plots[0]
    plot.gap_width = 80
    plot.series[0].format.fill.solid()
    plot.series[0].format.fill.fore_color.rgb = RGBColor(0x1F, 0x3A, 0x5F)
    plot.has_data_labels = True
    plot.data_labels.number_format, plot.data_labels.number_format_is_linked = "0.0", False
    plot.data_labels.show_value = True
    ch.value_axis.maximum_scale = 20
    ch.value_axis.has_major_gridlines = True
    ch.value_axis.major_gridlines.format.line.color.rgb = RGBColor(0xDD, 0xDD, 0xDD)
    ch.category_axis.tick_labels.font.size = Pt(10)
    cd2 = CategoryChartData()
    cd2.categories = ["North", "South", "West"]
    cd2.add_series("Share", (0.5, 0.3, 0.2))
    pie = s4.shapes.add_chart(XL_CHART_TYPE.PIE, Emu(500000), Emu(3300000), Emu(3400000), Emu(2800000), cd2).chart
    pie.has_legend = True
    pie.plots[0].has_data_labels = True
    pie.plots[0].data_labels.show_percentage, pie.plots[0].data_labels.show_value = True, False
    for i, col in enumerate(("1F3A5F", "2E86C1", "F4B942")):
        pt = pie.plots[0].series[0].points[i]
        pt.format.fill.solid()
        pt.format.fill.fore_color.rgb = RGBColor.from_string(col)
    cd3 = CategoryChartData()
    cd3.categories = ["a", "b", "c", "d"]
    cd3.add_series("Trend", (1, 3, 2, 5))
    line = s4.shapes.add_chart(
        XL_CHART_TYPE.LINE_MARKERS, Emu(4200000), Emu(4300000), Emu(3600000), Emu(2200000), cd3
    ).chart
    line.has_legend = False
    s4.notes_slide.notes_text_frame.text = "Chart notes"  # type: ignore[union-attr]
    # 5: hidden slide, background, slide-number field; sections
    s5 = prs.slides.add_slide(lay["Title and Content"])
    assert s5.shapes.title is not None
    s5.shapes.title.text_frame.text = "Hidden appendix"
    s5._element.set("show", "0")
    bg = f'<p:bg {nsdecls("p", "a")}><p:bgPr><a:solidFill><a:srgbClr val="F4F7FA"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'
    s5._element.cSld.insert(0, parse_xml(bg))
    num = s5.shapes.add_textbox(Emu(10500000), Emu(6300000), Emu(1000000), Emu(300000))
    num.name = "Page"
    fld = f'<a:fld {nsdecls("a")} id="{{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}}" type="slidenum"><a:rPr lang="en-US" sz="1000"/><a:t>5</a:t></a:fld>'
    num.text_frame.paragraphs[0]._p.append(parse_xml(fld))
    prs.save(str(path))
    rb_prs = Presentation(str(path))
    rb.sections(rb_prs, [("Main", [1, 2, 3]), ("Backup", [4, 5])])
    rb_prs.save(str(path))
    return path


def signature(path):
    """Per slide: a multiset of (position, attributes, text) of its XML, without what the script leaves out
    on purpose (editor bookkeeping, ids, relationship ids, locks, empty containers, schema defaults)."""

    def build(el, parent):
        t = etree.QName(el).localname
        if (
            (t == "extLst" and parent in ("cSld", "nvPr"))
            or t in ("graphicFrameLocks", "spLocks", "picLocks", "grpSpLocks", "cxnSpLocks")
            or (t == "grpSpPr" and parent == "spTree")
            or (t in ("tcPr", "pPr", "rPr", "endParaRPr") and not len(el) and not set(el.attrib) - {"lang", "dirty"})
        ):
            return None
        attrs = tuple(
            sorted(
                (k, v)
                for k, v in el.attrib.items()
                if etree.QName(k).localname not in {"id", "embed", *BOOKKEEPING}
                and not (k in SCHEMA_DEFAULTS and v == "0")
                and (k, v) != ("wrap", "square")
            )
        )
        text = (el.text or "").strip() if not len(el) else ""
        if t == "v" and text:
            text = repr(float(text)) if text.replace(".", "", 1).lstrip("-").isdigit() else text
        kids = tuple(x for x in (build(c, t) for c in el if isinstance(c.tag, str)) if x is not None)
        return None if t in ("cNvGraphicFramePr", "extLst") and not kids else (t, attrs, text, kids)

    def flat(node, path, out):
        t, attrs, text, kids = node
        out[path + "/" + t, attrs, text] += 1
        for i, k in enumerate(kids):
            flat(k, f"{path}/{t}[{i}]", out)
        return out

    prs = Presentation(str(path))
    res = []
    for s in prs.slides:
        notes = s.notes_slide.notes_text_frame.text if s.has_notes_slide else ""  # type: ignore[union-attr]
        charts = [
            dec.spec_sig(sh.chart._chartSpace)  # type: ignore[union-attr]
            for sh in s.shapes
            if getattr(sh, "has_chart", False)
        ]
        res.append((flat(build(s._element, ""), "", Counter()), notes, charts, s.slide_layout.name, s.slide_id))
    return res


def run_script(doc):
    """Run <doc>/build_from_scratch.py like a user does; returns the built deck."""
    r = subprocess.run(
        [sys.executable, str(doc / "build_from_scratch.py")],
        capture_output=True,
        text=True,
        env={**os.environ, "PPTX_KIT": str(SCRIPTS)},
    )
    assert r.returncode == 0, r.stderr
    assert r.stdout.startswith("built ")
    return doc / "out" / f"{doc.name}.pptx"


@pytest.fixture
def doc(tmp_path):
    d = tmp_path / "work" / "job" / "doc"  # three levels below the repo root, like work/<job>/<doc>
    d.mkdir(parents=True)
    return d


@pytest.fixture
def decompiled(doc):
    src = make_deck(doc / "source.pptx")
    lost = dec.decompile(src, doc / "build_from_scratch.py")
    return doc, src, lost


def test_rebuilt_deck_says_the_same_as_the_original(decompiled):
    doc, src, lost = decompiled
    assert lost == []
    built = run_script(doc)
    a, b = signature(src), signature(built)
    assert len(a) == len(b) == 5
    for i, (x, y) in enumerate(zip(a, b, strict=True), 1):
        assert x[0] - y[0] == y[0] - x[0] == Counter(), f"slide {i}"
        assert x[1:4] == y[1:4]
    assert inventory.inventory(src).split("\n", 1)[1] == inventory.inventory(built).split("\n", 1)[1]


def test_sections_and_hidden_slide_survive(decompiled):
    doc, _, _ = decompiled
    built = Presentation(str(run_script(doc)))
    assert dec.sections_of(built) == [("Main", [1, 2, 3]), ("Backup", [4, 5])]
    assert built.slides[4]._element.get("show") == "0"


def test_script_reads_like_a_script(decompiled):
    doc, _, _ = decompiled
    text = (doc / "build_from_scratch.py").read_text(encoding="utf-8")
    assert text.startswith('"""Build script of this deck') and "Nothing was left out." in text
    assert 'sys.path.insert(0, os.environ.get("PPTX_KIT"' in text and "HERE = Path(__file__).resolve().parent" in text
    assert text.index("# --- slide 1") < text.index("# --- slide 5") and '# chart "Chart 3"' in text
    assert 'name="Gradient box"' in text and "1\\u202f100" in text  # texts and no-break spaces are explicit
    assert 'shape(g2, "ellipse", name="In inner"' in text  # nested group children are created on their group
    assert text.rstrip().endswith('print(f"built {out} ({len(prs.slides)} slides)")')


def test_rerunning_the_script_is_idempotent(decompiled):
    doc, _, _ = decompiled
    first = signature(run_script(doc))
    second = signature(run_script(doc))
    assert [x[:4] for x in first] == [x[:4] for x in second]
    assert sorted(p.name for p in (doc / "assets").iterdir()) == ["image1.png", "image2.png"]
    dec.decompile(doc / "source.pptx", doc / "build_from_scratch.py")  # overwrites script and assets
    assert [x[:4] for x in signature(run_script(doc))] == [x[:4] for x in first]


def test_edited_value_lands_in_the_rebuilt_deck(decompiled):
    doc, _, _ = decompiled
    script = doc / "build_from_scratch.py"
    script.write_text(script.read_text(encoding="utf-8").replace("Speaker notes: mention", "Edited notes: mention"))
    built = Presentation(str(run_script(doc)))
    assert built.slides[0].notes_slide.notes_text_frame.text.startswith("Edited notes")  # type: ignore[union-attr]


def test_slide_links_point_at_the_slide_object(decompiled):
    doc, _, _ = decompiled
    built = Presentation(str(run_script(doc)))
    box = next(sh for sh in built.slides[1].shapes if sh.name == "Gradient box")
    assert box.click_action.target_slide == built.slides[0]


def test_unreproducible_content_is_reported_three_times(doc, capsys):
    src = make_deck(doc / "source.pptx")
    prs = Presentation(str(src))
    s = prs.slides[1]
    s._element.append(parse_xml(f"<p:transition {nsdecls('p')} spd='slow'><p:fade/></p:transition>"))
    s._element.append(parse_xml(f"<p:timing {nsdecls('p')}><p:tnLst/></p:timing>"))
    smart = (
        f'<p:graphicFrame {nsdecls("p", "a")}><p:nvGraphicFramePr><p:cNvPr id="99" name="Diagram 9"/><p:cNvGraphicFramePr/>'
        '<p:nvPr/></p:nvGraphicFramePr><p:xfrm><a:off x="0" y="0"/><a:ext cx="10" cy="10"/></p:xfrm><a:graphic>'
        '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/diagram"/></a:graphic></p:graphicFrame>'
    )
    s.shapes._spTree.append(parse_xml(smart))
    prs.save(str(src))
    assert dec.main([str(src), "-o", str(doc / "build_from_scratch.py")]) is None
    printed = [ln for ln in capsys.readouterr().out.splitlines() if ln.startswith("NOT REPRODUCED:")]
    assert printed == [
        'NOT REPRODUCED: slide 2 "Shapes and connectors": slide transition',
        'NOT REPRODUCED: slide 2 "Shapes and connectors": animations',
        'NOT REPRODUCED: slide 2 "Shapes and connectors": SmartArt "Diagram 9"',
    ]
    text = (doc / "build_from_scratch.py").read_text(encoding="utf-8")
    docstring = ast.get_docstring(ast.parse(text)) or ""
    assert all(item[len("NOT REPRODUCED: ") :] in docstring for item in printed)
    assert text.count("# NOT REPRODUCED: SmartArt") == 1 and "# NOT REPRODUCED: animations" in text
    run_script(doc)  # the rest of the deck is still built


def test_chart_the_api_cannot_write_keeps_its_formatting_as_raw_xml(doc):
    src = make_deck(doc / "source.pptx")
    prs = Presentation(str(src))
    chart = next(sh for sh in prs.slides[3].shapes if sh.name == "Chart 3").chart  # type: ignore[union-attr]
    chart._chartSpace.insert(0, parse_xml(f'<c:roundedCorners {nsdecls("c")} val="1"/>'))
    prs.save(str(src))
    assert dec.decompile(src, doc / "build_from_scratch.py") == []
    text = (doc / "build_from_scratch.py").read_text(encoding="utf-8")
    assert "xml=CHART1" in text and "roundedCorners" in text
    rebuilt = Presentation(str(run_script(doc)))
    got = next(sh for sh in rebuilt.slides[3].shapes if sh.name == "Chart 3").chart  # type: ignore[union-attr]
    assert got._chartSpace.find(qn("c:roundedCorners")).get("val") == "1"  # type: ignore[union-attr]
    assert [list(s.values) for s in got.plots[0].series] == [[10, 14, 9], [8, 15, 11]]


def test_potx_is_read_and_named_in_the_script(doc):
    src = make_deck(doc / "source.pptx")
    potx = doc / "source.potx"
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(potx, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "[Content_Types].xml":
                data = data.replace(pptx_new.PPTX_CT.encode(), pptx_new.POTX_CT.encode())
            zout.writestr(item, data)
    dec.decompile(potx, doc / "build_from_scratch.py")
    assert 'template(HERE / "source.potx")' in (doc / "build_from_scratch.py").read_text(encoding="utf-8")
    assert len(Presentation(str(run_script(doc))).slides) == 5


def test_unknown_input_is_an_error(doc):
    with pytest.raises(SystemExit, match="no such file"):
        dec.main([str(doc / "nope.pptx"), "-o", str(doc / "x.py")])


def test_text_literals_keep_invisible_characters_visible():
    assert dec.qstr("1\u202f100 \u20ac\n") == '"1\\u202f100 €\\n"'
    assert dec.qstr('say "hi"') == "'say \"hi\"'"


def test_long_calls_wrap_like_ruff_format():
    call = dec.Call("shape", dec.Raw("s"), name="x" * 60, at=(1, 2, 3, 4), text=["a" * 50, "b" * 50])
    out = dec.fmt(call)
    assert out.splitlines()[0] == "shape(" and out.splitlines()[-1] == ")"
    assert all(len(ln) <= 120 for ln in out.splitlines())
    ns = {"shape": lambda *a, **k: (a, k), "s": 1}
    assert eval(out, ns) == eval(dec.one(call), ns)


def test_colour_specs_round_trip():
    for spec in (
        "1F3A5F",
        "accent1",
        "accent2 lumMod=75000 lumOff=25000",
        "sys:windowText:000000",
        "1F3A5F alpha=50000",
    ):
        assert dec.col(rb.color(spec)) == spec


NASTY = 'say """hi""" \'q\' \\n {x} back\\slash \\" tail\\ line\nbreak'


def test_hostile_text_survives_the_round_trip(doc):
    src = doc / "source.pptx"
    pptx_new.new_deck(src)
    prs = Presentation(str(src))
    s = prs.slides.add_slide(next(lay for lay in prs.slide_layouts if lay.name == "Title Only"))
    s.shapes.title.text_frame.text = NASTY
    s.notes_slide.notes_text_frame.text = NASTY
    prs.save(str(src))
    dec.decompile(src, doc / "build_from_scratch.py")
    rebuilt = Presentation(str(run_script(doc)))
    assert rebuilt.slides[0].shapes.title.text_frame.text == NASTY
    assert rebuilt.slides[0].notes_slide.notes_text_frame.text == NASTY


def test_chart_cache_without_point_count_keeps_its_points():
    c = "http://schemas.openxmlformats.org/drawingml/2006/chart"
    cache = etree.fromstring(
        f'<c:numCache xmlns:c="{c}"><c:pt idx="0"><c:v>3</c:v></c:pt><c:pt idx="2"><c:v>5</c:v></c:pt></c:numCache>'
    )
    assert dec.points_of(cache, float) == [3.0, None, 5.0]


def test_table_without_table_properties_is_rebuilt(doc):
    src = doc / "source.pptx"
    pptx_new.new_deck(src)
    prs = Presentation(str(src))
    s = prs.slides.add_slide(next(lay for lay in prs.slide_layouts if lay.name == "Blank"))
    tbl = s.shapes.add_table(2, 2, Emu(0), Emu(0), Emu(3000000), Emu(800000)).table
    tbl.cell(0, 0).text, tbl.cell(1, 1).text = "head", "value"
    tbl._tbl.remove(tbl._tbl.tblPr)  # optional in the schema
    prs.save(str(src))
    dec.decompile(src, doc / "build_from_scratch.py")
    rebuilt = Presentation(str(run_script(doc)))
    cells = next(sh for sh in rebuilt.slides[0].shapes if sh.has_table).table
    assert (cells.cell(0, 0).text, cells.cell(1, 1).text) == ("head", "value")


def test_names_with_line_breaks_stay_inside_their_comments(doc):
    src = doc / "source.pptx"
    pptx_new.new_deck(src)
    prs = Presentation(str(src))
    s = prs.slides.add_slide(next(lay for lay in prs.slide_layouts if lay.name == "Blank"))

    def payload(kind):
        return f"x\nINJECTED_{kind}() #"

    group = s.shapes.add_group_shape()
    a = group.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, 100, 100)
    group.name = payload("group")
    picture = s.shapes.add_picture(io.BytesIO(png()), 0, 0)
    picture.name = payload("picture")
    s.shapes.add_table(2, 2, 0, 0, 3000000, 800000).name = payload("table")
    data = CategoryChartData()
    data.categories = ["a"]
    data.add_series("s", [1])
    s.shapes.add_chart(XL_CHART_TYPE.PIE, 0, 0, 3000000, 3000000, data).name = payload("chart")
    line = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, 0, 0, 100, 100)
    line.begin_connect(a, 0)
    prs.save(str(src))
    dec.decompile(src, doc / "build_from_scratch.py")
    assert injected_names(doc / "build_from_scratch.py") == []


def test_a_connection_index_that_is_not_a_number_is_refused(doc):
    src = doc / "source.pptx"
    pptx_new.new_deck(src)
    prs = Presentation(str(src))
    s = prs.slides.add_slide(next(lay for lay in prs.slide_layouts if lay.name == "Blank"))
    a = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, 100, 100)
    line = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, 0, 0, 100, 100)
    line.begin_connect(a, 0)
    line._element.find(f".//{qn('a:stCxn')}").set("idx", "0)); INJECTED_idx(((0")
    prs.save(str(src))
    with pytest.raises(ValueError, match="INJECTED_idx"):
        dec.decompile(src, doc / "build_from_scratch.py")
