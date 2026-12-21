#!/usr/bin/env bash
# Deterministic quality gate: runs the project's steps and reports PASS/FAIL per step plus the first failure. The
# engine is gate.ts (node 22.18 or later, no dependency); this file is the stable entry point and takes the same flags.
#
#   bash gate.sh [--fail-fast] [--skip <step,...>] [--no-e2e (steps named e2e or e2e-*)] [--changed] [--config <file>]
#
# The steps come from the `verify:` section of .agents/skills.config.yaml (any steps, parallel, cached, retried alone,
# killed with their children on timeout; see references/gate-config.md), or, with no such section, from the variables of
# the first version of this skill: GATE_TYPECHECK, GATE_LINT, GATE_BUILD, GATE_UNIT, GATE_E2E (the command of each step,
# split on spaces), GATE_INPUTS_<NAME>, GATE_RETRY_<NAME>, GATE_<NAME>_CHANGED.
# Always: GATE_JOBS (steps at once), GATE_STEP_TIMEOUT (seconds), GATE_FRESH=1 (ignore the cache), GATE_LOGS, GATE_CACHE.
# Exit 0 all passed, 1 a step failed, 2 usage or configuration, 130 interrupted.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
command -v node >/dev/null 2>&1 || { echo "gate.sh needs node 22.18 or later: its engine is gate.ts" >&2; exit 2; }
exec node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON "$here/gate.ts" "$@"
