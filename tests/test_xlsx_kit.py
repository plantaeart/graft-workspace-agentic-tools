import shutil
import subprocess
import warnings
import zipfile

import openpyxl
import pytest
import xlsx_kit as kit
import xlsxwriter
from openpyxl.cell.rich_text import CellRichText
from openpyxl.styles import Font
from openpyxl.worksheet.worksheet import Worksheet


@pytest.fixture(autouse=True)
def palette():
    saved = dict(kit.T)
    yield
    kit.T.clear()
    kit.T.update(saved)


def make(path, build):
    """Create a workbook with xlsxwriter: build(wb, ws) fills the first sheet 'Data'."""
    wb = xlsxwriter.Workbook(str(path))
    build(wb, wb.add_worksheet("Data"))
    wb.close()
    return path


def chart_book(tmp_path):
    def build(wb, ws):
        ws.write_column("A1", [1, 2, 3])
        chart = wb.add_chart({"type": "column"})
        chart.add_series({"values": "=Data!$A$1:$A$3"})
        ws.insert_chart("C2", chart)

    return make(tmp_path / "chart.xlsx", build)


def with_parts(src, dst, parts=None, edit=None):
    """Copy a package adding parts ({name: bytes}) and/or rewriting one part's XML text: edit=(name, old, new)."""
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if edit and item.filename == edit[0]:
                assert edit[1] in data.decode()
                data = data.decode().replace(edit[1], edit[2]).encode()
            zout.writestr(item, data)
        for name, data in (parts or {}).items():
            zout.writestr(name, data)
    return dst


# ---------------------------------------------------------------- at-risk detection


def test_plain_workbook_with_images_tables_validation_formats_has_nothing_at_risk(tmp_path):
    from PIL import Image

    Image.new("RGB", (20, 10), "red").save(tmp_path / "i.png")

    def build(wb, ws):
        ws.write_row("A1", ["a", "b"])
        ws.write_formula("C1", "=1+1")
        ws.insert_image("E2", str(tmp_path / "i.png"), {"description": "alt"})
        ws.add_table("A3:B5", {"columns": [{"header": "x"}, {"header": "y"}]})
        ws.data_validation("A1", {"validate": "list", "source": ["a", "b"]})
        ws.conditional_format("A1:B1", {"type": "cell", "criteria": ">", "value": 1, "format": wb.add_format()})
        ws.write_comment("D1", "note")
        ws.write_array_formula("F1:F2", "{=SUM(A1:B1)}")

    assert kit.at_risk(make(tmp_path / "plain.xlsx", build)) == {}


def test_chart_textbox_sparkline_and_button_are_found_with_their_sheet(tmp_path):
    def build(wb, ws):
        ws.write_column("A1", [1, 2, 3])
        chart = wb.add_chart({"type": "line"})
        chart.add_series({"values": "=Data!$A$1:$A$3"})
        ws.insert_chart("C2", chart)
        ws.insert_textbox("H2", "hello")
        ws.add_sparkline("B1", {"range": "Data!A1:A3"})
        ws.insert_button("A10", {"macro": "x", "caption": "Go"})

    found = kit.at_risk(make(tmp_path / "rich.xlsx", build))
    assert list(found) == ["charts", "shapes", "form-controls", "sparklines"]  # KINDS order
    assert found["charts"][0].startswith("Data: ")
    assert "TextBox" in found["shapes"][0]
    assert "Button" in found["form-controls"][0]


def test_dynamic_array_is_found_but_legacy_array_formula_is_not(tmp_path):
    def build(wb, ws):
        ws.write_column("A1", [3, 1, 2])
        ws.write_dynamic_array_formula("C1:C3", "=SORT(A1:A3)")

    found = kit.at_risk(make(tmp_path / "dyn.xlsx", build))
    assert "first C1" in found["dynamic-arrays"][0]


def test_sheet_elements_openpyxl_ignores_are_found(tmp_path):
    def build(wb, ws):
        ws.write("A1", "1")
        ws.ignore_errors({"number_stored_as_text": "A1"})

    assert kit.at_risk(make(tmp_path / "ign.xlsx", build)) == {"sheet-settings": ["Data: <ignoredErrors>"]}


def test_parts_dropped_by_openpyxl_are_found_at_workbook_level(tmp_path):
    base = make(tmp_path / "base.xlsx", lambda wb, ws: ws.write("A1", 1))
    path = with_parts(
        base,
        tmp_path / "parts.xlsx",
        {
            "xl/threadedComments/threadedComment1.xml": b"<x/>",
            "xl/slicers/slicer1.xml": b"<x/>",
            "xl/model/item.data": b"x",
            "xl/vbaProject.bin": b"x",
        },
    )
    assert list(kit.at_risk(path)) == ["slicers", "threaded-comments", "macros", "data-model"]


