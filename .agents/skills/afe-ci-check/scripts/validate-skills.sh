#!/usr/bin/env bash
# Validate agent skills the same way locally and in CI: one script, called by both.
# Usage: validate-skills.sh [skills-dir]     (default: .agents/skills, else skills)
#   1. skills-ref validate on every directory holding a SKILL.md
#   2. skill-check (pinned, via npx) on the whole tree
#   3. every file in a skill's scripts/ has a shebang and the executable bit
# Strict when CI is set (CI systems export it): a missing validator is a hard failure there, so CI
# can never pass on a validator that never ran. Locally a missing tool is reported and skipped.
# Needs the network only for npx to fetch skill-check on first use.
set -euo pipefail

root="${1:-}"
if [ -z "$root" ]; then
  if [ -d .agents/skills ]; then root=.agents/skills; else root=skills; fi
fi
[ -d "$root" ] || { echo "No skills directory at $root; nothing to validate."; exit 0; }

check_version="${SKILL_CHECK_VERSION:-1.2.0}"
strict="${CI:-}"
status=0

missing() { # tool, install hint
  if [ -n "$strict" ]; then echo "ERROR: $1 is required in CI but not on PATH ($2)." >&2; status=1
  else echo "$1 not installed, skipping ($2)."; fi
}

mapfile -t skill_dirs < <(find "$root" -name SKILL.md -exec dirname {} \; | sort)
[ "${#skill_dirs[@]}" -gt 0 ] || { echo "No SKILL.md under $root."; exit 0; }

echo "--- skills-ref validate ---"
if command -v skills-ref >/dev/null 2>&1; then
  for d in "${skill_dirs[@]}"; do skills-ref validate "$d" || status=1; done
else
  missing skills-ref "install the agentskills reference validator, e.g. with uv tool install"
fi

echo
echo "--- skill-check $check_version ---"
if command -v npx >/dev/null 2>&1; then
  # The vendor security scan needs an outside service and fails a CI job that has none ("security FAIL" with no findings): this check is the format one.
  npx --yes "skill-check@$check_version" check --no-security-scan "$root" || status=1
else
  missing npx "install Node.js"
fi

echo
echo "--- skill scripts ---"
for d in "${skill_dirs[@]}"; do
  [ -d "$d/scripts" ] || continue
  for f in "$d"/scripts/*; do
    [ -f "$f" ] || continue
    [ -x "$f" ] || { echo "ERROR: $f is not executable (chmod +x)" >&2; status=1; }
    head -n 1 "$f" | grep -q '^#!' || { echo "ERROR: $f has no shebang line" >&2; status=1; }
  done
done
[ "$status" -eq 0 ] && echo "ok"

exit "$status"
