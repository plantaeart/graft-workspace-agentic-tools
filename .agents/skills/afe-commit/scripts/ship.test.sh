#!/usr/bin/env bash
# Self-check for ship.sh on throwaway git repositories (a clone and a bare origin): it prints commands and never runs
# them, so every test reads what it printed. Prints PASS or exits non-zero.
set -uo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ship=$here/ship.sh
gate=$here/../../afe-verify/scripts/gate.sh
dir=$(mktemp -d)
trap 'rm -rf -- "$dir"' EXIT

# A clone of a bare origin, on main, with one commit holding package.json 1.0.0.
make_repo() {
	local name=$1
	git init -q --bare -b main "$dir/$name.git"
	git clone -q "$dir/$name.git" "$dir/$name" 2>/dev/null
	cd "$dir/$name" || exit 1
	git config user.name test
	git config user.email "$(printf '%s@%s' test example.invalid)"
	printf '{\n  "name": "x",\n  "version": "1.0.0"\n}\n' >package.json
	git add -A
	git commit -q -m "chore: start"
	git push -q origin main 2>/dev/null
}
make_repo r
repo=$dir/r

fails=0
out=""
code=0
ship() {
	code=0
	out=$(cd "$repo" && bash "$ship" "$@" 2>&1) || code=$?
}
expect() { [ "$code" -eq "$2" ] || { echo "FAIL: $1 (exit $code, wanted $2)" >&2; printf '%s\n' "$out" | head -6 >&2; fails=$((fails + 1)); }; }
has() { case "$out" in *"$2"*) ;; *) echo "FAIL: $1 (output lacks: $2)" >&2; printf '%s\n' "$out" | head -6 >&2; fails=$((fails + 1)) ;; esac; }
lacks() { case "$out" in *"$2"*) echo "FAIL: $1 (output has: $2)" >&2; fails=$((fails + 1)) ;; esac; }
is() { [ "$out" = "$2" ] || { echo "FAIL: $1 (got: $out; wanted: $2)" >&2; fails=$((fails + 1)); }; }
bump() { sed -i "s/\"version\": \"[^\"]*\"/\"version\": \"$1\"/" "$repo/package.json"; }

# --- info
ship info "feat: add a thing"
expect "info" 0
has "message" "message: feat: add a thing"
has "no bump" "version: 1.0.0 (no bump, no tag)"
has "branch" "branch:  main"
has "base" "base:    main"
ship info "two
lines"
expect "a multi-line message is refused" 2
ship info
expect "a missing message is refused" 2

bump 1.1.0
ship info "release: v1.1.0 (a thing)"
has "bump seen" "version: 1.0.0 -> 1.1.0 (tag v1.1.0)"

# --- commit: the line to run, a tag when the version moved, a hint when the message does not read like a release
ship commit "release: v1.1.0 (a thing)"
is "commit with a bump tags" "git add -A && git commit -m 'release: v1.1.0 (a thing)' && git tag v1.1.0"
ship commit "feat: add a thing"
has "a bump with a non-release message warns" "a release commit reads \"release: v1.1.0"
ship commit "fix: it's the user's" a.txt "b c.txt"
has "named files are staged, quoted" "git add 'a.txt' 'b c.txt' && git commit -m 'fix: it'\\''s the user'\\''s'"
git -C "$repo" tag v1.1.0
ship commit "release: v1.1.0 (a thing)"
has "an existing tag is not added again" "NOTE: a tag of v1.1.0 already exists"
lacks "no second tag" "git tag v1.1.0"
git -C "$repo" tag -d v1.1.0 >/dev/null
bump 1.0.0
ship commit "feat: add a thing"
is "no bump, no tag" "git add -A && git commit -m 'feat: add a thing'"

# --- suggest-branch
ship suggest-branch "feat: add the Thing, now!"
is "slug from the message" "feat/add-the-thing-now"
ship suggest-branch "update stuff"
is "an unknown type becomes change, the whole message is the slug" "change/update-stuff"
bump 2.0.0
ship suggest-branch "release: v2.0.0 (x)"
is "a bump is a release branch" "release/v2.0.0"
bump 1.0.0

