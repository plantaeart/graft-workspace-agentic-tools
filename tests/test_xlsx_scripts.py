# pyright: reportArgumentType=false, reportCallIssue=false, reportOptionalMemberAccess=false
# (xlsxwriter takes A1 strings through decorators that type checkers cannot see)
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import openpyxl
import pytest
import xlsx_inventory as inventory
import xlsx_kit
import xlsx_new as new
import xlsx_theme as theme
import xlsxwriter


def sales_book(tmp_path):
    path = tmp_path / "sales.xlsx"
    wb = xlsxwriter.Workbook(str(path))
    head = wb.add_format({"bold": True, "bg_color": "#0A2342", "font_color": "#FFFFFF"})
    pct = wb.add_format({"num_format": "0.0%"})
    ws = wb.add_worksheet("Data")
    ws.write_row("A1", ["Item", "Net", "Share"], head)
    for r in range(2, 8):
        ws.write(f"A{r}", f"item {r}")
        ws.write(f"B{r}", r * 10)
        ws.write_formula(f"C{r}", f"=B{r}/SUM($B$2:$B$7)", pct, 0.1)
    ws.freeze_panes(1, 0)
    ws.merge_range("E1:F1", "merged", head)
    ws.set_column("A:A", 24)
    ws.add_table("H1:I3", {"name": "Tbl", "columns": [{"header": "k"}, {"header": "v"}]})
    ws.data_validation("B2:B7", {"validate": "list", "source": ["a", "b"]})
    chart = wb.add_chart({"type": "column"})
    chart.add_series({"values": "=Data!$B$2:$B$7"})
    ws.insert_chart("K2", chart)
    wb.define_name("Total", "=Data!$B$2")
    wb.add_worksheet("Empty").hide()
    wb.close()
    return path


def test_blank_workbook_has_one_sheet_and_opens(tmp_path):
    out = new.new_workbook(tmp_path / "b.xlsx")
    assert openpyxl.load_workbook(out).sheetnames == ["Sheet1"]


def test_xltx_template_becomes_a_workbook_and_xlsx_is_copied(tmp_path):
    base = sales_book(tmp_path)
    xltx = tmp_path / "t.xltx"
    with zipfile.ZipFile(base) as zin, zipfile.ZipFile(xltx, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "[Content_Types].xml":
                data = data.replace(new.XLSX_CT.encode(), new.XLTX_CT.encode())
            zout.writestr(item, data)
    out = new.new_workbook(tmp_path / "from_t.xlsx", xltx)
    with zipfile.ZipFile(out) as z:
        types = z.read("[Content_Types].xml").decode()
    assert new.XLSX_CT in types and new.XLTX_CT not in types
    assert openpyxl.load_workbook(out).sheetnames == ["Data", "Empty"]
    assert new.new_workbook(tmp_path / "copy.xlsx", base).read_bytes() == base.read_bytes()
    with pytest.raises(ValueError, match="template must be"):
        new.new_workbook(tmp_path / "x.xlsx", tmp_path / "t.xlsm")


def test_new_cli_rejects_a_missing_template(tmp_path):
    with pytest.raises(SystemExit):
        new.main([str(tmp_path / "x.xlsx"), "--template", str(tmp_path / "nope.xltx")])


def test_inventory_lists_at_risk_objects_first_and_sheet_facts(tmp_path):
    md = inventory.inventory(sales_book(tmp_path))
    assert md.index("## AT-RISK OBJECTS") < md.index("## Sheet: Data")
    assert "**charts**" in md and "- Data: " in md
    assert "`Total` = Data!$B$2" in md
    assert "freeze panes: A2" in md and "merged: E1:F1" in md and "table `Tbl` H1:I3" in md
    assert "validation B2:B7: list" in md and "column widths: A=24.7" in md
    assert "state hidden" in md and "formulas: 6 (6 with a stored value)" in md
    assert "C2 =B2/SUM($B$2:$B$7) → 0.1 [0.0%]" in md  # formula, stored value and number format of the cell


def test_inventory_bounds_rows_and_filters_sheets(tmp_path):
    path = sales_book(tmp_path)
    md = inventory.inventory(path, only="Data", max_rows=2)
    assert "first 2 rows" in md and "- 2: A2 'item 2'" in md and "item 3" not in md
    assert "## Sheet: Empty" not in md
    assert "## Sheet: Empty" in inventory.inventory(path)


def test_inventory_says_so_when_nothing_is_at_risk(tmp_path):
    out = new.new_workbook(tmp_path / "b.xlsx")
    assert "none: openpyxl round-trips" in inventory.inventory(out)


def test_inventory_flags_a_workbook_that_was_never_recalculated(tmp_path):
    assert "never recalculated" in inventory.inventory(sales_book(tmp_path))  # xlsxwriter sets fullCalcOnLoad


def test_theme_palette_header_and_formats_come_from_the_workbook(tmp_path):
    data = theme.extract(sales_book(tmp_path))
    assert data["palette"]["primary"] == "0A2342"
    assert data["header_style"] == {"bold": True, "fill": "0A2342", "font_color": "FFFFFF"}
    assert data["number_formats"] == {"0.0%": 6}
    assert data["column_widths"] == {25: 1}
    assert data["theme_colors"]["accent1"] and data["fonts"]["minorFont"]
    assert data["sheets"] == ["Data", "Empty"]


def test_theme_resolves_theme_indexed_colours_with_tint():
    colors = {"lt1": "FFFFFF", "dk1": "000000", "accent1": "FF0000"}
    from openpyxl.styles.colors import Color

    assert theme.resolve(Color(theme=4), colors) == "FF0000"  # index 4 is accent1
    assert theme.resolve(Color(theme=1), colors) == "000000"  # index 1 is dk1, not lt1
    assert theme.resolve(Color(theme=4, tint=0.5), colors) == "FF8080"
    assert theme.resolve(Color(rgb="FF1F3A5F"), colors) == "1F3A5F"
    assert theme.resolve(Color(indexed=2), colors) == "FF0000"
    assert theme.resolve(Color(theme=4), {}) is None


@pytest.mark.parametrize("skeleton", ["build.py", "build_blank.py"])
def test_build_skeletons_run_untouched_and_survive_missing_excel(tmp_path, skeleton):
    kit_dir = Path(xlsx_kit.__file__).parent
    doc = tmp_path / "work" / "job" / "doc"
    doc.mkdir(parents=True)
    new.new_workbook(doc / "source.xlsx")
    shutil.copy(kit_dir.parent / "templates" / skeleton, doc / "build.py")
    env = {"XLSX_KIT": str(kit_dir), "PATH": str(Path(sys.executable).parent)}  # no powershell.exe: recalc must skip
    run = subprocess.run([sys.executable, doc / "build.py"], env=env, capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    assert "recalc skipped" in run.stderr and "built" in run.stdout
    assert openpyxl.load_workbook(doc / "out" / "doc.xlsx").sheetnames