def test_workbook_extensions_excel_writes_everywhere_are_not_at_risk(tmp_path):
    base = make(tmp_path / "base.xlsx", lambda wb, ws: ws.write("A1", 1))
    harmless = '<extLst><ext uri="{140A7094-0E35-4892-8432-C4D2E57EDEB5}"/></extLst></workbook>'
    path = with_parts(base, tmp_path / "ok.xlsx", edit=("xl/workbook.xml", "</workbook>", harmless))
    assert kit.at_risk(path) == {}
    unknown = '<extLst><ext uri="{00000000-0000-0000-0000-000000000000}"/></extLst></workbook>'
    path = with_parts(base, tmp_path / "bad.xlsx", edit=("xl/workbook.xml", "</workbook>", unknown))
    assert "extension" in kit.at_risk(path)["workbook-settings"][0]


# ---------------------------------------------------------------- open_workbook


def test_open_workbook_stops_listing_what_would_be_lost(tmp_path):
    with pytest.raises(kit.AtRiskError) as err:
        kit.open_workbook(chart_book(tmp_path))
    assert "[charts]" in str(err.value) and "Data:" in str(err.value) and "allow_loss" in str(err.value)
    assert list(err.value.found) == ["charts"]


def test_allow_loss_must_name_every_kind_present(tmp_path):
    def build(wb, ws):
        ws.insert_textbox("A1", "t")
        chart = wb.add_chart({"type": "line"})
        chart.add_series({"values": "=Data!$A$1:$A$3"})
        ws.insert_chart("C2", chart)

    path = make(tmp_path / "two.xlsx", build)
    with pytest.raises(kit.AtRiskError) as err:
        kit.open_workbook(path, allow_loss=("charts",))
    assert list(err.value.found) == ["shapes"]
    with pytest.warns(UserWarning, match="accepted loss of charts, shapes"):
        wb = kit.open_workbook(path, allow_loss=("charts", "shapes"))
    assert len(wb.worksheets[0]._charts) == 1  # pyright: ignore[reportAttributeAccessIssue]


def test_allow_loss_rejects_unknown_kinds_and_macro_or_legacy_files(tmp_path):
    book = make(tmp_path / "b.xlsx", lambda wb, ws: ws.write("A1", 1))
    with pytest.raises(ValueError, match="unknown allow_loss"):
        kit.open_workbook(book, allow_loss=("chart",))
    for suffix in (".xlsm", ".xls", ".csv"):
        with pytest.raises(ValueError, match="out of scope"):
            kit.open_workbook(tmp_path / f"x{suffix}")


def test_rich_text_survives_an_edit_round_trip(tmp_path):
    def build(wb, ws):
        ws.write_rich_string("A1", "plain ", wb.add_format({"bold": True}), "bold", " tail")

    wb = kit.open_workbook(make(tmp_path / "rt.xlsx", build))
    wb["Data"]["B1"] = "other"
    wb.save(tmp_path / "out.xlsx")
    value = openpyxl.load_workbook(tmp_path / "out.xlsx", rich_text=True)["Data"]["A1"].value
    assert isinstance(value, CellRichText) and str(value) == "plain bold tail"
    assert any(not isinstance(part, str) and part.font.b for part in value)


def test_template_source_is_saved_as_a_plain_workbook(tmp_path):
    base = make(tmp_path / "t.xlsx", lambda wb, ws: ws.write("A1", 1))
    import xlsx_new

    xltx = with_parts(base, tmp_path / "t.xltx", edit=("[Content_Types].xml", xlsx_new.XLSX_CT, xlsx_new.XLTX_CT))
    wb = kit.open_workbook(xltx)
    wb.save(tmp_path / "out.xlsx")
    with zipfile.ZipFile(tmp_path / "out.xlsx") as z:
        types = z.read("[Content_Types].xml").decode()
    assert xlsx_new.XLSX_CT in types and xlsx_new.XLTX_CT not in types


# ---------------------------------------------------------------- finding and editing cells


def sheet():
    ws = openpyxl.Workbook().active
    assert isinstance(ws, Worksheet)
    return ws


