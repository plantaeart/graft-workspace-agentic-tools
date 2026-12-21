#!/usr/bin/env bash
# Bump the version in the project's manifest and release the changelog's Unreleased notes under it.
# Usage: bump.sh <major|minor|patch|fix> [--file <manifest>] [--changelog <file>]     (fix = patch)
# The manifest is the first of package.json, Cargo.toml, pyproject.toml, VERSION, project.godot (or --file). This edits
# the version line only, then runs changelog-release.sh. Never commits, tags or touches the network.
# The project can say otherwise in .agents/skills.config.yaml (read with node; a project without that file needs none):
#   project.versionFile   the manifest (--file beats it)
#   version.changelog     the changelog file (--changelog beats it), default CHANGELOG.md
#   version.tool          the project's own bump tool, a command list; {level} and {version} are replaced. It runs
#                         instead of the line edit (it keeps lockfiles in step) and must not commit or tag. The
#                         changelog is checked before it runs, and the manifest must hold the expected version after.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
level=""
file=""
changelog=""
while [ $# -gt 0 ]; do
  case "$1" in
    --file) file="${2:-}"; shift 2 ;;
    --changelog) changelog="${2:-}"; shift 2 ;;
    major | minor | patch) level=$1; shift ;;
    fix) level="patch"; shift ;;
    *) echo "usage: bump.sh <major|minor|patch|fix> [--file <manifest>] [--changelog <file>]" >&2; exit 2 ;;
  esac
done
[ -n "$level" ] || { echo "usage: bump.sh <major|minor|patch|fix> [--file <manifest>] [--changelog <file>]" >&2; exit 2; }

config_file="${SKILLS_CONFIG:-.agents/skills.config.yaml}"
cfg() { [ -f "$config_file" ] || return 0; node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON "$here/config-get.ts" "$@"; }
cfg --check project versionFile,tagPrefix,tagVariants,base || exit 2
cfg --check version changelog,tool || exit 2
changelog=${changelog:-$(cfg version.changelog)}
changelog=${changelog:-CHANGELOG.md}
tool=()
while IFS= read -r word; do [ -z "$word" ] || tool+=("$word"); done < <(cfg version.tool)
[ -n "$file" ] || file=$(cfg project.versionFile)

if [ -z "$file" ]; then
  for f in package.json Cargo.toml pyproject.toml VERSION project.godot; do
    if [ -f "$f" ]; then file=$f; break; fi
  done
fi
[ -n "$file" ] && [ -f "$file" ] || { echo "FAIL: no manifest found (package.json, Cargo.toml, pyproject.toml, VERSION, project.godot): pass --file" >&2; exit 1; }

# The line that holds the version: a sed address and the part to replace, by manifest kind.
case "${file##*/}" in
  project.godot) read_re='^config\/version="\([^"]*\)".*' write_re='^\(config\/version="\)[^"]*\(".*\)' ;;
  VERSION) read_re='^[[:space:]]*\([^[:space:]]*\)[[:space:]]*$' write_re='^.*$' ;;
  package.json | *.json) read_re='^[[:space:]]*"version"[[:space:]]*:[[:space:]]*"\([^"]*\)".*' write_re='^\([[:space:]]*"version"[[:space:]]*:[[:space:]]*"\)[^"]*\(".*\)' ;;
  *) read_re='^version[[:space:]]*=[[:space:]]*"\([^"]*\)".*' write_re='^\(version[[:space:]]*=[[:space:]]*"\)[^"]*\(".*\)' ;;
esac
old=$(sed -n "s/$read_re/\1/p" "$file" | head -n 1)
[ -n "$old" ] || { echo "FAIL: no version found in $file" >&2; exit 1; }
[[ "$old" =~ ^([0-9]+)\.([0-9]+)\.([0-9]+)$ ]] || { echo "FAIL: version $old in $file is not plain X.Y.Z (a pre-release is bumped by hand)" >&2; exit 1; }
major=${BASH_REMATCH[1]} minor=${BASH_REMATCH[2]} patch=${BASH_REMATCH[3]}
case "$level" in
  major) new="$((major + 1)).0.0" ;;
  minor) new="$major.$((minor + 1)).0" ;;
  patch) new="$major.$minor.$((patch + 1))" ;;
esac

if [ "${#tool[@]}" -gt 0 ]; then
  # The changelog is checked first, so a refusal leaves the manifest as it was; it is released once the tool has worked.
  bash "$here/changelog-release.sh" "$new" "$changelog" --check >/dev/null
  targs=()
  for word in "${tool[@]}"; do
    word=${word//\{level\}/$level}
    targs+=("${word//\{version\}/$new}")
  done
  tool_out=$("${targs[@]}" 2>&1) || { printf '%s\n' "$tool_out" >&2; echo "FAIL: the version tool failed: ${targs[*]}" >&2; exit 1; }
  got=$(sed -n "s/$read_re/\1/p" "$file" | head -n 1)
  [ "$got" = "$new" ] || { echo "FAIL: the version tool left ${got:-no version} in $file, expected $new ($old $level)" >&2; exit 1; }
  released=$(bash "$here/changelog-release.sh" "$new" "$changelog")
else
  # The changelog first: it refuses an empty Unreleased or a used version, and then nothing has been touched.
  released=$(bash "$here/changelog-release.sh" "$new" "$changelog")

  # Only the first version line changes (a dependency's own "version" key further down stays).
  line=$(grep -n -m 1 "$(printf '%s' "$read_re" | sed 's/\\\//\//g; s/\\(//; s/\\)//')" "$file" | cut -d: -f1)
  if [ "${file##*/}" = VERSION ]; then
    printf '%s\n' "$new" >"$file"
  else
    sed -i "${line}s/$write_re/\1$new\2/" "$file"
  fi
fi

echo "PASS $old -> $new ($level), ${released#PASS }"
if [ "${#tool[@]}" -eq 0 ]; then
  for lock in package-lock.json npm-shrinkwrap.json Cargo.lock uv.lock poetry.lock; do
    [ -f "$(dirname "$file")/$lock" ] && echo "NOTE: $lock may also hold the version: refresh it with the package manager (no install of dependencies needed)" || true
  done
fi
echo "Next: review the diff, then the afe-commit skill (a release commit reads \"release: v$new (<highlights>)\")."
