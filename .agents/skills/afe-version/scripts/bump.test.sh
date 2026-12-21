#!/usr/bin/env bash
# Self-check for bump.sh on throwaway projects: every manifest kind, the four levels, the changelog, and the refusals
# that must leave the files untouched. Prints PASS or exits non-zero.
set -uo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
bump=$here/bump.sh
dir=$(mktemp -d)
trap 'rm -rf -- "$dir"' EXIT

fails=0
out=""
code=0
n=0
# A project folder holding `file` with `content` and a changelog with one entry under Unreleased.
project() { # file, content
	n=$((n + 1))
	proj=$dir/p$n
	mkdir -p "$proj"
	printf '%s\n' "$2" >"$proj/$1"
	printf '# Changelog\n\n## [Unreleased]\n\n### Added\n- a thing\n\n## [1.0.0] - 2020-01-01\n- old\n' >"$proj/CHANGELOG.md"
}
run() {
	code=0
	out=$(cd "$proj" && bash "$bump" "$@" 2>&1) || code=$?
}
expect() { [ "$code" -eq "$2" ] || { echo "FAIL: $1 (exit $code, wanted $2)" >&2; printf '%s\n' "$out" | head -5 >&2; fails=$((fails + 1)); }; }
has() { case "$out" in *"$2"*) ;; *) echo "FAIL: $1 (output lacks: $2)" >&2; fails=$((fails + 1)) ;; esac; }
file_has() { grep -qF -- "$3" "$proj/$2" || { echo "FAIL: $1 ($2 lacks: $3)" >&2; fails=$((fails + 1)); }; }
file_lacks() { ! grep -qF -- "$3" "$proj/$2" || { echo "FAIL: $1 ($2 has: $3)" >&2; fails=$((fails + 1)); }; }

pkg=$'{\n  "name": "x",\n  "version": "1.2.3",\n  "dependencies": {\n    "y": { "version": "9.9.9" }\n  }\n}'

