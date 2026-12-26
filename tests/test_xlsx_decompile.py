# pyright: reportArgumentType=false, reportCallIssue=false, reportOptionalMemberAccess=false, reportAttributeAccessIssue=false, reportOptionalSubscript=false
# (xlsxwriter takes A1 strings through decorators that type checkers cannot see)
import datetime as dt
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import openpyxl
import pytest
import xlsx_decompile as dec
import xlsx_kit
import xlsxwriter
from conftest import injected_names
from PIL import Image
from xlsx_theme import resolve, theme_colors_fonts

KIT = Path(xlsx_kit.__file__).parent


def rich_book(tmp_path):
    """A workbook with most of what the decompiler reproduces."""
    path = tmp_path / "rich.xlsx"
    wb = xlsxwriter.Workbook(str(path))
    wb.set_properties({"title": "Rich", "author": "Me"})
    head = wb.add_format(
        {
            "bold": True,
            "font_color": "#FFFFFF",
            "bg_color": "#0A2342",
            "border": 1,
            "align": "center",
            "valign": "vcenter",
            "text_wrap": True,
        }
    )
    money = wb.add_format({"num_format": "#,##0.00 €", "font_color": "#C00000", "italic": True})
    pct = wb.add_format({"num_format": "0.0%"})
    day = wb.add_format({"num_format": 14})
    stamp = wb.add_format({"num_format": "yyyy-mm-dd hh:mm"})
    link = wb.add_format({"font_color": "#0000FF", "underline": 1})
    fancy = wb.add_format(
        {
            "font_name": "Arial",
            "font_size": 14,
            "underline": 2,
            "font_script": 1,
            "pattern": 6,
            "fg_color": "#FFCC00",
            "bg_color": "#0000FF",
            "indent": 2,
            "rotation": 45,
            "shrink": True,
            "bottom": 5,
            "bottom_color": "#00AA00",
            "diag_type": 3,
            "diag_border": 1,
        }
    )
    ws = wb.add_worksheet("Data")
    ws.write_row("A1", ["Item", "Net", "Share", "Date", "Flag"], head)
    for r in range(2, 8):
        ws.write(f"A{r}", f"item {r}")
        ws.write(f"B{r}", r * 10.5, money)
        ws.write_formula(f"C{r}", f"=B{r}/SUM($B$2:$B$7)", pct)
        ws.write_datetime(f"D{r}", dt.datetime(2024, 1, r), day)
        ws.write_boolean(f"E{r}", r % 2 == 0)
    ws.write_string("A9", "=literal string")
    ws.write_string("A10", "http://not-a-link")
    ws.write_url("A11", "https://example.com", link, "Example", "tip")
    ws.write_url("A12", "internal:Other!A1", link, "go")
    ws.write_rich_string("A13", "plain ", wb.add_format({"bold": True, "font_color": "#FF0000"}), "bold red", " end")
    ws.write_comment("B2", "hello note", {"author": "me"})
    ws.write_datetime("D9", dt.datetime(2024, 3, 4, 13, 45), stamp)
    ws.write_datetime("D10", dt.datetime(1900, 1, 2), day)
    ws.write("F1", "fancy", fancy)
    ws.write_formula("F2", '="x"&A2')
    ws.write("F4", "_x000D_")
    ws.merge_range("G1:H2", "merged", head)
    ws.merge_range("G4:H5", "", head)
    ws.write_formula("G4", "=SUM(B2:B7)", head)
    ws.set_column("A:A", 24)
    ws.set_column("B:C", 12, None, {"level": 1})
    ws.set_column("I:I", 8, money, {"hidden": True})
    ws.set_row(3, 30)
    ws.set_row(5, None, None, {"hidden": True})
    ws.freeze_panes(1, 1)
    ws.add_table(
        "J1:L5",
        {
            "name": "Tbl",
            "style": "Table Style Medium 2",
            "total_row": True,
            "columns": [
                {"header": "k", "total_string": "Sum"},
                {"header": "v", "total_function": "sum"},
                {"header": "w", "formula": "=[@v]*2"},
            ],
        },
    )
    ws.data_validation("B2:B7", {"validate": "list", "source": ["a", "b"]})
    ws.data_validation(
        "C2:C7",
        {
            "validate": "decimal",
            "criteria": "between",
            "minimum": 0,
            "maximum": 1,
            "input_title": "t",
            "input_message": "m",
            "error_message": "bad",
            "error_type": "warning",
        },
    )
    ws.data_validation("D2:D7", {"validate": "date", "criteria": ">", "value": dt.date(2020, 1, 1)})
    ws.data_validation("E2:E3", {"validate": "custom", "value": "=ISNUMBER(E2)", "ignore_blank": False})
    ws.data_validation("A2:A3", {"validate": "list", "source": "=$A$2:$A$4", "dropdown": False})
    red = wb.add_format({"bg_color": "#FFC7CE", "font_color": "#9C0006"})
    ws.conditional_format("B2:B7", {"type": "cell", "criteria": ">", "value": 50, "format": red})
    ws.conditional_format("C2:C7", {"type": "3_color_scale"})
    ws.conditional_format("A2:A7", {"type": "text", "criteria": "containing", "value": "3", "format": red})
    ws.conditional_format(
        "E2:E7",
        {
            "type": "icon_set",
            "icon_style": "3_arrows",
            "icons": [
                {"criteria": ">=", "type": "number", "value": 5},
                {"criteria": ">=", "type": "percentile", "value": 30},
            ],
        },
    )
    ws.conditional_format("D2:D7", {"type": "data_bar", "bar_color": "#638EC6"})
    ws.conditional_format(
        "F2:F7", {"type": "formula", "criteria": "=$B2>40", "format": wb.add_format({"italic": True})}
    )
    ws.conditional_format("B2:B7", {"type": "top", "value": 2, "format": wb.add_format({"bold": True})})
    ws.conditional_format("C2:C7", {"type": "average", "criteria": "below", "format": red})
    ws.conditional_format("H8:H12", {"type": "duplicate", "format": red})
    ws.autofilter("A1:E7")
    ws.set_landscape()
    ws.set_paper(9)
    ws.fit_to_pages(1, 0)
    ws.repeat_rows(0)
    ws.print_area("A1:H20")
    ws.set_footer("&CPage &P")
    ws.set_margins(0.5, 0.5, 1, 1)
    ws.set_h_pagebreaks([10])
    ws.set_tab_color("#FF0000")
    ws.set_zoom(90)
    ws.hide_gridlines(2)
    vis = wb.add_worksheet("Visuals")
    Image.new("RGB", (60, 30), (200, 30, 30)).save(tmp_path / "pic.png")
    vis.insert_image("H30", str(tmp_path / "pic.png"), {"x_offset": 5, "y_offset": 3, "x_scale": 2, "y_scale": 1.5})
    col = wb.add_chart({"type": "column", "subtype": "stacked"})
    col.add_series(
        {
            "name": "=Data!$B$1",
            "categories": "=Data!$A$2:$A$7",
            "values": "=Data!$B$2:$B$7",
            "fill": {"color": "#C00000"},
            "data_labels": {"value": True},
        }
    )
    col.add_series({"name": "=Data!$C$1", "categories": "=Data!$A$2:$A$7", "values": "=Data!$C$2:$C$7"})
    col.set_title({"name": "Net"})
    col.set_x_axis({"name": "Items"})
    col.set_y_axis({"name": "EUR", "num_format": "0.0", "min": 0})
    col.set_legend({"position": "bottom"})
    vis.insert_chart("A3", col)
    pie = wb.add_chart({"type": "pie"})
    pie.add_series({"categories": "=Data!$A$2:$A$7", "values": "=Data!$B$2:$B$7", "data_labels": {"percentage": True}})
    vis.insert_chart("K3", pie)
    line = wb.add_chart({"type": "line"})
    line.add_series(
        {
            "name": "Net",
            "categories": "=Data!$A$2:$A$7",
            "values": "=Data!$B$2:$B$7",
            "marker": {"type": "circle", "size": 7},
            "smooth": True,
        }
    )
    line.set_legend({"none": True})
    vis.insert_chart("A20", line, {"x_scale": 1.2})
    other = wb.add_worksheet("Other")
    other.write("A1", 1)
    other.write_formula("A2", "=A1+1")
    other.write_array_formula("B1:B3", "{=ROW(A1:A3)*2}")
    other.write_number("C2", 1e-7)
    other.write_comment("C3", "note")
    other.hide()
    cs = wb.add_chartsheet("Chart")
    bar = wb.add_chart({"type": "bar"})
    bar.add_series({"values": "=Data!$B$2:$B$7", "categories": "=Data!$A$2:$A$7"})
    cs.set_chart(bar)
    wb.define_name("Total", "=Data!$B$2")
    wb.define_name("Other!loc", "=Other!$A$1")
    wb.define_name("Rate", "=0.2")
    wb.close()
    return path


