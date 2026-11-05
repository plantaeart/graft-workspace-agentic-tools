"""Demo build (used by `just demo`): a deck created from scratch with fictional content, showing the
main kit patterns: title slide, chevron chain, timeline + illustrative curve, KPI + native chart,
grouped matrix, and an internal link with a page reference.
"""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, os.environ.get("PPTX_KIT", str(HERE.parents[2] / ".agents/skills/pptx/scripts")))

from pptx import Presentation  # noqa: E402
from pptx_kit import *  # noqa: E402

prs = Presentation(str(HERE / "source.pptx"))
W, H = prs.slide_width, prs.slide_height
assert W is not None and H is not None
M = cm(1.2)  # outer margin
CW = W - 2 * M  # content width
TOP = cm(4.2)  # content starts under the title

title_layout = layout_named(prs, "Title Slide")
only_title = layout_named(prs, "Title Only")


def content_slide(title):
    s = new_slide(prs, only_title, title)
    t = s.shapes.title  # placed by the layout (pptx_new rescales layouts to 16:9)
    assert t is not None
    for p in t.text_frame.paragraphs:
        for r in p.runs:
            r.font.size, r.font.bold = Pt(30), True
            r.font.color.rgb = RGBColor.from_string(T["primary"])
    return s


# 1. title
s = new_slide(prs, title_layout, "Migration du SI de facturation", "Bilan à mi-parcours · démo pptx-agentic")

# 2. chevron chain: a sequence of stages
s = content_slide("Cinq étapes, de l'audit à la mise en service")
stages = [
    ("Audit", "Code, données et dépendances inventoriés"),
    ("Cadrage", "Backlog découpé, environnement prêt"),
    ("Migration", "Modules migrés par lots, tests en continu"),
    ("Recette", "Parcours métier validés par les référents"),
    ("Bascule", "Mise en service et suivi des incidents"),
]
for i, ((x, w), (name, body)) in enumerate(zip(cols(5, M, CW, cm(0.15)), stages, strict=True)):
    step(s, x, TOP, w, cm(1.5), name, first=i == 0, fill="secondary" if i == 2 else "primary")
    box(s, x, TOP + cm(1.8), w, cm(4.2), [[(body, 13, False, None)]], anchor="t", ins=(cm(0.3), cm(0.3), cm(0.25), 0))
box(
    s,
    M,
    TOP + cm(6.6),
    CW,
    cm(1.6),
    [[("Le lot 3 (en bleu) est en cours : voir le détail p. 4", 15, True, None, "c")]],
    fill="primary",
    line=None,
)
ref_box = s.shapes[-1]

# 3. timeline + illustrative curve
s = content_slide("La vélocité a progressé à chaque lot")
xs = [M + cm(2) + i * (CW - cm(4)) // 3 for i in range(4)]
arrow(s, M, TOP + cm(0.8), M + CW, TOP + cm(0.8), color="border", w=38100)
for i, (x, col) in enumerate(zip(xs, ["danger", "warning", "success", "success"], strict=True)):
    circle(s, x, TOP + cm(0.8), cm(0.8), str(i + 1), fill=col)
    text(s, x - cm(2), TOP - cm(0.4), cm(4), cm(0.6), [[(f"Lot {i + 1}", 13, True, T["text"], "c")]])
curve(s, s_curve(M + cm(1), TOP + cm(6.5), M + CW - cm(1), TOP + cm(2)), w=34925)
text(
    s,
    M + cm(1),
    TOP + cm(2),
    cm(8),
    cm(1.2),
    [[("Vélocité de l'équipe", 13, True, T["secondary"])], [("courbe illustrative", 10, False, T["muted"])]],
)

# 4. KPI + native chart
s = content_slide("Le lot 3 concentre la moitié des écrans restants")
bar_chart(
    s,
    M,
    TOP,
    cm(19),
    cm(9),
    ["Lot 1", "Lot 2", "Lot 3", "Lot 4"],
    [42, 58, 121, 19],
    ["primary", "primary", "secondary", "primary"],
)
box(
    s,
    M + cm(20),
    TOP,
    CW - cm(20),
    cm(9),
    [[("50 %", 44, True, T["accent"], "c")], [("des écrans restants sont dans le lot 3", 14, False, None, "c")]],
    fill="primary",
    line=None,
)
detail = s

# 5. grouped matrix
s = content_slide("Qui fait quoi pendant la migration")
rows = [
    ["", "Activité", "Propose", "Décide", "Valide"],
    ["", "Découpage du lot", "Agent", "Tech lead", "PO"],
    ["", "Spécifications", "Agent", "PO", "Référent métier"],
    ["", "Implémentation", "Agent", "Dev", "Dev"],
    ["", "Tests", "Agent", "Dev", "CI"],
    ["", "Recette", "Référent métier", "PO", "Chef de projet"],
]
tbl = table(s, rows, M, TOP, [cm(1.2), cm(9), cm(6), cm(6), CW - cm(22.2)], row_h=cm(1))
merge_label(tbl, 0, 1, 2, "Cadrer", fill="primary")
merge_label(tbl, 0, 3, 4, "Construire", fill="secondary")
merge_label(tbl, 0, 5, 5, "Livrer", fill="accent")

link_to(ref_box, detail)

out = HERE / "out" / f"{HERE.name}.pptx"
out.parent.mkdir(exist_ok=True)
prs.save(str(out))
print(f"built {out} ({len(prs.slides)} slides)")
