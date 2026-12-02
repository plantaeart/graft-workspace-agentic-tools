import re
from pathlib import Path

import pytest

SKILLS = sorted((Path(__file__).resolve().parents[1] / ".agents/skills").glob("*/SKILL.md"))


@pytest.mark.parametrize("path", SKILLS, ids=lambda p: p.parent.name)
def test_skill_declares_its_directory_name_and_a_description(path):
    m = re.match(r"^---\n(.*?)\n---\n", path.read_text(encoding="utf-8"), re.S)
    assert m, f"{path.parent.name}: SKILL.md must start with a --- frontmatter block"
    fields = dict(re.findall(r"^(\w[\w-]*):\s*(.+)$", m[1], re.M))
    assert fields.get("name") == path.parent.name
    assert fields.get("description", "").strip("\"'"), f"{path.parent.name}: description is required"