def facts(path):
    """What of a workbook the decompiler must reproduce, as comparable lines."""
    wb = openpyxl.load_workbook(path)
    theme, _ = theme_colors_fonts(wb)
    hx = lambda c: resolve(c, theme) if c is not None else None  # noqa: E731
    out = [f"name {n} {d.attr_text}" for n, d in wb.defined_names.items()]
    out += [f"props {wb.properties.title} {wb.properties.creator}"]
    for s in wb._sheets:
        out.append(f"== {s.title} {s.sheet_state} chartsheet={not hasattr(s, '_cells')}")
        if not hasattr(s, "_cells"):
            out.append(f"charts {[type(c).__name__ for c in s._charts]}")
            continue
        out += [f"lname {n} {d.attr_text}" for n, d in s.defined_names.items()]
        for _, c in sorted(s._cells.items()):
            if c.__class__.__name__ == "MergedCell" or (c.value is None and not c.has_style):
                continue
            f, fl, b, a = c.font, c.fill, c.border, c.alignment
            v = getattr(c.value, "text", None) or (str(c.value) if c.data_type == "d" else c.value)
            style = (
                f.name,
                f.sz,
                f.b,
                f.i,
                f.u,
                f.strike,
                f.vertAlign,
                hx(f.color),
                c.number_format,
                fl.fill_type,
                hx(fl.fgColor) if fl.fill_type else None,
                [(getattr(b, k).style, hx(getattr(b, k).color)) for k in ("left", "right", "top", "bottom")],
                a.horizontal,
                a.vertical,
                a.wrap_text,
                a.indent,
                a.text_rotation,
                a.shrink_to_fit,
            )
            link = c.hyperlink and (c.hyperlink.target, c.hyperlink.location, c.hyperlink.tooltip)
            out.append(f"{c.coordinate} {v!r} {style} {c.comment and (c.comment.text, c.comment.author)} {link}")
        out.append(
            f"merged {sorted(str(r) for r in s.merged_cells.ranges)} freeze {s.freeze_panes} filter {s.auto_filter.ref}"
        )
        out.append(
            "cols "
            + str(
                sorted(
                    (k, d.min, d.max, round(d.width or 0, 1), d.hidden, d.outlineLevel)
                    for k, d in s.column_dimensions.items()
                )
            )
        )
        out.append("rows " + str(sorted((k, d.ht, d.hidden) for k, d in s.row_dimensions.items() if d.ht or d.hidden)))
        for t in s.tables.values():
            cols = [
                (c.name, c.totalsRowFunction, c.totalsRowLabel, bool(c.calculatedColumnFormula)) for c in t.tableColumns
            ]
            out.append(f"table {t.displayName} {t.ref} {t.tableStyleInfo.name} {cols} {t.totalsRowCount}")
        for dv in s.data_validations.dataValidation:
            out.append(
                f"dv {dv.sqref} {dv.type} {dv.operator} {dv.formula1} {dv.formula2} {dv.allow_blank} {dv.showDropDown} {dv.prompt} {dv.error} {dv.errorStyle}"
            )
        for cf in sorted(
            ((r.priority, str(c.sqref), r) for c in s.conditional_formatting for r in c.rules), key=lambda x: x[0]
        ):
            _, sq, r = cf
            scale = r.colorScale and ([v.type for v in r.colorScale.cfvo], [hx(c) for c in r.colorScale.color])
            icons = r.iconSet and (r.iconSet.iconSet, [(v.type, v.val) for v in r.iconSet.cfvo])
            bar = r.dataBar and hx(r.dataBar.color)
            dxf = r.dxf and (
                r.dxf.font and (r.dxf.font.b, r.dxf.font.i, hx(r.dxf.font.color)),
                r.dxf.fill and hx(r.dxf.fill.bgColor),
            )
            out.append(
                f"cf {sq} {r.type} {r.operator} {r.formula} {r.text} {r.rank} {r.bottom} {r.aboveAverage} {scale} {icons} {bar} {dxf}"
            )
        ps = s.page_setup
        out.append(
            f"print {s.print_area} {s.print_title_rows} {ps.orientation} {ps.paperSize} {ps.fitToHeight} {s.page_margins.left} {s.oddFooter.center.text} {[b.id for b in s.row_breaks.brk]}"
        )
        out.append(
            f"view {s.sheet_view.zoomScale} {s.sheet_view.showGridLines} {s.sheet_properties.tabColor and hx(s.sheet_properties.tabColor)}"
        )
        out.append(
            f"images {[(i.anchor._from.col, i.anchor._from.row, i.anchor._from.colOff, i.anchor.to.col, i.anchor.to.row) for i in s._images]}"
        )
        out.append(
            f"charts {[(type(c).__name__, [x.val.numRef.f for x in c.series], c.anchor._from.col) for c in s._charts]}"
        )
    return out


