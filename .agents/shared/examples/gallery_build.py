"""Gallery build (used by `just gallery [pptx|odp]`): one slide per registered slide component, drawn by its own
@example, under the component's name and the first sentence of its docstring. A visual catalogue to pick a component
from, and a check that every component still renders and passes the lint on both formats.
"""

import importlib
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
FMT = "odp" if (HERE / "source.odp").exists() else "pptx"
sys.path.insert(0, str(ROOT / ".agents/shared"))
sys.path.insert(0, os.environ.get(f"{FMT.upper()}_KIT", str(ROOT / f".agents/skills/{FMT}/scripts")))

from slide_components import EXAMPLES, REGISTRY, bind  # noqa: E402

kit = importlib.import_module(f"{FMT}_kit")
C = bind(kit)
if FMT == "pptx":
    from pptx import Presentation

    prs = Presentation(str(HERE / "source.pptx"))
    W, H = prs.slide_width or 0, prs.slide_height or 0
else:
    prs = kit.open_deck(HERE / "source.odp")
    W, H = prs.size
M = kit.cm(1.2)
blank = kit.layout_named(prs, "Blank")

for name in sorted(REGISTRY):
    s = kit.new_slide(prs, blank)
    first = " ".join((REGISTRY[name].__doc__ or "").split()).split(". ")[0].rstrip(".") + "."
    kit.text(s, M, kit.cm(0.8), W - 2 * M, kit.cm(1.2), [[(name, 28, True, kit.T["primary"])]], anchor="ctr")
    kit.text(s, M, kit.cm(2.1), W - 2 * M, kit.cm(1.6), [[(first, 13, False, kit.T["muted"])]])
    EXAMPLES[name](C, s, M, kit.cm(4.4), W - 2 * M, H - kit.cm(5.6))

out = HERE / "out" / f"{HERE.name}.{FMT}"
out.parent.mkdir(exist_ok=True)
prs.save(str(out))
print(f"built {out} ({len(prs.slides)} slides)")
