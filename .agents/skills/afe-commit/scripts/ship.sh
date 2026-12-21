#!/usr/bin/env bash
# Prints, never runs, the git and gh commands that ship a change: one subcommand per step of the afe-commit skill. The
# agent shows a line to the user, who says "run it for me" or copies it. Nothing here touches the network or the repo.
#   info "<msg>"                         message, version move and tag, branch, base
#   commit "<msg>" [files...]            add (named files, else all) + commit, + tag when the version moved and its tag is free
#   suggest-branch "<msg>"               release/vX.Y.Z when the version moved, else <type>/<short-slug>
#   branch <name> "<msg>" [files...]     switch -c + add + commit (no tag: the tag comes after the merge)
#   pr <branch> "<title>" <body-file|-> [--draft]    push + gh pr create (body from a file, or stdin with -)
#   push                                 push the current branch and the version tags at HEAD (after `commit`)
#   tag-after-merge                      switch to base, pull, tag the new version, push the tag
# The version is read from the first of package.json, Cargo.toml, pyproject.toml, VERSION, project.godot and compared
# with HEAD's. The project can say otherwise in the `project:` section of .agents/skills.config.yaml (read with node;
# a project without that file needs none), and an environment variable beats the file:
#   versionFile (SHIP_VERSION_FILE)   the manifest that holds the version
#   tagPrefix   (SHIP_TAG_PREFIX)     opens the tag, default v
#   base        (SHIP_BASE)           the base branch, default origin's HEAD, else main
#   tagVariants { name: suffix }      `commit` and `tag-after-merge` take --name: the tag gets that suffix (v1.2.3+release)
# A push and a PR warn when the afe-verify gate has not passed on the exact tree.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "$(git rev-parse --show-toplevel 2>/dev/null)" || { echo "FAIL: not a git repository" >&2; exit 2; }

die() { echo "FAIL: $*" >&2; exit 2; }
# Single quotes survive any text ($, backticks, double quotes); an inner ' becomes '\''.
quote() { printf "'%s'" "${1//\'/\'\\\'\'}"; }
one_line() { [ -n "${1:-}" ] || die "$2"; case "$1" in *$'\n'*) die "the message/title must be one line" ;; esac; }

# --- the project's settings
config_file="${SKILLS_CONFIG:-.agents/skills.config.yaml}"
cfg() { [ -f "$config_file" ] || return 0; node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON "$here/config-get.ts" "$@"; }
cfg --check project versionFile,tagPrefix,tagVariants,base || exit 2
variant_lines=()
while IFS= read -r line; do [ -z "$line" ] || variant_lines+=("$line"); done < <(cfg project.tagVariants)
variant_names() { local l out=""; for l in ${variant_lines[@]+"${variant_lines[@]}"}; do out="$out --${l%%=*}"; done; echo "${out# }"; }
variant_suffix() { local l; for l in ${variant_lines[@]+"${variant_lines[@]}"}; do [ "${l%%=*}" = "$1" ] && { printf '%s' "${l#*=}"; return 0; }; done; return 1; }

# --- the version: where it lives, and what it was at HEAD
version_file="${SHIP_VERSION_FILE:-$(cfg project.versionFile)}"
if [ -z "$version_file" ]; then
  for f in package.json Cargo.toml pyproject.toml VERSION project.godot; do
    if [ -f "$f" ]; then version_file=$f; break; fi
  done
elif [ ! -f "$version_file" ]; then
  die "the version file $version_file (SHIP_VERSION_FILE or project.versionFile) does not exist"
