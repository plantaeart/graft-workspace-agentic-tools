import zipfile

import openpyxl
import xlsx_check as check
import xlsxwriter
from openpyxl.workbook.defined_name import DefinedName


def calculated(path):
    """Mark an xlsxwriter file as recalculated, like an Excel save does (it drops fullCalcOnLoad)."""
    out = path.with_name("calc_" + path.name)
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(out, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "xl/workbook.xml":
                data = data.replace(b' fullCalcOnLoad="1"', b"")
            zout.writestr(item, data)
    return out


def book(tmp_path, build):
    path = tmp_path / "b.xlsx"
    wb = xlsxwriter.Workbook(str(path))
    build(wb, wb.add_worksheet("Data"), wb.add_worksheet("My Sheet"))
    wb.close()
    return calculated(path)


def test_clean_recalculated_workbook_passes(tmp_path):
    def build(wb, ws, other):
        ws.write("A1", 5)
        ws.write_formula("A2", "=A1+A1", None, 10)
        ws.write_formula("A3", "='My Sheet'!A1+Data!A1", None, 6)
        ws.write_formula("A4", '=IF(A1>A1,A1,"")', None, "")  # an empty-string result has no stored value
        other.write("A1", 1)

    problems, info, stats = check.check(book(tmp_path, build))
    assert (problems, info, stats["formulas"]) == ([], [], 3)


def test_error_values_are_reported_with_their_formula(tmp_path):
    def build(wb, ws, other):
        ws.write_formula("A1", "=1/0", None, "#DIV/0!")
        ws.write_formula("A2", "=NA()", None, "#N/A")
        ws.write_formula("A3", "=1+1", None, 2)

    problems, _, _ = check.check(book(tmp_path, build))
    assert problems == ["Data!A1: error value #DIV/0! (formula =1/0)", "Data!A2: error value #N/A (formula =NA())"]


def test_never_recalculated_workbook_is_one_problem(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws["A1"], ws["A2"] = 1, "=A1+1"
    wb.save(tmp_path / "new.xlsx")  # openpyxl keeps no computed values
    problems, _, _ = check.check(tmp_path / "new.xlsx")
    assert len(problems) == 1 and "never recalculated" in problems[0]
    assert check.main([str(tmp_path / "new.xlsx")]) == 1


def test_missing_sheets_ref_errors_and_broken_names_are_reported(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Data"
    wb.create_sheet("It's here")
    ws["A1"] = "=Nope!A1+1"
    ws["A2"] = "=#REF!+1"
    ws["A3"] = "=SUM('Gone sheet'!A1:A3)"
    ws["A4"] = "='It''s here'!A1+Data!A1"  # fine: quoted names, existing sheets
    ws["A5"] = "=[1]Other!A1+'[2]x'!A1"  # external workbooks are not ours to check
    ws["A6"] = "=Data!A1+Jan:Mar!A1"  # 3D reference: both ends must exist
    wb.defined_names["Dead"] = DefinedName("Dead", attr_text="Data!#REF!")
    wb.save(tmp_path / "bad.xlsx")
    problems, _, _ = check.check(tmp_path / "bad.xlsx")
    text = "\n".join(problems)
    assert "Data!A1: refers to missing sheet 'Nope'" in text
    assert "Data!A2: contains #REF!" in text
    assert "Data!A3: refers to missing sheet 'Gone sheet'" in text
    assert "Data!A6: refers to missing sheet 'Jan'" in text and "'Mar'" in text
    assert "A4" not in text and "A5" not in text
    assert "defined name Dead points at #REF!" in text


def test_hard_coded_numbers_are_information_not_failure(tmp_path):
    def build(wb, ws, other):
        ws.write("A1", 100)
        ws.write_formula("A2", "=A1*1.2", None, 120)
        ws.write_formula("A3", "=A1+1", None, 101)  # 0 and 1 are structural
        ws.write_formula("A4", "=ROUND(A1,2)", None, 100)

    problems, info, _ = check.check(book(tmp_path, build))
    assert problems == []
    assert len(info) == 1 and "2 formula(s)" in info[0] and "Data!A2 =A1*1.2" in info[0]
    assert check.main([str(book(tmp_path, build))]) == 0


def test_array_formulas_are_inspected_too(tmp_path):
    def build(wb, ws, other):
        ws.write_column("A1", [1, 2])
        ws.write_array_formula("B1:B2", "{=A1:A2*Missing!A1}", None, 0)

    problems, _, stats = check.check(book(tmp_path, build))
    assert stats["formulas"] >= 1 and any("missing sheet 'Missing'" in p for p in problems)
