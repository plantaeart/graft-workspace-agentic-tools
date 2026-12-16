import odp_check
import odp_kit
import odp_new
import pptx_check
import pptx_kit as k
import pytest
import slide_lint
from conftest import titled


def rules(path):
    return {(f.level, f.rule) for f in slide_lint.lint_file(path)}


def test_word_wider_than_its_box_is_an_error(prs, tmp_path):
    s = titled(prs, "T")
    k.text(s, k.cm(2), k.cm(5), k.cm(1.6), k.cm(2), [[("Développement", 13, True, "000000")]])
    prs.save(tmp_path / "d.pptx")
    assert ("error", "word-split") in rules(tmp_path / "d.pptx")


def test_text_that_fits_its_box_gives_no_finding(prs, tmp_path):
    s = titled(prs, "T")
    k.text(s, k.cm(2), k.cm(5), k.cm(6), k.cm(1), [[("Développement", 13, True, "000000")]])
    prs.save(tmp_path / "d.pptx")
    assert slide_lint.lint_file(tmp_path / "d.pptx") == []


def test_overflow_is_an_error_only_when_it_runs_into_other_text(prs, tmp_path):
    long = "Une phrase longue qui ne tient pas sur une seule ligne dans une boîte étroite et basse"
    s = titled(prs, "T")
    k.text(s, k.cm(2), k.cm(5), k.cm(5), k.cm(0.5), [[(long, 12, False, "000000")]])
    prs.save(tmp_path / "alone.pptx")
    assert ("warn", "overflow") in rules(tmp_path / "alone.pptx")

    k.text(s, k.cm(2), k.cm(5.7), k.cm(5), k.cm(0.5), [[("Juste en dessous", 12, False, "000000")]])
    prs.save(tmp_path / "crowded.pptx")
    assert ("error", "overflow") in rules(tmp_path / "crowded.pptx")


def test_a_title_on_two_lines_is_flagged(prs, tmp_path):
    titled(prs, "Un titre beaucoup trop long pour tenir sur une seule ligne de la diapositive, même large")
    prs.save(tmp_path / "d.pptx")
    assert ("warn", "title-wrap") in rules(tmp_path / "d.pptx")


def test_pptx_check_fails_on_lint_errors_unless_disabled(prs, tmp_path, capsys):
    s = titled(prs, "T")
    k.text(s, k.cm(2), k.cm(5), k.cm(1.6), k.cm(2), [[("Développement", 13, True, "000000")]])
    path = str(tmp_path / "d.pptx")
    prs.save(path)
    assert pptx_check.main([path]) == 1
    assert "word-split" in capsys.readouterr().out
    assert pptx_check.main([path, "--no-lint"]) == 0


def test_odp_word_split_fails_odp_check(tmp_path):
    path = tmp_path / "d.odp"
    odp_new.new_deck(path)
    prs = odp_kit.open_deck(path)
    s = odp_kit.new_slide(prs, odp_kit.layout_named(prs, "Blank"))
    odp_kit.text(s, 2, 5, 1.6, 2, [[("Développement", 13, True, "000000")]])
    prs.save(path)
    assert ("error", "word-split") in rules(path)
    assert odp_check.main([str(path)]) == 1


@pytest.mark.parametrize("x", [-1.0, 30.0])
def test_shape_off_the_slide_is_a_warning(prs, tmp_path, x):
    s = titled(prs, "T")
    k.text(s, k.cm(x), k.cm(5), k.cm(5), k.cm(1), [[("Hors cadre", 12, False, "000000")]])
    prs.save(tmp_path / "d.pptx")
    assert ("warn", "off-slide") in rules(tmp_path / "d.pptx")