fi
version_in() { # file name, text on stdin
  case "$1" in
    *package.json) sed -n 's/^[[:space:]]*"version"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1 ;;
    *project.godot) sed -n 's/^config\/version="\([^"]*\)".*/\1/p' | head -n 1 ;;
    *VERSION) tr -d '[:space:]' ;;
    *) sed -n 's/^version[[:space:]]*=[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1 ;;
  esac
}
now=""
before=""
if [ -n "$version_file" ]; then
  kind=${version_file##*/}
  now=$(version_in "$kind" <"$version_file" || true)
  before=$(git show "HEAD:$version_file" 2>/dev/null | version_in "$kind" || true)
fi
bumped=0
[ -n "$before" ] && [ -n "$now" ] && [ "$before" != "$now" ] && bumped=1
prefix="${SHIP_TAG_PREFIX:-$(cfg project.tagPrefix)}"
prefix=${prefix:-v}
tag="$prefix$now"
branch=$(git branch --show-current)
base="${SHIP_BASE:-$(cfg project.base)}"
base="${base:-$(git symbolic-ref --short refs/remotes/origin/HEAD 2>/dev/null | cut -d/ -f2- || true)}"
base=${base:-main}

# The version is taken when its tag exists, plain or with any variant's suffix.
tag_exists() {
  [ -n "$now" ] || return 1
  git rev-parse -q --verify "refs/tags/$tag" >/dev/null && return 0
  local l
  for l in ${variant_lines[@]+"${variant_lines[@]}"}; do
    git rev-parse -q --verify "refs/tags/$tag${l#*=}" >/dev/null && return 0
  done
  return 1
}
# The arguments after the message: --<variant> picks a tag suffix, anything else is a file. Sets suffix and files.
split_args() {
  suffix=""
  files=()
  local a name
  for a in "$@"; do
    case "$a" in
      --*)
        name=${a#--}
        suffix=$(variant_suffix "$name") || die "unknown option $a${variant_lines:+ (tag variants: $(variant_names))}"
        ;;
      *) files+=("$a") ;;
    esac
  done
}
warn_release() {
  [ "$bumped" = 1 ] || return 0
  case "$1" in "release: $tag"*) ;; *) echo "WARN: version $before -> $now: a release commit reads \"release: $tag (<highlights>)\"" >&2 ;; esac
}

# The afe-verify gate records the tree it passed on; a different tree (or none recorded: the project may not use the
# gate) says nothing here, so only a recorded pass on another tree warns.
warn_unverified() {
  local dir="${GATE_CACHE:-$(git rev-parse --absolute-git-dir)/afe-gate-cache}"
  [ -f "$dir/_gate-pass" ] || return 0
  local tree
  tree=$(git ls-files -coz --exclude-standard | xargs -0 sha256sum 2>/dev/null | sha256sum | cut -c1-24)
  [ "$(cat "$dir/_gate-pass")" = "$tree" ] || echo "WARN: no passing afe-verify gate on this exact tree (CI will run every step; run the gate first)" >&2
}

suggest_branch() {
  if [ "$bumped" = 1 ]; then echo "release/$tag"; return; fi
  local type=${1%%:*} slug
  case "$type" in feat | fix | chore | docs | refactor | test | release) ;; *) type=change ;; esac
  slug=$(printf %s "${1#*: }" | tr '[:upper:]' '[:lower:]' | tr -cs 'a-z0-9' '-' | cut -c1-40)
  slug=${slug#-}; slug=${slug%-}
  echo "$type/${slug:-change}"
}

add_of() { # the files to stage: the named ones, else everything
  if [ "$#" -eq 0 ]; then echo "git add -A"; return; fi
  local out="git add" f
  for f in "$@"; do out="$out $(quote "$f")"; done
  echo "$out"
}

