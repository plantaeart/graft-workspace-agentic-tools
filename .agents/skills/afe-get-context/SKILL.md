---
name: afe-get-context
description: Use when starting a session, after switching projects, or before touching code in an unfamiliar repo, as the first step. Takes a read-only snapshot (what the project is, its declared commands, toolchain, CI, tests, recent changes, installed agent skills) so nothing is guessed, then points to the files and skills that fit the task.
license: MIT
---

# Get context

Orient before you edit. A dozen exploratory reads become one snapshot plus the few files that matter. Never guess a command, a layout or a convention when the repo declares it.

## 1. Take the snapshot

```bash
bash scripts/context.sh [dir]     # this skill's script; read-only, prints markdown (then `.agents/context-footer.md` of the project, as it is, if there is one)
```

It prints: name and one-line summary, manifests and version, the docs to read first, commands the project declares (package scripts, `just`/`make` targets, pyproject), tool versions, CI config, test file count, git branch / uncommitted files / recent commits, and every installed agent skill with its description. It writes nothing and never touches the network.

When the project has `specs/INDEX.md` (skill `afe-spec`), the snapshot also prints its summary table: read the index next, then only the specs your change touches. Starting a project's `AGENTS.md`? `references/agents-rules.md` is a list of working rules to choose from with the owner.

No script available? Do the same by hand: manifest + README + `AGENTS.md`/`CLAUDE.md`/`CONTRIBUTING.md`, `git status --short`, `git log --oneline -10`, the command list (`package.json` scripts, `justfile`, `Makefile`), the CI config.

## 2. Read, in this order

1. **AGENTS.md / CLAUDE.md / CONTRIBUTING.md**: the rules, vocabulary and hard constraints. They override your habits.
2. **README**: intent and entry points.
3. **The manifest** (`package.json`, `Cargo.toml`, `pyproject.toml`, `go.mod`): the real dependencies, scripts and entry points. The lockfile tells what version actually resolves.
4. **A glossary or domain file** (`CONTEXT.md`, `docs/`, `specs/`, ADRs) when the task touches that area, so names in your code and tests match the project's language.
5. **Recent changes** (`git log`, `git status`): what is in flight, whose uncommitted work is in the tree. Unexpected changes there are the user's: adapt, never revert them.

Read a section with a line range, once; do not dump whole files.

## 3. Pick the command, not a guess

- Use the project's own recipe or script for build, test, lint and verify; do not invent a path or flag when one is declared.
- Several runners present (npm and bun, just and make)? The one the lockfile, README or CI uses wins.
- "tool missing" in the snapshot: install it only if the project says how; otherwise report it.

## 4. Match the task to a skill

The snapshot lists installed skills. Before writing your own helper, check whether one exists for the job. Typical routing (these skills ship with this collection):

| Task | Skill |
| --- | --- |
| Vague or open-ended request | settle the spec first (a grilling or planning skill, if installed) |
| Writing or fixing tests | `afe-testing` |
| Before handing over | `afe-verify`, `afe-ci-check` |
| Commit message or commit | `afe-commit` |
| Version bump, changelog | `afe-version` |
| Branch, PR, tag, publish | `afe-release` |

## 5. Then

State, in two or three lines, what you learned that changes the plan (the command you will use, the convention you must follow, the work already in the tree), and proceed. The snapshot is a point in time: rerun it after a long session, a branch switch or a pull, not before every step.

## Extending

When the repo has state worth a snapshot (suites, jobs, pinned versions, ports), add a section to a copy of the script inside that repo; keep it read-only and deterministic, and read values from files instead of hardcoding lists that go stale.
