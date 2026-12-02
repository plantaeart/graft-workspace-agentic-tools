---
name: get-context
description: Snapshot of this repo before any work - what the app is, dev environment and pinned dependency versions, installed agent skills, every justfile recipe, existing jobs and documents (pptx, docx, xlsx, odp, odt, ods) and available renderers. Use at the start of a session or when unsure which command, version or skill to use.
---

# Get context

Run, from anywhere in the repo:

```bash
just context            # same as: python3 .agents/skills/get-context/scripts/get_context.py
just context --no-renderer   # skip the Office COM checks
```

It prints markdown with:

| Section | Source |
|---|---|
| App | `flake.nix` description, README summary, repo root |
| Environment | nix shell loaded?, Python + package versions (python-pptx, python-docx, openpyxl, xlsxwriter, lxml, pillow, pytest, types-lxml), tool versions (ruff, basedpyright, node, just, git) |
| Pinned versions | `flake.lock` inputs (revision, date), `skills` CLI version from the justfile, `skills-lock.json` entries |
| Agent skills | name and description of every `.agents/skills/*/SKILL.md` |
| Justfile recipes | `just --dump --dump-format json`: every public recipe with its parameters and doc comment; recipes needing `just --yes` are flagged |
| Jobs | `work/<job>/<doc>/`: format, last build and original file of every document |
| Renderers | PowerPoint, Word and Excel through COM, or the LibreOffice fallback |

## How to use the result

- **Commands**: use only recipes listed in the output; do not guess script paths when a recipe exists.
- **Missing tool or "nix dev shell loaded: NO"**: run `direnv allow` (or `nix develop`) before anything else.
- **Versions**: quote them from the output; upgrades are deliberate (`nix flake update`, `just skills-update`), never ad hoc `pip`/`npm` installs.
- **Skills**: pick the skill that matches the document and the need (`pptx`, `docx`, `xlsx` for the workflow; `python-pptx`, `python-docx`, `openpyxl`, `xlsxwriter` for library details; `slide-design`, `document-design`, `spreadsheet-design` for what to build; `slide-visual-design` to make slides graphical; `grill-me` to align on a plan). A task over several files loads several skills.
- The script is read-only; it never builds, downloads or modifies anything.