case "${1:-}" in
  info)
    one_line "${2:-}" 'usage: ship.sh info "<message>"'
    echo "message: $2"
    if [ -z "$now" ]; then echo "version: none found"
    elif [ "$bumped" = 1 ]; then
      line="version: $before -> $now (tag $tag"
      for l in ${variant_lines[@]+"${variant_lines[@]}"}; do line="$line, or $tag${l#*=} with --${l%%=*}"; done
      echo "$line)"
    else echo "version: $now (no bump, no tag)"; fi
    echo "branch:  ${branch:-detached}"
    echo "base:    $base"
    ;;
  commit)
    one_line "${2:-}" 'usage: ship.sh commit "<message>" [--<variant>] [files...]'
    warn_release "$2"
    msg=$2
    shift 2
    split_args "$@"
    cmd="$(add_of ${files[@]+"${files[@]}"}) && git commit -m $(quote "$msg")"
    if [ "$bumped" = 1 ]; then
      if tag_exists; then echo "NOTE: a tag of $tag already exists, not adding another" >&2
      else cmd="$cmd && git tag $tag$suffix"; fi
    fi
    echo "$cmd"
    ;;
  suggest-branch)
    one_line "${2:-}" 'usage: ship.sh suggest-branch "<message>"'
    suggest_branch "$2"
    ;;
  branch)
    [ -n "${2:-}" ] || die 'usage: ship.sh branch <name> "<message>" [files...]'
    one_line "${3:-}" 'usage: ship.sh branch <name> "<message>" [files...]'
    name=$2
    msg=$3
    shift 3
    git check-ref-format --branch "$name" >/dev/null 2>&1 || die "not a valid branch name: $name"
    ! git rev-parse -q --verify "refs/heads/$name" >/dev/null || die "branch $name already exists"
    warn_release "$msg"
    echo "git switch -c $(quote "$name") && $(add_of "$@") && git commit -m $(quote "$msg")"
    ;;
  pr)
    warn_unverified
    [ -n "${2:-}" ] || die 'usage: ship.sh pr <branch> "<title>" <body-file|-> [--draft]'
    one_line "${3:-}" 'usage: ship.sh pr <branch> "<title>" <body-file|-> [--draft]'
    [ -n "${4:-}" ] || die 'a PR body file (or - for stdin) is required'
    if [ "$4" = - ]; then body=$(cat); else body=$(cat "$4"); fi
    [ -n "$body" ] || die "the PR body is empty"
    ! printf '%s\n' "$body" | grep -qx SHIP_PR_BODY || die "the body must not contain a line SHIP_PR_BODY"
    draft=""
    [ "${5:-}" = --draft ] && draft=" --draft"
    printf '%s\n' "git push -u origin $(quote "$2") && gh pr create --base $(quote "$base") --head $(quote "$2") --title $(quote "$3")$draft --body \"\$(cat <<'SHIP_PR_BODY'" "$body" "SHIP_PR_BODY" ")\""
    ;;
  push)
    warn_unverified
    [ -n "$branch" ] || die "detached HEAD: switch to a branch first"
    cmd="git push -u origin $(quote "$branch")"
    tags=$(git tag --points-at HEAD --list "${prefix}*")
    for t in $tags; do cmd="$cmd $(quote "$t")"; done
    if remote=$(git ls-remote --tags --refs origin 2>/dev/null); then
      missing=$(comm -23 <(git tag | sort) <(printf '%s\n' "$remote" | sed 's#.*refs/tags/##' | sort))
      for t in $tags; do missing=$(printf '%s\n' "$missing" | grep -vxF "$t" || true); done
      [ -z "$missing" ] || echo "WARN: local tags origin lacks (not pushed): ${missing//$'\n'/ }" >&2
    else
      echo "WARN: could not read origin's tags, orphan-tag check skipped" >&2
    fi
    echo "$cmd"
    ;;
  tag-after-merge)
    # On the PR branch the bump is already committed (HEAD == the manifest): only the tag decides.
    [ -n "$now" ] || die "no version found: nothing to tag"
    ! tag_exists || die "a tag of $tag already exists: this change has no new version to tag"
    shift
    split_args "$@"
    [ "${#files[@]}" -eq 0 ] || die "tag-after-merge takes no file: ${files[*]}"
    echo "git switch $(quote "$base") && git pull --ff-only && git tag $tag$suffix && git push origin $tag$suffix"
    ;;
  *) die "usage: ship.sh <info|commit|suggest-branch|branch|pr|push|tag-after-merge> ..." ;;
esac
