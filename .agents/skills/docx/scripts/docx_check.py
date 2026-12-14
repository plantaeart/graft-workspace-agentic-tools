#!/usr/bin/env python3
"""Check a .docx for problems a reader would see. ERRORS (exit code 1): REF/PAGEREF/HYPERLINK targets that are
not bookmarks, placeholder leftovers ({{ }}, TODO, Lorem ipsum, XXX, unfilled content controls), empty headings,
a TOC that does not list the document's headings, fields without a cached result. WARNINGS: heading level jumps,
runs of empty paragraphs, images without alt text. INFO: tracked changes and comments still in the file.

Usage: python3 docx_check.py doc.docx
"""

import argparse
import re
import sys

from docx.oxml.ns import qn
from docx_kit import (
    bookmark_names,
    heading_level,
    iter_fields,
    locator,
    norm,
    open_doc,
    paragraphs,
    review_markup,
    text_of,
    xml_parts,
    xp,
)

PLACEHOLDER = re.compile(r"\{\{[^{}]*\}\}|\bTODO\b|[Ll]orem ipsum|\bXXX+\b")
# Fields without a visible result by nature, and layout fields every viewer computes itself.
NO_RESULT = {"XE", "TC", "TA", "RD", "SET", "ASK", "PAGE", "NUMPAGES", "SECTIONPAGES"}
# Field instructions naming a bookmark: REF/PAGEREF/NOTEREF name, HYPERLINK \\l "name".
REFERENCE = re.compile(
    r'^\s*(?:(?:REF|PAGEREF|NOTEREF)\s+(?:"([^"]+)"|([^\s\\]+))|HYPERLINK\b.*?\\l\s+"?([^"\s]+)"?)', re.IGNORECASE
)


def heading_text(p):
    return " ".join(norm(text_of(p)).split())


def toc_findings(doc, pars, add):
    """Compare each TOC field's cached entries with the headings its \\o switch selects."""
    for f in iter_fields(doc.element.body):
        if f.code != "TOC":
            continue
        m = re.search(r'\\o\s+"(\d)-(\d)"', f.instr)
        low, high = (int(m.group(1)), int(m.group(2))) if m else (1, 9)
        headings = [
            heading_text(p)
            for p in pars
            if low <= (heading_level(p.style.name if p.style else None) or 0) <= high and text_of(p).strip()
        ]
        entries = [" ".join(norm(line.rsplit("\t", 1)[0] if "\t" in line else line).split()) for line in f.lines]
        entries = [e for e in entries if e]
        missing = [h for h in headings if not any(h in e for e in entries)]
        extra = [e for e in entries if not any(h in e for h in headings)]
        if missing:
            add("ERROR", f"TOC is out of date: missing headings {missing[:5]}{' …' if len(missing) > 5 else ''}")
        if extra:
            add("ERROR", f"TOC is out of date: entries without a heading {extra[:5]}{' …' if len(extra) > 5 else ''}")


def check(path):
    """Return a list of (level, message)."""
    doc = open_doc(path)
    pars = paragraphs(doc)
    where = locator(doc)
    found = []

    def add(level, msg):
        found.append((level, msg))

    bookmarks = {n for _, root in xml_parts(doc) for n in bookmark_names(root)}

    prev, empties = None, 0
    for i, p in enumerate(pars):
        level = heading_level(p.style.name if p.style else None)
        if level is not None:
            if not text_of(p).strip() and not xp(p._p, ".//w:drawing"):
                add("ERROR", f"para {i}: empty heading ({p.style.name if p.style else ''})")
            elif prev is not None and level > prev + 1:
                add("WARN", f"para {i}: H{prev} -> H{level} ({heading_text(p)[:40]!r}) skips a level")
            if level > 0 and text_of(p).strip():
                prev = level
        empty = not text_of(p).strip() and not xp(p._p, ".//w:drawing | .//w:br | .//w:fldChar | ./w:pPr/w:sectPr")
        empties = empties + 1 if empty else 0
        if empties == 2:
            add("WARN", f"para {i}: consecutive empty paragraphs: use paragraph spacing or page breaks")

    for name, root in xml_parts(doc):
        if name.startswith("comments"):
            continue
        for p in xp(root, ".//w:p[not(ancestor::mc:Fallback)]"):
            text = "".join(xp(p, ".//w:t/text()"))
            for m in PLACEHOLDER.finditer(text):
                around = text[max(0, m.start() - 20) : m.end() + 20]
                add("ERROR", f"{where(p) if name == 'document' else name}: leftover {m.group(0)!r} in {around!r}")
        for f in iter_fields(root):
            at = where(f.p) if name == "document" else name
            instr = f.instr.strip()
            ref = REFERENCE.match(f.instr)
            if ref and next(g for g in ref.groups() if g) not in bookmarks:
                add("ERROR", f"{at}: `{instr}` points to a missing bookmark")
            if f.code and f.code not in NO_RESULT and not f.has_result:
                add("ERROR", f"{at}: field `{instr}` has no cached result: run refresh_fields (Word) before delivering")
            elif f.dirty:
                add("WARN", f"{at}: field `{instr}` is marked dirty")
        for h in xp(root, ".//w:hyperlink[@w:anchor]"):
            if h.get(qn("w:anchor")) not in bookmarks:
                add("ERROR", f"{name}: link to missing bookmark {h.get(qn('w:anchor'))!r}")
        for s in xp(root, ".//w:sdt[w:sdtPr/w:showingPlcHdr]"):
            label = xp(s, "string(./w:sdtPr/w:alias/@w:val)") or xp(s, "string(./w:sdtPr/w:tag/@w:val)") or "?"
            add("ERROR", f"{name}: content control {label!r} still shows its placeholder text")
        for d in xp(root, ".//wp:docPr[not(@descr) or @descr='']"):
            if xp(d, "ancestor::w:drawing[1]//a:blip"):
                add("WARN", f"{name}: image {d.get('name')!r} has no alt text")

    toc_findings(doc, pars, add)
    if marks := review_markup(doc):
        total = sum(sum(c.values()) for c in marks.values())
        add("INFO", f"{total} tracked change(s) in the file ({', '.join(marks)}); not checked")
    if n := len(doc.comments):
        add("INFO", f"{n} comment(s) still in the document")
    return found


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("doc")
    args = ap.parse_args(argv)
    found = check(args.doc)
    for level, msg in found:
        print(f"{level:<5} {msg}")
    errors = sum(1 for level, _ in found if level == "ERROR")
    warns = sum(1 for level, _ in found if level == "WARN")
    print(f"{errors} error(s), {warns} warning(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
