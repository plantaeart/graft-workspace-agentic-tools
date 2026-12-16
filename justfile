# ---
# name: Justifile
# description: "workspace-agentic-tools: working folders live in work/<job>/<doc>/ (git-ignored); a job groups the documents (.pptx .docx .xlsx .odp .odt .ods) of one task. Commands dispatch on the document's extension. Destructive recipes ask for confirmation; agents pass `just --yes <recipe>`."
# ---

set shell := ["bash", "-euo", "pipefail", "-c"]

work_py := justfile_directory() / ".agents/shared/work.py"
work := justfile_directory() / "work"

skills_cli := "skills@1.7.4"

# List recipes
default:
    @just --list --unsorted

# Repo context for agents: app, environment, pinned versions, skills, recipes, jobs, renderers
context *args:
    bash "{{justfile_directory()}}/.agents/skills/afe-get-context/scripts/context.sh" {{args}}

# Check the Nix shell, the tools and the available renderers
setup:
    #!/usr/bin/env bash
    set -uo pipefail
    [[ -n ${IN_NIX_SHELL:-} || -n ${DIRENV_DIR:-} ]] && echo "nix shell: ok" || echo "nix shell: NOT loaded (run 'direnv allow')"
    for t in python3 ruff node just git pdftoppm; do printf '%-8s %s\n' "$t" "$(command -v $t >/dev/null && $t --version 2>&1 | head -1 || echo MISSING)"; done
    python3 -c "import pptx, docx, openpyxl, xlsxwriter, lxml, PIL, pytest; print('python-pptx', pptx.__version__, '| python-docx', docx.__version__, '| openpyxl', openpyxl.__version__, '| xlsxwriter', xlsxwriter.__version__)"
    for app in PowerPoint Word Excel; do
      if command -v powershell.exe >/dev/null && powershell.exe -NoProfile -Command "try{\$a=New-Object -ComObject $app.Application;\$a.Quit();'yes'}catch{'no'}" 2>/dev/null | tr -d '\r' | grep -qx yes; then
        echo "renderer $app: COM"
      else
        echo "renderer $app: LibreOffice fallback (nix develop .#render, downloaded on first use)"
      fi
    done
    printf '%-8s %s\n' soffice "$(command -v soffice >/dev/null && soffice --version 2>/dev/null | head -1 || echo "not on PATH: .odp/.odt/.ods render through 'nix develop .#render'")"

# Add a document to job <job> from an existing .pptx/.docx/.xlsx/.odp/.odt/.ods: copy, build.py skeleton, theme, inventory, render of the original
new job source:
    python3 "{{work_py}}" new "{{job}}" "{{source}}"

# Add a document made from scratch to job <job>: name.pptx|docx|xlsx|odp|odt|ods, optionally from a template (.potx/.dotx/.xltx/.otp/.ott/.ots or a document)
blank job name template="":
    python3 "{{work_py}}" blank "{{job}}" "{{name}}" "{{template}}"

# List jobs and their documents with format, last build and source
list:
    python3 "{{work_py}}" list

# Regenerate inventory.md from the source document; doc may be omitted when the job has one
inventory job doc="":
    python3 "{{work_py}}" inventory "{{job}}" "{{doc}}"

# Write inventory-out.md: the same inventory of the built document
inventory-out job doc="":
    python3 "{{work_py}}" inventory "{{job}}" "{{doc}}" out

# Regenerate theme.json (style tokens) from the source document
theme job doc="":
    python3 "{{work_py}}" theme "{{job}}" "{{doc}}"

# Write build_from_scratch.py (+ assets/): a script that recreates the source document from nothing, to read or edit (lossy: it lists what it could not reproduce)
decompile job doc="":
    python3 "{{work_py}}" decompile "{{job}}" "{{doc}}"

# Run build.py: source.<ext> -> out/<doc>.<ext>
build job doc="":
    python3 "{{work_py}}" build "{{job}}" "{{doc}}"

# Render the built document to PNG in render/out/ (RENDERER=auto|com|libreoffice)
render job doc="":
    python3 "{{work_py}}" render "{{job}}" "{{doc}}"

# Render the untouched source to render/original/
render-original job doc="":
    python3 "{{work_py}}" render "{{job}}" "{{doc}}" original

# Contact sheets of render/out/ in render/sheet-N.png (4 pages each) to review the whole document; pages like 3-6,9
sheet job doc="" pages="":
    python3 "{{work_py}}" sheet "{{job}}" "{{doc}}" "{{pages}}"

