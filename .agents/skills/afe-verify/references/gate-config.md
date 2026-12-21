# The gate's configuration

`scripts/gate.sh` (this skill) runs the steps a project declares and reports each one. Steps live in the `verify:` section of `.agents/skills.config.yaml`, the file every afe skill reads its project settings from (`--config <file>` reads another). The format is the YAML subset `afe-spec` documents (comments, block and one-line collections; no anchors, tags or block scalars). The tool refuses an unknown key and lists the allowed ones.

```yaml
verify:
  jobs: 99                    # steps at once (default 1: one after the other, in the order written)
  stepTimeout: 1500           # seconds before a step is killed with everything it started
  failFast: false             # stop the steps still running at the first failure
  cleanup: [just, stale]      # runs once at the end, passed, failed or interrupted (servers a step left behind)
  steps:
    build:
      command: [bun, run, build]
      first: true             # with jobs > 1: runs alone before the others, which read its output; if it fails they do not start
    unit:
      command: [bunx, vitest, --run]
      inputs: [".", ":(exclude)tests/e2e"]     # git pathspecs the step reads (default ["."])
      heavy: true             # when `jobs` limits the steps: runs alone, before the others (fails under load otherwise)
      retry: { parser: vitest, command: [bunx, vitest, --run] }
    lint:
      command: [bun, run, lint]
      changed: [bash, scripts/lint-changed.sh]   # with --changed: this instead
    e2e:
      command: [bunx, playwright, test]
      env: { E2E_PROJECT: main }
      timeout: 2400           # seconds, for this step only
      changed: skip           # with --changed: leave it out
      retry: { parser: playwright, command: [bunx, playwright, test] }
    spec:
      command: [node, scripts/spec.ts, check]
      cache: false            # always runs
```

## Step keys

| Key | Meaning |
| --- | --- |
| `command` | program and arguments, a list. Required |
| `inputs` | git pathspecs the step reads. A step that passed on the exact same files (committed or not, untracked included, ignored left out) and command is `CACHED`, not run; `GATE_FRESH=1` runs everything. A failed step is never cached, nor one whose files changed while it ran |
| `cache` | `false`: the step always runs |
| `first`, `heavy` | scheduling, see the example. Both only matter when steps run in parallel |
| `timeout` | seconds, default `stepTimeout`. The step's whole process group gets SIGTERM, then SIGKILL after `GATE_KILL_GRACE` seconds (default 30), and the log says `step timed out` |
| `env` | variables added to the step's environment |
| `retry` | after every step has ended, a failed step is rerun alone, one at a time. It passing alone makes the step a `FLAKE`: the gate passes and nothing is cached. `command` alone is run as it is. With a `parser` the log is read and the command gets what failed appended (below) |
| `changed` | with `--changed`, the command to run instead (the tests and files the change touches), or `skip` |

## Retry parsers

A parser reads the failed step's log and also counts the failures the runner's own summary reports. If the two differ, nothing is rerun and the step stays `FAIL`: a half rerun is never a pass.

| Parser | Reads | Appends to `command` |
| --- | --- | --- |
| `vitest` | ` FAIL  <file> > ...` lines, `Test Files  N failed` | the failed files |
| `playwright` | `[project] › file:line:col › title` lines, `N failed` and `N flaky` | the failed files, `-g <titles as a regex>`, `--retries=0` |
| `pytest` | `FAILED id` and `ERROR id` lines, the `=== N failed, M errors ===` line | the failed test ids |

Another runner: give `retry.command` alone (it reruns what it decides; `afe-test-ledger todo` prints a filter for the failed tests).

## What it prints and exits

One line per step as it ends, then the steps in the order written: `PASS`, `FAIL`, `FLAKE`, `CACHED`, `SKIP` (left out by `--skip`, `--changed` or no command), `NOT-RUN` (a `first` step failed, or `--fail-fast`), `STOP` (interrupted). Then the first failure, with the lines that explain it (failing tests first, then lines that say error or failed, else the end of the log) and the log path, then `GATE PASS` or exit 1. With `GITHUB_STEP_SUMMARY` set, a table of the steps (result, seconds ran, seconds waited for a slot) is appended to it, also on failure. Exit 0 all passed, 1 a step failed, 2 usage or configuration, 130 interrupted.

A full pass (no `--changed`, no `--skip`) records the fingerprint of the whole tree in the cache folder (`_gate-pass`), which the `afe-commit` ship script reads to warn before a push when the gate has not passed on the exact tree being sent.

## Flags and variables

`--fail-fast`, `--skip <step,...>`, `--no-e2e` (leaves out every step named `e2e` or `e2e-<project>`), `--changed` (a loop between edits, never the gate: no cache, e2e-like steps marked `changed: skip` left out), `--config <file>`.

`GATE_JOBS`, `GATE_STEP_TIMEOUT` override the file; `GATE_FRESH`, `GATE_LOGS` (a folder, default a temporary one), `GATE_CACHE` (default `afe-gate-cache` in the git folder: never committed, per checkout), `GATE_KILL_GRACE`.

## Without a configuration file

The first version's variables still work: `GATE_TYPECHECK`, `GATE_LINT`, `GATE_BUILD`, `GATE_UNIT`, `GATE_E2E` (each a command split on spaces, no pipes or `&&`), `GATE_INPUTS_<NAME>`, `GATE_RETRY_<NAME>`, `GATE_<NAME>_CHANGED`. They become the five steps above, with `build` as `first` and `e2e` left out of `--changed` unless it has a changed command. An unset step is `SKIP`, so a project's gaps show.
