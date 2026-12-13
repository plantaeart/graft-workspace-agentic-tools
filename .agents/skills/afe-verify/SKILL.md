---
name: afe-verify
description: Use when about to declare a change done, after every fix loop, or when asked to run the tests, typecheck, lint or build. A deterministic gate (typecheck, lint, build, unit, e2e; no LLM) that reports PASS/FAIL per step with the first failure, a cheapest-rung-first test ladder, and rules for whose failure it is. The project supplies the commands.
license: MIT
---

# Verify

Run this before telling the user a change is done, and after every fix loop. Done means: it builds, the type checker and linter are clean or accounted for, and the tests pass.

## 1. Find the project's commands

Never guess. Read AGENTS.md / README / `justfile` / `Makefile` / `package.json` scripts / CI config. Look for a single gate command first (`verify`, `check`, `ci`); it beats running steps by hand. Note, for each step, the command that runs it:

| Step | Typical source |
| --- | --- |
| typecheck | `tsc --noEmit`, `svelte-check`, `vue-tsc`, `mypy`, `pyright`, `cargo check` |
| lint | `eslint`, `oxlint`, `ruff`, `clippy`, `golangci-lint`, `gdlint`, formatter `--check` |
| build | the production build (it catches what dev servers and tests do not) |
| unit | the test runner on unit/component tests |
| e2e | browser or integration tests against the built app |

## 2. The gate

Fixed order: **typecheck, lint, build, unit, e2e**. Cheap checks first so they fail fast; e2e last because it is slow and needs the build. If the project already has a gate command, use it. Otherwise `scripts/gate.sh` (this skill) runs the commands you give it and reports per step:

```bash
GATE_TYPECHECK='<cmd>' GATE_LINT='<cmd>' GATE_BUILD='<cmd>' GATE_UNIT='<cmd>' GATE_E2E='<cmd>' \
  bash scripts/gate.sh [--fail-fast] [--no-e2e]
```

It prints `PASS|FAIL|SKIP <step> (Ns)` per step, then the first failure's log lines and the log path, and exits 1 on any failure. Commands are split on spaces and run directly (no pipes or `&&`): wrap those in a script. Unset steps are SKIP, so the project's own gaps show up instead of being hidden.

## 3. The test ladder: run the cheapest rung that can catch what you changed

| Rung | When | Run |
| --- | --- | --- |
| 0 | question, investigation, docs only | nothing (or the docs check) |
| 1 | after each batch of edits | typecheck + the tests the change touches (changed files only, if the runner can select them) |
| 2 | a test failed | rerun only that test by name or file, fix, same filter until green |
| 3 | the last fix is in, once | the full gate |
| 4 | a visible change, once | open it and look (screenshot, run it); the gate does not see pixels |

Never: the whole suite after each edit, the full gate after a partial fix, the whole e2e suite to check one test. A typecheck after any type or shape change names every broken fixture at once. Long runs go to the background with output in a log: do other work meanwhile instead of polling.

## 4. On FAIL

- Read the first failure, not the last: later errors are often cascades. The gate prints it with its log path.
- **Fix the cause, never the test**, unless the test itself is wrong (a locator matching two elements, a stale expectation of an old requirement). Never delete or weaken an assertion to get green.
- Lint with only formatting complaints: run the formatter, re-verify.
- **Whose failure is it?** Decide with evidence: `git status --short` (is the failing area in your working tree?) and `git log --oneline -3 -- <files the test drives>`. Clean tree plus a recent commit on those files means the failure predates your change: report it as not yours and name the commit; fix it only when asked. Never say "probably unrelated" without looking.
- **New warning or old?** Compare to `HEAD` before "fixing" code you were not asked to touch: `git stash push --include-untracked`, count warnings, `git stash pop`. A warning already at `HEAD` is pre-existing: say so.
- **Flake?** A test that fails under the full run but passes alone, repeatedly, is a load or ordering flake: say so with that evidence; do not "fix" it blindly. A test that fails alone is a real failure.
- Failed e2e: list the failed tests, free the ports they use, rerun only those, read the framework's failure artifact (error context, trace, screenshot) before editing. Run the full e2e suite once at the end.

## 5. Report

End with the result per step, the counts, and anything not run, in a few lines:

```
PASS typecheck  PASS lint  PASS build  PASS unit (212)  SKIP e2e (not configured)
```

If something cannot be fixed, report it as a known remaining item with the reason; never leave it silent.

## Not covered by the gate (say so when your change touches it)

Real third-party services, container images, deployment, the visual look, performance, and any tool that exited 0 on errors. Some tools do (a game engine exits 0 on script errors; a test runner exits 0 when it finds nothing to run): check the output for "ran 0 tests" or an error line, not only the exit code.
