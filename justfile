# pptx-agentic: deck working folders live in decks/<name>/ (git-ignored).
# Destructive recipes ask for confirmation; agents pass `just --yes <recipe>`.

set shell := ["bash", "-euo", "pipefail", "-c"]

kit := justfile_directory() / ".agents/skills/pptx/scripts"
skill := justfile_directory() / ".agents/skills/pptx"
decks := justfile_directory() / "decks"
skills_cli := "skills@1.7.4"

export PPTX_KIT := kit
export PPTX_ROOT := justfile_directory()

# List recipes
default:
    @just --list --unsorted

# Repo context for agents: app, environment, pinned versions, skills, recipes, decks, renderer
context *args:
    python3 "{{justfile_directory()}}/.agents/skills/get-context/scripts/get_context.py" {{args}}

# Check the Nix shell, the tools and the available renderer
setup:
    #!/usr/bin/env bash
    set -uo pipefail
    [[ -n ${IN_NIX_SHELL:-} || -n ${DIRENV_DIR:-} ]] && echo "nix shell: ok" || echo "nix shell: NOT loaded (run 'direnv allow')"
    for t in python3 ruff node just git; do printf '%-8s %s\n' "$t" "$(command -v $t >/dev/null && $t --version 2>&1 | head -1 || echo MISSING)"; done
    python3 -c "import pptx, lxml, PIL, pytest; print('python-pptx', pptx.__version__)"
    if command -v powershell.exe >/dev/null && powershell.exe -NoProfile -Command "try{\$a=New-Object -ComObject PowerPoint.Application;\$a.Quit();'yes'}catch{'no'}" 2>/dev/null | tr -d '\r' | grep -qx yes; then
      echo "renderer: PowerPoint (COM)"
    else
      echo "renderer: LibreOffice fallback (nix develop .#render, downloaded on first use)"
    fi

# Create decks/<name>/ from an existing deck: copy, build.py skeleton, theme, inventory, render of the original
new name source: (_valid name)
    #!/usr/bin/env bash
    set -euo pipefail
    d="{{decks}}/{{name}}"
    [[ ! -e $d ]] || { echo "deck '{{name}}' already exists: $d" >&2; exit 1; }
    src=$(realpath "{{source}}")
    [[ -f $src && $src == *.pptx ]] || { echo "source must be an existing .pptx: {{source}}" >&2; exit 1; }
    mkdir -p "$d/out" "$d/render"
    cp "$src" "$d/source.pptx"
    printf 'SOURCE=%q\n' "$src" > "$d/deck.env"
    cp "{{skill}}/templates/build.py" "$d/build.py"
    python3 "{{kit}}/theme.py" "$d/source.pptx" -o "$d/theme.json"
    python3 "{{kit}}/inventory.py" "$d/source.pptx" -o "$d/inventory.md"
    "{{kit}}/render.sh" "$d/source.pptx" "$d/render/original"
    echo "deck '{{name}}' ready: edit $d/build.py, then 'just loop {{name}}'"

# Create decks/<name>/ for a deck made from scratch (16:9 blank, or a .pptx/.potx template)
blank name template="": (_valid name)
    #!/usr/bin/env bash
    set -euo pipefail
    d="{{decks}}/{{name}}"
    [[ ! -e $d ]] || { echo "deck '{{name}}' already exists: $d" >&2; exit 1; }
    mkdir -p "$d/out" "$d/render"
    python3 "{{kit}}/new_deck.py" "$d/source.pptx" {{ if template != "" { "--template " + quote(template) } else { "" } }}
    echo "SOURCE=" > "$d/deck.env"
    cp "{{skill}}/templates/build.py" "$d/build.py"
    python3 "{{kit}}/theme.py" "$d/source.pptx" -o "$d/theme.json"
    python3 "{{kit}}/inventory.py" "$d/source.pptx" -o "$d/inventory.md"
    echo "deck '{{name}}' ready: edit $d/build.py, then 'just loop {{name}}'"

