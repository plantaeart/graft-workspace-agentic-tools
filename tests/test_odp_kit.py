import re
import shutil
import subprocess
import zipfile

import odp_kit as k
import odp_new
import pytest
from odf_chart import read_chart
from odf_core import Package, get, to_cm, xp


@pytest.fixture
def prs(tmp_path):
    path = tmp_path / "blank.odp"
    odp_new.new_deck(path)
    return k.open_deck(path)


def roundtrip(prs, tmp_path):
    out = tmp_path / "out.odp"
    prs.save(out)
    return k.open_deck(out)


def test_new_deck_has_named_layouts_and_16_9_size(prs):
    assert prs.layouts == ["Title Slide", "Title Only", "Title and Content", "Blank"]
    assert prs.size == pytest.approx((33.867, 19.05))
    with pytest.raises(KeyError, match="available"):
        k.layout_named(prs, "Nope")


def test_new_slide_fills_placeholders_and_survives_save(prs, tmp_path):
    k.new_slide(prs, k.layout_named(prs, "Title Slide"), "Hello", "World")
    again = roundtrip(prs, tmp_path)
    s = again.slides[0]
    assert k.shape_text(k.placeholder(s, "title")) == "Hello"
    assert k.shape_text(k.placeholder(s, "subtitle")) == "World"
    assert get(s, "draw:master-page-name") == "Title_20_Slide"


def test_new_slide_index_moves_it(prs):
    lay = k.layout_named(prs, "Title Only")
    k.new_slide(prs, lay, "B")
    k.new_slide(prs, lay, "A", index=0)
    assert [k.shape_text(k.placeholder(s, "title")) for s in prs.slides] == ["A", "B"]


def test_find_replace_and_paras_keep_run_formatting(prs):
    s = k.new_slide(prs, k.layout_named(prs, "Title Only"), "T")
    b = k.box(
        s, 1, 1, 5, 2, [[("Bonjour ", 14, True, "primary"), ("monde", 14, False, None)], [("second", 10, False, None)]]
    )
    assert k.find(s, "Bonjour") is b
    k.replace(s, "Bonjour", "monde", "tout le monde")
    assert k.shape_text(b) == "Bonjour tout le monde\nsecond"
    bold_style = xp(b, ".//text:span/@text:style-name")[0]
    k.set_paras(b, ["un", "deux", "trois"])
    assert k.shape_text(b) == "un\ndeux\ntrois"
    assert xp(b, ".//text:span/@text:style-name")[0] == bold_style
    k.add_para(b, "quatre")
    k.set_paras(b, ["seul"])
    assert k.shape_text(b) == "seul"
    with pytest.raises(KeyError, match="no shape"):
        k.find(s, "absent")


def test_find_ignores_no_break_spaces(prs):
    s = k.new_slide(prs, k.layout_named(prs, "Title Only"), "T")
    k.box(s, 1, 1, 5, 2, [[("10\u202f000 €", 12, False, None)]])
    assert k.find(s, "10 000") is not None


def test_outline_placeholder_clones_list_items(prs):
    s = k.new_slide(prs, k.layout_named(prs, "Title and Content"), "T")
    out = k.placeholder(s, "outline")
    k.set_paras(out, ["a", "b", "c"])
    assert len(xp(out, ".//text:list-item")) == 3
    assert k.shape_text(out) == "a\nb\nc"


def test_duplicate_slide_copies_charts_so_edits_do_not_leak(prs, tmp_path):
    s = k.new_slide(prs, k.layout_named(prs, "Title Only"), "T")
    k.bar_chart(s, 1, 4, 10, 6, ["A", "B"], [1, 2])
    copy_ = k.duplicate_slide(prs, s)
    frames = [xp(sl, "draw:frame[draw:object]")[0] for sl in (s, copy_)]
    assert get(xp(frames[0], "draw:object")[0], "xlink:href") != get(xp(frames[1], "draw:object")[0], "xlink:href")
    again = roundtrip(prs, tmp_path)
    kinds = [read_chart(again.pkg, xp(sl, "draw:frame[draw:object]")[0]) for sl in again.slides]
    assert kinds[0] == kinds[1] == ("bar", ["A", "B"], [("s", [1.0, 2.0])])
    assert get(again.slides[0], "draw:name") != get(again.slides[1], "draw:name")


