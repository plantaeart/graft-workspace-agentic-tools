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
    assert items["new"][0] == "<job> <source>"
    assert items["blank"][0] == "<job> <name> [template]"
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


def test_jobs_section_reports_format_source_and_build(tmp_path):
    doc = tmp_path / "work" / "q3" / "report"
    (doc / "out").mkdir(parents=True)
    (doc / "source.docx").touch()
    (doc / "doc.env").write_text("SOURCE=/data/report.docx\n")
    scratch = tmp_path / "work" / "q3" / "draft"
    scratch.mkdir()
    (scratch / "source.xlsx").touch()
    (scratch / "doc.env").write_text("SOURCE=\n")
    text = "\n".join(get_context.jobs_section(tmp_path))
    assert "`q3/report` (.docx): built never, source /data/report.docx" in text
    assert "`q3/draft` (.xlsx): built never, source (from scratch)" in text