def test_find_cell_ignores_no_break_spaces_and_returns_nth_match():
    ws = sheet()
    ws["A1"], ws["A2"], ws["A3"] = "Total\u202fnet  (EUR)", "Total gross", "Total \u00a0 other"
    ws["B1"], ws["A4"] = 1100, "Total"
    assert kit.find_cell(ws, "Total net (EUR)").coordinate == "A1"
    assert kit.find_cell(ws, "Total", nth=2).coordinate == "A3"
    assert kit.value_right_of(kit.find_cell(ws, "Total net")) == 1100
    assert kit.value_below(kit.find_cell(ws, "Total net")) == "Total gross"
    with pytest.raises(KeyError, match="no cell #5 starting with 'Total'.*Total gross"):
        kit.find_cell(ws, "Total", nth=5)


def test_set_value_keeps_style_and_protects_formulas_and_merged_cells():
    ws = sheet()
    ws["A1"] = "old"
    ws["A1"].font = Font(bold=True)
    kit.set_value(ws["A1"], "new")
    assert ws["A1"].value == "new" and ws["A1"].font.b
    ws["B1"] = "=A1&A1"
    with pytest.raises(ValueError, match="holds the formula"):
        kit.set_value(ws["B1"], 5)
    kit.set_value(ws["B1"], "=A1")
    assert ws["B1"].value == "=A1"
    ws.merge_cells("C1:D1")
    with pytest.raises(ValueError, match="merged"):
        kit.set_value(ws["D1"], 1)


def test_copy_style_works_across_workbooks():
    src, dst = sheet(), sheet()
    src["A1"].font = Font(bold=True, color="FF0000")
    src["A1"].number_format = "0.00"
    kit.copy_style(src["A1"], dst["B2"])
    assert dst["B2"].font.b and dst["B2"].font.color.rgb == "00FF0000" and dst["B2"].number_format == "0.00"


def test_write_table_keeps_formulas_styles_headers_and_returns_the_range():
    ws = sheet()
    ref = kit.write_table(ws, "B3", [["Qty", "Price", "Total"], [2, 5, "=B4*C4"], [3, None, "=B5*C5"]])
    assert ref == "B3:D5"
    assert ws["D4"].value == "=B4*C4" and ws["C5"].value is None
    assert ws["B3"].font.b and ws["B3"].fill.fgColor.rgb.endswith(kit.T["primary"])
    assert not ws["B4"].font.b
    with pytest.raises(ValueError, match="no rows"):
        kit.write_table(ws, "A1", [])


def test_add_excel_table_requires_unique_text_headers(tmp_path):
    ws = sheet()
    kit.write_table(ws, "A1", [["a", "a"], [1, 2]])
    with pytest.raises(ValueError, match="unique"):
        kit.add_excel_table(ws, "A1:B2", "T1")
    ws["B1"] = "b"
    ws["B1"].value = "b"
    kit.add_excel_table(ws, "A1:B2", "T1")
    with pytest.raises(ValueError, match="invalid table name"):
        kit.add_excel_table(ws, "A1:B2", "1bad")
    ws.parent.save(tmp_path / "t.xlsx")  # pyright: ignore[reportOptionalMemberAccess]
    assert list(openpyxl.load_workbook(tmp_path / "t.xlsx").worksheets[0].tables) == ["T1"]


def test_named_ranges_are_absolute_scoped_and_validated():
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "My Data"
    kit.add_named_range(ws, "Rate", "B2")
    kit.add_named_range(ws, "Block", "A1:A9")
    kit.add_named_range(ws, "Local", "C3", local=True)
    assert wb.defined_names["Rate"].attr_text == "'My Data'!$B$2"
    assert wb.defined_names["Block"].attr_text == "'My Data'!$A$1:$A$9"
    assert ws.defined_names["Local"].attr_text == "'My Data'!$C$3" and "Local" not in wb.defined_names
    for bad in ("Q1", "R1C1", "1abc", "has space"):
        with pytest.raises(ValueError, match="invalid name"):
            kit.add_named_range(ws, bad, "A1")


def test_validation_list_inline_or_from_a_range():
    ws = sheet()
    assert kit.add_validation_list(ws, "A1:A5", ["Low", "High"]).formula1 == '"Low,High"'
    assert kit.add_validation_list(ws, "B1", "=Lists!$A$2:$A$9").formula1 == "=Lists!$A$2:$A$9"
    with pytest.raises(ValueError, match="no commas"):
        kit.add_validation_list(ws, "C1", ["a,b", "c"])
    assert len(ws.data_validations.dataValidation) == 2


def test_conditional_fill_uses_palette_roles_or_hex():
    ws = sheet()
    kit.add_conditional_fill(ws, "C2:C9", "$C2>100", "danger")
    kit.add_conditional_fill(ws, "D2:D9", "$D2<0", "ABCDEF")
    rules = {str(r.sqref): cf.rules[0] for r in ws.conditional_formatting for cf in [r]}
    assert rules["C2:C9"].dxf.fill.bgColor.rgb.endswith(kit.T["danger"])
    assert rules["D2:D9"].dxf.fill.bgColor.rgb.endswith("ABCDEF")


