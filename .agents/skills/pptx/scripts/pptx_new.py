#!/usr/bin/env python3
"""Start a deck from scratch: from a template (.pptx or .potx) with its slides removed, or from the
python-pptx default master resized to 16:9.

Usage: python3 pptx_new.py out.pptx [--template corporate.potx] [--keep-slides]
"""

import argparse
import tempfile
import zipfile
from pathlib import Path

from pptx import Presentation

WIDE = (12192000, 6858000)  # 33.867 × 19.05 cm, PowerPoint's default 16:9

POTX_CT = "application/vnd.openxmlformats-officedocument.presentationml.template.main+xml"
PPTX_CT = "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"


def potx_to_pptx(src, dst):
    """python-pptx refuses .potx: rewrite the main part's content type."""
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "[Content_Types].xml":
                data = data.replace(POTX_CT.encode(), PPTX_CT.encode())
            zout.writestr(item, data)


def drop_all_slides(prs):
    lst = prs.slides._sldIdLst
    for el in list(lst):
        prs.part.drop_rel(el.rId)
        lst.remove(el)


def new_deck(out, template=None, keep_slides=False):
    if template:
        src = Path(template)
        with tempfile.TemporaryDirectory() as tmp:
            if src.suffix.lower() == ".potx":
                conv = Path(tmp) / "template.pptx"
                potx_to_pptx(src, conv)
                src = conv
            prs = Presentation(str(src))
            if not keep_slides:
                drop_all_slides(prs)
            prs.save(str(out))
    else:
        prs = Presentation()
        resize(prs, *WIDE)
        prs.save(str(out))
    return out


def resize(prs, width, height):
    """Change the slide size and scale master + layout shapes with it (python-pptx only sets the size,
    leaving 4:3 placeholders stranded on the left of a 16:9 slide)."""
    sx, sy = width / prs.slide_width, height / prs.slide_height
    for master in prs.slide_masters:
        for container in (master, *master.slide_layouts):
            for sh in container.shapes:
                # A layout placeholder without its own xfrm inherits the master's (scaled once, there). Setting
                # one coordinate on it would create an xfrm with the other three at 0.
                if not sh._element.xpath("./p:spPr/a:xfrm | ./p:grpSpPr/a:xfrm | ./p:xfrm"):
                    continue
                x, y, w, h = sh.left, sh.top, sh.width, sh.height
                sh.left, sh.top, sh.width, sh.height = round(x * sx), round(y * sy), round(w * sx), round(h * sy)
    prs.slide_width, prs.slide_height = width, height


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out")
    ap.add_argument("--template")
    ap.add_argument("--keep-slides", action="store_true", help="keep the template's example slides")
    args = ap.parse_args(argv)
    if args.template and not Path(args.template).is_file():
        ap.error(f"template not found: {args.template}")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    new_deck(args.out, args.template, args.keep_slides)
    print(f"new deck: {args.out}")


if __name__ == "__main__":
    main()