def test_delete_slide_drops_its_chart_and_links_to_it(prs, tmp_path):
    lay = k.layout_named(prs, "Title Only")
    a, b = k.new_slide(prs, lay, "A"), k.new_slide(prs, lay, "B")
    k.bar_chart(b, 1, 4, 10, 6, ["x"], [1])
    ref = k.box(a, 1, 1, 3, 1, [[("see p. 2", 10, False, None)]])
    k.link_to(ref, b)
    assert k.link_target(prs, ref) is b
    k.delete_slide(prs, b)
    assert k.link_target(prs, ref) is None
    out = tmp_path / "o.odp"
    prs.save(out)
    names = zipfile.ZipFile(out).namelist()
    assert not any(n.startswith("Object ") for n in names)


def test_icon_is_stored_once_per_colour(prs, tmp_path):
    svg = tmp_path / "i.svg"
    svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24">'
        '<path stroke="currentColor" d="M0 0L9 9"/></svg>'
    )
    s = k.new_slide(prs, k.layout_named(prs, "Blank"))
    k.icon(s, svg, 3, 3, 1, "primary")
    k.icon(s, svg, 6, 3, 1, "primary")
    k.icon(s, svg, 9, 3, 1, "danger")
    out = tmp_path / "o.odp"
    prs.save(out)
    pics = [n for n in zipfile.ZipFile(out).namelist() if n.startswith("Pictures/")]
    assert len(pics) == 2


def test_table_and_merge_label(prs, tmp_path):
    s = k.new_slide(prs, k.layout_named(prs, "Title Only"), "T")
    t = k.table(s, [["h1", "h2"], ["a", "b"], ["c", "d"]], 1, 4, [3, 3])
    k.merge_label(t, 0, 1, 2, "Group")
    again = roundtrip(prs, tmp_path)
    tbl = xp(again.slides[0], ".//table:table")[0]
    assert get(k.cell(tbl, 1, 0), "table:number-rows-spanned") == "2"
    assert k.cell(tbl, 2, 0).tag.endswith("covered-table-cell")
    assert [k.para_text(p) for p in xp(k.cell(tbl, 1, 0), ".//text:p")] == ["Group"]


def test_notes_roundtrip(prs, tmp_path):
    s = k.new_slide(prs, k.layout_named(prs, "Blank"))
    k.set_notes(s, "line one\nline two")
    assert k.get_notes(roundtrip(prs, tmp_path).slides[0]) == "line one\nline two"


def test_clone_shape_shifts_position_and_drops_links(prs):
    lay = k.layout_named(prs, "Blank")
    a, b = k.new_slide(prs, lay), k.new_slide(prs, lay)
    src = k.box(a, 1, 2, 3, 1, [[("x", 10, False, None)]])
    k.link_to(src, b)
    dup = k.clone_shape(src, b, dx=5, dy=1)
    assert (to_cm(get(dup, "svg:x")), to_cm(get(dup, "svg:y"))) == (6, 3)
    assert k.link_target(prs, dup) is None


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice not on PATH")
def test_libreoffice_renders_every_slide(prs, tmp_path):
    s = k.new_slide(prs, k.layout_named(prs, "Title Only"), "Chart")
    k.bar_chart(s, 1, 4, 12, 7, ["A", "B"], [3, 5])
    k.step(s, 14, 4, 5, 1.5, "Step")
    k.new_slide(prs, k.layout_named(prs, "Blank"))
    out = tmp_path / "o.odp"
    prs.save(out)
    subprocess.run(
        [
            "soffice",
            f"-env:UserInstallation=file://{tmp_path}/lo",
            "--headless",
            "--convert-to",
            "pdf",
            "--outdir",
            str(tmp_path),
            str(out),
        ],
        check=True,
        capture_output=True,
    )
    info = subprocess.run(["pdfinfo", str(tmp_path / "o.pdf")], check=True, capture_output=True, text=True).stdout
    assert re.search(r"Pages:\s+2\b", info)
    assert Package.open(out).kind == "presentation"
