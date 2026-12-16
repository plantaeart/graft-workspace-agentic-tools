from pathlib import Path

import odp_kit
import odp_new
import pptx_kit
import pptx_new
import pytest
import slide_lint
from pptx import Presentation
from slide_components import EXAMPLES, REGISTRY, bind, component, measure

REFERENCE = Path(__file__).resolve().parents[1] / ".agents/skills/slide-visual-design/references/components.md"


def deck(fmt, tmp_path):
    """A blank deck of that format, its kit, a slide on the Blank layout and a save() returning the saved path."""
    path = tmp_path / f"deck.{fmt}"
    if fmt == "pptx":
        pptx_new.new_deck(path)
        prs, kit = Presentation(str(path)), pptx_kit
    else:
        odp_new.new_deck(path)
        prs, kit = odp_kit.open_deck(path), odp_kit
    slide = kit.new_slide(prs, kit.layout_named(prs, "Blank"))

    def save():
        prs.save(str(path))
        return path

    return kit, slide, save


@pytest.mark.parametrize("fmt", ["pptx", "odp"])
@pytest.mark.parametrize("name", sorted(EXAMPLES))
def test_every_component_example_renders_without_lint_errors(name, fmt, tmp_path):
    kit, slide, save = deck(fmt, tmp_path)
    EXAMPLES[name](bind(kit), slide, kit.cm(1.2), kit.cm(4.4), kit.cm(31.4), kit.cm(13.4))
    errors = [f for f in slide_lint.lint_file(save()) if f.level == "error"]
    assert errors == []


def test_every_component_has_an_example_and_a_reference_entry():
    assert set(REGISTRY) == set(EXAMPLES)
    doc = REFERENCE.read_text(encoding="utf-8")
    missing = [n for n in REGISTRY if f"`{n}(" not in doc]
    assert missing == [], f"document these components in {REFERENCE.name}"


def test_a_component_must_live_in_a_file_named_after_it():
    def misplaced(k, slide):
        return None

    with pytest.raises(ValueError, match="one component per file"):
        component(misplaced)


@pytest.mark.parametrize("fmt", ["pptx", "odp"])
def test_lanes_shrinks_labels_instead_of_splitting_words(fmt, tmp_path):
    kit, slide, save = deck(fmt, tmp_path)
    rows = [("Flux", [("Développement", "plain"), ("Recette", "plain"), ("Bascule", "plain")])]
    bind(kit).lanes(slide, kit.cm(1), kit.cm(3), kit.cm(6.5), rows)
    assert [f for f in slide_lint.lint_file(save()) if f.rule == "word-split"] == []


def test_text_width_matches_powerpoint_calibration():
    # PowerPoint wraps "Développement" at 10 pt below 2.30-2.40 cm, "Confluence" at 12 pt below 1.94 cm
    assert measure.text_width("Développement", 10) == pytest.approx(2.35, abs=0.08)
    assert measure.text_width("Confluence", 12) == pytest.approx(1.94, abs=0.08)
    assert measure.text_width("Ab", 12, bold=True) > measure.text_width("Ab", 12)


def test_wrap_counts_a_word_wider_than_the_box_as_split():
    lines, widest = measure.wrap("Développement", 13, 1.5, bold=True)
    assert lines == 3 and widest > 1.5  # 3.1 cm cut into 1.5 cm pieces


def test_no_break_space_keeps_words_together():
    assert measure.words("MCP\u00a0: ni Jira") == ["MCP\u00a0:", "ni", "Jira"]


def test_fit_size_shrinks_until_the_longest_word_fits():
    size = measure.fit_size("Développement", 2.0, 1.0, 14)
    assert size < 14
    assert measure.fits([("Développement", size, False)], 2.0, 1.0)
