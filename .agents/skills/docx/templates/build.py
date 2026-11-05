"""Build script of this document. Every change lives here and is re-applied from the source file on each
`just build <job> <doc>`: never edit source.docx or out/*.docx by hand.

Order inside the script:
  1. structure: insert / delete / move paragraphs, sections and tables (find them by text, not by index)
  2. text edits on existing content: find_para / find_heading + replace / set_text / set_cell
  3. new content: insert_paragraph_after(style=...), add_table, add_image, add_hyperlink, fill_sdt
  4. headers, footers, then references and fields last: bookmarks, add_ref, add_toc, captions
Ends by saving and refresh_fields(), which lets Word update every field and the TOC.
"""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, os.environ.get("DOCX_KIT", str(HERE.parents[2] / ".agents/skills/docx/scripts")))

from docx_kit import *  # noqa: E402

source = next(HERE.glob("source.*"))
doc = open_doc(source)
# Tracked changes are not supported: this stops when the source has any. Ask the user to accept or reject them in
# Word first, or, once the user agreed to untracked edits next to them, pass allow_review_markup=True.
assert_no_review_markup(doc)
if (HERE / "theme.json").exists():
    use_theme(HERE / "theme.json")

# --- 1. structure --------------------------------------------------------------------------

# --- 2. text edits -------------------------------------------------------------------------

# --- 3. new content ------------------------------------------------------------------------

# --- 4. headers, footers, references and fields --------------------------------------------

out = HERE / "out" / f"{HERE.name}{source.suffix}"
out.parent.mkdir(exist_ok=True)
save_doc(doc, out)
refresh_fields(out)
print(f"built {out} ({len(paragraphs(doc))} paragraphs, {len(tables(doc))} tables)")
