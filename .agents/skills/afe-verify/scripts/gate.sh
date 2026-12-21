#!/usr/bin/env bash
# Deterministic quality gate: runs the project's own commands in a fixed order and reports PASS/FAIL per step
# plus the first lines of the first failure. It knows no toolchain: the project supplies each command.
#
# Usage: GATE_TYPECHECK='npm run check' GATE_LINT='npm run lint' GATE_BUILD='npm run build' \
#        GATE_UNIT='npm test' GATE_E2E='npm run test:e2e' gate.sh [--fail-fast] [--no-e2e]
#
# Order: typecheck, lint, build, unit, e2e. A step whose variable is unset is reported SKIP.
# A command is split on spaces and run directly (no pipes, no &&, no quoting): wrap anything fancier in a
# script or a recipe of the project. Run from the repo root (or any folder: it moves to the git root).
# Every step runs to its end unless --fail-fast. GATE_STEP_TIMEOUT (seconds, default 1500) kills a hung
# step when `timeout` exists. Logs go to $GATE_LOGS or a temp folder. Exit 1 when any step failed.
set -euo pipefail

fail_fast=0
skip_e2e=0
for arg in "$@"; do
  case "$arg" in
    --fail-fast) fail_fast=1 ;;
    --no-e2e) skip_e2e=1 ;;
    *) echo "usage: gate.sh [--fail-fast] [--no-e2e]" >&2; exit 2 ;;
  esac
done

cd "$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
logs="${GATE_LOGS:-$(mktemp -d)}"
mkdir -p "$logs"
limit="${GATE_STEP_TIMEOUT:-1500}"

steps=(typecheck lint build unit e2e)
declare -A cmds=(
  [typecheck]="${GATE_TYPECHECK:-}" [lint]="${GATE_LINT:-}" [build]="${GATE_BUILD:-}"
  [unit]="${GATE_UNIT:-}" [e2e]="${GATE_E2E:-}"
)
[ "$skip_e2e" -eq 1 ] && cmds[e2e]=""

configured=0
for s in "${steps[@]}"; do [ -n "${cmds[$s]}" ] && configured=$((configured + 1)); done
[ "$configured" -gt 0 ] || { echo "No step configured: set GATE_TYPECHECK, GATE_LINT, GATE_BUILD, GATE_UNIT and/or GATE_E2E to the project's commands." >&2; exit 2; }

summary=()
first_failed=""
for s in "${steps[@]}"; do
  if [ -z "${cmds[$s]}" ]; then summary+=("SKIP $s"); continue; fi
  read -r -a argv <<<"${cmds[$s]}"
  started=$SECONDS
  if command -v timeout >/dev/null 2>&1; then run=(timeout "$limit" "${argv[@]}"); else run=("${argv[@]}"); fi
  if "${run[@]}" >"$logs/$s.log" 2>&1; then result=PASS; else result=FAIL; fi
  line="$result $s ($((SECONDS - started))s)"
  echo "$line"
  summary+=("$line")
  if [ "$result" = FAIL ]; then
    [ -n "$first_failed" ] || first_failed=$s
    [ "$fail_fast" -eq 1 ] && break
  fi
done

echo
printf '%s\n' "${summary[@]}"
if [ -n "$first_failed" ]; then
  echo
  echo "First failure: $first_failed (full log: $logs/$first_failed.log)"
  grep -E -i -m 25 'error|fail|✘|panic|exception' "$logs/$first_failed.log" || tail -n 25 "$logs/$first_failed.log"
  exit 1
fi
echo "GATE PASS"
