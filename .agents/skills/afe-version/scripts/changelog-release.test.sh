#!/usr/bin/env bash
# Self-check for changelog-release.sh: runs in a temp dir, prints PASS or exits non-zero.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
dir=$(mktemp -d)
trap 'rm -rf -- "$dir"' EXIT
cd "$dir"

printf '# Changelog\n\n## [Unreleased]\n\n### Added\n- a thing\n\n## [1.0.0] - 2020-01-01\n- old\n' >CHANGELOG.md
"$here/changelog-release.sh" 1.1.0 >/dev/null

# fresh empty Unreleased on top, entry now under the new version, old section untouched
[ "$(sed -n 3p CHANGELOG.md)" = '## [Unreleased]' ]
[ "$(grep -c '^## \[1.1.0\] - ' CHANGELOG.md)" = 1 ]
awk '/^## \[1.1.0\]/ { on = 1 } on && /- a thing/ { ok = 1 } END { exit !ok }' CHANGELOG.md

# a second run has nothing left to release, and a used version is refused
if "$here/changelog-release.sh" 1.2.0 2>/dev/null; then echo "FAIL: empty Unreleased accepted" >&2; exit 1; fi
printf '## [Unreleased]\n- x\n\n## [1.1.0] - 2020-01-01\n- old\n' >CHANGELOG.md
if "$here/changelog-release.sh" 1.1.0 2>/dev/null; then echo "FAIL: duplicate version accepted" >&2; exit 1; fi

# --check says whether the release would work, and touches nothing
printf '## [Unreleased]\n- x\n\n## [1.1.0] - 2020-01-01\n- old\n' >CHANGELOG.md
cp CHANGELOG.md before.md
"$here/changelog-release.sh" 1.2.0 CHANGELOG.md --check | grep -q '^PASS 1 entries ready as 1.2.0' || { echo "FAIL: --check did not pass a ready changelog" >&2; exit 1; }
cmp -s CHANGELOG.md before.md || { echo "FAIL: --check changed the changelog" >&2; exit 1; }
printf '## [Unreleased]\n\n## [1.1.0] - 2020-01-01\n- old\n' >CHANGELOG.md
if "$here/changelog-release.sh" 1.2.0 CHANGELOG.md --check 2>/dev/null; then echo "FAIL: --check accepted an empty Unreleased" >&2; exit 1; fi

echo "PASS changelog-release.sh"
