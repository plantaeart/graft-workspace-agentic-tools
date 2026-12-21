---
name: afe-commit
description: "Use when the user asks for a commit message, a commit, a branch or PR, or to ship a change, and only then; never on your own when work or a review is done. Reads all current changes (staged, unstaged, untracked), writes one line in `type: summary` style, then asks the user, for each git command, whether to run it or hand it over to copy."
license: MIT
---

# One-line commit message

Finishing a task is not a request to commit. Hand over the work, let the user verify, and act only when they ask for a message, a commit, a branch/PR or a release in this conversation.

## 1. Read the whole change

The message describes what the next commit will contain, so read all of it, not just the staged part.

```bash
git status --short      # left column staged, right unstaged, ?? untracked
git diff HEAD --stat    # size per tracked file
git diff HEAD           # content; skip lockfile hunks, read the manifest instead
git log --oneline -10   # the house style and scope words
```

- Read untracked (`??`) files in full: `git diff` omits them.
- Staged and unstaged sets differ? Say which set the message covers.
- Several repos or workspaces changed (monorepo siblings, submodules)? One line per repo, each from its own `git status`.
- Unrelated files in the tree (scratch files, another task's work)? Stage only this task's files and tell the user about the rest.

## 2. Find the one idea

Group the changes by why they were made, not by file. Docs, tests, lockfiles, config and fixtures that follow from the main change are part of it: no clause of their own. Add a clause only for a truly separate change, main one first (`feat: a, b and c`).

## 3. Write the line

`<type>: <summary>`, with a `(scope)` only if the repo's log already uses scopes for that area.

| Type | When |
| --- | --- |
| `feat` | new capability a user or contributor can use |
| `fix` | bug fix |
| `chore` | tooling, dependencies, CI, scripts, config |
| `docs` | docs only |
| `refactor` | same behavior, different code |
| `test` | tests only |
| `release` | version bump: `release: vX.Y.Z (<highlights>)` |

If `git log` shows another convention (different types, a `(vX.Y.Z)` suffix, longer subjects), follow the log.

- One line, no body, no trailing period; about 72 characters, longer only for separate clauses.
- Imperative, lowercase after the colon: `add`, `fix`, `run`; not `added` / `adds`.
- Name the concrete thing (the command, key, feature, tool), never `update files`, `improvements`, `misc`.
- Describe the diff, not the session: `fix(contrast): deepen danger button fill to clear 4.5:1`, not `fix contrast issues`.
- Say what changes and, when it fits, why or where. No file lists, no ticket refs, no emoji.

## 4. Ask before every git command

Every question shows its inputs (message, branch, tag, the exact command). Use the question tool if you have one, else ask in plain text. Never run a git command on a guess.

1. **Version.** If the change should move the version and the level is unclear, ask `major` / `minor` / `patch` / `no bump` (recommended first); the bump itself is the `afe-version` skill, run before the commit.
2. **How to ship?** `Commit on <current branch>`, `Branch + PR`, or `I copy the message only` (stop).
3. **Commit.** Show the exact line, then ask `Run it for me` / `I copy it myself`:

   ```bash
   git add <files of this task> && git commit -m '<message>'
   ```

   Stage named files, not `git add -A`, unless the whole tree is this change. Single-quote the message (`$`, backticks and `"` survive; an inner `'` becomes `'\''`).
4. **Push.** Ask separately; show `git push -u origin <branch>`. Run one `git remote -v` / `git branch -vv` first if the target is unclear.
5. **Branch + PR.** Ask for the branch name (suggest `<type>/<short-slug>`, or `release/vX.Y.Z`), then `git switch -c <branch>` before the commit. The PR is the `afe-release` skill.
6. **Tag.** Only when the version moved, and see `afe-release` for when (after the merge on a PR flow). Push the branch first, then the tag alone: `git push origin vX.Y.Z`.

"Run it for me" = run exactly the line shown, then `git log -1 --oneline`. Never edit a line after the user approved it.

## Never

- Commit, push, tag or open a PR unprompted.
- `--no-verify`, `--amend`, `reset --hard`, force-push or rebase on shared branches without being asked.
- Stage secrets: check `.env`, tokens, key files and large binaries are not in `git status` before committing.
- Include another agent's or the user's unrelated edits silently.