# List decks with their source and last build
list:
    #!/usr/bin/env bash
    shopt -s nullglob
    dirs=("{{decks}}"/*/)
    (( ${#dirs[@]} )) || { echo "no decks (create one with 'just new <name> <file.pptx>')"; exit 0; }
    for d in "${dirs[@]}"; do
      n=$(basename "$d"); src=$(source "$d/deck.env"; echo "${SOURCE:-<from scratch>}")
      out="$d/out/$n.pptx"; built=$([[ -f $out ]] && date -r "$out" '+%F %R' || echo "never")
      printf '%-24s built: %-16s source: %s\n' "$n" "$built" "$src"
    done

# Regenerate inventory.md from the source deck (or `out` for the built one)
inventory name which="source": (_exists name)
    python3 "{{kit}}/inventory.py" {{ if which == "out" { decks / name / "out" / name + ".pptx" } else { decks / name / "source.pptx" } }} -o "{{decks}}/{{name}}/inventory{{ if which == "out" { "-out" } else { "" } }}.md"

# Regenerate theme.json (style tokens) from the source deck
theme name: (_exists name)
    python3 "{{kit}}/theme.py" "{{decks}}/{{name}}/source.pptx" -o "{{decks}}/{{name}}/theme.json"

# Run build.py: source.pptx -> out/<name>.pptx
build name: (_exists name)
    python3 "{{decks}}/{{name}}/build.py"

# Render out/<name>.pptx to render/out/slide-NN.png (RENDERER=auto|powerpoint|libreoffice)
render name: (_exists name)
    "{{kit}}/render.sh" "{{decks}}/{{name}}/out/{{name}}.pptx" "{{decks}}/{{name}}/render/out"

# Render the untouched source to render/original/
render-original name: (_exists name)
    "{{kit}}/render.sh" "{{decks}}/{{name}}/source.pptx" "{{decks}}/{{name}}/render/original"

# Check page references and internal links of the built deck
check name: (_exists name)
    python3 "{{kit}}/check_refs.py" "{{decks}}/{{name}}/out/{{name}}.pptx"

# Edit loop: build, render, check
loop name: (build name) (render name) (check name)

# Copy the built deck over the original file (the original is first saved as <file>_prev.pptx)
[confirm("Overwrite the original file with the built deck? (a _prev copy is kept)")]
publish name: (_exists name)
    #!/usr/bin/env bash
    set -euo pipefail
    d="{{decks}}/{{name}}"; source "$d/deck.env"
    [[ -n ${SOURCE:-} ]] || { echo "deck '{{name}}' was made from scratch: copy $d/out/{{name}}.pptx where you want it" >&2; exit 1; }
    [[ -f $d/out/{{name}}.pptx ]] || { echo "nothing built yet: run 'just build {{name}}'" >&2; exit 1; }
    prev="${SOURCE%.pptx}_prev.pptx"
    [[ -f $SOURCE ]] && cp "$SOURCE" "$prev" && echo "saved original: $prev"
    cp "$d/out/{{name}}.pptx" "$SOURCE" || { echo "copy failed: is the file open in PowerPoint?" >&2; exit 1; }
    echo "published: $SOURCE"

# Delete decks/<name>/ (the original file is never touched)
[confirm("Delete this deck working folder?")]
delete name: (_exists name)
    rm -rf "{{decks}}/{{name}}" && echo "deleted deck '{{name}}'"

# Delete every deck working folder (original files are never touched)
[confirm("Delete ALL deck working folders?")]
delete-all:
    rm -rf "{{decks}}" && echo "deleted all decks"

# Smoke test: build and render the demo deck from scratch (decks/demo)
demo:
    rm -rf "{{decks}}/demo"
    just blank demo
    cp "{{skill}}/examples/demo_build.py" "{{decks}}/demo/build.py"
    just loop demo

# Lint, format-check and type-check the Python scripts (same checks as the editor)
lint:
    ruff check .
    ruff format --check .
    basedpyright

# Format the Python scripts
fmt:
    ruff format .
    ruff check --fix .

# Unit tests of the scripts
test *args:
    pytest {{args}}

# Reinstall the pinned third-party skills from skills-lock.json
skills-install:
    npx --yes {{skills_cli}} experimental_install

# Add skills from a source, e.g. `just skills-add mattpocock/skills grill-me`
skills-add source +names:
    npx --yes {{skills_cli}} add {{source}} {{ prepend("-s ", names) }} -a universal -y --copy

# Update the third-party skills and their lock entries
skills-update:
    npx --yes {{skills_cli}} update -p -y

[private]
_valid name:
    @[[ "{{name}}" =~ ^[a-z0-9][a-z0-9_-]*$ ]] || { echo "deck name must match [a-z0-9][a-z0-9_-]*" >&2; exit 1; }

[private]
_exists name: (_valid name)
    @[[ -d "{{decks}}/{{name}}" ]] || { echo "no deck '{{name}}' (see 'just list')" >&2; exit 1; }
