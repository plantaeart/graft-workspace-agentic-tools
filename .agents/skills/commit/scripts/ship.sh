#!/usr/bin/env bash
# Print (never run) the git/gh commands that ship a change. One subcommand per step of the commit skill:
#   info "<msg>"                       message, branch, base
#   suggest-branch "<msg>"             <type>/<short-slug> from the message
#   branch <name> "<msg>"              switch -c + add + commit
#   commit "<msg>"                     add + commit on the current branch (when the commit namespace cannot be used)
#   push                               push the current branch (to its own push remote when it has one, e.g. a PR author's fork)
#   pr <branch> "<title>" <body-file|-> [--draft]    push + gh pr create (body from a file, or stdin with -)
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../../../.."

die() { echo "FAIL: $*" >&2; exit 2; }
# Single quotes survive any text ($, backticks, double quotes); an inner ' becomes '\''.
quote() { printf "'%s'" "${1//\'/\'\\\'\'}"; }
one_line() { [ -n "${1:-}" ] || die "$2"; case "$1" in *$'\n'*) die "the message/title must be one line" ;; esac; }

branch=$(git branch --show-current)
base=$(git symbolic-ref --short refs/remotes/origin/HEAD 2>/dev/null | cut -d/ -f2- || true)
base=${base:-main}

suggest_branch() {
  local type=${1%%[(:]*} slug
  case "$type" in feat | fix | chore | docs | refactor | test) ;; *) type=change ;; esac
  slug=$(printf %s "${1#*: }" | tr 'A-Z' 'a-z' | tr -cs 'a-z0-9' '-' | cut -c1-40)
  slug=${slug#-}; slug=${slug%-}
  echo "$type/${slug:-change}"
}

case "${1:-}" in
  info)
    one_line "${2:-}" 'usage: ship.sh info "<message>"'
    echo "message: $2"
    echo "branch:  ${branch:-detached}"
    echo "base:    $base"
    ;;
  suggest-branch)
    one_line "${2:-}" 'usage: ship.sh suggest-branch "<message>"'
    suggest_branch "$2"
    ;;
  branch)
    [ -n "${2:-}" ] || die 'usage: ship.sh branch <name> "<message>"'
    one_line "${3:-}" 'usage: ship.sh branch <name> "<message>"'
    git check-ref-format --branch "$2" >/dev/null 2>&1 || die "not a valid branch name: $2"
    ! git rev-parse -q --verify "refs/heads/$2" >/dev/null || die "branch $2 already exists"
    echo "git switch -c $(quote "$2") && git add -A && git commit -m $(quote "$3")"
    ;;
  commit)
    one_line "${2:-}" 'usage: ship.sh commit "<message>"'
    echo "git add -A && git commit -m $(quote "$2")"
    ;;
  push)
    [ -n "$branch" ] || die "detached HEAD: switch to a branch first"
    # A branch checked out from someone's PR (`gh pr checkout`) carries its own push remote (their fork): plain `git push` honours it,
    # while `git push origin <branch>` would create a stray branch here instead of updating the PR.
    if git config --get "branch.$branch.pushremote" >/dev/null || git config --get "branch.$branch.remote" >/dev/null; then
      echo "git push"
    else
      echo "git push -u origin $(quote "$branch")"
    fi
    ;;
  pr)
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
  *) die "usage: ship.sh <info|suggest-branch|branch|commit|push|pr> ..." ;;
esac
