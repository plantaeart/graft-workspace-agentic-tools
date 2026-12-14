#!/usr/bin/env python3
"""Start a document from scratch: an A4 OpenDocument text with the usual named styles (Heading 1-3, Title, Text body,
Caption, Contents, Header/Footer, Hyperlink, bullet list), or a copy of a template (.ott or .odt) with its body
emptied. The result is a plain .odt, never a template mimetype.

Usage: python3 odt_new.py out.odt [--template corporate.ott]
"""

import argparse
import sys
from pathlib import Path

from lxml import etree

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "shared"))
from odf_core import MIME, Package, sub, xp  # noqa: E402

FONT = "Arial"
NAVY, MUTED, INK = "#1F3A5F", "#8A94A6", "#1F2A37"

# name -> (parent, paragraph props, text props, extra style attributes)
PARAGRAPH_STYLES = {
    "Standard": (None, {}, {"fo:font-size": "11pt", "fo:color": INK}, {"style:class": "text"}),
    "Text_20_body": (
        "Standard",
        {"fo:margin-top": "0cm", "fo:margin-bottom": "0.25cm", "fo:line-height": "120%"},
        {},
        {"style:class": "text"},
    ),
    "Heading": (
        "Standard",
        {"fo:margin-top": "0.6cm", "fo:margin-bottom": "0.2cm", "fo:keep-with-next": "always"},
        {"fo:font-weight": "bold", "fo:color": NAVY},
        {"style:next-style-name": "Text_20_body", "style:class": "text"},
    ),
    "Heading_20_1": (
        "Heading",
        {"fo:margin-top": "0.8cm"},
        {"fo:font-size": "20pt"},
        {"style:default-outline-level": "1", "style:class": "text"},
    ),
    "Heading_20_2": (
        "Heading",
        {},
        {"fo:font-size": "15pt"},
        {"style:default-outline-level": "2", "style:class": "text"},
    ),
    "Heading_20_3": (
        "Heading",
        {},
        {"fo:font-size": "12pt"},
        {"style:default-outline-level": "3", "style:class": "text"},
    ),
    "Title": (
        "Standard",
        {"fo:margin-top": "0cm", "fo:margin-bottom": "0.3cm"},
        {"fo:font-size": "28pt", "fo:font-weight": "bold", "fo:color": NAVY},
        {"style:next-style-name": "Subtitle", "style:class": "chapter"},
    ),
    "Subtitle": (
        "Standard",
        {"fo:margin-bottom": "0.5cm"},
        {"fo:font-size": "14pt", "fo:color": MUTED},
        {"style:next-style-name": "Text_20_body", "style:class": "chapter"},
    ),
    "Caption": (
        "Standard",
        {"fo:margin-top": "0.1cm", "fo:margin-bottom": "0.3cm"},
        {"fo:font-size": "9pt", "fo:font-style": "italic", "fo:color": MUTED},
        {"style:class": "extra"},
    ),
    "Table_20_Contents": ("Standard", {}, {"fo:font-size": "10pt"}, {"style:class": "extra"}),
    "Table_20_Heading": (
        "Table_20_Contents",
        {},
        {"fo:font-weight": "bold"},
        {"style:class": "extra"},
    ),
    "Header": ("Standard", {}, {"fo:font-size": "9pt", "fo:color": MUTED}, {"style:class": "extra"}),
    "Footer": ("Standard", {}, {"fo:font-size": "9pt", "fo:color": MUTED}, {"style:class": "extra"}),
    "Contents_20_Heading": (
        "Heading",
        {},
        {"fo:font-size": "16pt"},
        {"style:class": "index"},
    ),
    "Contents_20_1": ("Standard", {"fo:margin-bottom": "0.1cm"}, {}, {"style:class": "index"}),
    "Contents_20_2": (
        "Standard",
        {"fo:margin-left": "0.6cm", "fo:margin-bottom": "0.1cm"},
        {},
        {"style:class": "index"},
    ),
    "Contents_20_3": (
        "Standard",
        {"fo:margin-left": "1.2cm", "fo:margin-bottom": "0.1cm"},
        {},
        {"style:class": "index"},
    ),
    "List_20_Bullet": ("Text_20_body", {"fo:margin-bottom": "0.1cm"}, {}, {"style:class": "list"}),
}


