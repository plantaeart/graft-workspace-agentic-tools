import subprocess
import sys
import zipfile
from pathlib import Path

import odt_inventory
import odt_kit as k
import odt_new
import odt_theme
import pytest
from odf_core import Package, xp

REPO = Path(__file__).resolve().parents[1]


def script(name, *args, env=None):
    return subprocess.run(
        [sys.executable, str(REPO / ".agents/skills/odt/scripts" / name), *map(str, args)],
        capture_output=True,
        text=True,
        env=env,
    )


@pytest.fixture
def report(tmp_path):
    path = tmp_path / "r.odt"
    odt_new.new_document(path)
    d = k.open_doc(path)
    k.append_paragraph(d, "Report", "Title")
    toc = k.append_paragraph(d, "", "Standard")
    k.add_toc(d, toc)
    k.append_heading(d, "Summary", 1)
    p = k.append_paragraph(
        d, ["Growth ", ("18 %", {"bold": True, "color": "danger"}), " see ", ("site", {"href": "https://e.org"})]
    )
    k.add_bookmark(d, p, "sum")
    k.append_list(d, ["one", "two"])
    t = k.add_table(d, [["Region", "Q1"], ["North", "10"]], widths=[8, 8])
    k.add_caption(t, "Table", "Sales")
    k.set_header_footer_text(d, "Report · {page} / {pages}")
    k.refresh_fields(d)
    d.save(path)
    return path


def test_new_from_template_keeps_styles_and_empties_the_body(report, tmp_path):
    tpl = tmp_path / "t.ott"
    pkg = Package.open(report)
    pkg.set_mimetype("application/vnd.oasis.opendocument.text-template")
    pkg.save(tpl)
    out = tmp_path / "o.odt"
    odt_new.new_document(out, template=tpl)
    again = Package.open(out)
    assert again.mimetype == "application/vnd.oasis.opendocument.text"
    assert not xp(again.body, "text:p | text:h | table:table")
    assert "Heading 1" in k.style_names(k.open_doc(out))
    assert zipfile.ZipFile(out).infolist()[0].filename == "mimetype"
    with pytest.raises(ValueError, match="not a text document"):
        odt_new.new_document(tmp_path / "x.odt", template=_other_kind(tmp_path))


def _other_kind(tmp_path):
    p = tmp_path / "s.ods"
    Package.new("spreadsheet").save(p)
    return p


def test_inventory_lists_blocks_styles_links_and_tables(report):
    md = odt_inventory.inventory(report)
    assert "- [4] H1 (Heading 1): Summary" in md
    assert "links: https://e.org; bookmarks: sum" in md
    assert "| Region | Q1 |" in md
    assert "table of contents: Summary" in md
    assert "footer: Report · 1 / 1" in md


def test_theme_reads_page_styles_and_palette(report):
    data = odt_theme.extract(report)
    assert data["page"]["page-width"] == "21cm"
    assert data["styles"]["Heading 1"]["font_size"] == "20pt"
    assert data["styles"]["Heading 1"]["outline_level"] == "1"
    assert data["palette"]["primary"] is not None or data["palette"]["text"] == "1F3A5F"


def test_check_passes_a_clean_document(report):
    res = script("odt_check.py", report)
    assert res.returncode == 0, res.stdout
    assert "0 error(s), 0 warning(s)" in res.stdout


def test_check_reports_each_defect_class(tmp_path):
    path = tmp_path / "bad.odt"
    odt_new.new_document(path)
    d = k.open_doc(path)
    k.append_heading(d, "Top", 1)
    k.append_heading(d, "Deep", 3)
    k.append_heading(d, "", 2)
    p = k.append_paragraph(d, "TODO fill this {{ name }}")
    k.add_hyperlink(d, p, " jump", anchor="missing")
    k.sub(p, "text:bookmark-ref", {"text:ref-name": "gone", "text:reference-format": "text"}, text="x")
    toc = k.append_paragraph(d, "", "Standard")
    k.add_toc(d, toc)
    k.append_heading(d, "Added after the TOC", 1)
    for _ in range(3):
        k.append_paragraph(d, "")
    d.save(path)
    res = script("odt_check.py", path)
    assert res.returncode == 1
    out = res.stdout
    for expected in (
        "placeholder 'TODO'",
        "placeholder '{{ name }}'",
        "empty heading",
        "reference to missing bookmark 'gone'",
        "link to missing bookmark 'missing'",
        "table of contents does not list:",
        "Added after the TOC",
        "heading level jumps from 1 to 3",
        "3 or more empty paragraphs",
    ):
        assert expected in out, expected


def test_decompile_then_rebuild_keeps_content(report, tmp_path):
    (tmp_path / "source.odt").write_bytes(report.read_bytes())
    gen = tmp_path / "build_from_scratch.py"
    assert script("odt_decompile.py", report, "-o", gen).returncode == 0
    built = subprocess.run(
        [sys.executable, str(gen)],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env={"ODT_KIT": str(REPO / ".agents/skills/odt/scripts"), "PATH": ""},
    )
    assert built.returncode == 0, built.stderr
    out = next((tmp_path / "out").glob("*.odt"))
    a, b = odt_inventory.inventory(report).split("## Content")[1], odt_inventory.inventory(out).split("## Content")[1]
    assert a == b
    assert "Report · 1 / 1" in odt_inventory.inventory(out)
