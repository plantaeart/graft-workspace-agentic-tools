"""Job/document lifecycle behind the justfile: work/<job>/<doc>/ folders for .pptx .docx .xlsx .odp .odt .ods.

A job groups the documents of one task. A document folder holds: source.<ext> (untouched copy of the
original), doc.env (SOURCE=<original path>, empty when made from scratch), build.py, theme.json,
inventory.md, out/<doc>.<ext> and render/{original,out}/. The format is the extension of source.

Per-format code is found by convention in .agents/skills/<fmt>/:
    scripts/<fmt>_new.py        out.<ext> [--template t]
    scripts/<fmt>_inventory.py  file -o inventory.md
    scripts/<fmt>_theme.py      file -o theme.json
    scripts/<fmt>_check.py      file               (exit code 1 when the document has problems)
    scripts/<fmt>_decompile.py  file -o script.py  (script that recreates the document from scratch; see decompile())
    templates/build.py          skeleton copied into each document folder (edit an existing file)
    templates/build_blank.py    optional: skeleton for a blank document made without a template (xlsx: xlsxwriter)

Usage: python3 work.py <new|blank|list|inventory|decompile|theme|build|render|check|publish|delete|delete-job|
delete-all|delete-preview> ...
"""

import argparse
import os
import re
import shlex
import shutil
import subprocess
import sys
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

ROOT = Path(os.environ.get("WORKSPACE_ROOT") or Path(__file__).resolve().parents[2])
WORK = ROOT / "work"
SKILLS = ROOT / ".agents/skills"
SHARED = ROOT / ".agents/shared"

FORMATS = {
    ".pptx": "pptx",
    ".potx": "pptx",
    ".docx": "docx",
    ".dotx": "docx",
    ".xlsx": "xlsx",
    ".xltx": "xlsx",
    ".odp": "odp",
    ".otp": "odp",
    ".odt": "odt",
    ".ott": "odt",
    ".ods": "ods",
    ".ots": "ods",
}
BLANK_EXTS = (".pptx", ".docx", ".xlsx", ".odp", ".odt", ".ods")
NAME = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


def die(msg):
    sys.exit(f"error: {msg}")


@dataclass(frozen=True)
class Doc:
    job: str
    name: str
    dir: Path
    ext: str  # with the dot, e.g. ".docx"

    @property
    def fmt(self):
        return FORMATS[self.ext]

    @property
    def source(self):
        return self.dir / f"source{self.ext}"

    @property
    def out(self):
        return self.dir / "out" / f"{self.name}{self.ext}"

    @property
    def original(self):
        """Path of the file this document came from, or None when it was made from scratch."""
        env = self.dir / "doc.env"
        line = next((ln for ln in env.read_text().splitlines() if ln.startswith("SOURCE=")), "") if env.exists() else ""
        parts = shlex.split(line.removeprefix("SOURCE="))
        return Path(parts[0]) if parts else None


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def valid(name, what):
    if not NAME.match(name):
        die(f"{what} name must match [a-z0-9][a-z0-9_-]*: {name!r}")
    return name


def docs(job):
    valid(job, "job")
    if not (WORK / job).is_dir():
        die(f"no job '{job}' (see 'just list')")
    found = []
    for d in sorted(p for p in (WORK / job).iterdir() if p.is_dir()):
        src = next(iter(d.glob("source.*")), None)
        if src and src.suffix in FORMATS:
            found.append(Doc(job, d.name, d, src.suffix))
    return found


def resolve(job, doc=None):
    found = docs(job)
    names = ", ".join(d.name for d in found) or "none"
    if doc:
        return next((d for d in found if d.name == doc), None) or die(f"job '{job}' has no doc '{doc}' (docs: {names})")
    if len(found) != 1:
        die(f"job '{job}' has {len(found)} docs ({names}): pass the doc name")
    return found[0]


def script(fmt, kind):
    path = SKILLS / fmt / "scripts" / f"{fmt}_{kind}.py"
    return path if path.exists() else die(f"no {kind} script for {fmt} ({path})")


def env():
    return {
        **os.environ,
        "WORKSPACE_ROOT": str(ROOT),
        **{f"{f.upper()}_KIT": str(SKILLS / f / "scripts") for f in ("pptx", "docx", "xlsx", "odp", "odt", "ods")},
    }


def run(*cmd):
    code = subprocess.run([str(c) for c in cmd], env=env()).returncode
    if code:
        sys.exit(code)


def py(fmt, kind, *args):
    run(sys.executable, script(fmt, kind), *args)