# --- the four levels on package.json; a nested "version" key stays
for spec in "patch 1.2.4" "fix 1.2.4" "minor 1.3.0" "major 2.0.0"; do
	level=${spec% *}
	want=${spec#* }
	project package.json "$pkg"
	run "$level"
	expect "$level" 0
	has "$level result" "1.2.3 -> $want"
	file_has "$level manifest" package.json "\"version\": \"$want\""
	file_has "$level nested version untouched" package.json '"version": "9.9.9"'
done

# --- the changelog moves under the new version
project package.json "$pkg"
run minor
file_has "changelog heading" CHANGELOG.md "## [1.3.0] - "
file_has "fresh Unreleased" CHANGELOG.md "## [Unreleased]"
file_has "old section kept" CHANGELOG.md "## [1.0.0] - 2020-01-01"

# --- the other manifests
project Cargo.toml $'[package]\nname = "x"\nversion = "0.4.0"\n\n[dependencies]\nserde = { version = "1" }'
run patch
expect "Cargo.toml" 0
file_has "Cargo.toml bumped" Cargo.toml 'version = "0.4.1"'
file_has "dependency version untouched" Cargo.toml 'serde = { version = "1" }'
project pyproject.toml $'[project]\nname = "x"\nversion = "2.0.0"'
run minor
file_has "pyproject.toml bumped" pyproject.toml 'version = "2.1.0"'
project VERSION "3.1.4"
run patch
file_has "VERSION bumped" VERSION "3.1.5"
project project.godot $'config_version=5\n\n[application]\nconfig/name="X"\nconfig/version="0.1.0"'
run minor
file_has "project.godot bumped" project.godot 'config/version="0.2.0"'
file_has "project.godot rest kept" project.godot 'config/name="X"'

# --- options
project app.json $'{\n  "version": "1.0.0"\n}'
run major --file app.json --changelog CHANGELOG.md
expect "--file names the manifest" 0
file_has "--file bumped" app.json '"version": "2.0.0"'

project package.json "$pkg"
printf '{}\n' >"$proj/package-lock.json"
run patch
has "a lockfile is mentioned" "package-lock.json"

# --- refusals leave everything as it was
project package.json "$pkg"
printf '# Changelog\n\n## [Unreleased]\n\n## [1.0.0] - 2020-01-01\n- old\n' >"$proj/CHANGELOG.md"
run minor
expect "an empty Unreleased is refused" 1
file_has "manifest untouched" package.json '"version": "1.2.3"'

project package.json $'{\n  "version": "1.2.3-rc.1"\n}'
run patch
expect "a pre-release version is refused" 1
file_has "pre-release manifest untouched" package.json '1.2.3-rc.1'

project notes.txt "nothing here"
run patch
expect "no manifest is refused" 1

project package.json "$pkg"
run huge
expect "an unknown level is a usage error" 2
run
expect "no level is a usage error" 2

# --- the project's settings in .agents/skills.config.yaml (read with node)
conf() { mkdir -p "$proj/.agents"; printf '%s\n' "$1" >"$proj/.agents/skills.config.yaml"; }
cat >"$dir/tool.mjs" <<'EOF'
import { appendFileSync, readFileSync, writeFileSync } from 'node:fs';
const [, , level, version] = process.argv;
appendFileSync('tool.log', `${level} ${version}\n`);
if (process.env.TOOL_FAIL) process.exit(3);
const p = JSON.parse(readFileSync('package.json', 'utf8'));
const [a, b, c] = p.version.split('.').map(Number);
p.version = process.env.TOOL_WRONG ? '9.9.9' : level === 'minor' ? `${a}.${b + 1}.0` : level === 'major' ? `${a + 1}.0.0` : `${a}.${b}.${c + 1}`;
writeFileSync('package.json', `${JSON.stringify(p, null, 2)}\n`);
EOF
tooled() { project package.json "$pkg"; cp "$dir/tool.mjs" "$proj/tool.mjs"; conf $'version:\n  tool: [node, tool.mjs, "{level}", "{version}"]'; }

tooled
run minor
expect "the project's own tool does the bump" 0
has "result" "1.2.3 -> 1.3.0 (minor)"
file_has "the tool wrote the manifest" package.json '"version": "1.3.0"'
file_has "the tool got the level and the version" tool.log "minor 1.3.0"
file_has "the changelog is released" CHANGELOG.md "## [1.3.0] - "

tooled
TOOL_FAIL=1 run minor
expect "a failing tool fails the bump" 1
file_has "the manifest is as it was" package.json '"version": "1.2.3"'
file_lacks "and the changelog" CHANGELOG.md "## [1.3.0]"

tooled
TOOL_WRONG=1 run minor
expect "a tool that sets another version is refused" 1
has "the version it was told is named" "expected 1.3.0"

tooled
printf '# Changelog\n\n## [Unreleased]\n\n## [1.0.0] - 2020-01-01\n- old\n' >"$proj/CHANGELOG.md"
run minor
expect "an empty Unreleased is refused" 1
[ ! -e "$proj/tool.log" ] || { echo "FAIL: the tool ran before the changelog was checked" >&2; fails=$((fails + 1)); }

project VERSION "3.0.0"
rm "$proj/VERSION"
mkdir -p "$proj/app" "$proj/docs"
printf '3.0.0\n' >"$proj/app/VERSION"
mv "$proj/CHANGELOG.md" "$proj/docs/CHANGES.md"
conf $'project:\n  versionFile: app/VERSION\nversion:\n  changelog: docs/CHANGES.md'
run patch
expect "versionFile and changelog come from the file" 0
file_has "the manifest" app/VERSION "3.0.1"
file_has "the changelog" docs/CHANGES.md "## [3.0.1] - "

project package.json "$pkg"
printf '3.0.0\n' >"$proj/OTHER"
conf $'project:\n  versionFile: nope.json'
run patch --file package.json
expect "--file beats the file" 0
file_has "the named manifest" package.json '"version": "1.2.4"'

project package.json "$pkg"
conf $'version:\n  tol: [x]'
run patch
expect "an unknown key is refused" 2
has "with the allowed keys" "version: unknown key tol (allowed: changelog, tool)"
file_has "nothing was touched" package.json '"version": "1.2.3"'

[ "$fails" -eq 0 ] || { echo "bump.test.sh: $fails failure(s)" >&2; exit 1; }
echo "PASS bump.sh"