def rebuild(tmp_path, book, name="doc"):
    """Decompile book into a job-like folder, run the script (no Excel: recalc is skipped): (script, built, lost)."""
    doc = tmp_path / "work" / "job" / name
    doc.mkdir(parents=True)
    script = doc / "build_from_scratch.py"
    lost = dec.decompile(book, script)
    env = {"XLSX_KIT": str(KIT), "PATH": str(Path(sys.executable).parent)}
    run = subprocess.run([sys.executable, script], env=env, capture_output=True, text=True, cwd=tmp_path)
    assert run.returncode == 0, run.stderr
    assert "built" in run.stdout
    return script, doc / "out" / f"{name}.xlsx", lost


def test_round_trip_reproduces_everything_it_supports(tmp_path):
    book = rich_book(tmp_path)
    _, built, lost = rebuild(tmp_path, book)
    a, b = facts(book), facts(built)
    assert [ln for ln in a if ln not in b] == [] and [ln for ln in b if ln not in a] == []
    assert len(a) > 80
    assert lost and all(" chart " in w and "only series, title" in w for _, w in lost)  # only the chart caveat


def test_script_is_organised_by_sheet_with_factored_formats(tmp_path):
    script, _, _ = rebuild(tmp_path, rich_book(tmp_path))
    text = script.read_text(encoding="utf-8")
    assert text.startswith("# pyright:") and 'sys.path.insert(0, os.environ.get("XLSX_KIT"' in text
    assert '# sheet 1: "Data"' in text and '# sheet 3: "Other"' in text
    assert 'out = HERE / "out" / f"{HERE.name}.xlsx"' in text and text.rstrip().endswith('sheets)")')
    assert "\nrecalc(out)" in text and "xlsxwriter.Workbook(" in text
    assert "F1 = wb.add_format({" in text and text.count("= wb.add_format(") < 25  # defined once, reused
    assert 'ws.write_formula("C2", "=B2/SUM($B$2:$B$7)", F' in text  # exact formula strings, one call per formula
    assert 'ws.write_string("A9", "=literal string")' in text  # not turned into a formula
    assert 'ws.merge_range("G1:H2", "merged", F' in text and "ws.add_table(" in text
    assert text.index("ws.add_table(") < text.index('ws.write_formula("L2"')  # table first: later cells win


