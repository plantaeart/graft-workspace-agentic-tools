---
name: commit
description: "Use when the user asks for a commit message, a commit, a branch or PR, or to ship the change, and only then: never on your own when work or a review is done (finish with a hand-over and let the user verify and ask). Reads all current changes (staged, unstaged, untracked), writes one line in this repo's `type(scope): summary` style, then asks the user, for each step, whether to run it or hand it over to copy."
---

# One-line commit message

## 1. Read the whole change

Read everything, not just the staged part. The message describes what the next commit will contain.

```bash
git status --short          # what changed, staged (left column) vs unstaged (right), ?? = untracked
git diff HEAD --stat        # size per tracked file
git diff HEAD               # the content; skip lockfile hunks (flake.lock, skills-lock.json)
git log --oneline -10       # house style
```

Read untracked files (`??`) in full: `git diff` does not show them. If the staged and unstaged sets differ, say which set the message covers. `work/` is git-ignored user data: it never belongs in a commit.

## 2. Find the one idea

Group the changes by why they were made, not by file. Docs, tests, recipes, lockfiles and config that follow from the main change are part of it: they do not get their own clause. List clauses only for changes that are truly separate, main one first.

## 3. Write the line

`<type>(<scope>): <summary>`, as in `feat(office): add docx and xlsx tools, multi-document jobs and just decompile`.

| Type       | When                                                      |
| ---------- | --------------------------------------------------------- |
| `feat`     | new capability a user of the skills can use               |
| `fix`      | bug fix                                                   |
| `chore`    | tooling, dependencies, flake, lockfiles, scripts          |
| `docs`     | README, AGENTS.md or skills text only                     |
| `refactor` | same behavior, different code                             |
| `test`     | tests only                                                |

Scope = the area touched: a format (`pptx`, `docx`, `xlsx`, `odp`, `odt`, `ods`), `office` / `odf` for a change across several formats, `skills`, `shared`, `just`. Leave it out when nothing fits.

- One line, no body, no trailing period. Aim for 120 characters or less; go longer only when several separate changes need a clause each (`feat(odf): a, b and c`).
- Imperative, lowercase after the colon: `add`, `fix`, `run`, not `added` / `adds`.
- Name the concrete thing: the recipe, skill or function (`just demo-odp`, `odp_kit.template()`). Never `update files`, `improvements`, `misc`.
- Say what changes and, when it fits, why or where.
- No file lists, no ticket refs, no emoji.

## 4. Ship it: one question per step

Every question goes through the question tool (`ask`) and **shows its inputs in the question text** (the message, the branch, the PR title and body). No question tool: print the message and stop. Never commit, push or open a PR without an answer. The user must have asked for it in this conversation.

```bash
S=.agents/skills/commit/scripts/ship.sh
bash $S info "<message>"      # message, branch, base
```

**Q1. How to ship?** Show the `info` output. Options, recommended first: `Commit on <current branch>`, `Branch + PR`, `I copy the message only` (stop).

**Commit on the current branch.** Make the commit with the `commit` namespace of `eval` (`d = await commit.draft()`, then `await d.commit("<message>")`): it commits only the lines you and your subagents wrote and leaves other staged or unstaged work alone. When the user wants *everything* in the tree committed, hand over `bash $S commit "<message>"` instead (it prints `git add -A && git commit -m …`; stash or revert unrelated files first). **Q: run it or copy it?** (`Run it for me`, `I copy it myself`). Then **Q: push it?** Show `bash $S push` (plain `git push` when the branch has its own push remote, else `git push -u origin <branch>`). Same two answers.

**Branch + PR**, in this order:

1. **Q2. Branch name.** Suggest `bash $S suggest-branch "<message>"`; the user can type another (the script refuses an invalid or existing name). Then `bash $S branch <name> "<message>"` prints `git switch -c … && git add -A && git commit -m …`. **Q: run it or copy it?**
2. **Q3. PR details.** Write the title (= the commit message) and a short body with two sections, `WHAT` (the problem or feature in one or two plain sentences) and `HOW` (one bullet per element changed, readable, not too technical; anything a reviewer must know before merging goes last). Show both in full with the base branch and draft or ready. Write the body to a temp file, then `bash $S pr <branch> "<title>" <body-file> [--draft]` prints `git push -u origin … && gh pr create …`. **Q4. Push and open the PR: run it or copy it?** (the only step that pushes).

Run it for me = run exactly the printed line, then show `git log -1 --oneline` (and `gh pr view --json url -q .url` after a PR). Never edit a printed line, never type a git push or `gh` command by hand.
