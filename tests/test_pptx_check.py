import pptx_check as check_refs
import pptx_kit as kit
from conftest import titled


def deck_with_refs(prs, path, texts, link_from=None, link_to=None):
    """Slides A, B, C; slide 1 holds one text box per reference text; optional click link."""
    slides = [titled(prs, t) for t in ("Alpha", "Beta", "Gamma")]
    boxes = [kit.text(slides[0], 0, 0, 100000, 100000, [[(t, 12, False, "000000")]]) for t in texts]
    if link_from is not None and link_to is not None:
        kit.link_to(boxes[link_from], slides[link_to])
    prs.save(path)
    return path


def test_reference_to_existing_slide_is_ok(prs, tmp_path):
    rows, errors = check_refs.check(deck_with_refs(prs, tmp_path / "d.pptx", ["see p. 2"]))
    assert errors == 0
    assert rows[0][3].startswith("[Beta]")


def test_out_of_range_reference_is_reported(prs, tmp_path):
    rows, errors = check_refs.check(deck_with_refs(prs, tmp_path / "d.pptx", ["voir p. 9"]))
    assert errors == 1
    assert "out of range" in rows[0][3]


def test_link_must_point_to_the_slide_the_text_names(prs, tmp_path):
    path = deck_with_refs(prs, tmp_path / "d.pptx", ["details p. 2"], link_from=0, link_to=2)
    rows, errors = check_refs.check(path)
    assert errors == 1
    assert "links to slide 3" in rows[0][3]


def test_matching_link_is_ok(prs, tmp_path):
    rows, errors = check_refs.check(deck_with_refs(prs, tmp_path / "d.pptx", ["details p. 3"], link_from=0, link_to=2))
    assert errors == 0
    assert "link → 3" in rows[0][3]


def test_ranges_and_no_break_spaces(prs, tmp_path):
    rows, errors = check_refs.check(deck_with_refs(prs, tmp_path / "d.pptx", ["p.\u00a02-3", "slide 3-4"]))
    assert [r[0] for r in rows] == [True, False]
    assert errors == 1


def test_exit_code_signals_problems(prs, tmp_path):
    path = deck_with_refs(prs, tmp_path / "d.pptx", ["p. 7"])
    assert check_refs.main([str(path)]) == 1