def test_pictures_go_to_assets_next_to_the_script_and_the_script_runs_from_anywhere(tmp_path):
    script, built, _ = rebuild(tmp_path, rich_book(tmp_path))
    assert [p.name for p in (script.parent / "assets").iterdir()] == ["Visuals-1.png"]
    assert '"assets" / "Visuals-1.png"' in script.read_text(encoding="utf-8")
    assert len(openpyxl.load_workbook(built)["Visuals"]._images) == 1


def test_rerun_is_idempotent(tmp_path):
    script, built, _ = rebuild(tmp_path, rich_book(tmp_path))
    first = facts(built)
    env = {"XLSX_KIT": str(KIT), "PATH": str(Path(sys.executable).parent)}
    assert subprocess.run([sys.executable, script], env=env, capture_output=True).returncode == 0
    assert facts(built) == first
    first_script = script.read_text(encoding="utf-8")
    dec.decompile(tmp_path / "rich.xlsx", script)  # regenerating overwrites script and assets
    assert script.read_text(encoding="utf-8") == first_script


def test_editing_the_script_changes_the_rebuilt_workbook(tmp_path):
    script, built, _ = rebuild(tmp_path, rich_book(tmp_path))
    script.write_text(script.read_text(encoding="utf-8").replace('"item 3"', '"edited"'), encoding="utf-8")
    env = {"XLSX_KIT": str(KIT), "PATH": str(Path(sys.executable).parent)}
    assert subprocess.run([sys.executable, script], env=env, capture_output=True).returncode == 0
    assert openpyxl.load_workbook(built)["Data"]["A3"].value == "edited"


