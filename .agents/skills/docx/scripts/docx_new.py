#!/usr/bin/env python3
"""Start a document from scratch: from a template (.docx or .dotx) with its body content removed (styles, headers,
footers and the last section's page setup stay), or from python-docx's default template set to A4, 2.5 cm margins.

Usage: python3 docx_new.py out.docx [--template corporate.dotx] [--keep-content]
"""

import argparse
from pathlib import Path

from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml.ns import qn
from docx.shared import Cm
from docx_kit import open_doc, save_doc, set_footer_tabs, xp

COMPAT_MODE = "15"  # Word 2013+ layout: python-docx's template says 14 and Word shows "Compatibility Mode"


def blank_doc():
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = sec.top_margin = sec.bottom_margin = Cm(2.5)
    sec.header_distance = sec.footer_distance = Cm(1.25)
    set_footer_tabs(doc)
    for setting in xp(doc.settings.element, "//w:compatSetting[@w:name='compatibilityMode']"):
        setting.set(qn("w:val"), COMPAT_MODE)
    doc.core_properties.author = doc.core_properties.comments = ""
    return doc


def clear_content(doc):
    """Remove the body content but the last section's properties, then the relationships only that content used."""
    body = doc.element.body
    for el in list(body):
        if el.tag != qn("w:sectPr"):
            body.remove(el)
    used = {v for el in body.iter() for v in el.attrib.values()}
    for rid, rel in list(doc.part.rels.items()):
        kind = rel.reltype.rsplit("/", 1)[-1]
        if kind.startswith("comments") or (rel.reltype in (RT.IMAGE, RT.HYPERLINK) and rid not in used):
            del doc.part.rels[rid]


def new_doc(out, template=None, keep_content=False):
    if template:
        doc = open_doc(template)
        if not keep_content:
            clear_content(doc)
    else:
        doc = blank_doc()
    save_doc(doc, out)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out")
    ap.add_argument("--template")
    ap.add_argument("--keep-content", action="store_true", help="keep the template's body content")
    args = ap.parse_args(argv)
    if args.template and not Path(args.template).is_file():
        ap.error(f"template not found: {args.template}")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    new_doc(args.out, args.template, args.keep_content)
    print(f"new document: {args.out}")


if __name__ == "__main__":
    main()
