"""Demo build: an .odt report created from scratch with fictional content, showing the main kit patterns: title,
table of contents, headings, runs with formatting and a link, bullet list, table with caption, bookmark and
cross-reference, footer with page numbers.
"""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, os.environ.get("ODT_KIT", str(HERE.parents[2] / ".agents/skills/odt/scripts")))

from odt_kit import *  # noqa: E402

doc = open_doc(HERE / "source.odt")

append_paragraph(doc, "Rapport trimestriel", "Title")
append_paragraph(doc, "Données fictives · démo odt", "Subtitle")
toc = append_paragraph(doc, "", "Standard")
add_toc(doc, toc)

append_heading(doc, "Synthèse", 1)
summary = append_paragraph(
    doc,
    ["Le chiffre d'affaires progresse de ", ("18 %", {"bold": True, "color": "success"}), " sur un an ; détail sur ",
     ("le site interne", {"href": "https://example.org"}), "."],
)  # fmt: skip
add_bookmark(doc, summary, "synthese")
append_list(doc, ["Trois régions sur quatre en croissance", "Marge stable", "Pipeline 2027 déjà à 60 %"])

append_heading(doc, "Détail par région", 1)
table = add_table(
    doc,
    [
        ["Région", "T1", "T2", "Évolution"],
        ["Nord", "10", "12", "+20 %"],
        ["Sud", "8", "9", "+12 %"],
        ["Est", "7", "6", "-14 %"],
    ],
    widths=[5, 3.5, 3.5, 4],
)  # fmt: skip
add_caption(table, "Tableau", "Chiffre d'affaires par région (M€)")
back = append_paragraph(doc, "Retour à la synthèse : ")
add_ref(doc, back, "synthese")

set_header_footer_text(doc, "Rapport trimestriel · page {page} sur {pages}")
refresh_fields(doc)

out = HERE / "out" / f"{HERE.name}.odt"
out.parent.mkdir(exist_ok=True)
save_doc(doc, out)
print(f"built {out}")