def test_unreproducible_objects_are_reported_everywhere(tmp_path, capsys):
    path = tmp_path / "loss.xlsx"
    wb = xlsxwriter.Workbook(str(path))
    ws = wb.add_worksheet("Dash")
    ws.write_row("A1", [1, 3, 2, 5])
    ws.add_sparkline("F1", {"range": "Dash!A1:D1"})
    ws.insert_textbox("B4", "a text box")
    ws.write_formula("A21", "=#N/A")
    chart = wb.add_chart({"type": "stock"})
    chart.add_series({"values": "=Dash!$A$1:$D$1"})
    ws.insert_chart("H10", chart)
    wb.add_worksheet("Secret").hide()
    wb.close()
    script, built, lost = rebuild(tmp_path, path)
    kinds = " | ".join(w for _, w in lost)
    assert "sparklines" in kinds and "shapes" in kinds and "chart" in kinds
    text = script.read_text(encoding="utf-8")
    top = text.split("import ")[0]
    assert "# NOT REPRODUCED from the original workbook:" in top and "sparklines" in top and "shapes" in top
    assert text.count("# NOT REPRODUCED:") >= 3  # at the place of the objects
    assert openpyxl.load_workbook(built).sheetnames == ["Dash", "Secret"]  # nothing silently dropped from the sheets
    dec.main([str(path), "-o", str(tmp_path / "again.py")])
    out = capsys.readouterr().out
    assert "NOT REPRODUCED:" in out and "sparklines" in out


def test_xltx_template_and_cli_errors(tmp_path):
    wb = openpyxl.Workbook()
    wb.active["A1"] = "template"
    wb.template = True
    wb.save(tmp_path / "t.xltx")
    _, built, lost = rebuild(tmp_path, tmp_path / "t.xltx")
    assert openpyxl.load_workbook(built).active["A1"].value == "template" and lost == []
    with pytest.raises(SystemExit):
        dec.main([str(tmp_path / "x.xlsm"), "-o", str(tmp_path / "o.py")])


def test_helpers():
    assert dec.lit({"a": [1, True, None, "é\n"]}) == '{"a": [1, True, None, "é\\n"]}'
    assert dec.value("_x000D_") == "\r" and dec.value("plain") == "plain"
    assert dec.value(dt.datetime(1900, 1, 2)) == 2 and dec.value(dt.datetime(2024, 1, 2)) == dt.datetime(2024, 1, 2)
    assert dec.xl_width(24.7109375) == 24.0 and dec.xl_width(9.140625) == 8.43


def test_hostile_text_names_and_a_string_that_looks_like_a_formula(tmp_path):
    nasty = 'say """hi""" \'q\' \\n {x} back\\slash \\" tail\\'
    book = tmp_path / "nasty.xlsx"
    wb = xlsxwriter.Workbook(str(book))
    ws = wb.add_worksheet('it\'s "q"')
    ws.write_string("A1", nasty)
    ws.write_string("A2", "=not a formula")
    ws.write_comment("A1", nasty + "\nsecond")
    wb.close()
    _, built, _ = rebuild(tmp_path, book)
    out = openpyxl.load_workbook(built)
    sheet = out['it\'s "q"']
    assert sheet["A1"].value == nasty and sheet["A2"].value == "=not a formula" and sheet["A2"].data_type == "s"


def test_literal_escape_text_is_not_turned_into_a_control_character(tmp_path):
    book = tmp_path / "esc.xlsx"
    wb = xlsxwriter.Workbook(str(book))
    ws = wb.add_worksheet("S")
    ws.write_string("A1", "_x000D_")  # literal text: stored as _x005F_x000D_
    ws.write_string("A2", "a\rb")  # a real carriage return: stored as a_x000D_b
    wb.close()
    _, built, _ = rebuild(tmp_path, book)

    def strings(path):  # openpyxl reads both cells as "_x000D_"-like text: only the raw XML tells them apart
        with zipfile.ZipFile(path) as z:
            return sorted(re.findall(r"<t[^>]*>([^<]*)</t>", z.read("xl/sharedStrings.xml").decode()))

    assert strings(built) == strings(book) == ["_x005F_x000D_", "a_x000D_b"]


def test_a_sheet_name_with_a_line_break_cannot_become_code(tmp_path):
    book = tmp_path / "hostile.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "a\nINJECTED_sheet() #"
    ws["A1"] = "x"
    ws["A1"].font = openpyxl.styles.Font(bold=True)
    wb.save(book)
    dec.decompile(book, tmp_path / "build_from_scratch.py")
    assert injected_names(tmp_path / "build_from_scratch.py") == []