def _styles(pkg):
    root = pkg.styles
    sub(
        xp(root, "office:font-face-decls")[0],
        "style:font-face",
        {"style:name": FONT, "svg:font-family": FONT, "style:font-family-generic": "swiss"},
    )
    st = xp(root, "office:styles")[0]
    d = sub(st, "style:default-style", {"style:family": "paragraph"})
    sub(d, "style:text-properties", {"style:font-name": FONT, "fo:font-size": "11pt"})
    for name, (parent, para, text, extra) in PARAGRAPH_STYLES.items():
        s = sub(
            st,
            "style:style",
            {
                "style:name": name,
                "style:display-name": name.replace("_20_", " "),
                "style:family": "paragraph",
                **({"style:parent-style-name": parent} if parent else {}),
                **extra,
            },
        )
        if para:
            sub(s, "style:paragraph-properties", para)
        if text:
            sub(s, "style:text-properties", text)
    link = sub(
        st,
        "style:style",
        {"style:name": "Internet_20_link", "style:display-name": "Internet link", "style:family": "text"},
    )
    sub(link, "style:text-properties", {"fo:color": "#2E86C1", "style:text-underline-style": "solid"})
    ls = sub(st, "text:list-style", {"style:name": "List_20_Bullet", "style:display-name": "List Bullet"})
    for lvl in range(1, 4):
        lv = sub(ls, "text:list-level-style-bullet", {"text:level": lvl, "text:bullet-char": "\u2022"})
        pos = sub(lv, "style:list-level-properties", {"text:list-level-position-and-space-mode": "label-alignment"})
        sub(
            pos,
            "style:list-level-label-alignment",
            {
                "text:label-followed-by": "listtab",
                "text:list-tab-stop-position": f"{lvl * 0.8}cm",
                "fo:text-indent": "-0.6cm",
                "fo:margin-left": f"{lvl * 0.8}cm",
            },
        )
    auto = xp(root, "office:automatic-styles")[0]
    pl = sub(auto, "style:page-layout", {"style:name": "Mpm1"})
    sub(
        pl,
        "style:page-layout-properties",
        {
            "fo:page-width": "21cm",
            "fo:page-height": "29.7cm",
            "style:print-orientation": "portrait",
            "fo:margin-top": "2cm",
            "fo:margin-bottom": "2cm",
            "fo:margin-left": "2.5cm",
            "fo:margin-right": "2.5cm",
        },
    )
    sub(
        sub(pl, "style:header-style"),
        "style:header-footer-properties",
        {"fo:min-height": "0cm", "fo:margin-bottom": "0.3cm"},
    )
    sub(
        sub(pl, "style:footer-style"),
        "style:header-footer-properties",
        {"fo:min-height": "0cm", "fo:margin-top": "0.3cm"},
    )
    sub(
        xp(root, "office:master-styles")[0],
        "style:master-page",
        {"style:name": "Standard", "style:page-layout-name": "Mpm1"},
    )


def new_document(out, template=None):
    if template:
        pkg = Package.open(template)
        if pkg.kind != "text":
            raise ValueError(f"template is not a text document: {template}")
        pkg.set_mimetype(MIME["text"])
        for child in list(pkg.body):
            if child.tag.split("}")[1] not in ("sequence-decls", "tracked-changes"):
                pkg.body.remove(child)
    else:
        pkg = Package.new("text")
        _styles(pkg)
    pkg.save(out)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out")
    ap.add_argument("--template")
    args = ap.parse_args(argv)
    if args.template and not Path(args.template).is_file():
        ap.error(f"template not found: {args.template}")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    try:
        new_document(args.out, args.template)
    except (ValueError, etree.XMLSyntaxError) as e:
        ap.error(str(e))
    print(f"new document: {args.out}")


if __name__ == "__main__":
    main()
