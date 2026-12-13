---
name: afe-sanctuary-skill-maintain
description: "Use when the user created or improved a skill, or a script that ships with a skill, and wants to share it with the afe-sanctuary-skills repo, or asks to fix or update a sanctuary skill. Makes it generic, places it in the right folder, runs the repo's own checks, shows the diff, and opens a pull request so the sanctuary stays the single source of truth."
license: MIT
---

# Contribute a skill to the sanctuary

The sanctuary repo (`plantaeart/afe-sanctuary-skills`) is the one source of truth for our reusable skills. A skill born in a project goes back there by pull request, so every other project gets the improvement and nobody keeps a drifting copy.

You prepare the change and open the PR. **Nothing is pushed and no PR is opened until the user has seen the diff and said yes.** Never push to `main`, never force-push.

## Before you start

- `git` and the GitHub CLI are needed (`gh auth status` must be logged in). If not, say what is missing and stop.
- Read the target repo's **`CONTRIBUTING.md` and `README.dev.md`** once you have a clone: they hold the current rules and win over this skill when they differ.
- Everything in that repo is **public**. Tell the user once, before copying anything from a private project.

## Steps

1. **Identify the change.** Which skill folder (and its `scripts/`, `references/`, `templates/`)? New, or an update of an existing sanctuary skill? One skill per PR; several unrelated skills are several PRs.
2. **Is it ours to share?**
   - A skill from someone else (installed with `npx skills add owner/repo`, listed in a `skills-lock.json`) is **not copied**. Propose a line in the sanctuary's `third-party.tsv` instead (name, `owner/repo`, class).
   - A skill tied to one project (its names, paths, data, internal tools) is not shared as is. Make it generic (step 4) or tell the user it stays in their project.
3. **Get a working clone**, outside the user's project:
   - write access: `gh repo clone plantaeart/afe-sanctuary-skills <dir>`;
   - otherwise: `gh repo fork plantaeart/afe-sanctuary-skills --clone <dir>`.
   Update from upstream `main`, then `git switch -c feat/<skill-name>` (or `fix/<skill-name>` for a fix).
4. **Make it generic and place it.**
   - Folder and frontmatter `name` are `afe-<short-name>` (lowercase, digits, hyphens), in `skills/<type>/`: `core/` (any language), `domain/` (a field), or `lang/<language>/`, `framework/<name>/`, `tool/<name>/`.
   - `description` says what it does **and when to use it** (start with "Use when").
   - Remove project names, absolute paths, user names, emails, tokens, internal URLs. Where a command depends on the project, say "use the project's own command" (look in its README, `AGENTS.md`, build file).
   - Keep it short (aim under 150 lines) and concrete; move bulk into `references/`.
   - Scripts only when they are deterministic and read-only or confined to the project: `#!/usr/bin/env bash`, `set -euo pipefail`, shellcheck-clean, **no network, no download-and-run one-liners, no `eval`, no `sudo`, no recursive delete on a variable path**, no binaries or symlinks, each file under 200 KB. The repo's checks reject these.
   - **Update of an existing skill:** diff against the sanctuary version, change only what is needed, keep other people's content, and explain every script change.
5. **Run the repo's checks** in the clone: `just ci` (or `bash scripts/ci.sh`). Fix until green. Then `just readme` (or `bash scripts/gen-readme.sh`) so the README skill list includes the change. Report any check that was skipped because a tool is missing (CI runs them all).
6. **Show the user** the file list, the diff stats and the PR text (below). Wait for a yes.
7. **Commit, push, open the PR.**
   - One-line message, `type: summary` (`feat: add afe-x`, `fix: afe-y script handles empty input`).
   - `git push -u origin <branch>` (the fork, or the repo for a maintainer).
   - `gh pr create --repo plantaeart/afe-sanctuary-skills --base main --title "<message>" --body "<body>"`; from a fork add `--head <login>:<branch>`.
   - Give the user the PR URL **alone on its own line**. Say that `main` only takes pull requests with all CI jobs green, and that a maintainer merges.
8. **Follow up.** Read the CI result; fix a failure with a new commit on the same branch (no force-push). Answer review comments the same way. Never merge the PR yourself.
9. **After it is merged, offer** to replace the project's local copy with the sanctuary one (`npx skills add plantaeart/afe-sanctuary-skills --skill <name>`) and to delete the old folder. Do it only if the user agrees. From then on, changes to that skill go through this flow, not through edits of the installed copy.

## PR body

```
## What
<new skill, or what changed in which skill, in two lines>

## Why
<the job it does, or the problem the change fixes; where it was used>

## Checked
- [ ] just ci green (list anything skipped)
- [ ] just readme run
- [ ] no project names, paths, emails or tokens
- [ ] scripts: no network, shellcheck-clean (or no scripts)
```

## Rules

- Never copy a secret, a token, a private path or client data. If you find one in the source, stop and tell the user.
- Never edit the user's project while contributing; the work happens in the clone.
- Never skip or weaken a check to get green; if a check is wrong, say so in the PR and let a maintainer decide.
- If the user asks you to push straight to `main`, refuse: the repo only accepts pull requests.