# Fetch Lucide icons (pinned, ISC) into work/<job>/assets/icons/ for pptx_kit.icon(), e.g. `just icons myjob user sparkles`
icons job +names:
    python3 "{{justfile_directory()}}/.agents/skills/pptx/scripts/pptx_icons.py" --dir "{{work}}/{{job}}/assets/icons" {{names}}

# Format-specific checks of the built document (pptx page references and links; docx fields and references; xlsx/ods recalculation and error cells; odp/odt as their Office counterparts)
check job doc="":
    python3 "{{work_py}}" check "{{job}}" "{{doc}}"

# Edit loop: build, render, check
loop job doc="": (build job doc) (render job doc) (check job doc)

# Copy the built document over the original file (the original is first saved as <file>_prev.<ext>, kept from the first publish)
[confirm("Overwrite the original file with the built document? (the first _prev backup is kept)")]
publish job doc="":
    python3 "{{work_py}}" publish "{{job}}" "{{doc}}"

# Delete work/<job>/<doc>/ (doc may be omitted when the job has one; original files are never touched)
[confirm("Delete this document's working folder?")]
delete job doc="":
    python3 "{{work_py}}" delete "{{job}}" "{{doc}}"

# Delete work/<job>/ with ALL its documents (original files are never touched)
[confirm("Delete this job and the working folders of ALL its documents?")]
delete-job job:
    python3 "{{work_py}}" delete-job "{{job}}"

# Delete every working folder (original files are never touched)
[confirm("Delete ALL working folders?")]
delete-all:
    python3 "{{work_py}}" delete-all

# Show what delete-job <job> (or delete-all, without job) would remove, flagging edited build scripts; deletes nothing
delete-preview job="":
    python3 "{{work_py}}" delete-preview "{{job}}"

# Smoke test: build and render the demo deck from scratch (work/demo/demo)
demo:
    rm -rf "{{work}}/demo"
    just blank demo demo.pptx
    cp "{{justfile_directory()}}/.agents/skills/pptx/examples/demo_build.py" "{{work}}/demo/demo/build.py"
    just loop demo

# Visual catalogue of the slide components (.agents/shared/slide_components), one slide each: fmt pptx|odp; contact sheets in work/gallery-<fmt>/gallery/render/
gallery fmt="pptx":
    rm -rf "{{work}}/gallery-{{fmt}}"
    just blank gallery-{{fmt}} gallery.{{fmt}}
    cp "{{justfile_directory()}}/.agents/shared/examples/gallery_build.py" "{{work}}/gallery-{{fmt}}/gallery/build.py"
    just loop gallery-{{fmt}}
    just sheet gallery-{{fmt}}

# Smoke test: build and render the OpenDocument demo deck from scratch (work/demo-odp/demo)
demo-odp:
    rm -rf "{{work}}/demo-odp"
    just blank demo-odp demo.odp
    cp "{{justfile_directory()}}/.agents/skills/odp/examples/demo_build.py" "{{work}}/demo-odp/demo/build.py"
    just loop demo-odp

# Smoke test: build and render the OpenDocument demo report from scratch (work/demo-odt/demo)
demo-odt:
    rm -rf "{{work}}/demo-odt"
    just blank demo-odt demo.odt
    cp "{{justfile_directory()}}/.agents/skills/odt/examples/demo_build.py" "{{work}}/demo-odt/demo/build.py"
    just loop demo-odt

# Smoke test: build and render the OpenDocument demo workbook from scratch (work/demo-ods/demo)
demo-ods:
    rm -rf "{{work}}/demo-ods"
    just blank demo-ods demo.ods
    cp "{{justfile_directory()}}/.agents/skills/ods/examples/demo_build.py" "{{work}}/demo-ods/demo/build.py"
    just loop demo-ods

# Smoke test of a multi-document job: a workbook from scratch, then a Word report that reads its values (work/demo-report)
demo-report:
    rm -rf "{{work}}/demo-report"
    just blank demo-report sales.xlsx
    cp "{{justfile_directory()}}/.agents/shared/examples/sales_build.py" "{{work}}/demo-report/sales/build.py"
    just loop demo-report sales
    just blank demo-report report.docx
    cp "{{justfile_directory()}}/.agents/shared/examples/report_build.py" "{{work}}/demo-report/report/build.py"
    just loop demo-report report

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

# Add skills from a source, e.g. `just skills-add mattpocock/skills grilling`
skills-add source +names:
    npx --yes {{skills_cli}} add {{source}} {{ prepend("-s ", names) }} -a universal -y --copy

# Update the third-party skills and their lock entries
skills-update:
    npx --yes {{skills_cli}} update -p -y
