import json
from pathlib import Path

import get_context

ROOT = Path(__file__).resolve().parents[1]


def test_recipes_match_the_justfile():
    names = {name for name, _, _ in get_context.recipes(ROOT) or []}
    assert {"new", "blank", "build", "loop", "publish", "delete", "delete-all", "context", "lint", "test"} <= names
    assert not {n for n in names if n.startswith("_")}  # private helpers hidden


def test_recipe_parameters_and_confirmation_flag():
    items = {name: (params, doc) for name, params, doc in get_context.recipes(ROOT) or []}
    assert items["new"][0] == "<name> <source>"
    assert items["blank"][0] == "<name> [template]"
    assert "just --yes" in items["publish"][1] and "just --yes" not in items["build"][1]


def test_every_skill_is_listed_with_its_description():
    section = "\n".join(get_context.skills_section(ROOT))
    for skill_md in (ROOT / ".agents/skills").glob("*/SKILL.md"):
        name, desc = get_context.frontmatter(skill_md)
        assert name == skill_md.parent.name and desc
        assert f"**{name}**" in section


def test_pins_come_from_the_lock_files(tmp_path):
    (tmp_path / "flake.lock").write_text(
        json.dumps(
            {
                "nodes": {
                    "root": {"inputs": {"nixpkgs": "nixpkgs"}},
                    "nixpkgs": {
                        "locked": {"owner": "NixOS", "repo": "nixpkgs", "rev": "abcdef0123456789", "lastModified": 0}
                    },
                }
            }
        )
    )
    (tmp_path / "justfile").write_text('skills_cli := "skills@9.9.9"\n')
    (tmp_path / "skills-lock.json").write_text(json.dumps({"skills": {"x": {"source": "o/r", "skillPath": "p"}}}))
    text = "\n".join(get_context.pins_section(tmp_path))
    assert "NixOS/nixpkgs @ abcdef012345 (1970-01-01)" in text
    assert "npx skills@9.9.9" in text and "`x`: o/r" in text


def test_decks_section_reports_source_and_build(tmp_path):
    deck = tmp_path / "decks" / "q3"
    (deck / "out").mkdir(parents=True)
    (deck / "deck.env").write_text("SOURCE=/data/q3.pptx\n")
    blank = tmp_path / "decks" / "draft"
    blank.mkdir()
    (blank / "deck.env").write_text("SOURCE=\n")
    text = "\n".join(get_context.decks_section(tmp_path))
    assert "`q3`: built never, source /data/q3.pptx" in text
    assert "`draft`: built never, source (from scratch)" in text
