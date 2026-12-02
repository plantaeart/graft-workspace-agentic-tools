"""Build script of this document. Every change lives here and is re-applied from source.odt on each
`just build <doc>`: never edit source.odt or out/*.odt by hand.

Order inside the script:
  1. structure: delete / insert sections and paragraphs (find_heading, section_blocks, insert_paragraph_after)
  2. text edits: find_para(doc, "start of text") then replace / set_text; tables: find_table / set_cell / add_row
  3. new content: add_table, add_image, add_hyperlink, add_caption, add_toc... (see odt_kit.py)
  4. references last: bookmarks, cross-references, then refresh_fields(doc)
"""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, os.environ.get("ODT_KIT", str(HERE.parents[2] / ".agents/skills/odt/scripts")))

from odt_kit import *  # noqa: E402

doc = open_doc(HERE / "source.odt")
assert_no_review_markup(doc)  # tracked changes are not supported: accept or reject them first
if (HERE / "theme.json").exists():
    use_theme(HERE / "theme.json")

# --- 1. structure --------------------------------------------------------------------------

# --- 2. text edits -------------------------------------------------------------------------

# --- 3. new content ------------------------------------------------------------------------

# --- 4. references and fields --------------------------------------------------------------

refresh_fields(doc)
out = HERE / "out" / f"{HERE.name}.odt"
out.parent.mkdir(exist_ok=True)
save_doc(doc, out)
print(f"built {out}")
