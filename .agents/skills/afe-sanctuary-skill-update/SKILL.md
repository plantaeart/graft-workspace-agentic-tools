---
name: afe-sanctuary-skill-update
description: "Use when the user asks which installed afe- skills are out of date, to check or update the sanctuary skills in a project or on this machine, or at the start of a session to see if the shared skills drifted. A script compares every installed afe- skill with a fresh checkout of the sanctuary repo and prints a deterministic CURRENT / OUTDATED / GONE report; a second script updates the outdated ones after the user agrees."
license: MIT
---

# Update the installed sanctuary skills

The sanctuary repo (`plantaeart/afe-sanctuary-skills`) is the source of truth. This skill reports which installed `afe-*` skills differ from it and updates them. The scripts are offline and only read the checkout you give them; **you** fetch it.

## Steps

1. **Fetch the sanctuary** into a temp folder, outside the user's project (ask first if the user did not request a check):

   ```bash
   up="$(mktemp -d)" && git clone --depth 1 https://github.com/plantaeart/afe-sanctuary-skills "$up"
   ```

2. **Report** (read-only). Without folders it scans `./.agents/skills`, `./.claude/skills`, `~/.agents/skills`, `~/.claude/skills`; pass folders to scan others.

   ```bash
   bash scripts/report.sh --upstream "$up" --detail [--only <name>] [skills-dir ...]
   ```

   One line per skill, sorted by name: `STATUS<TAB>name<TAB>installed path<TAB>upstream path`, then (with `--detail`) the differing files.

   | Status | Meaning |
   | --- | --- |
   | `CURRENT` | identical to the sanctuary |
   | `OUTDATED` | files differ: a newer sanctuary version **or** a local edit (the script cannot tell which; read the diff) |
   | `GONE` | not in the sanctuary: local-only, renamed or removed. Never touched |

   Exit code 1 means at least one `OUTDATED`. Show the user the report as is.

3. **Check for local edits** on each `OUTDATED` skill (`diff -r <installed> <upstream>`). A local improvement is not overwritten silently: offer `afe-sanctuary-skill-maintain` to share it first, or skip that skill with `--only` on the others.

4. **Ask before updating**, naming the skills. Dry run first, then apply:

   ```bash
   bash scripts/update.sh --upstream "$up" [--only <name>]... [skills-dir ...]            # dry run, same as the report
   bash scripts/update.sh --upstream "$up" --apply [--only <name>]... [skills-dir ...]
   ```

   `--apply` makes each `OUTDATED` skill an exact copy of the sanctuary one (files copied, files the sanctuary dropped removed) and prints the report again; every updated skill must now read `CURRENT`.

5. **Clean up** the temp clone: `rm -rf "$up"` after the user agrees (it is a folder you created).

## Rules

- Never update without the user's yes; the report alone is the default.
- Skills that are symlinks to one shared copy (the `skills` CLI does this) are reported once, by real path.
- Third-party skills (`third-party.tsv`) are not `afe-*`; update them with `npx skills update`-style tooling from their own upstream.
- `scripts/update.test.sh` is the self-check for both scripts.
