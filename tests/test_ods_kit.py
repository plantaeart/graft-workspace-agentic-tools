import datetime as dt
import shutil
import zipfile

import ods_kit as k
import ods_new
import pytest
from odf_core import get, xp


@pytest.fixture
def wb(tmp_path):
    path = tmp_path / "b.ods"
    ods_new.new_workbook(path)
    return k.open_workbook(path)


def reopen(wb, tmp_path):
    out = tmp_path / "o.ods"
    wb.save(out)
    return k.open_workbook(out)


def test_values_formulas_and_types_survive_a_roundtrip(wb, tmp_path):
    ws = wb["Sheet1"]
    k.write_table(ws, "A1", [["Item", "Qty", "Price"], ["pen", 3, 1.5], ["ink", 2, 4]])
    k.set_values(ws, {"D1": "Total", "D2": "=B2*C2", "E1": True, "F1": dt.date(2026, 3, 4)})
    book = reopen(wb, tmp_path)
    again = book["Sheet1"]
    assert [c.value for c in k.cells(again, "A1:C3")] == ["Item", "Qty", "Price", "pen", 3, 1.5, "ink", 2, 4]
    assert k.cell(again, "D2").formula == "=B2*C2"
    assert k.cell(again, "E1").value is True
    assert k.cell(again, "F1").value == dt.date(2026, 3, 4)
    assert k.dimensions(again) == (3, 6)


def test_writing_far_cells_splits_repeats_without_exploding_the_sheet(wb):
    ws = wb["Sheet1"]
    k.cell(ws, "C1000000").value = "far"
    k.cell(ws, "A3").value = "near"
    assert k.cell(ws, "C1000000").value == "far"
    assert k.cell(ws, "A3").value == "near"
    assert k.cell(ws, "B3").value is None
    assert len(xp(ws, "table:table-row")) < 10
    rows = sum(int(get(r, "table:number-rows-repeated", "1")) for r in xp(ws, "table:table-row"))
    assert rows == 1048576


def test_find_cell_by_label_and_neighbours(wb):
    ws = wb["Sheet1"]
    k.set_values(ws, {"A1": "Rate", "B1": 0.2, "A2": "Rate (net)", "B2": 0.1, "A3": "10\u202f000 €", "B3": 7})
    assert k.value_right_of(k.find_cell(ws, "Rate")) == 0.2
    assert k.value_right_of(k.find_cell(ws, "Rate", nth=1)) == 0.1
    assert k.value_below(k.find_cell(ws, "Rate")) == "Rate (net)"
    assert k.value_right_of(k.find_cell(ws, "10 000")) == 7
    with pytest.raises(KeyError, match="no cell"):
        k.find_cell(ws, "absent")


def test_set_value_protects_formulas_and_merged_cells(wb):
    ws = wb["Sheet1"]
    k.set_values(ws, {"A1": 1, "A2": "=A1*2"})
    with pytest.raises(ValueError, match="holds the formula"):
        k.set_value(k.cell(ws, "A2"), 5)
    k.set_value(k.cell(ws, "A2"), "=A1*3")
    k.merge_cells(ws, "C1:D2")
    with pytest.raises(ValueError, match="merged range"):
        k.set_value(k.cell(ws, "D2"), 1)
    k.cell(ws, "A2").value = None
    assert k.cell(ws, "A2").value is None


def test_styles_merge_and_number_formats_roundtrip(wb, tmp_path):
    ws = wb["Sheet1"]
    k.set_values(ws, {"A1": 1234.5, "A2": 0.256, "A3": dt.date(2026, 1, 15)})
    k.set_number_format(ws, "A1", "#,##0.00 €")
    k.set_number_format(ws, "A2", "0.0%")
    k.set_number_format(ws, "A3", "dd/mm/yyyy")
    k.restyle(k.cell(ws, "A1"), fill="primary", color_="white", bold=True)
    k.restyle(k.cell(ws, "A1"), align="right")  # merges into the existing style
    book = reopen(wb, tmp_path)
    again = book["Sheet1"]
    assert [k.cell_format(k.cell(again, r)) for r in ("A1", "A2", "A3")] == ["#,##0.00 €", "0.0%", "dd/mm/yyyy"]
    style = k._state(k.pkg_of(again), k.cell(again, "A1").element())["props"]
    assert style["table-cell"]["fo:background-color"] == "#1F3A5F"
    assert style["text"]["fo:font-weight"] == "bold"
    assert style["paragraph"]["fo:text-align"] == "end"
    with pytest.raises(ValueError, match="unsupported number format"):
        k.set_number_format(ws, "B1", "[Red]0;@@")


