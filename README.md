<p align="center">
  <img src="assets/logo.svg" alt="Graft logo: a smiling document holding a pen" width="128">
</p>

# workspace-agentic-tools

[![CI](https://github.com/plantaeart/graft-workspace-agentic-tools/actions/workflows/ci.yml/badge.svg)](https://github.com/plantaeart/graft-workspace-agentic-tools/actions/workflows/ci.yml)

Agent skills and tooling to read, edit, create and visually check office documents in two families: Microsoft Office (PowerPoint `.pptx`, Word `.docx`, Excel `.xlsx`, each with its own Python library) and OpenDocument (Impress `.odp`, Writer `.odt`, Calc `.ods`, written natively as ODF XML). The agent asks which family the user wants for a new document, then loads the tool that matches the need (a deck → `pptx` or `odp`; update a Word report from a workbook → `docx` and `xlsx`); the tools stand alone and the agent decides the order. Built for [omp](https://omp.sh), which loads the skills from `.agents/skills/`.

## Skills

| Skill | Use |
|---|---|
| `afe-get-context` | Snapshot of the repo for an agent: app, environment and pinned versions, skills, every justfile recipe, jobs, renderers (`just context`) |
| `pptx` · `docx` · `xlsx` · `odp` · `odt` · `ods` | Workflow per format: one working folder per document, edit through a re-runnable `build.py`, render, check, publish |
| `python-pptx` · `python-docx` · `openpyxl` · `xlsxwriter` | The libraries: object model, preserving formatting, limits and raw-XML workarounds. `openpyxl` edits workbooks, `xlsxwriter` creates them from scratch (never both on one file) |
| `afe-commit` · `afe-ci-check` | Ship a change (one-line message in the repo's style, then commit, branch or PR, one question per step) · what "green" means here: `just lint` and `just test`, plus the SKILL.md frontmatter contract |
| `slide-design` · `document-design` · `spreadsheet-design` | What makes a good slide / document / workbook: structure, patterns, honest data, checklist |
| `slide-visual-design` | Make slides graphical, new or existing, in the deck's own palette: diagnosis, metaphors, icons, recurring actors, shared slide components (cards, flows, workflow lanes, layers, legends, KPI tiles...) for .pptx and .odp, geometry lint, contact-sheet review, and how to add a component |
| `grilling` | [mattpocock/skills](https://github.com/mattpocock/skills) (MIT): interview to align on a plan before acting. Invoke `/skill:grilling` |

## Prerequisites

- [Nix](https://nixos.org/download) with flakes enabled (`experimental-features = nix-command flakes`)
- [direnv](https://direnv.net) hooked in your shell, and [nix-direnv](https://github.com/nix-community/nix-direnv) sourced from `~/.config/direnv/direnvrc`:
  ```bash
  echo 'source $HOME/.nix-profile/share/nix-direnv/direnvrc' >> ~/.config/direnv/direnvrc
  ```
- Rendering: PowerPoint, Word and Excel on Windows (used through COM from WSL, reference renderers), otherwise LibreOffice from the flake's `render` shell (downloaded on first use, fonts approximated). OpenDocument files always render with LibreOffice

```bash
cd workspace-agentic-tools
direnv allow      # loads the dev shell: python 3.14 + python-pptx/python-docx/openpyxl/xlsxwriter/lxml/pillow/pytest, poppler, ruff, node 26, just
just setup        # checks tools and renderers
```

Everything is pinned: `flake.lock` (nixpkgs revision, so every tool version), `skills-lock.json` (third-party skills), and the `skills` CLI version in the `justfile`. Upgrade deliberately with `nix flake update` / `just skills-update`.

## Working folders

A **job** groups the documents of one task; each **document** has its own folder in `work/<job>/<doc>/` (git-ignored: client content never enters the repo). The original file is only copied in, and only overwritten by `just publish`. The format is the extension of `source.<ext>`.

```
work/<job>/<doc>/
  doc.env             SOURCE=<path of the original> (empty when made from scratch)
  source.<ext>        untouched copy; every build starts from it
  build.py            all the changes for this document
  theme.json          style tokens (palette, fonts, sizes, margins...)
  inventory.md        everything the document contains
  out/<doc>.<ext>     result
  render/original/    PNGs of the original (slide-NN / page-NN / sheet-NN)
  render/out/         PNGs of the result
```

## Commands

Recipes dispatch on the file extension. `[doc]` can be left out when the job has a single document.

| Command | What it does |
|---|---|
| `just context` | Repo snapshot: app, environment, pinned versions, skills, recipes, jobs, renderers |
| `just new <job> <file>` | Add a document to a job from an existing `.pptx`/`.docx`/`.xlsx`/`.odp`/`.odt`/`.ods` (the doc is named after the file) |
| `just blank <job> <name.ext> [template]` | Add a document made from scratch (`.pptx`, `.docx`, `.xlsx`, `.odp`, `.odt`, `.ods`; optional template) |
| `just list` | Jobs, their documents, format, last build, source |
| `just inventory <job> [doc]` · `just inventory-out <job> [doc]` · `just theme <job> [doc]` | Regenerate inventory (source / built file) / style tokens |
| `just decompile <job> [doc]` | Write `build_from_scratch.py` (+ `assets/`): a readable script that recreates the source document without editing it in place, to read, change and re-run. Lossy: it lists what it could not reproduce (`NOT REPRODUCED`). Never overwrites an existing script: it writes `build_from_scratch.new.py` instead |
| `just build <job> [doc]` | `build.py` → `out/<doc>.<ext>` |
| `just render <job> [doc]` · `just render-original <job> [doc]` | PNG per slide / page / sheet-page (`RENDERER=auto\|com\|libreoffice`) |
| `just check <job> [doc]` | pptx/odp: page references and links, then the geometry lint (split words, text overflow, title wraps, overlaps) · docx/odt: fields, references, leftovers · xlsx/ods: error cells, missing cached values |
| `just loop <job> [doc]` | build → render → check |
| `just sheet <job> [doc] [pages]` | Contact sheets of the render (4 pages per image) in `render/sheet-N.png` |
| `just icons <job> <names...>` | Fetch Lucide SVG icons (pinned, ISC) into `work/<job>/assets/icons/` |
| `just publish <job> [doc]` | Copy the result over the original; the first publish keeps `<file>_prev.<ext>`, later ones never overwrite it (asks confirmation) |
| `just delete <job> [doc]` · `just delete-job <job>` · `just delete-all` | Remove one document / a job with all its documents / everything; originals untouched (asks confirmation) |
| `just delete-preview [job]` | What `delete-job` (or `delete-all`, without job) would remove, with `build.py` marked EDITED or skeleton and generated scripts listed; deletes nothing |
| `just gallery [pptx\|odp]` | Every slide component drawn on its own slide, rendered to contact sheets in `work/gallery-<fmt>/gallery/render/` |
| `just demo` · `just demo-report` | Smoke tests: a deck from scratch; a workbook from scratch feeding a Word report (one job, two documents) |
| `just demo-odp` · `just demo-odt` · `just demo-ods` | The same smoke tests for the OpenDocument formats (LibreOffice renders them) |
| `just lint` · `just fmt` · `just test` | ruff, basedpyright and pytest on the scripts |
| `just skills-install` · `just skills-add <src> <skill>...` · `just skills-update` | Third-party skills, pinned CLI |

Agents run confirmation recipes with `just --yes <recipe>`, only when asked.

## Typical sessions

```text
you   > /skill:pptx update ~/Documents/quarterly-review.pptx: add a timeline slide after slide 4
agent > just new q3 ~/Documents/quarterly-review.pptx
        reads work/q3/quarterly-review/{inventory.md,theme.json,render/original/}
        edits work/q3/quarterly-review/build.py
        just loop q3   (until the render is clean and check passes)
you   > publish it
agent > just --yes publish q3

you   > update the Word report with the figures of the new workbook
agent > just new q3 ~/Documents/sales.xlsx ; just new q3 ~/Documents/report.docx
        reads both inventories, edits report/build.py to pull values from sales/out with openpyxl
        just loop q3 report
```

## Layout

```
flake.nix flake.lock .envrc     dev environment
justfile                        commands
ruff.toml pytest.ini tests/     quality of the scripts
skills-lock.json                pinned third-party skills
.agents/shared/                 work.py (jobs/docs lifecycle), render.sh + render.d/<fmt>.sh (renderers),
                                slide_components/ (one file per component, pptx + odp), slide_lint.py
.agents/skills/
  afe-get-context/   SKILL.md, scripts/context.sh
  pptx/ docx/ xlsx/ odp/ odt/ ods/       SKILL.md, scripts/<fmt>_{kit,inventory,theme,check,new}.py, templates/
  python-pptx/ python-docx/ openpyxl/ xlsxwriter/   SKILL.md, references/
  slide-design/ slide-visual-design/ document-design/ spreadsheet-design/
  afe-commit/ afe-ci-check/                      SKILL.md
  grilling/
work/                           working folders (ignored)
```

## Licence

[MIT](LICENSE)
