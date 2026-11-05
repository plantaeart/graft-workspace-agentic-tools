import warnings

import pptx_kit as kit
import pytest
from conftest import titled
from pptx import Presentation
from pptx.shapes.autoshape import Shape
from pptx.util import Pt


def styled_box(slide, text, size=20, bold=True, color="AA0000"):
    return kit.text(slide, 0, 0, 3000000, 1000000, [[(text, size, bold, color)]])


def test_set_paras_keeps_first_run_formatting(prs):
    s = titled(prs, "T")
    b = styled_box(s, "old text")
    kit.set_paras(b, ["new text", "second line"])
    paras = b.text_frame.paragraphs
    assert [p.text for p in paras] == ["new text", "second line"]
    for p in paras:
        r = p.runs[0]
        assert (r.font.size, r.font.bold, str(r.font.color.rgb)) == (Pt(20), True, "AA0000")


def test_set_paras_removes_extra_paragraphs(prs):
    s = titled(prs, "T")
    b = kit.text(s, 0, 0, 100, 100, [[("a", 10, False, "000000")], [("b", 10, False, "000000")]])
    kit.set_paras(b, ["only"])
    assert [p.text for p in b.text_frame.paragraphs] == ["only"]


def test_find_matches_through_no_break_spaces(prs):
    s = titled(prs, "T")
    styled_box(s, "1\u202f100 € par mois")
    assert kit.find(s, "1 100 €").text_frame.text.startswith("1\u202f100")


def test_find_reports_texts_on_slide_when_missing(prs):
    s = titled(prs, "Some title")
    with pytest.raises(KeyError, match="Some title"):
        kit.find(s, "absent")


def test_replace_inside_a_run_keeps_style(prs):
    s = titled(prs, "T")
    b = styled_box(s, "Coût : 1 100 € / mois")
    kit.replace(s, "Coût", "€", "$")
    r = b.text_frame.paragraphs[0].runs[0]
    assert r.text == "Coût : 1 100 $ / mois" and r.font.bold


def test_replace_refuses_text_spanning_runs(prs):
    s = titled(prs, "T")
    kit.text(s, 0, 0, 100, 100, [[("Out", 10, True, "000000"), ("ils", 10, False, "000000")]])
    with pytest.raises(KeyError):
        kit.replace(s, "Outils", "Outils", "Tools")


def test_new_slide_is_inserted_at_index(prs):
    for t in ("A", "B", "C"):
        titled(prs, t)
    layout = kit.layout_named(prs, "Title Only")
    kit.new_slide(prs, layout, "Inserted", index=1)
    assert [s.shapes.title.text for s in prs.slides] == ["A", "Inserted", "B", "C"]


def test_duplicate_slide_copies_content_and_is_independent(prs, tmp_path):
    src = titled(prs, "Original")
    styled_box(src, "body")
    dup = kit.duplicate_slide(prs, src, index=0)
    kit.set_paras(kit.find(dup, "body"), ["changed"])
    path = tmp_path / "d.pptx"
    prs.save(path)
    reopened = Presentation(path)
    texts = [[sh.text_frame.text for sh in s.shapes if isinstance(sh, Shape)] for s in reopened.slides]
    assert texts == [["Original", "changed"], ["Original", "body"]]


def test_duplicate_slide_refuses_charts(prs):
    s = titled(prs, "Chart")
    kit.bar_chart(s, 0, 0, 3000000, 2000000, ["a", "b"], [1, 2])
    with pytest.raises(NotImplementedError, match="chart"):
        kit.duplicate_slide(prs, s)


def test_delete_slide(prs, tmp_path):
    for t in ("A", "B", "C"):
        titled(prs, t)
    kit.delete_slide(prs, prs.slides[1])
    path = tmp_path / "d.pptx"
    prs.save(path)
    titles = [t.text for s in Presentation(path).slides if (t := s.shapes.title) is not None]
    assert titles == ["A", "C"]


def test_delete_slide_then_add_saves_cleanly_and_drops_links(prs, tmp_path):
    # new slide parts are named after the slide count: without renaming (and dropping the link that keeps the
    # deleted slide in the package) "D" reused a surviving part name and the zip got a duplicate entry
    a, b, _ = (titled(prs, t) for t in ("A", "B", "C"))
    kit.link_to(styled_box(a, "go to B"), b)
    kit.delete_slide(prs, b)
    titled(prs, "D")
    path = tmp_path / "d.pptx"
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # zipfile warns "Duplicate name" on a part name clash
        prs.save(path)
    reopened = Presentation(path)
    assert [t.text for s in reopened.slides if (t := s.shapes.title) is not None] == ["A", "C", "D"]
    assert kit.find(reopened.slides[0], "go to B").click_action.target_slide is None


def test_icon_embeds_recoloured_svg_that_survives_save(prs, tmp_path):
    svg = tmp_path / "dot.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><circle stroke="currentColor"/></svg>')
    kit.icon(titled(prs, "T"), svg, 1000000, 1000000, 360000, color="112233")
    path = tmp_path / "d.pptx"
    prs.save(path)
    s = Presentation(path).slides[0]
    rids = s.shapes._spTree.xpath(".//p:pic//a:extLst//@r:embed")
    assert len(rids) == 1
    part = s.part.related_part(rids[0])
    assert part.content_type == "image/svg+xml" and b'stroke="#112233"' in part.blob


def test_link_to_survives_save_and_clone_drops_links(prs, tmp_path):
    a, b = titled(prs, "A"), titled(prs, "B")
    btn = kit.link_to(styled_box(a, "go to B"), b)
    copy = kit.clone_shape(btn, b)
    assert copy.click_action.target_slide is None
    path = tmp_path / "d.pptx"
    prs.save(path)
    reopened = Presentation(path)
    target = kit.find(reopened.slides[0], "go to B").click_action.target_slide
    assert target.slide_id == reopened.slides[1].slide_id


def test_use_theme_overrides_palette(tmp_path, monkeypatch):
    monkeypatch.setattr(kit, "T", dict(kit.T))
    (tmp_path / "theme.json").write_text('{"palette": {"primary": "112233", "accent": null}}')
    before = kit.T["accent"]
    kit.use_theme(tmp_path / "theme.json")
    assert kit.T["primary"] == "112233" and kit.T["accent"] == before


def test_ink_is_readable_on_fill():
    assert kit.ink("FFFFFF") == kit.T["text"]
    assert kit.ink("101010") == kit.T["white"]


def test_s_curve_runs_between_endpoints():
    pts = kit.s_curve(0, 1000, 800, 200, n=20)
    assert pts[0] == (0, 1000) and pts[-1] == (800, 200)
    ys = [y for _, y in pts]
    assert ys == sorted(ys, reverse=True)


def test_cols_split_width_exactly():
    parts = kit.cols(3, 100, 1000, 50)
    assert parts[0][0] == 100 and len({w for _, w in parts}) == 1
    assert parts[-1][0] + parts[-1][1] <= 1100


def test_merge_label_spans_rows(prs):
    s = titled(prs, "T")
    tbl = kit.table(s, [["", "h"], ["", "a"], ["", "b"]], 0, 0, [300000, 2000000])
    kit.merge_label(tbl, 0, 1, 2, "Group")
    assert tbl.cell(1, 0).is_merge_origin and tbl.cell(2, 0).is_spanned
    assert tbl.cell(1, 0).text == "Group"
