#!/usr/bin/env bash
# Self-check for gate.sh on a throwaway git repository: serial and parallel steps, the step cache, the rerun-alone hook,
# the --changed loop, the CI summary and the timeout. Prints PASS or exits non-zero.
set -uo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
gate_sh=$here/gate.sh
dir=$(mktemp -d)
trap 'rm -rf -- "$dir"' EXIT
repo=$dir/repo
mkdir -p "$repo"
git -C "$repo" init -q -b main
printf 'one\n' >"$repo/a.txt"
printf 'docs\n' >"$repo/doc.md"

# Step programs: pass, fail, count a run, meet another step, need a file.
step() { cat >"$dir/$1.sh"; } # the program of a step, from stdin
step ok <<'EOF'
exit 0
EOF
step bad <<'EOF'
exit 1
EOF
step count <<'EOF'
echo run >>"$1"
EOF
step meet <<'EOF'
touch "$1"
for _ in $(seq 1 50); do [ -e "$2" ] && exit 0; sleep 0.1; done
exit 1
EOF
step slowbuild <<'EOF'
sleep 0.3
touch "$1"
EOF
step needs <<'EOF'
[ -e "$1" ]
EOF
step flaky <<'EOF'
if [ -e "$1" ]; then exit 0; fi
touch "$1"
exit 1
EOF
step edits <<'EOF'
echo changed >>"$1"
EOF
step hang <<'EOF'
sleep 5
EOF

