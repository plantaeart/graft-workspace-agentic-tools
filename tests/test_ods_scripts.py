import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import ods_inventory
import ods_kit as k
import ods_new
import ods_theme
import pytest
from odf_core import Package, xp

REPO = Path(__file__).resolve().parents[1]
needs_lo = pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice not on PATH")


def script(name, *args, env=None):
    return subprocess.run(
        [sys.executable, str(REPO / ".agents/skills/ods/scripts" / name), *map(str, args)],
        capture_output=True,
        text=True,
        env=env,
    )


@pytest.fixture
def book(tmp_path):
    path = tmp_path / "s.ods"
    ods_new.new_workbook(path)
    wb = k.open_workbook(path)
    ws = wb["Sheet1"]
    k.write_table(
        ws, "A1", [["Region", "Q1", "Q2", "Total"], ["North", 120, 135, "=B2+C2"], ["South", 98, 91, "=B3+C3"]]
    )
    k.set_number_format(ws, "B2:D3", "#,##0")
    k.set_values(ws, {"A5": "Rate", "B5": 0.2})
    k.restyle(k.cell(ws, "A5"), bold=True, fill="surface")
    k.add_named_range(ws, "Rate", "B5")
    k.merge_cells(ws, "A7:B7")
    k.cell(ws, "A7").value = "merged"
    k.add_validation_list(ws, "C7", ["x", "y"])
    k.add_conditional_fill(ws, "D2:D3", "D2>200", "success")
    k.freeze(ws, "A2")
    k.set_column_width(ws, "A", 4)
    k.add_excel_table(ws, "A1:D3", "Sales")
    k.add_bar_chart(ws, "F2", "A2:A3", "B1:C3", title="Sales")
    wb.save(path)
    return path


def test_new_from_template_keeps_sheets_and_becomes_a_plain_workbook(book, tmp_path):
    tpl = tmp_path / "t.ots"
    pkg = Package.open(book)
    pkg.set_mimetype("application/vnd.oasis.opendocument.spreadsheet-template")
    pkg.save(tpl)
    out = tmp_path / "o.ods"
    ods_new.new_workbook(out, template=tpl)
    assert Package.open(out).mimetype == "application/vnd.oasis.opendocument.spreadsheet"
    book = k.open_workbook(out)
    assert k.cell(book["Sheet1"], "A1").value == "Region"
    assert zipfile.ZipFile(out).infolist()[0].filename == "mimetype"
    other = tmp_path / "x.odt"
    Package.new("text").save(other)
    with pytest.raises(ValueError, match="not a spreadsheet"):
        ods_new.new_workbook(tmp_path / "y.ods", template=other)


def test_inventory_lists_sheets_formulas_formats_and_objects(book):
    md = ods_inventory.inventory(book)
    assert "- Rate: $Sheet1.$B$5" in md
    assert "- Sales: Sheet1.A1:.D3" in md
    assert "freeze panes: A2" in md
    assert "merged: A7:B7" in md
    assert "D2==B2+C2 (not calculated) [#,##0]" in md
    assert "conditional format Sheet1.D2:Sheet1.D3: formula-is([.D2]>200)" in md
    assert "chart column: categories=['North', 'South']" in md
    assert "A5='Rate'" in md
    assert "A1='Region'" not in ods_inventory.inventory(book, only="Nope")


def test_theme_reports_palette_fonts_and_formats(book):
    data = ods_theme.extract(book)
    assert data["palette"]["primary"] == "1F3A5F"
    assert data["number_formats"] == {"#,##0": 6}
    assert data["fonts"] == ["Arial"]


def test_check_flags_uncalculated_formulas_missing_sheets_and_errors(tmp_path):
    path = tmp_path / "bad.ods"
    ods_new.new_workbook(path)
    wb = k.open_workbook(path)
    ws = wb["Sheet1"]
    k.set_values(ws, {"A1": 2, "A2": "=A1*A1", "A3": "=Nowhere!A1+1", "A4": "=A1*37"})
    el = k.cell(ws, "A2").element()
    el.set(k.q("office:value-type"), "float")
    el.set(k.q("office:value"), "4")
    err = k.cell(ws, "B1").element()
    err.set(k.q("table:formula"), "of:=[.A1]/0")
    err.set(k.q("office:value-type"), "string")
    err.set(k.q("calcext:value-type"), "error")
    k.sub(err, "text:p", text="#DIV/0!")
    k.add_named_range(ws, "Gone", "C1")
    xp(wb.pkg.body, "table:named-expressions/table:named-range")[0].set(k.q("table:cell-range-address"), "$#REF!.$A$1")
    wb.save(path)
    res = script("ods_check.py", path)
    assert res.returncode == 1
    for expected in (
        "Sheet1!B1: error value '#DIV/0!'",
        "Sheet1!A3: formula =Nowhere!A1+1 has no calculated value",
        "Sheet1!A3: =Nowhere!A1+1 uses missing sheet 'Nowhere'",
        "Sheet1!A4: formula =A1*37 has no calculated value",
        "named range 'Gone' points at #REF!",
        "Sheet1!A4: formula with hard-coded number(s) ['37']",
    ):
        assert expected in res.stdout, expected
    assert "Sheet1!A2:" not in res.stdout  # calculated and valid


@needs_lo
def test_check_passes_after_recalc(book):
    assert script("ods_check.py", book).returncode == 1  # formulas never calculated
    assert k.recalc(book)
    res = script("ods_check.py", book)
    assert res.returncode == 0, res.stdout
    assert "0 problem(s)" in res.stdout


@needs_lo
def test_decompile_then_rebuild_keeps_the_workbook(book, tmp_path):
    k.recalc(book)
    gen = tmp_path / "build_from_scratch.py"
    assert script("ods_decompile.py", book, "-o", gen).returncode == 0
    built = subprocess.run(
        [sys.executable, str(gen)],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env={
            "ODS_KIT": str(REPO / ".agents/skills/ods/scripts"),
            "PATH": str(Path(shutil.which("soffice") or "/usr/bin/soffice").parent) + ":/usr/bin",
        },
    )
    assert built.returncode == 0, built.stderr
    out = next((tmp_path / "out").glob("*.ods"))
    a, b = ods_inventory.inventory(book), ods_inventory.inventory(out)
    assert a.split("## Sheet")[1].split("top 25 rows:")[1] == b.split("## Sheet")[1].split("top 25 rows:")[1]
    for part in ("freeze panes: A2", "merged: A7:B7", "- Rate:", "- Sales:", "conditional format", "chart column"):
        assert part in b, part
    assert k.read_values(out)[1][3] == 255
