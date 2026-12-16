"""Build script of this deck. Every change lives here and is re-applied from source.pptx on each
`just build <deck>`: never edit source.pptx or out/*.pptx by hand.

Order inside the script:
  1. structure: insert / duplicate / delete / move slides (insert from the end so S[i] stays valid)
  2. text edits on existing slides: find(S[i], "start of text") then set_paras / replace / add_para
  3. content of new slides: box, step, arrow, table, bar_chart... (see pptx_kit.py)
  4. page references and internal links last, once the slide order is final
"""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, os.environ.get("PPTX_KIT", str(HERE.parents[2] / ".agents/skills/pptx/scripts")))
sys.path.insert(0, str(HERE.parents[2] / ".agents/shared"))

import pptx_kit  # noqa: E402
from pptx import Presentation  # noqa: E402
from pptx_kit import *  # noqa: E402
from slide_components import bind  # noqa: E402

C = bind(pptx_kit)  # graphical components: C.card, C.flow, C.lanes, C.legend ... (`just gallery`)

prs = Presentation(str(HERE / "source.pptx"))  # python-pptx is typed for str paths
if (HERE / "theme.json").exists():
    use_theme(HERE / "theme.json")
S = list(prs.slides)  # original slides, 0-based: S[0] is slide 1 of source.pptx

# --- 1. structure --------------------------------------------------------------------------

# --- 2. text edits -------------------------------------------------------------------------

# --- 3. new content ------------------------------------------------------------------------

# --- 4. references and links ---------------------------------------------------------------

out = HERE / "out" / f"{HERE.name}.pptx"
out.parent.mkdir(exist_ok=True)
prs.save(str(out))
print(f"built {out} ({len(prs.slides)} slides)")
