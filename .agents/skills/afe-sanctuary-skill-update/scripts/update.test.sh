#!/usr/bin/env bash
# Self-check for report.sh and update.sh. Usage: bash update.test.sh
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "${tmp}"' EXIT # rm-ok: mktemp dir
fail() { echo "FAIL: $*" >&2; exit 1; }

up="${tmp}/up/skills/core"; inst="${tmp}/inst"
mkdir -p "${up}/afe-a" "${up}/afe-b/sub" "${inst}/afe-a" "${inst}/afe-b" "${inst}/afe-c"
for n in a b c; do printf -- '---\nname: afe-%s\n---\n' "$n" > "${inst}/afe-${n}/SKILL.md"; done
cp "${inst}/afe-a/SKILL.md" "${up}/afe-a/"
printf 'new\n' > "${up}/afe-b/SKILL.md"; printf 'x\n' > "${up}/afe-b/sub/f.txt"
printf 'stale\n' > "${inst}/afe-b/old.txt"

out="$(bash "${here}/report.sh" --upstream "${tmp}/up" "${inst}" || [ $? -eq 1 ])"
[ "$(printf '%s\n' "$out" | cut -f1,2 | tr '\t\n' '  ')" = "CURRENT afe-a OUTDATED afe-b GONE afe-c " ] || fail "report: ${out}"
bash "${here}/report.sh" --upstream "${tmp}/up" "${inst}" >/dev/null && fail "exit code must be 1 when outdated"

bash "${here}/update.sh" --upstream "${tmp}/up" "${inst}" >/dev/null
[ ! -e "${inst}/afe-b/sub/f.txt" ] || fail "dry run wrote"

bash "${here}/update.sh" --upstream "${tmp}/up" --apply "${inst}" >/dev/null
diff -r "${inst}/afe-b" "${up}/afe-b" || fail "afe-b not synced"
[ -e "${inst}/afe-c/SKILL.md" ] || fail "GONE skill touched"
bash "${here}/report.sh" --upstream "${tmp}/up" --only afe-b "${inst}" | grep -q '^CURRENT' || fail "still outdated"
echo "update.test: OK"
