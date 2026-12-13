#!/usr/bin/env bash
# Update installed afe-* skills from a sanctuary checkout. Dry run unless --apply.
# Usage: update.sh --upstream <sanctuary-checkout> [--apply] [--only <name>]... [skills-dir ...]
# --apply makes every OUTDATED skill an exact copy of the sanctuary one: files are copied over,
# files the sanctuary no longer has are removed. Local edits in those skills are overwritten
# (commit them first, or share them with afe-sanctuary-skill-maintain). GONE skills are never touched.
set -euo pipefail
export LC_ALL=C
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

apply="" args=()
for a in "$@"; do
	if [ "$a" = --apply ]; then apply=1; else args+=("$a"); fi
done

report="$(bash "${here}/report.sh" --detail "${args[@]}")" || [ $? -eq 1 ]
printf '%s\n' "$report"
[ -n "$apply" ] || { echo "dry run: add --apply to update the OUTDATED skills"; exit 0; }

while IFS=$'\t' read -r status _ real src; do
	[ "$status" = OUTDATED ] || continue
	(cd "$src" && find . -type f -print0) | while IFS= read -r -d '' f; do
		mkdir -p "${real}/$(dirname "$f")"
		cp -p "${src}/${f}" "${real}/${f}"
	done
	(cd "$real" && find . -type f -print0) | while IFS= read -r -d '' f; do
		[ -e "${src}/${f}" ] || rm -f "${real:?}/${f}"
	done
done < <(printf '%s\n' "$report" | grep -P '^OUTDATED\t' || true)

echo "--- after update ---"
bash "${here}/report.sh" "${args[@]}" || [ $? -eq 1 ]