def test_charts_take_categories_and_series_with_names_from_the_header_row():
    ws = sheet()
    kit.write_table(ws, "A1", [["Q", "Net", "Cost"], ["Q1", 5, 3], ["Q2", 6, 4]])
    bars = kit.add_bar_chart(ws, "F2", "A2:A3", "B1:C3", title="T", horizontal=True, stacked=True, labels=True)
    assert [s.tx.strRef.f for s in bars.series] == ["'Sheet'!B1", "'Sheet'!C1"]
    assert [s.val.numRef.f for s in bars.series] == ["'Sheet'!$B$2:$B$3", "'Sheet'!$C$2:$C$3"]
    assert bars.type == "bar" and bars.grouping == "stacked" and bars.x_axis.scaling.orientation == "maxMin"
    assert bars.dataLabels.showSerName is False and bars.x_axis.delete is False
    line = kit.add_line_chart(ws, "F20", "A2:A3", "B1:B3")
    assert line.legend is None  # one series needs no legend
    assert len(ws._charts) == 2  # pyright: ignore[reportAttributeAccessIssue]


def test_autofit_columns_is_bounded_and_ignores_formulas():
    ws = sheet()
    ws["A1"], ws["B1"], ws["C1"] = "x" * 200, "=SUM(1,2)*" + "9" * 100, "ab"
    kit.autofit_columns(ws, min_width=8, max_width=40)
    assert ws.column_dimensions["A"].width == 40
    assert ws.column_dimensions["C"].width == 8
    assert ws.column_dimensions["B"].width != 40  # formula text says nothing about its result


def test_use_theme_overrides_palette_and_keeps_other_roles(tmp_path):
    (tmp_path / "theme.json").write_text('{"palette": {"primary": "AA0000", "accent": null}}')
    kit.use_theme(tmp_path / "theme.json")
    assert kit.T["primary"] == "AA0000" and kit.T["accent"] == "F4B942"
    assert kit.color("primary") == "AA0000" and kit.color("123456") == "123456"


# ---------------------------------------------------------------- values and recalculation


def test_read_values_returns_computed_results_without_trailing_blank_rows(tmp_path):
    def build(wb, ws):
        ws.write_row("A1", ["x", "y"])
        ws.write_formula("A2", "=1+1", None, 2)
        ws.write("A5", "")

    path = make(tmp_path / "v.xlsx", build)
    with pytest.warns(UserWarning, match="not recalculated"):  # xlsxwriter files ask Excel to recalculate
        assert kit.read_values(path) == [("x", "y"), (2, None)]
    done = with_parts(path, tmp_path / "done.xlsx", edit=("xl/workbook.xml", ' fullCalcOnLoad="1"', ""))
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert kit.read_values(done, "Data")[1] == (2, None)


def test_recalc_warns_and_returns_false_without_excel(tmp_path, monkeypatch):
    path = make(tmp_path / "r.xlsx", lambda wb, ws: ws.write_formula("A1", "=1+1"))
    before = path.read_bytes()
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.warns(UserWarning, match="recalc skipped"):
        assert kit.recalc(path) is False
    assert path.read_bytes() == before


def test_recalc_failure_of_the_excel_run_never_raises_and_cleans_up(tmp_path, monkeypatch):
    path = make(tmp_path / "r.xlsx", lambda wb, ws: ws.write_formula("A1", "=1+1"))
    temp = tmp_path / "wtemp"
    temp.mkdir()
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/powershell.exe")
    monkeypatch.setattr(kit, "_windows_temp", lambda: ("C:\\Temp", temp))

    class Failed:
        returncode, stdout, stderr = 1, "", "no Excel"

    monkeypatch.setattr(kit.subprocess, "run", lambda *a, **k: Failed())
    with pytest.warns(UserWarning, match="Excel COM failed: no Excel"):
        assert kit.recalc(path) is False
    assert list(temp.iterdir()) == []


def test_powershell_is_retried_while_wsl_interop_times_out(monkeypatch):
    calls = []

    def flaky(cmd, **_kwargs):
        calls.append(cmd)
        timed_out = len(calls) < 3
        return subprocess.CompletedProcess(
            cmd, 1 if timed_out else 0, "" if timed_out else "ok", "WSL ERROR: accept4 failed 110" if timed_out else ""
        )

    monkeypatch.setattr(kit.subprocess, "run", flaky)
    monkeypatch.setattr(kit.time, "sleep", lambda _s: None)
    assert kit._powershell("1").stdout == "ok"
    assert len(calls) == 3
