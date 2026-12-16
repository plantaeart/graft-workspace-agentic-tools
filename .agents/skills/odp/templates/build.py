"""Build script of this deck. Every change lives here and is re-applied from source.odp on each
`just build <deck>`: never edit source.odp or out/*.odp by hand.

Order inside the script:
  1. structure: insert / duplicate / delete / move slides (insert from the end so S[i] stays valid)
  2. text edits on existing slides: find(S[i], "start of text") then set_paras / replace / add_para
  3. content of new slides: box, step, arrow, table, bar_chart... (see odp_kit.py)
  4. page references and internal links last, once the slide order is final
"""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, os.environ.get("ODP_KIT", str(HERE.parents[2] / ".agents/skills/odp/scripts")))
sys.path.insert(0, str(HERE.parents[2] / ".agents/shared"))

import odp_kit  # noqa: E402
from odp_kit import *  # noqa: E402
from slide_components import bind  # noqa: E402

C = bind(odp_kit)  # graphical components: C.card, C.flow, C.lanes, C.legend ... (`just gallery odp`)

prs = open_deck(HERE / "source.odp")
if (HERE / "theme.json").exists():
    use_theme(HERE / "theme.json")
S = list(prs.slides)  # original slides, 0-based: S[0] is slide 1 of source.odp

# --- 1. structure --------------------------------------------------------------------------

# --- 2. text edits -------------------------------------------------------------------------

# --- 3. new content ------------------------------------------------------------------------

# --- 4. references and links ---------------------------------------------------------------

out = HERE / "out" / f"{HERE.name}.odp"
out.parent.mkdir(exist_ok=True)
prs.save(out)
print(f"built {out} ({len(prs.slides)} slides)")
