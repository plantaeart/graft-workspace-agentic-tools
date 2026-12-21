#!/usr/bin/env bash
# Read-only snapshot of a project: what it is, how to run it, what changed lately.
# Usage: context.sh [dir]      (default: the git root of the current folder, else the current folder)
# Prints markdown. Never writes, never installs, never touches the network; it only reads files, asks git for
# its status and log, and asks installed tools for `--version`. Every section degrades when its source is absent.
set -euo pipefail

if [ -n "${1:-}" ]; then
  cd "$1"
else
  cd "$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
fi

has() { command -v "$1" >/dev/null 2>&1; }
hdr() { printf '\n## %s\n' "$1"; }

echo "# Project context"
echo "- root: $PWD"

hdr "What it is"
if [ -f README.md ]; then
  title=$(sed -n 's/^# *//p' README.md | head -n 1 || true)
  echo "- name: ${title:-$(basename "$PWD")}"
  # First prose line after the title.
  summary=$(awk '/^#/ { next } NF && !/^(\[|!\[|<|---|```)/ { print; exit }' README.md || true)
  [ -z "$summary" ] || echo "- summary: ${summary:0:200}"
else
  echo "- name: $(basename "$PWD") (no README.md)"
fi
for f in package.json Cargo.toml pyproject.toml go.mod pom.xml build.gradle build.gradle.kts Gemfile composer.json project.godot VERSION; do
  [ -f "$f" ] || continue
  ver=$(grep -m 1 -E '^[[:space:]]*"?(config/)?version"?[[:space:]]*[:=]' "$f" 2>/dev/null | sed -E 's/^[^:=]*[:=][[:space:]]*//; s/[",[:space:]]//g' || true)
  [ "$f" = VERSION ] && ver=$(head -n 1 VERSION || true)
  echo "- manifest: $f${ver:+ (version $ver)}"
done

hdr "Read first"
for f in AGENTS.md CLAUDE.md CONTRIBUTING.md CONTEXT.md ARCHITECTURE.md CHANGELOG.md docs specs; do
  [ -e "$f" ] && echo "- $f"
done

if [ -f specs/INDEX.md ]; then
  hdr "Specs"
  echo "- map: specs/INDEX.md (one row per spec: read it first, then the specs your change touches)"
  awk '/^## Summary/ { on = 1; next } on && /^## / { exit } on' specs/INDEX.md | sed '/./,$!d' || true
fi

hdr "Commands the project declares"
if [ -f package.json ]; then
  echo "package.json scripts:"
  awk '
    /"scripts"[[:space:]]*:[[:space:]]*\{/ { on = 1; next }
    on && /^[[:space:]]*\}/ { on = 0 }
    on && /^[[:space:]]*"[^"]+"[[:space:]]*:/ {
      l = $0; sub(/^[[:space:]]*"/, "", l); sub(/"[[:space:]]*:[[:space:]]*"/, ": ", l); sub(/",?[[:space:]]*$/, "", l); print "  " l
    }' package.json || true
fi
for j in justfile Justfile; do
  [ -f "$j" ] || continue
  echo "justfile recipes:"
  if has just; then just --list --unsorted 2>/dev/null | sed 's/^/  /' || true
  else grep -oE '^[a-zA-Z0-9_-]+' "$j" | sort -u | sed 's/^/  /' || true; fi
  break
done
if [ -f Makefile ]; then
  echo "Makefile targets: $(grep -oE '^[a-zA-Z0-9_.-]+:' Makefile | tr -d ':' | tr '\n' ' ' || true)"
fi
if [ -f pyproject.toml ]; then
  echo "pyproject.toml:"
  grep -nE '^\[(project\.scripts|tool\.[a-z]+)\]' pyproject.toml | sed 's/^/  /' || true
fi
[ -f Cargo.toml ] && echo "Cargo: build/test/clippy via cargo"
[ -f go.mod ] && echo "Go: build/test via go"

hdr "Environment"
for t in git just make node npm bun pnpm python3 uv cargo go docker; do
  has "$t" || continue
  if [ "$t" = go ]; then v=$(go version 2>&1 | head -n 1 || true); else v=$("$t" --version 2>&1 | head -n 1 || true); fi
  echo "- $t: $v"
done
[ -n "${IN_NIX_SHELL:-}${DIRENV_DIR:-}" ] && echo "- nix/direnv shell: loaded"

hdr "CI and tests"
ci=$(find .github/workflows .gitlab-ci.yml Jenkinsfile azure-pipelines.yml .circleci -maxdepth 1 -type f 2>/dev/null | sort || true)
if [ -n "$ci" ]; then printf '%s\n' "$ci" | sed 's/^/- CI: /'; else echo "- CI: none found"; fi
tests=$(find . \( -name node_modules -o -name .git -o -name target -o -name dist -o -name build -o -name .venv \) -prune -o -type f \
  \( -name '*.test.*' -o -name '*.spec.*' -o -name 'test_*.py' -o -name '*_test.go' -o -name '*_test.py' -o -name '*Test.java' \) -print 2>/dev/null | wc -l || true)
echo "- test files: $tests"

hdr "Git"
if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  echo "- branch: $(git branch --show-current 2>/dev/null || true)"
  echo "- last tag: $(git describe --tags --abbrev=0 2>/dev/null || echo none)"
  changed=$(git status --short | wc -l | tr -d ' ')
  echo "- uncommitted: $changed file(s)"
  git status --short | head -n 15 | sed 's/^/  /' || true
  echo "- recent commits:"
  git log --oneline -8 2>/dev/null | sed 's/^/  /' || true
else
  echo "- not a git repository"
fi

hdr "Agent skills"
found=0
for d in .agents/skills .claude/skills .omp/skills .pi/skills skills; do
  [ -d "$d" ] || continue
  while IFS= read -r f; do
    found=1
    name=$(basename "$(dirname "$f")")
    desc=$(awk '/^---/ { n++; next } n == 1 && /^description:/ { sub(/^description:[[:space:]]*/, ""); print substr($0, 1, 140); exit }' "$f" || true)
    echo "- $name: ${desc:-(no description)}"
  done < <(find "$d" -name SKILL.md 2>/dev/null | sort)
done
[ "$found" -eq 1 ] || echo "- none found"

# What this project wants every session to read last (its workflow gates, its hand-over rules): printed as it is.
if [ -f .agents/context-footer.md ]; then
  echo
  cat .agents/context-footer.md
fi
exit 0
