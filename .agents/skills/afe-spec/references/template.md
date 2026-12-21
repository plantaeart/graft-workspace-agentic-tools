# The template: every key

`specs/spec-template.yaml` (`.yml` and `.json` are read too; exactly one may exist) is the only place the rules live. The tool refuses an unknown key and lists the allowed ones, so a typo never silently turns a rule off. The format is a YAML subset: comments, block and one-line `{a: 1}` / `[a, b]` collections, quoted and plain scalars. Anchors, tags, block scalars (`|`, `>`), tabs and duplicate keys are refused with the line number.

Top level: `specCode`, `types`, `statuses`, `testCode`, `runners`, `risk`, `sections`, `frontmatter`, `select`, `audit`. The shipped `templates/spec-template.yaml` is the commented starting point.

## `testCode.kinds.<KIND>`

| Key | Meaning |
| --- | --- |
| `roots`, `suffix` | where tests live: files under a root whose name ends with `suffix` |
| `excludeSuffix` | files ending like this are not this kind's (a narrower kind's files, e.g. `.spec.ts` minus `.cmp.spec.ts`) |
| `style` | `title` (default): the code opens a quoted title; `name`: the code is in a function name |
| `runSuffix` | only files ending like this are run. Other files of the kind (shared helpers) define tests, and those run by code inside the files that import the helper; a helper test no running file imports is named in the plan notes |
| `runner` | the key of `runners` that runs this kind's files |

## `select`: how `tests` picks tests for a change

Every key is optional. The default is the import graph plus the specs' `refs`.

| Key | Meaning |
| --- | --- |
| `roots`, `extensions` | where the import graph looks, and which extensions it reads |
| `hub`, `hubTier` | a file reached by more than `hub` (0 to 1) of the test files is a hub: only the files naming it run, plus the tests of `hubTier` and above (`--transitive` lifts it) |
| `hubData`, `hubDataTier` | paths that are mostly data (catalogues, constants, enums): a hub there uses `hubDataTier` |
| `full` | a change to one of these paths selects every test (lockfile, root config) |
| `harness` | `{ KIND: [paths] }`: a change there runs every file of that kind (its fixtures, its servers) |
| `ordered` | files whose tests need the ones before them: a run by code runs the whole file |
| `shell` | `{ paths, tier, kinds, fallback }`: a change to an app entry point runs the tests of `kinds` (default every kind) at risk `tier` and above. A file under `fallback` that no test and no spec reaches (a route) counts as one |

## `runners`: how the selection runs

```yaml
runners:
  unit:
    command: [bunx, vitest, --run]          # files are appended
    byCode: [-t, "{pattern}"]               # restricts a run to some tests by title; without it a file runs whole
  e2e:
    command: [bunx, playwright, test]
    byCode: [-g, "{pattern}"]
    env: { CI: "1" }
    prepare:                                # once, before the runner's commands
      command: [bun, run, build]
      skipIfEnv: SKIP_BUILD                 # not when this variable is set
      setEnv: { SKIP_BUILD: "1" }             # added to the environment of the runs
    groups:                                 # groups run at the same time, a group's commands one after the other
      main: { files: [tests/e2e/a.e2e.ts], env: { E2E_PROJECT: main } }
      other: { rest: true, env: { E2E_PROJECT: other } }   # `rest` takes every file no group lists
```

A kind names its runner (`runner: unit`). `{pattern}` is a regex over the selected codes, `(?:T-A-001|T-A-002)(?!\d)`, so a code never matches a longer one. A file goes to the first group listing it (a path or a folder), else to the `rest` group, else the plan fails. Whole files are named in one command and the partial ones in a second, because a runner cannot filter titles per file. A runner that selects every one of its files and has no groups names none.

`spec.ts tests` prints the commands under the plan; `--run` runs them (`--dry-run` only prints them). Output lines are prefixed with `[runner:group]`, a group stops at its first failure, and the exit code is the first non-zero one.

## `sections`: `kind: keys`

A `keys` section is a list whose items start with a backticked key. With `source: [command, args]` (run from the project root, printing one valid key per line, run once per check and only if a spec has the section) an item whose key is not printed is `key-unknown`. Use it for anything a project keeps as a closed list: message keys, error codes, permissions.

## What stays in the project

The rules above are data. What a project keeps for itself is the glue the template names: the command a `source` runs, the runner commands, the e2e group lists. The tool never reads a project's code beyond import paths and test titles.
