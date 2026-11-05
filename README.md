# pptx-agentic

Agent skills and tooling to read, edit, create and visually check PowerPoint decks, for any `.pptx`. Built for [omp](https://omp.sh), which loads the skills from `.agents/skills/`.

## Skills

| Skill | Use |
|---|---|
| `get-context` | Snapshot of the repo for an agent: app, environment and pinned versions, skills, every justfile recipe, decks, renderer (`just context`) |
| `pptx` | Workflow: one working folder per deck, edit through a re-runnable `build.py`, render, check, publish |
| `python-pptx` | The library: object model, text without losing formatting, shapes, tables, charts, slides, limits and raw-XML workarounds |
| `slide-design` | What makes a great slide: message-first titles, pattern per message, template respect, hierarchy, honest data, checklist |
| `grill-me` / `grilling` | [mattpocock/skills](https://github.com/mattpocock/skills) (MIT): interview to align on a plan before acting. Invoke `/skill:grill-me` (or `/skill:grilling`) |

## Prerequisites

- [Nix](https://nixos.org/download) with flakes enabled (`experimental-features = nix-command flakes`)
- [direnv](https://direnv.net) hooked in your shell, and [nix-direnv](https://github.com/nix-community/nix-direnv) sourced from `~/.config/direnv/direnvrc`:
  ```bash
  echo 'source $HOME/.nix-profile/share/nix-direnv/direnvrc' >> ~/.config/direnv/direnvrc
  ```
- Rendering: PowerPoint on Windows (used through COM from WSL, reference renderer), otherwise LibreOffice from the flake's `render` shell (downloaded on first use, fonts approximated)

```bash
cd pptx-agentic
direnv allow      # loads the dev shell: python 3.14 + python-pptx/lxml/pillow/pytest, ruff, node 26, just
just setup        # checks tools and renderer
```

Everything is pinned: `flake.lock` (nixpkgs revision, so every tool version), `skills-lock.json` (third-party skills), and the `skills` CLI version in the `justfile`. Upgrade deliberately with `nix flake update` / `just skills-update`.

## Deck working folders

Each deck lives in `decks/<name>/` (git-ignored: client content never enters the repo). The original file is only copied in, and only overwritten by `just publish`.

```
decks/<name>/
  deck.env            SOURCE=<path of the original>
  source.pptx         untouched copy; every build starts from it
  build.py            all the changes for this deck
  theme.json          palette, fonts, sizes, margins, layouts of the deck
  inventory.md        slides, shapes, texts, tables, charts, links, notes
  out/<name>.pptx     result
  render/original/    PNGs of the original
  render/out/         PNGs of the result
```

## Commands

| Command | What it does |
|---|---|
| `just context` | Repo snapshot: app, environment, pinned versions, skills, recipes, decks, renderer |
| `just new <name> <file.pptx>` | Create a working folder from an existing deck |
| `just blank <name> [template]` | Create a working folder for a deck made from scratch (16:9 blank or `.pptx`/`.potx` template) |
| `just list` | Decks, last build, source |
| `just inventory <name> [out]` · `just theme <name>` | Regenerate inventory / style tokens |
| `just build <name>` | `build.py` → `out/<name>.pptx` |
| `just render <name>` · `just render-original <name>` | PNG per slide (`RENDERER=auto\|powerpoint\|libreoffice`) |
| `just check <name>` | Page references ("p. 12") and internal links vs real slides |
| `just loop <name>` | build → render → check |
| `just publish <name>` | Copy the result over the original, keeping `<file>_prev.pptx` (asks confirmation) |
| `just delete <name>` · `just delete-all` | Remove working folders; originals untouched (asks confirmation) |
| `just demo` | Smoke test: builds and renders a demo deck from scratch |
| `just lint` · `just fmt` · `just test` | ruff and pytest on the scripts |
| `just skills-install` · `just skills-add <src> <skill>...` · `just skills-update` | Third-party skills, pinned CLI |

Agents run confirmation recipes with `just --yes <recipe>`, only when asked.

## Typical session

```text
you   > /skill:pptx update ~/Documents/quarterly-review.pptx: add a timeline slide after slide 4
agent > just new quarterly-review ~/Documents/quarterly-review.pptx
        reads inventory.md, theme.json, render/original/
        edits decks/quarterly-review/build.py
        just loop quarterly-review   (until the render is clean and check passes)
you   > publish it
agent > just --yes publish quarterly-review
```

## Layout

```
flake.nix flake.lock .envrc     dev environment
justfile                        commands
ruff.toml pytest.ini tests/     quality of the scripts
skills-lock.json                pinned third-party skills
.agents/skills/
  get-context/   SKILL.md, scripts/get_context.py
  pptx/          SKILL.md, scripts/ (kit, inventory, theme, check_refs, render, new_deck), templates/, examples/
  python-pptx/   SKILL.md, references/recipes.md
  slide-design/  SKILL.md, references/patterns.md
  grill-me/ grilling/
decks/                          working folders (ignored)
```