def test_copy_style_and_header_look(wb):
    ws = wb["Sheet1"]
    k.write_table(ws, "A1", [["h1", "h2"], [1, 2]])
    k.restyle(k.cell(ws, "A2"), bold=True, fmt="0.00")
    k.copy_style(k.cell(ws, "A2"), k.cell(ws, "B2"))
    assert k.cell_format(k.cell(ws, "B2")) == "0.00"
    state = k._state(k.pkg_of(ws), k.cell(ws, "A1").element())
    assert state["props"]["table-cell"]["fo:background-color"] == "#1F3A5F"


def test_sheets_rename_rewrites_formulas(wb):
    ws = wb["Sheet1"]
    data = wb.create_sheet("Data", 0)
    k.cell(data, "A1").value = 5
    k.cell(ws, "A1").value = "=Data!A1*2"
    assert wb.sheetnames == ["Data", "Sheet1"]
    wb.rename_sheet(data, "Raw data")
    assert k.cell(ws, "A1").formula == "='Raw data'!A1*2"
    with pytest.raises(ValueError, match="already exists"):
        wb.create_sheet("Raw data")
    with pytest.raises(ValueError, match="invalid sheet name"):
        wb.create_sheet("a/b")
    wb.remove_sheet(data)
    with pytest.raises(ValueError, match="at least one sheet"):
        wb.remove_sheet(ws)


def test_names_tables_validation_and_conditional_format(wb, tmp_path):
    ws = wb["Sheet1"]
    k.write_table(ws, "A1", [["Item", "Qty"], ["pen", 3], ["ink", 12]])
    k.add_named_range(ws, "Limit", "D1")
    with pytest.raises(ValueError, match="invalid name"):
        k.add_named_range(ws, "A1", "D2")
    with pytest.raises(ValueError, match="already exists"):
        k.add_named_range(ws, "Limit", "D2")
    k.add_excel_table(ws, "A1:B3", "Stock")
    with pytest.raises(ValueError, match="headers"):
        k.add_excel_table(ws, "A2:B3", "Bad")
    k.add_validation_list(ws, "C2:C3", ["a", "b"], prompt="pick")
    k.add_conditional_fill(ws, "B2:B3", "B2>10", "danger")
    k.freeze(ws, "B2")
    k.set_column_width(ws, "A", 5)
    again = reopen(wb, tmp_path)
    ws2 = again["Sheet1"]
    assert xp(again.pkg.body, "table:named-expressions/table:named-range/@table:name") == ["Limit"]
    assert xp(again.pkg.body, "table:database-ranges/table:database-range/@table:name") == ["Stock"]
    assert get(k.cell(ws2, "C3").element(), "table:content-validation-name") == "val1"
    assert k.frozen_cell(ws2) == "B2"
    assert k.column_width(ws2, "A") == 5
    cond = xp(ws2, "calcext:conditional-formats//calcext:condition")[0]
    assert get(cond, "calcext:value") == "formula-is([.B2]>10)"


def test_charts_are_linked_to_cells(wb, tmp_path):
    ws = wb["Sheet1"]
    k.write_table(ws, "A1", [["Region", "Q1", "Q2"], ["N", 1, 2], ["S", 3, 4]])
    k.add_bar_chart(ws, "E2", "A2:A3", "B1:C3", title="T", y_title="Revenue", labels=True)
    k.add_line_chart(ws, "E20", "A2:A3", "B1:B3")
    book = reopen(wb, tmp_path)
    again = book["Sheet1"]
    (_, kind1, cats, series), (_, kind2, _, _) = k.charts(again)
    assert (kind1, kind2) == ("column", "line")
    assert cats == ["N", "S"] and series == [("Q1", [1.0, 3.0]), ("Q2", [2.0, 4.0])]
    frame = k.charts(again)[0][0]
    assert k.chart_cells(k.pkg_of(again), frame) == ("A2:A3", "B1:C3", "T")
    assert k.cell_at_xy(again, *(k.core.to_cm(get(frame, f"svg:{a}")) + 0.01 for a in ("x", "y"))) == "E2"


