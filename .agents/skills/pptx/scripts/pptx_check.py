#!/usr/bin/env python3
"""Check every in-deck page reference ("p. 12", "p. 3-5", "slide 7", "page 4") against the deck:
the target slide must exist, and a clickable reference must link to the slide it names.
Then the geometry lint (.agents/shared/slide_lint.py): text overflow, split words, title wraps, overlaps.
Prints one line per finding; exit code 1 on a wrong reference or a lint error (usable in `just loop`).

Usage: python3 pptx_check.py deck.pptx [--pattern REGEX] [--no-lint]
"""

import argparse
import re
import sys
from pathlib import Path

from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "shared"))
import slide_lint  # noqa: E402

DEFAULT_PATTERN = r"\b(?:p\.|pp\.|page|slide|diapositive)\s*(\d+)(?:\s*[-–]\s*(\d+))?"


def title(slide):
    phs = sorted(
        (p for p in slide.placeholders if p.has_text_frame and p.text_frame.text.strip()), key=lambda p: p.top or 0
    )
    return phs[0].text_frame.text.replace("\n", " ")[:50] if phs else "(no title)"


def shapes(container):
    for sh in container:
        if sh.shape_type == 6:
            yield from shapes(sh.shapes)
        else:
            yield sh


def check(path, pattern=DEFAULT_PATTERN):
    """Return (rows, errors); rows are (ok, slide_no, ref_text, message)."""
    prs = Presentation(path)
    slides = list(prs.slides)
    n = len(slides)
    rx = re.compile(pattern, re.IGNORECASE)
    rows = []
    for i, slide in enumerate(slides, 1):
        for sh in shapes(slide.shapes):
            if not sh.has_text_frame:
                continue
            target = sh.click_action.target_slide
            link = slides.index(target) + 1 if target is not None else None
            for m in rx.finditer(sh.text_frame.text.replace("\u00a0", " ").replace("\u202f", " ")):
                a, b = int(m.group(1)), int(m.group(2)) if m.group(2) else None
                if not 1 <= a <= n or (b is not None and not a <= b <= n):
                    rows.append((False, i, m.group(0), f"out of range: deck has {n} slides"))
                elif link is not None and link != a:
                    rows.append(
                        (False, i, m.group(0), f"text says {a} but links to slide {link} [{title(slides[link - 1])}]")
                    )
                else:
                    span = f" .. [{title(slides[b - 1])}]" if b else ""
                    via = f" (link → {link})" if link else ""
                    rows.append((True, i, m.group(0), f"[{title(slides[a - 1])}]{span}{via}"))
    return rows, sum(1 for r in rows if not r[0])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("deck")
    ap.add_argument("--pattern", default=DEFAULT_PATTERN)
    ap.add_argument("--no-lint", action="store_true", help="skip the geometry lint (slide_lint.py)")
    args = ap.parse_args(argv)
    rows, errors = check(args.deck, args.pattern)
    for ok, i, ref, msg in rows:
        print(f"{'OK ' if ok else 'BAD'} slide {i:>3}  {ref!r:<14} {msg}")
    print(f"{len(rows)} references, {errors} problem(s)")
    if not args.no_lint:
        errors += slide_lint.report(slide_lint.lint_file(args.deck))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
