#!/usr/bin/env python3
"""Check an .odt for problems a reader would see. ERRORS (exit code 1): cross-references and links to bookmarks that
do not exist, placeholder leftovers ({{ }}, TODO, Lorem ipsum, XXX), empty headings, a table of contents that does not
list the document's headings, references without a cached result. WARNINGS: heading level jumps, runs of empty
paragraphs, images without alt text. INFO: tracked changes and comments still in the file.

Usage: python3 odt_check.py doc.odt
"""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "shared"))
import odt_kit as kit  # noqa: E402
from odf_core import get, xp  # noqa: E402

PLACEHOLDER = re.compile(r"\{\{[^{}]*\}\}|\bTODO\b|[Ll]orem ipsum|\bXXX+\b")


def short(p):
    return " ".join(kit.norm(kit.text_of(p)).split())[:50]


def check(path):
    """Return (errors, warnings, infos): lists of strings."""
    doc = kit.open_doc(path)
    errors, warnings, infos = [], [], []
    pars = kit.paragraphs(doc, tables=True)
    names = set(kit.bookmark_names(doc.body))
    for p in pars:
        text = kit.text_of(p)
        errors += [f"placeholder {m.group(0)!r} left in: {short(p)!r}" for m in PLACEHOLDER.finditer(text)]
        if kit.heading_level(p) and not text.strip():
            errors.append("empty heading")
    for ref in xp(doc.body, ".//text:bookmark-ref"):
        n = get(ref, "text:ref-name")
        if n not in names:
            errors.append(f"reference to missing bookmark {n!r}")
        elif not "".join(ref.itertext()).strip():
            errors.append(f"reference to {n!r} has no cached result")
    for a in xp(doc.body, ".//text:a/@xlink:href"):
        if a.startswith("#") and a[1:] not in names:
            errors.append(f"link to missing bookmark {a[1:]!r}")
    heads = [h for h in kit.paragraphs(doc) if kit.heading_level(h)]
    for toc in xp(doc.body, ".//text:table-of-content"):
        levels = int(get(xp(toc, "text:table-of-content-source")[0], "text:outline-level", "3"))
        want = [short(h) for h in heads if kit.heading_level(h) <= levels]
        # an entry is "[number<TAB>]title<TAB>page": a heading is listed when one of its parts is the title
        have = {
            " ".join(kit.norm(part).split())[:50]
            for p in xp(toc, "text:index-body/text:p")
            for part in kit.text_of(p).split("\t")
        }
        missing = [w for w in want if w not in have]
        if missing:
            errors.append(f"table of contents does not list: {missing}")
    prev = 0
    for h in heads:
        lvl = kit.heading_level(h)
        if prev and lvl > prev + 1:
            warnings.append(f"heading level jumps from {prev} to {lvl}: {short(h)!r}")
        prev = lvl
    empty = 0
    for p in doc.body.iterchildren():
        if p.tag.endswith("}p") and not kit.text_of(p).strip() and not len(p):
            empty += 1
            if empty == 3:
                warnings.append("3 or more empty paragraphs in a row: use spacing instead")
        else:
            empty = 0
    for fr in xp(doc.body, ".//draw:frame[draw:image]"):
        if not "".join(xp(fr, "svg:desc/text() | svg:title/text()")).strip():
            warnings.append(f"image {get(fr, 'draw:name')!r} has no alt text")
    for kind, n in kit.review_markup(doc).items():
        if n:
            infos.append(f"{n} {kind} still in the file")
    return errors, warnings, infos


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("doc")
    args = ap.parse_args(argv)
    errors, warnings, infos = check(args.doc)
    for tag, items in (("ERROR", errors), ("WARN ", warnings), ("INFO ", infos)):
        for msg in items:
            print(f"{tag} {msg}")
    print(f"{len(errors)} error(s), {len(warnings)} warning(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