# --- branch
ship branch "feat/x" "feat: add x"
is "branch line" "git switch -c 'feat/x' && git add -A && git commit -m 'feat: add x'"
ship branch "bad name" "feat: add x"
expect "an invalid branch name is refused" 2
ship branch "main" "feat: add x"
expect "an existing branch is refused" 2

# --- pr
printf 'Body line\n' >"$dir/body.md"
ship pr "feat/x" "feat: add x" "$dir/body.md"
expect "pr" 0
has "push and create" "git push -u origin 'feat/x' && gh pr create --base 'main' --head 'feat/x' --title 'feat: add x' --body \"\$(cat <<'SHIP_PR_BODY'"
has "body inside" "Body line"
has "closed heredoc" "SHIP_PR_BODY"
ship pr "feat/x" "feat: add x" "$dir/body.md" --draft
has "draft flag" "--title 'feat: add x' --draft --body"
ship pr "feat/x" "feat: add x"
expect "a PR needs a body" 2
printf 'a\nSHIP_PR_BODY\nb\n' >"$dir/evil.md"
ship pr "feat/x" "feat: add x" "$dir/evil.md"
expect "a body that closes the heredoc is refused" 2

# --- push: the branch, the tags at HEAD, a warning for tags the origin lacks
ship push
is "push line" "git push -u origin 'main'"
git -C "$repo" commit -q --allow-empty -m "chore: empty"
git -C "$repo" push -q origin main 2>/dev/null
git -C "$repo" tag v0.9.0 HEAD~1
ship push
has "a local tag the origin lacks is named" "WARN: local tags origin lacks (not pushed): v0.9.0"
is_line=$(printf '%s\n' "$out" | tail -n 1)
[ "$is_line" = "git push -u origin 'main'" ] || { echo "FAIL: an old tag must not ride along (got: $is_line)" >&2; fails=$((fails + 1)); }
git -C "$repo" tag v1.0.0
ship push
has "the tag at HEAD goes with the push" "git push -u origin 'main' 'v1.0.0'"
has "the old one is still named" "v0.9.0"
git -C "$repo" checkout -q --detach
ship push
expect "a detached HEAD is refused" 2
git -C "$repo" checkout -q main
git -C "$repo" tag -d v0.9.0 v1.0.0 >/dev/null

# --- tag-after-merge
ship tag-after-merge
is "tag after merge" "git switch 'main' && git pull --ff-only && git tag v1.0.0 && git push origin v1.0.0"
git -C "$repo" tag v1.0.0
ship tag-after-merge
expect "a tag that exists is refused" 2
git -C "$repo" tag -d v1.0.0 >/dev/null

# --- a push or a PR warns when the afe-verify gate has not passed on this exact tree
ship push
lacks "no gate marker, no warning (the project may not use the gate)" "WARN: no passing"
(cd "$repo" && GATE_UNIT="true" bash "$gate" >/dev/null 2>&1)
ship push
lacks "gate passed on this tree" "WARN: no passing"
printf 'later\n' >>"$repo/package.json.txt"
ship push
has "files changed after the gate" "WARN: no passing afe-verify gate on this exact tree"
ship pr "feat/x" "feat: add x" "$dir/body.md"
has "a PR warns too" "WARN: no passing afe-verify gate"
rm -f "$repo/package.json.txt"

