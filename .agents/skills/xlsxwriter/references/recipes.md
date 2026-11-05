# xlsxwriter recipes

Skeleton with palette, formats and `recalc`: `../../xlsx/templates/build_blank.py`.

```python
import xlsxwriter

wb = xlsxwriter.Workbook("out.xlsx", {"default_date_format": "yyyy-mm-dd", "use_future_functions": True})
```

## Formats built once, reused

```python
head = wb.add_format(
    {"bold": True, "font_color": "#FFFFFF", "bg_color": "#1F3A5F", "valign": "vcenter", "text_wrap": True}
)
money = wb.add_format({"num_format": "#,##0.00"})
pct = wb.add_format({"num_format": "0.0%"})
total = wb.add_format({"bold": True, "num_format": "#,##0.00", "top": 1})  # top: thin border
note = wb.add_format({"italic": True, "font_color": "#8A94A6"})
```

## Inputs sheet, named constants, calculations that use them

```python
inp = wb.add_worksheet("Inputs")
inp.write_row("A1", ["Assumption", "Value"], head)
inp.write("A2", "VAT rate")
inp.write("B2", 0.2, pct)
inp.set_column("A:A", 22)
wb.define_name("VatRate", "=Inputs!$B$2")

ws = wb.add_worksheet("Data")
ws.write_row("A1", ["Item", "Qty", "Unit price", "Net", "Gross"], head)
items = [("Widget", 10, 2.5), ("Gadget", 4, 12.0), ("Gizmo", 7, 5.25)]
for i, (name, qty, price) in enumerate(items, start=2):  # Excel rows are 1-based in A1 notation
    ws.write(f"A{i}", name)
    ws.write(f"B{i}", qty)
    ws.write(f"C{i}", price, money)
    ws.write_formula(f"D{i}", f"=B{i}*C{i}", money)
    ws.write_formula(f"E{i}", f"=D{i}*(1+VatRate)", money)
last = len(items) + 1
ws.write(f"A{last + 2}", "Total", total)
ws.write_formula(f"D{last + 2}", f"=SUM(D2:D{last})", total)
ws.write_formula(f"E{last + 2}", f"=SUM(E2:E{last})", total)
ws.freeze_panes(1, 0)
ws.set_column("A:A", 24)
ws.set_column("B:E", 12)
```

## Excel table with calculated columns

```python
t = wb.add_worksheet("Table")
t.add_table(
    "A1:E4",
    {
        "name": "Lines",
        "style": "Table Style Medium 2",
        "data": items,
        "columns": [
            {"header": "Item"},
            {"header": "Qty"},
            {"header": "Unit price", "format": money},
            {"header": "Net", "formula": "=[@Qty]*[@[Unit price]]", "format": money},
            {"header": "Gross", "formula": "=[@Net]*(1+VatRate)", "format": money},
        ],
    },
)
t.write("A6", "Total")
t.write_formula("D6", "=SUM(Lines[Net])", money)
```

## Column chart from a range, one message

```python
chart = wb.add_chart({"type": "column"})
chart.add_series(
    {
        "name": "=Data!$D$1",
        "categories": "=Data!$A$2:$A$4",
        "values": "=Data!$D$2:$D$4",
        "fill": {"color": "#1F3A5F"},
        "data_labels": {"value": True, "num_format": "#,##0"},
    }
)
chart.set_title({"name": "Net by item", "name_font": {"size": 12}})
chart.set_legend({"none": True})
chart.set_y_axis({"name": "EUR", "major_gridlines": {"visible": True, "line": {"color": "#C8CDD3"}}})
chart.set_size({"width": 560, "height": 300})
ws.insert_chart("G2", chart)

lines = wb.add_chart({"type": "line"})
lines.add_series(
    {"values": "=Data!$D$2:$D$4", "categories": "=Data!$A$2:$A$4", "line": {"color": "#2E86C1", "width": 2.25}}
)
lines.set_legend({"none": True})
ws.insert_chart("G20", lines)
```

## Validation, conditional formatting, sparklines

```python
ws.data_validation(
    "B2:B4", {"validate": "integer", "criteria": ">=", "value": 0, "error_message": "Quantity must be 0 or more"}
)
ws.data_validation("F2:F4", {"validate": "list", "source": ["Low", "Medium", "High"]})
warn = wb.add_format({"bg_color": "#E8A33D"})
ws.conditional_format("D2:D4", {"type": "cell", "criteria": ">", "value": 50, "format": warn})
ws.conditional_format("A2:E4", {"type": "formula", "criteria": "=$D2>50", "format": warn})  # whole row
ws.conditional_format("C2:C4", {"type": "3_color_scale"})
ws.add_sparkline("H2", {"range": "Data!B2:D2", "type": "line"})
```

## Dates, text, hyperlinks, comments

```python
dates = wb.add_format({"num_format": "yyyy-mm-dd"})
import datetime

ws.write_datetime("A10", datetime.date(2024, 3, 5), dates)  # a date WITHOUT a format shows as a serial number
ws.write_string("B10", "007")  # keep text that looks like a number
ws.write_url("C10", "https://example.com", string="Source")
ws.write_comment("D10", "ERP export 2024-03")
ws.write_rich_string("E10", "Net ", wb.add_format({"bold": True}), "total", " (EUR)")
```

## Print setup

```python
ws.set_landscape()
ws.set_paper(9)  # A4
ws.fit_to_pages(1, 0)  # one page wide, as many tall as needed
ws.repeat_rows(0)  # header row on every page
```

## Finish: close, then let Excel store the results

```python
wb.close()
# from xlsx_kit import recalc; recalc("out.xlsx")   # Excel COM: formulas get their computed values
```
