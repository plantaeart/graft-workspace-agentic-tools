#!/usr/bin/env bash
# Deterministic report: which installed afe-* skills differ from the sanctuary copy.
# Usage: report.sh --upstream <sanctuary-checkout> [--only <name>]... [--detail] [skills-dir ...]
# Default skills-dirs (those that exist): ./.agents/skills ./.claude/skills ~/.agents/skills ~/.claude/skills
# Prints one line per installed skill, sorted by name:  STATUS<TAB>name<TAB>installed path<TAB>upstream path
#   CURRENT   same files as the sanctuary
#   OUTDATED  files differ (a newer sanctuary version, or a local edit: this script cannot tell which)
#   GONE      no such skill in the sanctuary (local only, renamed or removed)
# Exit 1 if any skill is OUTDATED, else 0. Read-only, no network: the caller supplies the checkout.
set -euo pipefail
export LC_ALL=C

upstream="" detail="" only=() dirs=()
while [ $# -gt 0 ]; do
	case "$1" in
	--upstream) upstream="${2:?--upstream needs a directory}"; shift 2 ;;
	--only) only+=("${2:?--only needs a name}"); shift 2 ;;
	--detail) detail=1; shift ;;
	*) dirs+=("$1"); shift ;;
	esac
done
[ -d "${upstream}/skills" ] || { echo "ERROR: --upstream must be a sanctuary checkout (has skills/)" >&2; exit 2; }
if [ "${#dirs[@]}" -eq 0 ]; then
	for d in .agents/skills .claude/skills "${HOME}/.agents/skills" "${HOME}/.claude/skills"; do
		[ -d "$d" ] && dirs+=("$d")
	done
fi

declare -A up seen
while IFS= read -r -d '' f; do
	d="$(dirname "$f")"
	up["$(basename "$d")"]="$d"
done < <(find "${upstream}/skills" -name SKILL.md -print0)

lines=()
for dir in "${dirs[@]}"; do
	for skill in "${dir}"/afe-*/; do
		[ -f "${skill}SKILL.md" ] || continue
		real="$(realpath "${skill}")"
		[ -z "${seen[$real]:-}" ] || continue # the skills CLI symlinks one copy into several folders
		seen["$real"]=1
		name="$(basename "$real")"
		if [ "${#only[@]}" -gt 0 ]; then
			keep=""
			for o in "${only[@]}"; do [ "$o" = "$name" ] && keep=1; done
			[ -n "$keep" ] || continue
		fi
		src="${up[$name]:-}"
		if [ -z "$src" ]; then
			status=GONE
		elif diff -rq "$real" "$src" >/dev/null; then
			status=CURRENT
		else
			status=OUTDATED
		fi
		lines+=("${status}"$'\t'"${name}"$'\t'"${real}"$'\t'"${src:--}")
	done
done

rc=0
for l in "${lines[@]}"; do
	[[ "$l" == OUTDATED$'\t'* ]] && rc=1
done
[ "${#lines[@]}" -eq 0 ] || printf '%s\n' "${lines[@]}" | sort -t$'\t' -k2,2 -k3,3 | while IFS=$'\t' read -r status name real src; do
	printf '%s\t%s\t%s\t%s\n' "$status" "$name" "$real" "$src"
	if [ "$status" = OUTDATED ] && [ -n "$detail" ]; then
		{ diff -rq "$real" "$src" || true; } | sort | sed 's/^/    /'
	fi
done
exit "$rc"
