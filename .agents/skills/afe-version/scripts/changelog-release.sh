#!/usr/bin/env bash
# Move a Keep-a-Changelog "## [Unreleased]" section under a new version heading.
# Usage: changelog-release.sh <X.Y.Z> [CHANGELOG.md] [--check]     (--check: say whether it would work, change nothing)
# Refuses when the heading is missing, the section has no "- " entry, or the version already has a heading.
# Edits the changelog only: never touches the manifest, git or the network.
set -euo pipefail

version="${1:-}"
file="${2:-CHANGELOG.md}"
check=0
[ "${3:-}" = --check ] && check=1
unreleased='## [Unreleased]'

[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+([-+][0-9A-Za-z.-]+)?$ ]] || { echo "usage: changelog-release.sh <X.Y.Z> [file]" >&2; exit 2; }
[ -f "$file" ] || { echo "FAIL: $file not found" >&2; exit 1; }
grep -qxF "$unreleased" "$file" || { echo "FAIL: no '$unreleased' heading in $file" >&2; exit 1; }
if grep -q "^## \[$version\]" "$file"; then echo "FAIL: $file already has a $version section" >&2; exit 1; fi

# Count list entries between the Unreleased heading and the next "## " heading.
entries=$(awk -v h="$unreleased" '$0 == h { on = 1; next } on && /^## / { exit } on && /^[-*] / { n++ } END { print n + 0 }' "$file")
[ "$entries" -gt 0 ] || { echo "FAIL: nothing under '$unreleased' in $file; add the changes first" >&2; exit 1; }

if [ "$check" -eq 1 ]; then echo "PASS $entries entries ready as $version in $file"; exit 0; fi

tmp=$(mktemp "$file.XXXXXX")
trap 'rm -f -- "$tmp"' EXIT
awk -v h="$unreleased" -v r="## [$version] - $(date +%F)" '$0 == h { print h; print ""; print r; next } { print }' "$file" >"$tmp"
mv -- "$tmp" "$file"
trap - EXIT

echo "PASS $entries entries released as $version in $file"
