---
name: afe-ci-check
description: Use when you must confirm the whole pipeline is green before pushing or handing work over, when CI fails but the local run was green, or when adding a CI step. One command mirrors CI locally, CI and developers run the same scripts, and checks are strict when CI is set. Ships a validator for SKILL.md files.
license: MIT
---

# CI check

A green test run is not a green pipeline: tests may not typecheck, neither may validate configs, skills or packaging. The fix is one command that runs what CI runs, and CI calling that same command.

## 1. Find what CI runs

Read the CI definition (`.github/workflows/*.yml`, `.gitlab-ci.yml`, `Jenkinsfile`, `azure-pipelines.yml`) and list its jobs and steps. Then find the project's local equivalent: a `ci`/`check` script in `package.json`, a `just ci` / `make ci` recipe, or the commands from AGENTS.md / README. Do not guess commands.

| CI job | Steps | Local equivalent |
| --- | --- | --- |
| e.g. `test` | install, lint, typecheck, test | the project's `ci` command, or each step in the same order |
| e.g. `lint-docs` | install tools, run the script | the script itself |

No local `ci` command exists? Create one (a script or recipe that runs the steps in CI's order) and make the workflow call it: `run: <that command>`.

## 2. One source of truth

CI and local runs execute the **same script**, never two copies of the rules. The workflow only installs tools, sets versions and calls the script. If you change what is checked, change the script, not the workflow. Rules then cannot drift between CI and a contributor's machine.

## 3. Strict in CI, lenient locally

Scripts that need optional tools follow one pattern: when `CI` is set (most CI systems export it), a missing tool is a hard failure; locally it is reported and skipped, so nobody is blocked. This stops CI passing on a validator that never ran.

```bash
need() { # tool, install hint
  command -v "$1" >/dev/null 2>&1 && return 0
  if [ -n "${CI:-}" ]; then echo "ERROR: $1 required in CI ($2)" >&2; status=1
  else echo "$1 missing, skipping ($2)"; fi
  return 1
}
```

Reproduce CI's strictness locally with `CI=true <command>`.

## 4. Before saying "done"

Run the project's full CI command, not just the unit tests. If CI is red and local is green, compare the environment first:

- Tool versions (language runtime, package manager, linter): CI pins them, your machine may not.
- Fresh install: CI uses a lockfile-only install (`--frozen-lockfile`, `npm ci`); a stale local `node_modules` hides a missing dependency.
- Env vars and working directory: CI sets `CI`, has no `.env`, no cache, no network to private services.
- OS and file case-sensitivity, line endings, executable bits.
- Warnings promoted to errors in CI (`-D warnings`, `--max-warnings 0`): run the linter the same way.
- Order: a step that only works because an earlier local step already built something.

Also check what CI does not cover and say so (package contents before a publish, release artifacts, a toolchain patch version).

## 5. Validating skills

`scripts/validate-skills.sh [dir]` is a ready-made CI/local check for agent skills: `skills-ref validate` on each skill folder, `skill-check` pinned through `npx` (override with `SKILL_CHECK_VERSION`; without its vendor security scan, which needs an outside service), and every script in a skill's `scripts/` must have a shebang and be executable. Strict when `CI` is set. Default directory: `.agents/skills`, else `skills`.

The frontmatter contract those validators enforce, and the failure CI hits most often:

- `name` and `description` are required; `name` equals the folder name (lowercase, hyphens, 64 chars at most).
- Only `name`, `description`, `license`, `compatibility`, `metadata`, `allowed-tools` are allowed. A top-level `version` is rejected; put it under `metadata`.
- `description` says what the skill does and when to use it, in one line of 1024 characters or fewer.
- The file starts with `---`, and ends with exactly one newline.

| Message | Fix |
| --- | --- |
| `must start with YAML frontmatter` | add the `---` block |
| `Missing required field: name` | add it, equal to the directory |
| `Unexpected fields in frontmatter` | remove stray keys (`version`, `utility`…) |
| `description.use_when_phrase` | lead the description with when to use the skill |
| `file.trailing_newline_single` | end the file with exactly one newline |

A warning from a third-party skill you do not own is not yours to rewrite: note it, do not silence the checker. Fix skills you own.
