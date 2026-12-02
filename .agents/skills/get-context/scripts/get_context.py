"""Print the context of this repo as markdown: what the app is, the dev environment and every pinned
dependency, the installed agent skills, every justfile recipe, the existing jobs and documents and the renderers.
Read-only and fast; run it at the start of a session.

Usage: python3 get_context.py [--root DIR] [--no-renderer]
"""

import argparse
import importlib.metadata as md
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

PY_PACKAGES = ["python-pptx", "python-docx", "openpyxl", "xlsxwriter", "lxml", "pillow", "pytest", "types-lxml"]
TOOLS = {"ruff": "--version", "basedpyright": "--version", "node": "--version", "just": "--version", "git": "--version"}


def run(cmd, cwd=None, timeout=20):
    """stdout of cmd, or None when the command is missing or fails."""
    if shutil.which(cmd[0]) is None:
        return None
    try:
        out = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=True)
    except subprocess.SubprocessError, OSError:
        return None
    return out.stdout.strip()


def frontmatter(path):
    """name/description of a SKILL.md (simple 'key: value' YAML header)."""
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---", text, re.S)
    fields = dict(re.findall(r"^(\w[\w-]*):\s*(.+)$", m.group(1), re.M)) if m else {}
    return fields.get("name", path.parent.name), fields.get("description", "").strip("\"'")


def app_section(root):
    flake = root / "flake.nix"
    m = re.search(r'description\s*=\s*"([^"]+)"', flake.read_text()) if flake.exists() else None
    readme = root / "README.md"
    lines = readme.read_text(encoding="utf-8").splitlines() if readme.exists() else []
    summary = next((ln for ln in lines[1:] if ln.strip() and not ln.startswith("#")), "")
    out = ["## App", "", f"- root: `{root}`"]
    if m:
        out.append(f"- {m.group(1)}")
    if summary:
        out.append(f"- {summary}")
    return out


def env_section():
    in_shell = bool(os.environ.get("IN_NIX_SHELL") or os.environ.get("DIRENV_DIR"))
    out = ["## Environment", "", f"- nix dev shell loaded: {'yes' if in_shell else 'NO (run `direnv allow`)'}"]
    out.append(f"- python {sys.version.split()[0]} (`{sys.executable}`)")
    for pkg in PY_PACKAGES:
        try:
            out.append(f"- {pkg} {md.version(pkg)}")
        except md.PackageNotFoundError:
            out.append(f"- {pkg} MISSING")
    for tool, flag in TOOLS.items():
        version = run([tool, flag])
        first = version.splitlines()[0].removeprefix("git version ").removeprefix(f"{tool} ") if version else "MISSING"
        out.append(f"- {tool} {first}")
    return out


def pins_section(root):
    out = ["## Pinned versions", ""]
    lock = root / "flake.lock"
    if lock.exists():
        nodes = json.loads(lock.read_text())["nodes"]
        for name, node in nodes.items():
            locked = node.get("locked")
            if name == "root" or not locked:
                continue
            date = datetime.fromtimestamp(locked.get("lastModified", 0), UTC).date()
            rev = locked.get("rev", "?")[:12]
            out.append(f"- flake input `{name}`: {locked.get('owner', '')}/{locked.get('repo', '')} @ {rev} ({date})")
    just = root / "justfile"
    m = re.search(r'skills_cli\s*:=\s*"([^"]+)"', just.read_text()) if just.exists() else None
    if m:
        out.append(f"- skills CLI: `npx {m.group(1)}`")
    skills_lock = root / "skills-lock.json"
    if skills_lock.exists():
        for name, s in json.loads(skills_lock.read_text()).get("skills", {}).items():
            out.append(f"- third-party skill `{name}`: {s.get('source')} ({s.get('skillPath')})")
    out.append("- upgrade: `nix flake update` (tools), `just skills-update` (third-party skills)")
    return out


