#!/usr/bin/env python3
"""Start a deck from scratch: a 16:9 (33.867 x 19.05 cm, like the pptx kit) OpenDocument presentation with four named
master pages (Title Slide, Title Only, Title and Content, Blank), or a copy of a template (.otp or .odp) with its slides
removed. The result is a plain .odp, never a template mimetype.

Usage: python3 odp_new.py out.odp [--template corporate.otp] [--keep-slides]
"""

import argparse
import sys
from pathlib import Path

from lxml import etree

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "shared"))
from odf_core import MIME, Package, sub, xp  # noqa: E402

W, H = 33.867, 19.05
FONT = "Arial"

# layout -> placeholders (class, x, y, w, h, pt, bold, colour, align)
LAYOUTS = {
    "Title Slide": [
        ("title", 2.4, 6.0, W - 4.8, 3.4, 40, True, "#1F3A5F", "center"),
        ("subtitle", 2.4, 9.8, W - 4.8, 2.4, 20, False, "#8A94A6", "center"),
    ],
    "Title Only": [("title", 1.2, 0.9, W - 2.4, 2.6, 30, True, "#1F3A5F", "start")],
    "Title and Content": [
        ("title", 1.2, 0.9, W - 2.4, 2.6, 30, True, "#1F3A5F", "start"),
        ("outline", 1.2, 4.2, W - 2.4, 13.2, 20, False, "#1F2A37", "start"),
    ],
    "Blank": [],
}


def encode(name):
    """ODF style name of a master page: LibreOffice writes spaces as _20_ and finds the placeholder styles
    '<master>-title', '<master>-subtitle', '<master>-outline1' by that name."""
    return name.replace(" ", "_20_")


def _styles(pkg):
    """Fonts, graphic defaults, presentation styles, page layout and the master pages."""
    root = pkg.styles
    sub(
        xp(root, "office:font-face-decls")[0],
        "style:font-face",
        {"style:name": FONT, "svg:font-family": FONT, "style:font-family-generic": "swiss"},
    )
    st = xp(root, "office:styles")[0]
    d = sub(st, "style:default-style", {"style:family": "graphic"})
    sub(d, "style:paragraph-properties", {"style:writing-mode": "lr-tb"})
    sub(d, "style:text-properties", {"style:font-name": FONT, "fo:font-size": "18pt", "fo:color": "#1F2A37"})
    g = sub(st, "style:style", {"style:name": "standard", "style:family": "graphic"})
    sub(g, "style:graphic-properties", {"draw:stroke": "none", "draw:fill": "none"})
    for layout, phs in LAYOUTS.items():
        for cls, _x, _y, _w, _h, size, bold, color, align in phs:
            name = f"{encode(layout)}-{'outline1' if cls == 'outline' else cls}"
            p = sub(
                st,
                "style:style",
                {"style:name": name, "style:display-name": name.replace("_20_", " "), "style:family": "presentation"},
            )
            sub(p, "style:graphic-properties", {"draw:stroke": "none", "draw:fill": "none", "fo:min-height": "1cm"})
            sub(p, "style:paragraph-properties", {"fo:text-align": align})
            weight = "bold" if bold else "normal"
            sub(p, "style:text-properties", {"fo:font-size": f"{size}pt", "fo:font-weight": weight, "fo:color": color})
    ls = sub(st, "text:list-style", {"style:name": "ListBullet"})
    for lvl in range(1, 4):
        lv = sub(
            ls,
            "text:list-level-style-bullet",
            {"text:level": lvl, "text:bullet-char": "\u2022", "text:bullet-relative-size": "100%"},
        )
        pos = sub(lv, "style:list-level-properties", {"text:list-level-position-and-space-mode": "label-alignment"})
        sub(
            pos,
            "style:list-level-label-alignment",
            {
                "text:label-followed-by": "listtab",
                "text:list-tab-stop-position": f"{lvl * 0.9}cm",
                "fo:text-indent": "-0.9cm",
                "fo:margin-left": f"{lvl * 0.9}cm",
            },
        )
    dp = sub(
        xp(root, "office:automatic-styles")[0], "style:style", {"style:name": "Mdp1", "style:family": "drawing-page"}
    )
    sub(
        dp,
        "style:drawing-page-properties",
        {"draw:background-size": "border", "draw:fill": "solid", "draw:fill-color": "#FFFFFF"},
    )
    sub(
        xp(root, "office:automatic-styles")[0],
        "style:page-layout",
        {"style:name": "PM1"},
    )
    pl = xp(root, "office:automatic-styles/style:page-layout")[0]
    sub(
        pl,
        "style:page-layout-properties",
        {
            "fo:margin-top": "0cm",
            "fo:margin-bottom": "0cm",
            "fo:margin-left": "0cm",
            "fo:margin-right": "0cm",
            "fo:page-width": f"{W}cm",
            "fo:page-height": f"{H}cm",
            "style:print-orientation": "landscape",
        },
    )
    ms = xp(root, "office:master-styles")[0]
    for name, phs in LAYOUTS.items():
        mp = sub(
            ms,
            "style:master-page",
            {
                "style:name": encode(name),
                "style:display-name": name,
                "style:page-layout-name": "PM1",
                "draw:style-name": "Mdp1",
            },
        )
        for cls, x, y, w, h, *_ in phs:
            fr = sub(
                mp,
                "draw:frame",
                {
                    "presentation:style-name": f"{encode(name)}-{'outline1' if cls == 'outline' else cls}",
                    "draw:layer": "backgroundobjects",
                    "svg:x": f"{x}cm",
                    "svg:y": f"{y}cm",
                    "svg:width": f"{w}cm",
                    "svg:height": f"{h}cm",
                    "presentation:class": cls,
                    "presentation:placeholder": "true",
                },
            )
            tb = sub(fr, "draw:text-box")
            sub(tb, "text:p", text="Title" if cls == "title" else "Text")
    return ms


def new_deck(out, template=None, keep_slides=False):
    if template:
        pkg = Package.open(template)
        if pkg.kind != "presentation":
            raise ValueError(f"template is not a presentation: {template}")
        pkg.set_mimetype(MIME["presentation"])
        if not keep_slides:
            for page in xp(pkg.body, "draw:page"):
                pkg.body.remove(page)
    else:
        pkg = Package.new("presentation")
        _styles(pkg)
        pkg.xml("META-INF/manifest.xml")
    pkg.save(out)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out")
    ap.add_argument("--template")
    ap.add_argument("--keep-slides", action="store_true")
    args = ap.parse_args(argv)
    if args.template and not Path(args.template).is_file():
        ap.error(f"template not found: {args.template}")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    try:
        new_deck(args.out, args.template, args.keep_slides)
    except (ValueError, etree.XMLSyntaxError) as e:
        ap.error(str(e))
    print(f"new deck: {args.out}")


if __name__ == "__main__":
    main()
