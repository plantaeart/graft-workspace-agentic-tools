#!/usr/bin/env bash
# Self-check for context.sh on a throwaway repository: the specs section appears only when there is a spec index, and it
# carries the summary table, not the whole index. Prints PASS or exits non-zero.
set -uo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
script=$here/context.sh
dir=$(mktemp -d)
trap 'rm -rf -- "$dir"' EXIT
cd "$dir" || exit 1
git init -q -b main
printf '# Thing\n\nDoes a thing.\n' >README.md

fails=0
out=""
run() { out=$(bash "$script" "$dir" 2>&1); }
has() { case "$out" in *"$2"*) ;; *) echo "FAIL: $1 (output lacks: $2)" >&2; fails=$((fails + 1)) ;; esac; }
lacks() { case "$out" in *"$2"*) echo "FAIL: $1 (output has: $2)" >&2; fails=$((fails + 1)) ;; esac; }

run
lacks "no spec index, no specs section" "## Specs"
has "the rest still prints" "name: Thing"

mkdir specs
cat >specs/INDEX.md <<'EOF'
# Spec index

Read this first.

## Summary

| Type | draft | implemented | Total |
| --- | ---: | ---: | ---: |
| CORE | 1 | 4 | 5 |

Test codes in titles: UNIT 12.

## CORE

| Code | Title |
| --- | --- |
| S-CORE-001 | A long row that must not be printed |
EOF
run
has "a specs section" "## Specs"
has "the summary table" "| CORE | 1 | 4 | 5 |"
has "the counts line" "Test codes in titles: UNIT 12."
lacks "not the whole index" "A long row that must not be printed"
has "the way in" "specs/INDEX.md"

# --- the project's own footer: .agents/context-footer.md, printed as it is, last
lacks "no footer file, nothing added" "WORKFLOW-MARKER"
mkdir -p .agents
printf '## Workflow\n\nWORKFLOW-MARKER: analyse, plan, stop.\n' >.agents/context-footer.md
run
has "the footer is printed" "WORKFLOW-MARKER: analyse, plan, stop."
has "with its own heading" "## Workflow"
case "$out" in *"WORKFLOW-MARKER: analyse, plan, stop." | *"WORKFLOW-MARKER: analyse, plan, stop."$'\n') ;; *) echo "FAIL: the footer is not last" >&2; fails=$((fails + 1)) ;; esac

[ "$fails" -eq 0 ] || { echo "context.test.sh: $fails failure(s)" >&2; exit 1; }
echo "PASS context.sh"