def render_file(path, out_dir):
    run(SHARED / "render.sh", path, out_dir)


def scaffold(doc, blank=False):
    """build.py skeleton + theme.json + inventory.md for a fresh document folder."""
    templates = SKILLS / doc.fmt / "templates"
    skeleton = (
        templates / "build_blank.py" if blank and (templates / "build_blank.py").exists() else templates / "build.py"
    )
    shutil.copy(skeleton, doc.dir / "build.py")
    py(doc.fmt, "theme", doc.source, "-o", doc.dir / "theme.json")
    py(doc.fmt, "inventory", doc.source, "-o", doc.dir / "inventory.md")


def start(job, name, ext):
    valid(job, "job")
    valid(name, "doc")
    if ext not in FORMATS:
        die(f"unsupported file type {ext!r} (supported: {', '.join(FORMATS)})")
    doc = Doc(job, name, WORK / job / name, ext)
    script(doc.fmt, "new")
    if not (SKILLS / doc.fmt / "templates/build.py").exists():
        die(f"no build.py template for {doc.fmt}")
    if doc.dir.exists():
        die(f"doc '{name}' already exists in job '{job}': {doc.dir}")
    (doc.dir / "out").mkdir(parents=True)
    (doc.dir / "render").mkdir()
    return doc


@contextmanager
def discard_on_error(doc):
    """A failed new/blank leaves no half-made folder: it would block the retry ('already exists')."""
    try:
        yield
    except BaseException:
        shutil.rmtree(doc.dir, ignore_errors=True)
        with suppress(OSError):
            doc.dir.parent.rmdir()  # the job folder too, when this was its only document
        raise


def new(job, file):
    src = Path(file).resolve()
    if not src.is_file() or src.suffix.lower() not in FORMATS:
        die(f"source must be an existing {'/'.join(FORMATS)} file: {file}")
    doc = start(job, slug(src.stem) or die(f"cannot derive a doc name from {src.name}"), src.suffix.lower())
    with discard_on_error(doc):
        shutil.copy(src, doc.source)
        (doc.dir / "doc.env").write_text(f"SOURCE={shlex.quote(str(src))}\n")
        scaffold(doc)
        render_file(doc.source, doc.dir / "render/original")
    print(f"doc '{doc.name}' ready in job '{job}': edit {doc.dir}/build.py, then 'just loop {job} {doc.name}'")


def blank(job, filename, template=""):
    name, ext = slug(Path(filename).stem), Path(filename).suffix.lower()
    if ext not in BLANK_EXTS:
        die(f"blank document must be named <name>{'|'.join(BLANK_EXTS)}: {filename}")
    if template and not Path(template).is_file():
        die(f"template not found: {template}")
    doc = start(job, name, ext)
    with discard_on_error(doc):
        py(doc.fmt, "new", doc.source, *(["--template", template] if template else []))
        (doc.dir / "doc.env").write_text("SOURCE=\n")
        scaffold(doc, blank=not template)
    print(f"doc '{name}' ready in job '{job}': edit {doc.dir}/build.py, then 'just loop {job} {name}'")


def list_jobs():
    jobs = sorted(p for p in WORK.iterdir() if p.is_dir() and NAME.match(p.name)) if WORK.exists() else []
    if not jobs:
        print("no jobs (create one with 'just new <job> <file>' or 'just blank <job> <name.ext>')")
    for j in jobs:
        print(j.name)
        for d in docs(j.name):
            built = datetime.fromtimestamp(d.out.stat().st_mtime).strftime("%F %R") if d.out.exists() else "never"
            print(f"  {d.name:<22} {d.fmt:<5} built: {built:<16} source: {d.original or '<from scratch>'}")


def inventory(job, doc, which="source"):
    d = resolve(job, doc)
    src, suffix = (d.out, "-out") if which == "out" else (d.source, "")
    py(d.fmt, "inventory", src, "-o", d.dir / f"inventory{suffix}.md")


def theme(job, doc):
    d = resolve(job, doc)
    py(d.fmt, "theme", d.source, "-o", d.dir / "theme.json")


def decompile(job, doc):
    """build_from_scratch.py (+ assets/) next to build.py: recreates the source document without starting from it.
    Lossy by design: the script generator lists what it could not reproduce. An existing script is never
    overwritten (it may hold edits): the new one goes to build_from_scratch.new.py."""
    d = resolve(job, doc)
    target = d.dir / "build_from_scratch.py"
    if target.exists():
        target = target.with_name("build_from_scratch.new.py")
        print(f"build_from_scratch.py already exists and is kept; writing {target.name} instead")
    py(d.fmt, "decompile", d.source, "-o", target)
    print(f"edit {target}; to make it the build of this doc: cp it over build.py")