def test_charts_are_removed_nowhere_else_but_their_own_object(wb, tmp_path):
    ws = wb["Sheet1"]
    k.write_table(ws, "A1", [["r", "v"], ["a", 1]])
    k.add_bar_chart(ws, "D2", "A2:A2", "B1:B2")
    out = tmp_path / "o.ods"
    wb.save(out)
    assert any(n.startswith("Object 1/") for n in zipfile.ZipFile(out).namelist())


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice not on PATH")
def test_recalc_stores_cached_values_and_leaves_the_rest_alone(wb, tmp_path):
    ws = wb["Sheet1"]
    k.set_values(ws, {"A1": 2, "A2": 3, "A3": "=A1*A2", "B3": "=SUM(A1:A3)/Rate"})
    k.add_named_range(ws, "Rate", "C1")
    k.cell(ws, "C1").value = 2
    k.set_number_format(ws, "A3", "0.00")
    out = tmp_path / "o.ods"
    wb.save(out)
    assert k.read_values(out)[2][0] is None  # never calculated
    assert k.recalc(out) is True
    values = k.read_values(out)
    assert values[2][:2] == (6, 5.5)
    book = k.open_workbook(out)
    again = book["Sheet1"]
    assert k.cell(again, "A3").formula == "=A1*A2"
    assert k.cell_format(k.cell(again, "A3")) == "0.00"


def test_large_sheet_is_not_quadratic(wb):
    ws = wb["Sheet1"]
    import time

    t0 = time.time()
    k.write_table(ws, "A1", [["n", "v", "w"]] + [[f"r{i}", i, i * 2] for i in range(1, 3001)], header_style=False)
    assert sum(1 for _ in k.iter_cells(ws)) == 9003
    assert all(c.value is not None for c in k.iter_cells(ws))
    assert time.time() - t0 < 10  # about 15 s before the row cursor and cached elements; well under 2 s now


def test_cached_cell_elements_never_write_through_repeated_runs(wb):
    ws = wb["Sheet1"]
    run = k.cell(ws, "B2").element(create=True)
    run.set(k.q("table:number-columns-repeated"), "3")
    k._write(run, "same")
    cells_ = list(k.iter_cells(ws))
    assert [c.value for c in cells_] == ["same"]
    cells_[0].value = "changed"
    assert [k.cell(ws, r).value for r in ("B2", "C2", "D2")] == ["changed", "same", "same"]


def test_rename_sheet_updates_every_kind_of_reference(wb, tmp_path):
    ws = wb["Sheet1"]
    k.write_table(ws, "A1", [["Item", "Qty"], ["pen", 3], ["ink", 12]])
    k.add_named_range(ws, "Limit", "D1")
    k.add_excel_table(ws, "A1:B3", "Stock")
    k.add_validation_list(ws, "C2:C3", "=Sheet1!$A$2:$A$3")
    k.add_conditional_fill(ws, "B2:B3", "B2>10", "danger")
    k.add_bar_chart(ws, "E2", "A2:A3", "B1:B3")
    k.freeze(ws, "B2")
    k.cell(ws, "D2").value = "=Sheet1!B2*2"
    wb.rename_sheet(ws, "My data")
    again = reopen(wb, tmp_path)
    body, ws2 = again.pkg.body, again["My data"]
    assert xp(body, "table:named-expressions/table:named-range/@table:cell-range-address") == ["$'My data'.$D$1"]
    assert xp(body, "table:database-ranges/table:database-range/@table:target-range-address") == ["'My data'.A1:.B3"]
    assert "'My data'.$A$2:.$A$3" in xp(body, "table:content-validations/table:content-validation/@table:condition")[0]
    assert xp(ws2, "calcext:conditional-formats//@calcext:target-range-address") == ["'My data'.B2:'My data'.B3"]
    assert k.cell(ws2, "D2").formula == "='My data'!B2*2"
    assert k.frozen_cell(ws2) == "B2"
    chart = xp(again.pkg.xml("Object 1/content.xml"), "//chart:series/@chart:values-cell-range-address")
    assert chart == ["'My data'.$B$2:.$B$3"]
    assert "Sheet1" not in again.pkg.read("content.xml").decode()


def test_sheet_local_named_range_and_range_based_validation(wb, tmp_path):
    ws = wb["Sheet1"]
    lists = wb.create_sheet("Lists")
    k.write_table(lists, "A1", [["Status"], ["open"], ["done"]])
    k.add_named_range(ws, "Rate", "B1", local=True)
    k.add_named_range(ws, "Rate", "B2")  # same name at workbook level is a different scope
    k.add_validation_list(ws, "C1:C3", "=Lists!$A$2:$A$3")
    again = reopen(wb, tmp_path)
    local = xp(again["Sheet1"], "table:named-expressions/table:named-range/@table:name")
    assert local == ["Rate"] and xp(again.pkg.body, "table:named-expressions/table:named-range/@table:name") == ["Rate"]
    cond = xp(again.pkg.body, "table:content-validations/table:content-validation/@table:condition")[0]
    assert cond == "of:cell-content-is-in-list([Lists.$A$2:.$A$3])"
    assert get(k.cell(again["Sheet1"], "C3").element(), "table:content-validation-name") == "val1"
