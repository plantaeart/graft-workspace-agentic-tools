import subprocess
import sys
import zipfile
from pathlib import Path

import odp_inventory
import odp_kit as k
import odp_new
import odp_theme
import pytest
from conftest import injected_names
from odf_core import Package, q, xp

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture
def deck(tmp_path):
    path = tmp_path / "d.odp"
    odp_new.new_deck(path)
    prs = k.open_deck(path)
    s = k.new_slide(prs, k.layout_named(prs, "Title Only"), "Intro")
    k.box(s, 1, 4, 6, 2, [[("Navy box", 14, True, None)]], fill="1F3A5F", line=None)
    k.box(s, 8, 4, 6, 2, [[("Blue box", 14, True, None)]], fill="2E86C1", line=None)
    k.bar_chart(s, 1, 8, 10, 6, ["A", "B"], [3, 5])
    k.set_notes(s, "say hello")
    prs.save(path)
    return path


def test_new_from_template_becomes_a_plain_deck_without_slides(deck, tmp_path):
    tpl = tmp_path / "t.otp"
    pkg = Package.open(deck)
    pkg.set_mimetype("application/vnd.oasis.opendocument.presentation-template")
    pkg.save(tpl)
    out = tmp_path / "from_tpl.odp"
    odp_new.new_deck(out, template=tpl)
    again = Package.open(out)
    assert again.mimetype == "application/vnd.oasis.opendocument.presentation"
    assert not xp(again.body, "draw:page")
    assert k.open_deck(out).layouts == ["Title Slide", "Title Only", "Title and Content", "Blank"]
    assert zipfile.ZipFile(out).infolist()[0].filename == "mimetype"


def test_new_refuses_a_non_presentation(tmp_path):
    from odf_core import Package as P

    p = tmp_path / "x.odt"
    P.new("text").save(p)
    with pytest.raises(ValueError, match="not a presentation"):
        odp_new.new_deck(tmp_path / "o.odp", template=p)


def test_inventory_lists_text_chart_data_and_notes(deck):
    md = odp_inventory.inventory(deck)
    assert "## Slide 1: Intro" in md
    assert "Navy box" in md
    assert "series 's': [3.0, 5.0]" in md
    assert "notes: say hello" in md
    assert "## Slide" not in odp_inventory.inventory(deck, "2")


def test_theme_maps_used_fills_to_palette_roles(deck):
    data = odp_theme.extract(deck)
    assert data["palette"]["primary"] == "1F3A5F"
    assert data["palette"]["secondary"] == "2E86C1"
    assert data["layouts"][0] == "Title Slide"
    assert data["slide_size_cm"] == [33.87, 19.05]


def run(script, *args):
    return subprocess.run(
        [sys.executable, str(REPO / ".agents/skills/odp/scripts" / script), *map(str, args)],
        capture_output=True,
        text=True,
    )


def test_check_flags_references_out_of_range_and_wrong_links(tmp_path):
    path = tmp_path / "c.odp"
    odp_new.new_deck(path)
    prs = k.open_deck(path)
    lay = k.layout_named(prs, "Title Only")
    a, b = k.new_slide(prs, lay, "A"), k.new_slide(prs, lay, "B")
    good = k.box(a, 1, 4, 5, 1, [[("see p. 2", 12, False, None)]])
    k.link_to(good, b)
    k.box(a, 1, 6, 5, 1, [[("see p. 9", 12, False, None)]])
    wrong = k.box(a, 1, 8, 5, 1, [[("see p. 1", 12, False, None)]])
    k.link_to(wrong, b)
    prs.save(path)
    res = run("odp_check.py", path)
    assert res.returncode == 1
    assert "out of range: deck has 2 slides" in res.stdout
    assert "text says 1 but links to slide 2" in res.stdout
    assert "OK  slide   1  'p. 2'" in res.stdout
    assert "3 references, 2 problem(s)" in res.stdout


def test_decompile_then_rebuild_keeps_content(deck, tmp_path):
    script = tmp_path / "build_from_scratch.py"
    res = run("odp_decompile.py", deck, "-o", script)
    assert res.returncode == 0, res.stderr
    (tmp_path / "source.odp").write_bytes(deck.read_bytes())
    built = subprocess.run(
        [sys.executable, str(script)],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env={"ODP_KIT": str(REPO / ".agents/skills/odp/scripts"), "PATH": ""},
    )
    assert built.returncode == 0, built.stderr
    out = next((tmp_path / "out").glob("*.odp"))
    again = k.open_deck(out)
    assert [k.shape_text(k.placeholder(s, "title")) for s in again.slides] == ["Intro"]
    assert k.shape_text(k.find(again.slides[0], "Navy")) == "Navy box"
    assert k.get_notes(again.slides[0]) == "say hello"
    assert "series 's': [3.0, 5.0]" in odp_inventory.inventory(out)


def test_decompile_keeps_hostile_image_links_and_geometry_names_out_of_the_code(deck, tmp_path):
    prs = k.open_deck(deck)
    slide = prs.slides[0]
    geometry = xp(k.find(slide, "Navy"), "draw:enhanced-geometry")[0]
    geometry.set(q("draw:type"), '""" + INJECTED_geometry() #')
    frame = slide.makeelement(q("draw:frame"))
    image = frame.makeelement(q("draw:image"))
    image.set(q("xlink:href"), "x\nINJECTED_image() #")
    frame.append(image)
    slide.append(frame)
    prs.save(deck)
    script = tmp_path / "build_from_scratch.py"
    res = run("odp_decompile.py", deck, "-o", script)
    assert res.returncode == 0, res.stderr
    assert injected_names(script) == []
