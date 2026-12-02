---
name: ci-check
description: Use when you need to confirm the repo is green before handing work over, committing or pushing - `just lint` and `just test` are the whole pipeline - and when you add or edit a SKILL.md and need its frontmatter contract.
---

# ci-check

There is no CI service: the pipeline is two recipes. Run both before you say work is done, in the Nix shell (`direnv allow`, or `nix develop`; add `.#render` so the LibreOffice tests run instead of skipping).

```bash
just lint     # ruff check, ruff format --check, basedpyright (same checks as the editor)
just test     # pytest: every tests/test_*.py
```

| Step | Catches | Fix |
|---|---|---|
| `just lint` | unused imports, long lines, formatting, type errors | `just fmt` fixes the first three; type errors by hand |
| `just test` | behaviour regressions in the scripts and kits | read the failing test, fix the code; never weaken the assertion |

A green `just test` is not a green pipeline: pytest does not type-check, and `just lint` does not run a single test.

`just test` skips (does not fail) the tests that need `soffice` when LibreOffice is not on PATH: run it as `nix develop .#render --command just test` once before delivering a change to an ODF format (`odp`, `odt`, `ods`) or to `render.sh`.

## Skill frontmatter contract

`tests/test_skills_frontmatter.py` runs inside `just test` and enforces, for every `.agents/skills/*/SKILL.md`:

```markdown
---
name: <directory name>
description: Use when … <what the agent should match this skill to>
---
```

- `name` and `description` are required, and `name` equals the skill's directory name.
- `description` is one line and states when the skill applies.
- The file starts with the frontmatter block.

A skill that fails the test is invisible to the agent that should load it.