def build(job, doc):
    d = resolve(job, doc)
    run(sys.executable, d.dir / "build.py")


def render(job, doc, original=False):
    d = resolve(job, doc)
    render_file(d.source if original else built(d), d.dir / "render" / ("original" if original else "out"))


def sheet(job, doc, pages=""):
    """Contact sheets of render/out/ (4 pages per image) in render/sheet-N.png, to review the whole document."""
    d = resolve(job, doc)
    out = d.dir / "render"
    run(sys.executable, SHARED / "contact_sheet.py", out / "out", "-o", out / "sheet", "--pages", pages)


def built(d):
    return d.out if d.out.exists() else die(f"nothing built yet: run 'just build {d.job} {d.name}'")


def check(job, doc):
    d = resolve(job, doc)
    py(d.fmt, "check", built(d))


def publish(job, doc):
    d = resolve(job, doc)
    original = d.original or die(f"'{d.name}' was made from scratch: copy {d.out} where you want it")
    result = built(d)
    if original.exists():
        prev = original.with_name(f"{original.stem}_prev{original.suffix}")
        if prev.exists():
            print(f"kept the first backup: {prev} (not overwritten)")
        else:
            shutil.copy(original, prev)
            print(f"saved original: {prev}")
    try:
        shutil.copy(result, original)
    except OSError as e:
        die(f"copy failed (is the file open in Office?): {e}")
    print(f"published: {original}")


def delete(job, doc):
    target = resolve(job, doc).dir
    shutil.rmtree(target)
    print(f"deleted {target.relative_to(WORK)}")


def delete_job(job):
    docs(job)  # validates the job
    shutil.rmtree(WORK / job)
    print(f"deleted job {job}")


def delete_all():
    shutil.rmtree(WORK, ignore_errors=True)
    print("deleted all jobs")


def delete_preview(job=None):
    """What delete-job <job> (delete-all without a job) would remove; deletes nothing. build.py is flagged EDITED when
    it differs from its skeleton; generated scripts (build_from_scratch*.py) are listed as such: edits are unknown.
    """
    entries = sorted(p for p in WORK.iterdir() if p.is_dir()) if WORK.exists() else []
    jobs = [job] if job else [p.name for p in entries if NAME.match(p.name)]
    if not jobs:
        print("nothing to delete")
    for j in jobs:
        print(f"work/{j}/")
        for d in docs(j):
            skeletons = {p.read_bytes() for p in (SKILLS / d.fmt / "templates").glob("build*.py")}
            scripts = [
                f.name
                + (
                    " (generated, may hold edits)"
                    if f.name != "build.py"
                    else " (skeleton)"
                    if f.read_bytes() in skeletons
                    else " (EDITED)"
                )
                for f in sorted(d.dir.glob("build*.py"))
            ]
            print(f"  {d.name} ({d.fmt}): {', '.join(scripts) or 'no build script'}")
    if not job and (other := [p.name for p in entries if not NAME.match(p.name)]):
        print(f"also removed by delete-all: {', '.join(other)}")
    print("originals are never touched")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for cmd, fn, args in [
        ("new", new, ["job", "file"]),
        ("blank", blank, ["job", "filename", "?template"]),
        ("list", list_jobs, []),
        ("inventory", inventory, ["job", "?doc", "?which"]),
        ("theme", theme, ["job", "?doc"]),
        ("decompile", decompile, ["job", "?doc"]),
        ("build", build, ["job", "?doc"]),
        ("render", render, ["job", "?doc", "?original"]),
        ("sheet", sheet, ["job", "?doc", "?pages"]),
        ("check", check, ["job", "?doc"]),
        ("publish", publish, ["job", "?doc"]),
        ("delete", delete, ["job", "?doc"]),
        ("delete-job", delete_job, ["job"]),
        ("delete-all", delete_all, []),
        ("delete-preview", delete_preview, ["?job"]),
    ]:
        p = sub.add_parser(cmd)
        p.set_defaults(fn=fn)
        for a in args:
            p.add_argument(a.lstrip("?"), nargs="?" if a[0] == "?" else None, default="" if a[0] == "?" else None)
    ns = vars(ap.parse_args(argv))
    fn = ns.pop("fn")
    ns.pop("cmd")
    if "original" in ns:
        ns["original"] = ns["original"] == "original"
    fn(**{k: (v or None) if k == "doc" else v for k, v in ns.items()})


if __name__ == "__main__":
    main()
