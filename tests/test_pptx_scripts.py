import zipfile

import pptx_inventory as inventory
import pptx_kit as kit
import pptx_new as new_deck
import pptx_theme as theme
from conftest import titled
from pptx import Presentation


def test_blank_deck_is_16_9_with_layouts_rescaled(blank):
    prs = Presentation(blank)
    assert (prs.slide_width, prs.slide_height) == new_deck.WIDE
    title = next(sh for sh in kit.layout_named(prs, "Title Slide").placeholders if sh.placeholder_format.idx == 0)
    left, width, slide_w = title.left, title.width, prs.slide_width
    assert left is not None and width is not None and slide_w is not None
    assert abs(left + width / 2 - slide_w / 2) < slide_w * 0.02  # not stranded on the left


def test_template_slides_are_dropped_unless_kept(prs, tmp_path):
    titled(prs, "Example slide")
    tpl = tmp_path / "tpl.pptx"
    prs.save(tpl)
    assert len(Presentation(new_deck.new_deck(tmp_path / "a.pptx", tpl)).slides) == 0
    assert len(Presentation(new_deck.new_deck(tmp_path / "b.pptx", tpl, keep_slides=True)).slides) == 1


def test_potx_template_is_accepted(blank, tmp_path):
    potx = tmp_path / "tpl.potx"
    with zipfile.ZipFile(blank) as zin, zipfile.ZipFile(potx, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "[Content_Types].xml":
                data = data.replace(new_deck.PPTX_CT.encode(), new_deck.POTX_CT.encode())
            zout.writestr(item, data)
    out = new_deck.new_deck(tmp_path / "from_potx.pptx", potx)
    assert Presentation(out).slide_width == new_deck.WIDE[0]


def test_theme_palette_comes_from_used_fills(prs, tmp_path):
    s = titled(prs, "T")
    for _ in range(3):
        kit.box(s, 0, 0, 100, 100, fill="0A2342", line="D0D4DA")  # dark: primary
    kit.box(s, 0, 0, 100, 100, fill="2A9D8F", line=None)  # saturated mid: secondary
    kit.box(s, 0, 0, 100, 100, fill="F2F7F6", line=None)  # very light: surface
    path = tmp_path / "t.pptx"
    prs.save(path)
    palette = theme.extract(path)["palette"]
    assert palette["primary"] == "0A2342"
    assert palette["secondary"] == "2A9D8F"
    assert palette["surface"] == "F2F7F6"
    assert palette["border"] == "D0D4DA"


def test_theme_falls_back_to_theme_colours(blank):
    data = theme.extract(blank)
    assert data["theme_colors"] and all(data["palette"].values())
    assert data["slides"] == 0 and "Title Slide" in data["layouts"]


def test_parse_range():
    assert inventory.parse_range("2,4-5,9", 6) == {2, 4, 5}
    assert inventory.parse_range(None, 3) == {1, 2, 3}


def test_inventory_lists_titles_tables_charts_and_links(prs, tmp_path):
    a, b = titled(prs, "Overview"), titled(prs, "Numbers")
    kit.table(a, [["Role", "Owner"], ["Review", "Lead"]], 0, 0, [1000000, 1000000])
    kit.link_to(kit.text(a, 0, 0, 100, 100, [[("next", 10, False, "000000")]]), b)
    kit.bar_chart(b, 0, 0, 3000000, 2000000, ["Q1", "Q2"], [3, 5])
    path = tmp_path / "i.pptx"
    prs.save(path)
    md = inventory.inventory(path)
    assert "## Slide 1: Overview" in md and "## Slide 2: Numbers" in md
    assert "| Review | Lead |" in md
    assert "→ link to slide 2" in md
    assert "categories=['Q1', 'Q2']" in md and "[3.0, 5.0]" in md
    assert "## Slide 1" not in inventory.inventory(path, "2")