fails=0
out=""
code=0
gate() { # env assignments... -- args...
	local envs=() args=()
	while [ $# -gt 0 ] && [ "$1" != -- ]; do envs+=("$1"); shift; done
	[ "${1:-}" = -- ] && shift
	args=("$@")
	code=0
	out=$(cd "$repo" && env -u GITHUB_STEP_SUMMARY GATE_LOGS="$dir/logs" GATE_CACHE="$dir/cache" GATE_FRESH=1 "${envs[@]}" bash "$gate_sh" "${args[@]}" 2>&1) || code=$?
}
expect() { # what, wanted exit code
	[ "$code" -eq "$2" ] || { echo "FAIL: $1 (exit $code, wanted $2)" >&2; printf '%s\n' "$out" | head -8 >&2; fails=$((fails + 1)); }
}
has() { case "$out" in *"$2"*) ;; *) echo "FAIL: $1 (output lacks: $2)" >&2; printf '%s\n' "$out" | head -8 >&2; fails=$((fails + 1)) ;; esac; }
lacks() { case "$out" in *"$2"*) echo "FAIL: $1 (output has: $2)" >&2; fails=$((fails + 1)) ;; esac; }
runs() { [ -f "$1" ] && wc -l <"$1" | tr -d ' ' || echo 0; }
fresh() { rm -rf -- "$dir/cache" "$dir"/*.count "$dir"/*.done "$dir"/*.met "$dir/logs"; }
ok="bash $dir/ok.sh"
bad="bash $dir/bad.sh"

# --- the basics (unchanged behavior): fixed order, PASS/FAIL/SKIP per step, first failure, exit codes
gate GATE_TYPECHECK="$ok" GATE_UNIT="$ok" --
expect "two passing steps" 0
has "typecheck line" "PASS typecheck"
has "unit line" "PASS unit"
has "unset step is SKIP" "SKIP lint"
has "verdict" "GATE PASS"

gate GATE_LINT="$bad" GATE_UNIT="$ok" --
expect "a failing step fails the gate" 1
has "FAIL line" "FAIL lint"
has "first failure section" "First failure: lint"
has "the other step still ran" "PASS unit"

gate GATE_LINT="$bad" GATE_UNIT="$ok" -- --fail-fast
expect "--fail-fast stops at the first failure" 1
lacks "unit not run after the failure" "PASS unit"

gate GATE_UNIT="$ok" GATE_E2E="$bad" -- --no-e2e
expect "--no-e2e skips e2e" 0
has "e2e is SKIP" "SKIP e2e"

gate --
expect "no step configured is a usage error" 2
gate GATE_UNIT="$ok" -- --nope
expect "an unknown flag is a usage error" 2

gate GATE_UNIT="bash $dir/hang.sh" GATE_STEP_TIMEOUT=1 --
expect "a hung step is killed and fails" 1
has "timed out step is FAIL" "FAIL unit"

# --- parallel steps: GATE_JOBS lets independent steps run together, build first and alone
fresh
gate GATE_TYPECHECK="bash $dir/meet.sh $dir/a.met $dir/b.met" GATE_LINT="bash $dir/meet.sh $dir/b.met $dir/a.met" -- 
expect "serial by default: two steps that wait for each other cannot both pass" 1
fresh
gate GATE_JOBS=2 GATE_TYPECHECK="bash $dir/meet.sh $dir/a.met $dir/b.met" GATE_LINT="bash $dir/meet.sh $dir/b.met $dir/a.met" --
expect "GATE_JOBS=2 runs two steps at once" 0
fresh
gate GATE_JOBS=3 GATE_BUILD="bash $dir/slowbuild.sh $dir/build.done" GATE_UNIT="bash $dir/needs.sh $dir/build.done" GATE_LINT="bash $dir/needs.sh $dir/build.done" --
expect "with jobs, build runs first and alone: the others find its output" 0
has "summary lists every step in the fixed order" "PASS build"

# --- the step cache: a step that passed on these exact files is skipped
fresh
gate GATE_FRESH= GATE_UNIT="bash $dir/count.sh $dir/unit.count" --
[ "$(runs "$dir/unit.count")" = 1 ] || { echo "FAIL: first run did not run the step" >&2; fails=$((fails + 1)); }
gate GATE_FRESH= GATE_UNIT="bash $dir/count.sh $dir/unit.count" --
expect "second run on the same files" 0
has "cached line" "CACHED unit"
[ "$(runs "$dir/unit.count")" = 1 ] || { echo "FAIL: a cached step ran again" >&2; fails=$((fails + 1)); }
printf 'two\n' >"$repo/a.txt"
gate GATE_FRESH= GATE_UNIT="bash $dir/count.sh $dir/unit.count" --
[ "$(runs "$dir/unit.count")" = 2 ] || { echo "FAIL: a changed file did not rerun the step" >&2; fails=$((fails + 1)); }
gate GATE_FRESH=1 GATE_UNIT="bash $dir/count.sh $dir/unit.count" --
[ "$(runs "$dir/unit.count")" = 3 ] || { echo "FAIL: GATE_FRESH=1 did not rerun the step" >&2; fails=$((fails + 1)); }
gate GATE_FRESH= GATE_UNIT="bash $dir/count.sh $dir/unit.count --extra" --
[ "$(runs "$dir/unit.count")" = 4 ] || { echo "FAIL: a changed command did not rerun the step" >&2; fails=$((fails + 1)); }

fresh
gate GATE_FRESH= GATE_UNIT="$bad" --
gate GATE_FRESH= GATE_UNIT="$bad" --
lacks "a failed step is never cached" "CACHED"

fresh
gate GATE_FRESH= GATE_LINT="bash $dir/count.sh $dir/lint.count" GATE_INPUTS_LINT=doc.md --
printf 'three\n' >"$repo/a.txt"
gate GATE_FRESH= GATE_LINT="bash $dir/count.sh $dir/lint.count" GATE_INPUTS_LINT=doc.md --
has "a step only reads its inputs: a.txt is not one of lint's" "CACHED lint"
printf 'new docs\n' >"$repo/doc.md"
gate GATE_FRESH= GATE_LINT="bash $dir/count.sh $dir/lint.count" GATE_INPUTS_LINT=doc.md --
[ "$(runs "$dir/lint.count")" = 2 ] || { echo "FAIL: an input change did not rerun the step" >&2; fails=$((fails + 1)); }

fresh
gate GATE_FRESH= GATE_UNIT="bash $dir/edits.sh $repo/a.txt" --
gate GATE_FRESH= GATE_UNIT="bash $dir/edits.sh $repo/a.txt" --
lacks "a pass on files that changed while it ran is not cached" "CACHED"

# --- rerun alone: a failed step whose retry command passes is a flake, not a failure
fresh
gate GATE_UNIT="bash $dir/flaky.sh $dir/flaky.done" GATE_RETRY_UNIT="bash $dir/ok.sh" --
expect "a step that fails then passes alone does not fail the gate" 0
has "FLAKE is named" "FLAKE unit"
fresh
gate GATE_UNIT="$bad" GATE_RETRY_UNIT="$bad" --
expect "a step that fails alone too fails" 1
has "still FAIL" "FAIL unit"
fresh
gate GATE_UNIT="bash $dir/flaky.sh $dir/flaky.done" GATE_RETRY_UNIT="bash $dir/ok.sh" --
gate GATE_FRESH= GATE_UNIT="bash $dir/flaky.sh $dir/flaky.done" GATE_RETRY_UNIT="bash $dir/ok.sh" --
lacks "a flake is never cached as a pass" "CACHED unit"

# --- --changed: a loop between edits, with the project's own changed-only commands, never the cache
fresh
gate GATE_UNIT="$bad" GATE_UNIT_CHANGED="bash $dir/count.sh $dir/changed.count" GATE_LINT="$ok" GATE_E2E="$bad" -- --changed
expect "--changed swaps in the changed-only command, skips a slow step with none" 0
[ "$(runs "$dir/changed.count")" = 1 ] || { echo "FAIL: the changed variant did not run" >&2; fails=$((fails + 1)); }
has "e2e left out" "SKIP e2e"
gate GATE_UNIT="$bad" GATE_UNIT_CHANGED="bash $dir/count.sh $dir/changed.count" --  --changed
[ "$(runs "$dir/changed.count")" = 2 ] || { echo "FAIL: --changed used the cache" >&2; fails=$((fails + 1)); }
gate GATE_UNIT="$ok" -- --changed
has "--changed says it is not the gate" "not the gate"

# --- a full pass records the tree for the ship script; a partial or failed run does not
fresh
gate GATE_UNIT="$ok" --
[ -f "$dir/cache/_gate-pass" ] || { echo "FAIL: a full pass did not record the tree" >&2; fails=$((fails + 1)); }
fresh
gate GATE_UNIT="$ok" -- --no-e2e
gate GATE_UNIT="$ok" -- --changed
gate GATE_UNIT="$bad" --
[ ! -e "$dir/cache/_gate-pass" ] || { echo "FAIL: a partial or failed run recorded the tree" >&2; fails=$((fails + 1)); }

# --- the CI summary table
fresh
summary=$dir/summary.md
: >"$summary"
(cd "$repo" && GITHUB_STEP_SUMMARY="$summary" GATE_LOGS="$dir/logs" GATE_UNIT="$ok" GATE_LINT="$bad" bash "$gate_sh" >/dev/null 2>&1)
if ! grep -q '| unit | PASS |' "$summary" || ! grep -q '| lint | FAIL |' "$summary"; then
	echo "FAIL: the summary table lacks the steps" >&2
	fails=$((fails + 1))
fi

[ "$fails" -eq 0 ] || { echo "gate.test.sh: $fails failure(s)" >&2; exit 1; }
echo "PASS gate.sh"