# --- other manifests: Cargo.toml, pyproject.toml, VERSION, project.godot
other() { # file, content, new content, expected "from -> to"
	make_repo "$1"
	local r=$dir/$1 file=$2
	rm -f "$r/package.json"
	printf '%s\n' "$3" >"$r/$file"
	git -C "$r" add -A
	git -C "$r" commit -q -m "chore: manifest"
	printf '%s\n' "$4" >"$r/$file"
	out=$(cd "$r" && bash "$ship" info "release: x" 2>&1)
	has "$file adapter" "version: $5"
}
other cargo Cargo.toml $'[package]\nname = "x"\nversion = "1.2.3"\n\n[dependencies]\nserde = { version = "1" }' $'[package]\nname = "x"\nversion = "1.3.0"\n\n[dependencies]\nserde = { version = "1" }' "1.2.3 -> 1.3.0"
other py pyproject.toml $'[project]\nname = "x"\nversion = "0.4.0"' $'[project]\nname = "x"\nversion = "0.5.0"' "0.4.0 -> 0.5.0"
other plain VERSION "3.0.0" "3.0.1" "3.0.0 -> 3.0.1"
other godot project.godot $'config_version=5\n\n[application]\nconfig/name="X"\nconfig/version="0.1.0"' $'config_version=5\n\n[application]\nconfig/name="X"\nconfig/version="0.2.0"' "0.1.0 -> 0.2.0"
make_repo none
rm -f "$dir/none/package.json"
git -C "$dir/none" add -A
git -C "$dir/none" commit -q -m "chore: no manifest"
out=$(cd "$dir/none" && bash "$ship" info "feat: x" 2>&1)
has "no manifest is named, not an error" "version: none found"
out=$(cd "$dir/none" && SHIP_VERSION_FILE=nothing.txt bash "$ship" info "feat: x" 2>&1) && code=0 || code=$?
expect "a named version file that is missing is refused" 2

ship nonsense
expect "an unknown command is refused" 2

# --- the project's settings in .agents/skills.config.yaml (needs node; env variables still win)
make_repo cfg
repo=$dir/cfg
mkdir -p "$repo/.agents"
cfg() { printf 'project:\n%s\n' "$1" >"$repo/.agents/skills.config.yaml"; }
bump 1.1.0

cfg '  tagPrefix: rel-'
ship commit "release: rel-1.1.0 (a thing)"
is "tagPrefix opens the tag" "git add -A && git commit -m 'release: rel-1.1.0 (a thing)' && git tag rel-1.1.0"
ship suggest-branch "release: rel-1.1.0"
is "the branch carries the prefix" "release/rel-1.1.0"
SHIP_TAG_PREFIX=x- ship commit "release: x-1.1.0 (a)"
has "the env variable wins over the file" "git tag x-1.1.0"

cfg '  base: develop'
ship info "feat: x"
has "base from the file" "base:    develop"
printf 'body\n' >"$dir/body.md"
ship pr feat/x "feat: x" "$dir/body.md"
has "the PR targets it" "--base 'develop'"

mkdir -p "$repo/app"
printf '2.0.0\n' >"$repo/app/VERSION"
cfg '  versionFile: app/VERSION'
git -C "$repo" add -A
git -C "$repo" commit -q -m "chore: app version" 2>/dev/null
printf '2.1.0\n' >"$repo/app/VERSION"
ship info "release: v2.1.0"
has "versionFile names the manifest" "version: 2.0.0 -> 2.1.0 (tag v2.1.0)"

cfg $'  versionFile: app/VERSION\n  tagVariants: { release: "+release" }'
ship commit "release: v2.1.0 (a)"
is "no flag, the plain tag" "git add -A && git commit -m 'release: v2.1.0 (a)' && git tag v2.1.0"
ship commit "release: v2.1.0 (a)" --release
is "a variant flag adds its suffix" "git add -A && git commit -m 'release: v2.1.0 (a)' && git tag v2.1.0+release"
ship commit "release: v2.1.0 (a)" --release notes.md
has "a flag next to files" "git add 'notes.md'"
has "and the tag" "git tag v2.1.0+release"
ship commit "release: v2.1.0 (a)" --nope
expect "an option that is no variant is refused" 2
has "the allowed ones are named" "--release"
ship info "release: v2.1.0 (a)"
has "info names the variant" "or v2.1.0+release with --release"
ship tag-after-merge --release
has "tag-after-merge takes the variant" "git tag v2.1.0+release && git push origin v2.1.0+release"
git -C "$repo" tag "v2.1.0+release"
ship tag-after-merge
expect "a tag of any variant means the version is taken" 2

cfg '  tagPrefx: v'
ship info "feat: x"
expect "an unknown key is refused" 2
has "with the allowed keys" "project: unknown key tagPrefx (allowed: versionFile, tagPrefix, tagVariants, base)"
rm -f "$repo/.agents/skills.config.yaml"
repo=$dir/r

[ "$fails" -eq 0 ] || { echo "ship.test.sh: $fails failure(s)" >&2; exit 1; }
echo "PASS ship.sh"