def skills_section(root):
    out = ["## Agent skills (`.agents/skills/`)", ""]
    for path in sorted((root / ".agents/skills").glob("*/SKILL.md")):
        name, desc = frontmatter(path)
        out.append(f"- **{name}**: {desc}")
    return out


def recipes(root):
    """Recipes from `just --dump --dump-format json`: [(name, params, doc)], alphabetical."""
    dump = run(["just", "--justfile", str(root / "justfile"), "--dump", "--dump-format", "json"], cwd=root)
    if dump is None:
        return None
    items = []
    for name, r in json.loads(dump)["recipes"].items():
        if r.get("private") or name.startswith("_"):
            continue
        params = []
        for p in r.get("parameters", []):
            kind = p.get("kind", "singular")
            label = p["name"] + ("..." if kind != "singular" else "")
            params.append(f"[{label}]" if p.get("default") is not None or kind == "star" else f"<{label}>")
        confirm = any("confirm" in json.dumps(a) for a in r.get("attributes", []))
        doc = (r.get("doc") or "") + (" (asks confirmation: `just --yes`)" if confirm else "")
        items.append((name, " ".join(params), doc))
    return items


def recipes_section(root):
    items = recipes(root)
    out = ["## Justfile recipes", ""]
    if items is None:
        return [*out, "- `just` not available: load the nix shell"]
    out += ["| Recipe | Description |", "|---|---|"]
    out += [
        f"| `just {name}{' ' + params if params else ''}` | {doc.replace('|', '\\|')} |" for name, params, doc in items
    ]
    return out


def jobs_section(root):
    out = ["## Jobs (`work/<job>/<doc>/`, git-ignored)", ""]
    jobs = sorted(j for j in (root / "work").glob("*/") if j.is_dir()) if (root / "work").exists() else []
    docs = [(j, d) for j in jobs for d in sorted(j.glob("*/")) if next(d.glob("source.*"), None)]
    if not docs:
        return [
            *out,
            "- none (create with `just new <job> <file>` or `just blank <job> <name.pptx|docx|xlsx|odp|odt|ods>`)",
        ]
    for job, d in docs:
        ext = next(d.glob("source.*")).suffix
        env = d / "doc.env"
        src = re.search(r"^SOURCE=(.*)$", env.read_text(), re.M) if env.exists() else None
        built = d / "out" / f"{d.name}{ext}"
        when = datetime.fromtimestamp(built.stat().st_mtime).strftime("%Y-%m-%d %H:%M") if built.exists() else "never"
        source = src.group(1) if src and src.group(1) else "(from scratch)"
        out.append(f"- `{job.name}/{d.name}` ({ext}): built {when}, source {source}")
    return out


def renderer_section():
    out = ["## Renderers", ""]
    for app in ("PowerPoint", "Word", "Excel"):
        ps = run(
            [
                "powershell.exe",
                "-NoProfile",
                "-Command",
                f"try{{$a=New-Object -ComObject {app}.Application;$a.Quit();'yes'}}catch{{'no'}}",
            ],
            timeout=30,
        )
        if ps and ps.strip() == "yes":
            out.append(f"- {app} through COM (reference)")
        else:
            out.append(f"- {app}: LibreOffice fallback (`nix develop .#render`, downloaded on first use)")
    out.append("- OpenDocument (.odp, .odt, .ods): LibreOffice only (`soffice` on PATH, or `nix develop .#render`)")
    return out


def context(root, renderer=True):
    sections = [
        app_section(root),
        env_section(),
        pins_section(root),
        skills_section(root),
        recipes_section(root),
        jobs_section(root),
    ]
    if renderer:
        sections.append(renderer_section())
    return "# Context\n\n" + "\n\n".join("\n".join(s) for s in sections) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=os.environ.get("WORKSPACE_ROOT") or Path(__file__).resolve().parents[4])
    ap.add_argument("--no-renderer", action="store_true", help="skip the Office COM checks (slow on first call)")
    args = ap.parse_args(argv)
    sys.stdout.write(context(Path(args.root), renderer=not args.no_renderer))


if __name__ == "__main__":
    main()
