#!/usr/bin/env python3
"""Generate a Python script that RECREATES an .xlsx/.xltx from nothing with xlsxwriter, so the workbook can be
changed by editing the script and rebuilt (the original is never edited in place). The script is organised by
sheet (`# sheet 2: "Budget"`), defines every cell format once (`F1 = wb.add_format({...})`) and writes one call
per element; consecutive constants of one format share a `write_row`. Pictures are written to assets/ next to it.

Reproduced: sheets (order, hidden, tab colour, zoom, gridlines, active), values (numbers, text, booleans, dates,
rich text), formulas (array formulas too), cell formats (font, fill, border, number format, alignment), column
widths and row heights, hidden/grouped rows and columns, merges, freeze panes, autofilter range, tables (style,
totals row, calculated columns), defined names, data validation, conditional formatting (cell value, formula,
text, top/bottom, average, duplicates, blanks, errors, time periods, colour scales, data bars, icon sets), notes,
hyperlinks, pictures, bar/column/line/area/pie/doughnut/scatter/radar charts and chart sheets (series, titles,
axes, legend, data labels, colours), print setup, document properties.

Everything else is reported as `NOT REPRODUCED` on stdout, in a comment block at the top of the script and where it
belongs: the at-risk objects of xlsx_kit.at_risk (shapes, slicers, form controls, sparklines, threaded comments,
dynamic arrays, extensions...), pivot tables, chart formatting beyond the list above, gradient fills, filter
criteria, protection, error constants... Theme colours are written as fixed RGB, named cell styles as direct formats.

Usage: python3 xlsx_decompile.py book.xlsx -o build_from_scratch.py
"""

import argparse
import colorsys
import io
import json
import re
import sys
import warnings
import zipfile
from datetime import date
from pathlib import Path
from typing import Any

import openpyxl
import openpyxl.reader.drawings
from openpyxl.cell.cell import MergedCell
from openpyxl.cell.rich_text import CellRichText
from openpyxl.chart.reader import read_chart
from openpyxl.chartsheet import Chartsheet
from openpyxl.styles.numbers import BUILTIN_FORMATS
from openpyxl.utils import get_column_letter
from openpyxl.utils.datetime import CALENDAR_MAC_1904, from_excel, to_excel
from openpyxl.worksheet.cell_range import CellRange
from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula
from xlsx_kit import at_risk
from xlsx_theme import resolve, theme_colors_fonts, with_tint
from xlsxwriter.image import Image


def table(names, values=None):
    """{ooxml name: xlsxwriter name} from two whitespace-separated lists; one list: names kept ('a b:c' = a, b->c)."""
    if values is None:
        return dict(n.split(":") if ":" in n else (n, n) for n in names.split())
    return dict(zip(names.split(), values.split(), strict=True))


FILL_PATTERNS = {
    n: i
    for i, n in enumerate(
        [
            "none",
            "solid",
            "mediumGray",
            "darkGray",
            "lightGray",
            "darkHorizontal",
            "darkVertical",
            "darkDown",
            "darkUp",
            "darkGrid",
            "darkTrellis",
            "lightHorizontal",
            "lightVertical",
            "lightDown",
            "lightUp",
            "lightGrid",
            "lightTrellis",
            "gray125",
            "gray0625",
        ]
    )
}
BORDERS = {
    n: i
    for i, n in enumerate(
        [
            "none",
            "thin",
            "medium",
            "dashed",
            "dotted",
            "thick",
            "double",
            "hair",
            "mediumDashed",
            "dashDot",
            "mediumDashDot",
            "dashDotDot",
            "mediumDashDotDot",
            "slantDashDot",
        ]
    )
}
UNDERLINES = {"single": 1, "double": 2, "singleAccounting": 33, "doubleAccounting": 34}
HALIGN = table("left center right fill justify distributed centerContinuous:center_across")
VALIGN = table("top center:vcenter justify:vjustify distributed:vdistributed")
OPERATORS = table(
    "between notBetween equal notEqual greaterThan lessThan greaterThanOrEqual lessThanOrEqual",
    "between not_between == != > < >= <=",
)
TEXT_RULES = table(
    "containsText notContainsText beginsWith endsWith", "containing not_containing begins_with ends_with"
)
SIMPLE_RULES = table(
    "duplicateValues uniqueValues containsBlanks notContainsBlanks containsErrors notContainsErrors",
    "duplicate unique blanks no_blanks errors no_errors",
)
PERIODS = table(
    "last7Days lastWeek thisWeek nextWeek lastMonth thisMonth nextMonth today yesterday tomorrow",
    "last_7_days last_week this_week next_week last_month this_month next_month today yesterday tomorrow",
)
ICONS = table(
    "3Arrows 3Flags 3TrafficLights2 3Symbols 4Arrows 4RedToBlack 4TrafficLights 5ArrowsGray 5Quarters 3ArrowsGray "
    "3TrafficLights1 3Signs 3Symbols2 4ArrowsGray 4Rating 5Arrows 5Rating",
    "3_arrows 3_flags 3_traffic_lights_rimmed 3_symbols_circled 4_arrows 4_red_to_black 4_traffic_lights "
    "5_arrows_gray 5_quarters 3_arrows_gray 3_traffic_lights 3_signs 3_symbols 4_arrows_gray 4_ratings 5_arrows "
    "5_ratings",
)
VALIDATIONS = table("whole decimal list date time textLength custom", "integer decimal list date time length custom")
CHART_TYPES = table(
    "BarChart LineChart AreaChart PieChart DoughnutChart ScatterChart RadarChart",
    "column line area pie doughnut scatter radar",
)
LABEL_POSITIONS = table(
    "outEnd inEnd ctr inBase t b l r bestFit",
    "outside_end inside_end center inside_base above below left right best_fit",
)
LEGENDS = table("l t b tr", "left top bottom top_right")
SCHEME_ALIASES = {"tx1": "dk1", "bg1": "lt1", "tx2": "dk2", "bg2": "lt2"}
EMU_PX = 9525
URL_LIKE = re.compile(r"(ftp|http|https|mailto|internal|external):", re.I)
ESCAPE = re.compile(r"_x([0-9A-F]{4})_")  # OOXML escape of a character: openpyxl returns the raw text
UNDERSCORE = "\ue000"  # stands for an escaped "_" (_x005F_) that openpyxl would drop, see readable()
SIDES = ("left", "right", "top", "bottom")


class Raw(str):
    """Python source emitted as is (a format variable)."""


def read_chart_keeping_title_flag(cs):
    """openpyxl's chart reader, plus the autoTitleDeleted flag it drops (Excel titles a one-series chart itself)."""
    chart = read_chart(cs)
    chart.auto_title_deleted = cs.chart.autoTitleDeleted
    return chart


openpyxl.reader.drawings.read_chart = read_chart_keeping_title_flag  # type: ignore[attr-defined]


def lit(v):
    """Python source of a value (double-quoted strings; dicts and lists on one line)."""
    if isinstance(v, Raw):
        return str(v)
    if isinstance(v, dict):
        return "{" + ", ".join(f"{lit(k)}: {lit(x)}" for k, x in v.items()) + "}"
    if isinstance(v, list | tuple):
        return "[" + ", ".join(lit(x) for x in v) + "]"
    return json.dumps(v, ensure_ascii=False) if isinstance(v, str) else repr(v)  # datetime.* needs `import datetime`


def one_line(text):
    """text collapsed to one line: a line break (sheet names may hold one) would turn a comment into live code."""
    return " ".join(str(text).split())


def stmt(fn, *args, **kw):
    """`fn(args, key=value)` as source; trailing None arguments are left out."""
    args = list(args)
    while args and args[-1] is None:
        args.pop()
    return f"{fn}({', '.join([*map(lit, args), *(f'{k}={lit(v)}' for k, v in kw.items())])})"


def value(v):
    """A cell value as the script writes it: _xHHHH_ escapes decoded, dates before 1900-03-01 as serial numbers
    (xlsxwriter converts them wrongly)."""
    if isinstance(v, str):
        return ESCAPE.sub(lambda m: chr(int(m[1], 16)), v).replace(UNDERSCORE, "_")
    return to_excel(v) if isinstance(v, date) and (v.year, v.month) < (1900, 3) else v


def num(s):
    """The number a formula/cfvo text stands for, else the text."""
    try:
        f = float(s)
    except TypeError, ValueError:
        return s
    return int(f) if f.is_integer() else f


def trim(x):
    return int(x) if isinstance(x, float) and x.is_integer() else x


def xl_width(w):
    """File width of a column -> the width to pass to xlsxwriter, which adds 5 pixels of padding itself."""
    p = round(w * 7)
    return round((p - 5) / 7, 2) if p >= 12 else round(p / 12, 2)


def quote(sheet):
    return sheet if re.fullmatch(r"\w+", sheet) else "'" + sheet.replace("'", "''") + "'"


def readable(src):
    """The workbook with every escaped underscore (_x005F_) of the shared strings kept for value(): openpyxl strips
    'x005F_', which turns the literal text _x000D_ (stored _x005F_x000D_) into the escape of a carriage return."""
    buf = io.BytesIO()
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "xl/sharedStrings.xml":
                data = data.replace(b"_x005F_", UNDERSCORE.encode())
            zout.writestr(item, data)
    return buf


class Gen:
    def __init__(self, src, assets):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")  # what openpyxl cannot read is in the NOT REPRODUCED list
            self.wb: Any = openpyxl.load_workbook(readable(src), rich_text=True)
        self.src, self.assets = Path(src), assets
        self.theme, _ = theme_colors_fonts(self.wb)
        self.base = self.wb._fonts[0]  # the workbook's default font
        self.base_color = self.hexc(self.base.color)
        self.formats: dict[str, str] = {}  # json(props) -> variable name
        self.format_lines: list[str] = []
        self.styles: dict[tuple, Raw | None] = {}
        self.lost: list[tuple[str | None, str]] = []  # (sheet, or None for the workbook; what)
        self.body: list[str] = []
        self.where = ""
        self.merged: set[str] = set()
        self.risks = at_risk(self.src)
        if any("header or footer" in str(w.message) for w in caught):  # openpyxl ignores e.g. picture headers
            self.lost.append((None, "a header or footer openpyxl cannot parse (picture &G?) was dropped"))

    def add(self, *lines):
        self.body += lines

    def lose(self, what, sheet=None):
        """Report what the script cannot reproduce: in the list and, in place, as a comment."""
        what = one_line(what)
        self.lost.append((sheet, what))
        self.add(f"# NOT REPRODUCED: {what}")

    def at_risk_notes(self, sheet):
        """The at-risk objects of a sheet (None: of the workbook); charts are reported by chart()."""
        charts = 0
        for kind, items in self.risks.items():
            for item in items:
                where, what = item.split(": ", 1)
                if where == (sheet or "workbook") and kind != "charts":
                    self.lose(
                        f"{kind}: {what}" + " (written as a legacy array formula)" * (kind == "dynamic-arrays"), sheet
                    )
                charts += where == sheet and kind == "charts"
        unread = charts - len(self.wb[sheet]._charts) if sheet else 0
        if unread > 0:
            self.lose(f"{unread} chart(s) that openpyxl cannot read (e.g. chartex)", sheet)

    # ------------------------------------------------------------ colours and formats
    def hexc(self, color):
        if color is None or (color.type == "indexed" and color.indexed in (64, 65)):  # automatic
            return None
        if color.type == "theme" and color.theme in (10, 11):  # hyperlink colours: not in xlsx_theme's table
            base = self.theme.get(("hlink", "folHlink")[color.theme - 10])
            h = with_tint(base, color.tint or 0) if base else None
        else:
            h = resolve(color, self.theme)
        return f"#{h}" if h else None

    def font_props(self, f):
        """xlsxwriter font properties of an openpyxl Font/InlineFont that differ from the workbook default."""
        name = getattr(f, "rFont", None) or f.name  # InlineFont (rich text runs) names its font rFont
        p: dict[str, Any] = {}
        if name and name != self.base.name:
            p["font_name"] = name
        if f.sz and f.sz != self.base.sz:
            p["font_size"] = trim(f.sz)
        p |= {key: True for key, attr in (("bold", f.b), ("italic", f.i), ("font_strikeout", f.strike)) if attr}
        if f.u in UNDERLINES:
            p["underline"] = UNDERLINES[f.u]
        if f.vertAlign in ("superscript", "subscript"):
            p["font_script"] = 1 if f.vertAlign == "superscript" else 2
        color = self.hexc(f.color)
        if color and color != self.base_color:
            p["font_color"] = color
        return p

    def border_props(self, b):
        p: dict[str, Any] = {}
        for side in SIDES:
            s = getattr(b, side, None)
            if s is not None and s.style:
                p[side] = BORDERS[s.style]
                p[f"{side}_color"] = self.hexc(s.color)
        return p

    def cell_props(self, c):
        """xlsxwriter format properties of a cell, column or row (anything with font/fill/border/alignment)."""
        p = self.font_props(c.font)
        if c.number_format != "General":
            ids = {v: k for k, v in BUILTIN_FORMATS.items()}  # the locale-dependent date formats keep their id
            p["num_format"] = ids[c.number_format] if ids.get(c.number_format) in range(14, 23) else c.number_format
        fill = c.fill
        if getattr(fill, "stop", None):  # gradient: its first colour as a solid fill
            self.lose(f"gradient fill (first colour used as a solid fill), first used at {self.where}")
            p["bg_color"] = self.hexc(fill.stop[0].color)
        elif fill.fill_type == "solid":
            p["bg_color"] = self.hexc(fill.fgColor)
        elif fill.fill_type:
            p |= {"pattern": FILL_PATTERNS[fill.fill_type], "fg_color": self.hexc(fill.fgColor)}
            p["bg_color"] = self.hexc(fill.bgColor)
        p |= self.border_props(c.border)
        d = c.border.diagonal
        if d is not None and d.style and (c.border.diagonalUp or c.border.diagonalDown):
            p |= {"diag_type": c.border.diagonalUp + 2 * bool(c.border.diagonalDown), "diag_border": BORDERS[d.style]}
            p["diag_color"] = self.hexc(d.color)
        a = c.alignment
        p |= {"align": HALIGN.get(a.horizontal), "valign": VALIGN.get(a.vertical), "text_wrap": a.wrap_text or None}
        p |= {"shrink": a.shrink_to_fit or None, "indent": trim(a.indent) or None}
        if a.text_rotation:
            r = a.text_rotation
            p["rotation"] = 270 if r == 255 else -(r - 90) if r > 90 else r
        return {k: v for k, v in p.items() if v is not None and v != "#000000" or k == "font_color"}

    def dxf_props(self, d):
        """Format properties of a conditional format (a differential style: only what it sets)."""
        p: dict[str, Any] = {}
        if d.font is not None:
            p |= {k: v for k, v in self.font_props(d.font).items() if k not in ("font_name", "font_size")}
            p |= {"font_color": self.hexc(d.font.color)} if d.font.color is not None else {}
        if d.numFmt is not None and d.numFmt.formatCode != "General":
            p["num_format"] = d.numFmt.formatCode
        if d.fill is not None and d.fill.fill_type in (None, "solid"):  # here the fill colour sits in bgColor
            p["bg_color"] = self.hexc(d.fill.bgColor) or self.hexc(d.fill.fgColor)
        elif d.fill is not None:
            p |= {"pattern": FILL_PATTERNS[d.fill.fill_type], "fg_color": self.hexc(d.fill.fgColor)}
            p["bg_color"] = self.hexc(d.fill.bgColor)
        p |= self.border_props(d.border) if d.border is not None else {}
        return {k: v for k, v in p.items() if v is not None and v != "#000000" or k == "font_color"}

    def fmt(self, props, what=None):
        """Variable of the format with these properties (defined once, at the top of the script)."""
        if not props:
            return None
        key = json.dumps(props, sort_keys=True)
        if key not in self.formats:
            self.formats[key] = f"F{len(self.formats) + 1}"
            self.format_lines.append(
                f"{self.formats[key]} = wb.add_format({lit(props)})  # first used: {one_line(what or self.where)}"
            )
        return Raw(self.formats[key])

    def plain_format(self):
        """A format without properties: write_url would paint its blue underline on an unformatted cell."""
        if "plain" not in self.formats:
            self.formats["plain"] = "PLAIN"
            self.format_lines.append("PLAIN = wb.add_format()  # no formatting, for hyperlinks that are not styled")
        return Raw("PLAIN")

    def cell_fmt(self, c):
        if not c.has_style:  # cells openpyxl made for a comment only
            return None
        key = tuple(c._style)
        if key not in self.styles:
            self.styles[key] = self.fmt(self.cell_props(c), f"{self.where}!{c.coordinate}")
        return self.styles[key]

    # ------------------------------------------------------------ workbook
    def generate(self):
        for i, s in enumerate(self.wb._sheets, 1):
            self.where = s.title
            self.add("", f"# {'-' * 70}", f"# sheet {i}: {json.dumps(s.title, ensure_ascii=False)}")
            self.chartsheet(s) if isinstance(s, Chartsheet) else self.sheet(s)
        self.where = "workbook"
        names = list(self.wb.defined_names.items())
        names += [(f"{quote(ws.title)}!{n}", d) for ws in self.wb.worksheets for n, d in ws.defined_names.items()]
        self.add("", "# defined names" if names else "# workbook")
        for name, d in names:
            if d.hidden:
                self.lose(f"defined name {name} was hidden (now visible)")
            self.add(stmt("wb.define_name", name, "=" + d.attr_text))
        if self.wb.security is not None and self.wb.security.lockStructure:
            self.lose("workbook structure protection")
        self.at_risk_notes(None)
        return self.script()

    def script(self):
        wb, p = self.wb, self.wb.properties
        opts: dict[str, Any] = {"strings_to_urls": False}
        if (self.base.name, self.base.sz) != ("Calibri", 11):
            opts["default_format_properties"] = {"font_name": self.base.name, "font_size": trim(self.base.sz)}
        if wb.epoch == CALENDAR_MAC_1904:
            opts["date_1904"] = True
        meta = {"title": p.title, "subject": p.subject, "author": p.creator, "keywords": p.keywords}
        meta |= {"comments": p.description, "category": p.category}
        lost = [f"#   - {f'[{one_line(s)}] ' if s else ''}{w}" for s, w in self.lost]
        text = "\n".join(self.body)
        name = self.src.name.replace("\\", "\\\\").replace('"', '\\"')  # it must not close the docstring
        head = [
            "# pyright: reportArgumentType=false, reportCallIssue=false",
            "# (xlsxwriter accepts A1 strings through decorators that type checkers cannot see)",
            f'"""Build script of {name}: recreates the workbook from scratch with xlsxwriter (generated by',
            "xlsx_decompile.py). Edit it and re-run it: it rebuilds everything and writes out/<doc>.xlsx. Cell formats",
            "are defined once (F1, F2...); theme colours are fixed RGB values; values and formulas are written per",
            "sheet. Adopt it as the build of the document with `cp build_from_scratch.py build.py`.",
            '"""',
            "",
            *(["# NOT REPRODUCED from the original workbook:", *lost, ""] if lost else []),
            *(["import datetime"] if "datetime." in text else []),
            "import os",
            "import sys",
            "from pathlib import Path",
            "",
            "import xlsxwriter",
            "",
            "HERE = Path(__file__).resolve().parent",
            'sys.path.insert(0, os.environ.get("XLSX_KIT", str(HERE.parents[2] / ".agents/skills/xlsx/scripts")))',
            "",
            "from xlsx_kit import recalc  # noqa: E402",
            "",
            'out = HERE / "out" / f"{HERE.name}.xlsx"',
            "out.parent.mkdir(exist_ok=True)",
            f"wb = xlsxwriter.Workbook(str(out), {lit(opts)})",
            *([f"wb.set_properties({lit({k: v for k, v in meta.items() if v})})"] if any(meta.values()) else []),
            *(["", "# cell formats, defined once", *self.format_lines] if self.format_lines else []),
        ]
        tail = [
            "",
            "wb.close()",
            "recalc(out)  # xlsxwriter stores 0 for formulas: Excel fills the real results (skipped without Excel)",
            'print(f"built {out} ({len(wb.worksheets())} sheets)")',
        ]
        return "\n".join([*head, text, *tail]) + "\n"

    # ------------------------------------------------------------ one sheet
    def sheet(self, ws):
        self.add(stmt("ws = wb.add_worksheet", ws.title))
        self.view(ws)
        self.dimensions(ws)
        self.merges(ws)
        self.tables(ws)  # before the cells: add_table writes the header and total cells, the cells below overwrite
        self.cells(ws)
        self.validations(ws)
        self.conditional(ws)
        self.pictures(ws)
        for chart in ws._charts:
            self.chart(ws, chart)
        self.print_setup(ws)
        for pivot in ws._pivots:
            self.lose(f"pivot table {pivot.name!r}: its cells are plain values, the pivot itself is not recreated")
        if ws.protection.sheet:
            self.lose(f"sheet protection of {ws.title!r}", ws.title)
        self.at_risk_notes(ws.title)

    def view(self, ws):
        v, tab = ws.sheet_view, self.hexc(ws.sheet_properties.tabColor)
        if ws.sheet_state == "veryHidden":
            self.lose(f"sheet {ws.title!r} was very hidden (now hidden)")
        lines = [
            "ws.hide()" if ws.sheet_state != "visible" else None,
            "ws.activate()" if ws is self.wb.active else None,
        ]
        lines += [
            stmt("ws.set_tab_color", tab) if tab else None,
            stmt("ws.set_zoom", v.zoomScale) if v.zoomScale not in (None, 100) else None,
        ]
        lines += [
            "ws.hide_gridlines(2)" if v.showGridLines is False else None,
            "ws.right_to_left()" if v.rightToLeft else None,
        ]
        lines += [
            "ws.hide_row_col_headers()" if v.showRowColHeaders is False else None,
            "ws.hide_zero()" if v.showZeros is False else None,
        ]
        self.add(*(x for x in lines if x))
        if v.pane is not None and v.pane.state == "split":
            self.lose("split panes (not frozen)")
        elif ws.freeze_panes:
            self.add(stmt("ws.freeze_panes", ws.freeze_panes))
        if ws.auto_filter.ref:
            self.add(stmt("ws.autofilter", ws.auto_filter.ref))
            if ws.auto_filter.filterColumn:
                self.lose(f"autofilter criteria on {ws.auto_filter.ref} (the range is filterable, nothing is filtered)")

    def dimensions(self, ws):
        if ws.sheet_format.defaultRowHeight not in (None, 15):
            self.add(stmt("ws.set_default_row", trim(ws.sheet_format.defaultRowHeight)))
        for cd in sorted(ws.column_dimensions.values(), key=lambda d: d.min or 0):
            first, last = cd.min or 1, cd.max or cd.min or 1
            ref = f"{get_column_letter(first)}:{get_column_letter(last)}"
            fmt = self.fmt(self.cell_props(cd), f"{self.where} column {ref}") if cd.has_style else None
            opts = {
                k: v for k, v in (("level", cd.outlineLevel), ("hidden", cd.hidden), ("collapsed", cd.collapsed)) if v
            }
            width = xl_width(cd.width) if cd.width else None
            width = None if width == 8.43 else width
            if width or fmt or opts:
                self.add(stmt("ws.set_column", ref, width, fmt, opts or None))
        for r, rd in sorted(ws.row_dimensions.items()):
            fmt = self.fmt(self.cell_props(rd), f"{self.where} row {r}") if rd.has_style else None
            opts = {
                k: v for k, v in (("level", rd.outlineLevel), ("hidden", rd.hidden), ("collapsed", rd.collapsed)) if v
            }
            if rd.ht is not None or fmt or opts:
                self.add(f"{stmt('ws.set_row', r - 1, trim(rd.ht), fmt, opts or None)}  # row {r}")

    def merges(self, ws):
        self.merged = set()
        for r in sorted(ws.merged_cells.ranges, key=lambda r: (r.min_row, r.min_col)):
            tl = ws.cell(r.min_row, r.min_col)
            v = value(tl.value) if self.plain(tl) and tl.value not in (None, "") else ""
            if v != "":
                self.merged.add(tl.coordinate)  # written by merge_range: the cell loop skips it
            self.add(stmt("ws.merge_range", r.coord, v, self.cell_fmt(tl)))

    # ------------------------------------------------------------ cells
    def plain(self, c):
        """True when ws.write / write_row can write the value of the cell as it is."""
        v = c.value
        if c.hyperlink or isinstance(v, ArrayFormula | DataTableFormula | CellRichText):
            return False
        return not (isinstance(v, str) and (c.data_type in "fe" or v.startswith("=") or URL_LIKE.match(v)))

    def call(self, c, fmt):
        """Statement writing a cell that is not plain."""
        v, ref = c.value, c.coordinate
        if isinstance(v, ArrayFormula):
            return stmt("ws.write_array_formula", v.ref, v.text, fmt)
        if isinstance(v, DataTableFormula):
            self.lose(f"data table formula at {self.where}!{ref} (cell left blank)")
            return stmt("ws.write_blank", ref, None, fmt)
        if isinstance(v, CellRichText):
            return self.rich(c, fmt)
        if c.hyperlink:
            h = c.hyperlink
            url = f"internal:{h.location}" if not h.target else h.target + (f"#{h.location}" if h.location else "")
            if not re.match(r"(ftp|http)s?://|mailto:|internal:", url):  # a file: xlsxwriter wants external:<path>
                url = "external:" + re.sub(r"^file:///", "", url)
            extra = {"string": str(value(v))} if v is not None else {}
            return stmt(
                "ws.write_url",
                ref,
                url,
                fmt or self.plain_format(),
                **extra,
                **({"tip": h.tooltip} if h.tooltip else {}),
            )
        if c.data_type == "e":
            self.lose(f"error constant {v} at {self.where}!{ref} (written as a formula)")
            return stmt("ws.write_formula", ref, "=" + v, fmt)
        return stmt("ws.write_formula" if c.data_type == "f" else "ws.write_string", ref, value(v), fmt)

    def rich(self, c, fmt):
        runs: list[tuple[Raw | None, str]] = []  # (format, text); consecutive unformatted runs are joined
        for run in c.value:
            text, props = (value(run), {}) if isinstance(run, str) else (value(run.text), self.font_props(run.font))
            text = str(text)
            f = self.fmt(props, f"{self.where}!{c.coordinate} rich text") if text else None
            if runs and f is None and runs[-1][0] is None:
                runs[-1] = (None, runs[-1][1] + text)
            elif text:
                runs.append((f, text))
        if len(runs) < 2:
            self.lose(f"rich text with a single run at {self.where}!{c.coordinate} (written as plain text)")
            return stmt("ws.write_string", c.coordinate, value(str(c.value)), fmt)
        return stmt(
            "ws.write_rich_string", c.coordinate, *[x for f, text in runs for x in ((f, text) if f else (text,))], fmt
        )

    def write_run(self, run):
        """ws.write / write_row for consecutive plain cells of one format, [(cell, format, value)]."""
        (first, fmt, _), values = run[0], [v for _, _, v in run]
        if len(values) == 1:
            self.add(
                f"ws.write({lit(first.coordinate)}, None, {lit(fmt)})"
                if values[0] is None
                else stmt("ws.write", first.coordinate, values[0], fmt)
            )
        elif len(values) <= 8:
            self.add(stmt("ws.write_row", first.coordinate, values, fmt))
        else:
            rows = [", ".join(lit(v) for v in values[i : i + 8]) + "," for i in range(0, len(values), 8)]
            self.add(
                f"ws.write_row({lit(first.coordinate)}, [",
                *[f"    {r}" for r in rows],
                f"]{', ' + lit(fmt) if fmt else ''})",
            )

    def cells(self, ws):
        covered = {  # cells inside an array formula: Excel fills them
            cell
            for c in ws._cells.values()
            if isinstance(c.value, ArrayFormula)
            for cell in CellRange(c.value.ref).cells
            if cell != (c.row, c.column)
        }
        rows: dict[int, list] = {}
        for (r, col), c in sorted(ws._cells.items()):
            keep = not isinstance(c, MergedCell) and (r, col) not in covered and c.coordinate not in self.merged
            if keep and (c.value is not None or c.has_style or c.comment):
                rows.setdefault(r, []).append(c)
        self.add("")
        for row in rows.values():
            run: list = []
            for c in row:
                fmt = self.cell_fmt(c)
                if self.plain(c) or c.value in (None, ""):
                    if run and (run[-1][0].column + 1 != c.column or run[-1][1] != fmt):
                        self.write_run(run)
                        run = []
                    run.append((c, fmt, None if c.value == "" else value(c.value)))
                else:
                    if run:
                        self.write_run(run)
                        run = []
                    self.add(self.call(c, fmt))
            if run:
                self.write_run(run)
        for c in (c for row in rows.values() for c in row if c.comment):
            self.add(
                stmt(
                    "ws.write_comment",
                    c.coordinate,
                    c.comment.text,
                    {"author": c.comment.author} if c.comment.author else None,
                )
            )

    # ------------------------------------------------------------ tables, validation, conditional formats
    def tables(self, ws):
        for t in ws.tables.values():
            cols = []
            for tc in t.tableColumns:
                col: dict[str, Any] = {"header": tc.name}
                if tc.calculatedColumnFormula is not None and tc.calculatedColumnFormula.attr_text:
                    col["formula"] = "=" + tc.calculatedColumnFormula.attr_text
                fn = tc.totalsRowFunction
                if fn == "custom" and tc.totalsRowFormula is not None:
                    col["total_function"] = "=" + (tc.totalsRowFormula.attr_text or "")
                elif fn and fn not in ("none", "custom"):
                    col["total_function"] = {"countNums": "count_nums", "stdDev": "std_dev"}.get(fn, fn)
                elif tc.totalsRowLabel:
                    col["total_string"] = tc.totalsRowLabel
                cols.append(col)
            s = t.tableStyleInfo
            opts: dict[str, Any] = {"name": t.displayName or t.name, "columns": cols, "style": s.name if s else None}
            if s is not None:
                opts |= {
                    k: True
                    for k, v in (
                        ("first_column", s.showFirstColumn),
                        ("last_column", s.showLastColumn),
                        ("banded_columns", s.showColumnStripes),
                    )
                    if v
                }
                opts |= {"banded_rows": False} if not s.showRowStripes else {}
            opts |= {"total_row": True} if t.totalsRowCount else {}
            opts |= {"header_row": False} if t.headerRowCount == 0 else {}
            opts |= {"autofilter": False} if t.autoFilter is None else {}
            self.add("", f"# table {t.displayName!r}", stmt("ws.add_table", t.ref, opts))

    def validations(self, ws):
        for dv in ws.data_validations.dataValidation:
            ranges = str(dv.sqref).split()
            if dv.type is None and not (dv.promptTitle or dv.prompt):
                continue
            kind, f1, f2 = VALIDATIONS.get(dv.type or "", "any"), dv.formula1, dv.formula2

            def conv(f, dated=kind in ("date", "time")):
                if dated:
                    return from_excel(float(f)) if isinstance(num(f), int | float) else "=" + f
                return num(f) if num(f) != f else "=" + f

            o: dict[str, Any] = {"validate": kind}
            if kind == "list":
                o["source"] = f1[1:-1].replace('""', '"').split(",") if f1 and f1.startswith('"') else "=" + (f1 or "")
            elif kind == "custom":
                o["value"] = "=" + (f1 or "")
            elif kind != "any":
                o["criteria"] = OPERATORS[dv.operator or "between"].replace("_", " ")
                o |= (
                    {"minimum": conv(f1), "maximum": conv(f2)}
                    if o["criteria"] in ("between", "not between")
                    else {"value": conv(f1)}
                )
            o |= {
                k: False
                for k, off in (
                    ("ignore_blank", not dv.allow_blank),
                    ("dropdown", dv.showDropDown),
                    ("show_input", not dv.showInputMessage),
                    ("show_error", not dv.showErrorMessage),
                )
                if off
            }
            o |= {
                k: v
                for k, v in (
                    ("input_title", dv.promptTitle),
                    ("input_message", dv.prompt),
                    ("error_title", dv.errorTitle),
                    ("error_message", dv.error),
                )
                if v
            }
            o |= {"error_type": dv.errorStyle} if dv.errorStyle in ("warning", "information") else {}
            o |= {"multi_range": " ".join(ranges)} if len(ranges) > 1 else {}
            self.add(stmt("ws.data_validation", ranges[0], o))

    @staticmethod
    def cfvo(v):
        return v.type, (num(v.val) if v.type not in ("min", "max") and v.val is not None else None)

    def rule(self, rule, first):
        """xlsxwriter conditional_format options of an openpyxl Rule, or None (reported)."""
        t, f = rule.type, rule.formula
        o: dict[str, Any] = {}
        if t == "cellIs":
            crit = OPERATORS[rule.operator].replace("_", " ")
            o = {"type": "cell", "criteria": crit}
            o |= {"minimum": num(f[0]), "maximum": num(f[1])} if len(f) > 1 else {"value": num(f[0])}
        elif t == "expression":
            o = {"type": "formula", "criteria": "=" + f[0]}
        elif t in TEXT_RULES:
            o = {"type": "text", "criteria": TEXT_RULES[t].replace("_", " "), "value": rule.text}
        elif t in SIMPLE_RULES:
            o = {"type": SIMPLE_RULES[t]}
        elif t == "top10":
            o = {"type": "bottom" if rule.bottom else "top", "value": rule.rank} | (
                {"criteria": "%"} if rule.percent else {}
            )
        elif t == "aboveAverage":
            side = "below" if rule.aboveAverage is False else "above"
            o = {
                "type": "average",
                "criteria": f"{rule.stdDev} std dev {side}"
                if rule.stdDev
                else f"equal or {side}"
                if rule.equalAverage
                else side,
            }
        elif t == "timePeriod" and rule.timePeriod in PERIODS:
            o = {"type": "time_period", "criteria": PERIODS[rule.timePeriod].replace("_", " ")}
        elif t == "colorScale":
            kinds = [self.cfvo(v) for v in rule.colorScale.cfvo]
            o = {"type": f"{len(kinds)}_color_scale"}
            for n, (kind, val), color in zip(
                ("min", "mid", "max") if len(kinds) == 3 else ("min", "max"), kinds, rule.colorScale.color, strict=True
            ):
                o |= {f"{n}_type": kind, f"{n}_color": self.hexc(color)} | (
                    {f"{n}_value": val} if val is not None else {}
                )
        elif t == "dataBar":
            d = rule.dataBar
            (k1, v1), (k2, v2) = self.cfvo(d.cfvo[0]), self.cfvo(d.cfvo[1])
            o = {"type": "data_bar", "bar_color": self.hexc(d.color), "min_type": k1, "max_type": k2}
            o |= {k: v for k, v in (("min_value", v1), ("max_value", v2)) if v is not None}
            o |= {"bar_only": True} if d.showValue is False else {}
        elif t == "iconSet" and rule.iconSet.iconSet in ICONS:
            s = rule.iconSet
            icons = [
                {
                    "criteria": ">" if v.gte is False else ">=",
                    "type": "number" if v.type == "num" else v.type,
                    "value": num(v.val),
                }
                for v in s.cfvo[1:]
            ]
            o = {"type": "icon_set", "icon_style": ICONS[s.iconSet], "icons": icons[::-1]}  # xlsxwriter: highest first
            o |= {"reverse_icons": True} if s.reverse else {}
            o |= {"icons_only": True} if s.showValue is False else {}
        else:
            self.lose(f"conditional format rule {t!r} at {self.where}!{first} (not supported)")
            return None
        if rule.dxf is not None and t not in ("colorScale", "dataBar", "iconSet"):
            o["format"] = self.fmt(self.dxf_props(rule.dxf), f"{self.where} conditional format {first}")
        return {k: v for k, v in o.items() if v is not None} | ({"stop_if_true": True} if rule.stopIfTrue else {})

    def conditional(self, ws):
        rules = sorted(
            ((r.priority or 0, str(cf.sqref), r) for cf in ws.conditional_formatting for r in cf.rules),
            key=lambda x: x[0],
        )
        for _, sqref, rule in rules:
            ranges = sqref.split()
            if o := self.rule(rule, ranges[0]):
                self.add(
                    stmt("ws.conditional_format", ranges[0], o | ({"multi_range": sqref} if len(ranges) > 1 else {}))
                )

    # ------------------------------------------------------------ pictures and charts
    @staticmethod
    def box(ws, a):
        """(cell, x offset px, y offset px, width px, height px) of a drawing anchor."""
        px = lambda emu: round(emu / EMU_PX)  # noqa: E731
        if hasattr(a, "pos"):  # absolute anchor
            return "A1", px(a.pos.x), px(a.pos.y), px(a.ext.width), px(a.ext.height)
        f, x, y = a._from, px(a._from.colOff), px(a._from.rowOff)
        if getattr(a, "to", None) is None:
            w, h = px(a.ext.width), px(a.ext.height)
        else:
            widths = {}
            for cd in ws.column_dimensions.values():
                widths |= {
                    c: 0 if cd.hidden else round((cd.width or 9.140625) * 7)
                    for c in range(cd.min or 1, (cd.max or cd.min or 1) + 1)
                }

            def row_px(r):
                rd = ws.row_dimensions.get(r + 1)
                return round((getattr(rd, "ht", None) or ws.sheet_format.defaultRowHeight or 15) * 4 / 3)

            w = sum(widths.get(c + 1, 64) for c in range(f.col, a.to.col)) - x + px(a.to.colOff)
            h = sum(row_px(r) for r in range(f.row, a.to.row)) - y + px(a.to.rowOff)
        return f"{get_column_letter(f.col + 1)}{f.row + 1}", x, y, w, h

    def pictures(self, ws):
        for n, img in enumerate(ws._images, 1):
            cell, x, y, w, h = self.box(ws, img.anchor)
            stem = re.sub(r"[^A-Za-z0-9]+", "-", ws.title).strip("-") or "sheet"
            name = f"{stem}-{n}.{img.format.replace('jpeg', 'jpg')}"
            self.assets.mkdir(exist_ok=True)
            (self.assets / name).write_bytes(img._data())
            natural = Image(self.assets / name)  # xlsxwriter's own size of the picture, to derive the scale
            sx, sy = w / (natural._width * 96 / natural._x_dpi), h / (natural._height * 96 / natural._y_dpi)
            opts = {"x_offset": x, "y_offset": y} if x or y else {}
            opts |= (
                {"x_scale": round(sx, 4), "y_scale": round(sy, 4)} if abs(sx - 1) > 0.005 or abs(sy - 1) > 0.005 else {}
            )
            self.add(
                "",
                f"# picture {name}",
                f'ws.insert_image({lit(cell)}, str(HERE / "assets" / {lit(name)}), {lit(opts)})',
            )

    def scheme(self, name, mod=1.0, off=0.0):
        """'#RRGGBB' of a theme colour (accent1...) with DrawingML luminance modulation and offset."""
        base = self.theme.get(SCHEME_ALIASES.get(name, name))
        if not base:
            return None
        hue, light, sat = colorsys.rgb_to_hls(*(int(base[i : i + 2], 16) / 255 for i in (0, 2, 4)))
        rgb = colorsys.hls_to_rgb(hue, min(1.0, light * mod + off), sat)
        return "#" + "".join(f"{round(c * 255):02X}" for c in rgb)

    def paint(self, sp):
        """(fill colour, line colour) of chart shape properties, '#RRGGBB' or None."""

        def solid(fill):
            if fill is None:
                return None
            if fill.srgbClr is not None:
                return f"#{fill.srgbClr}"
            c = fill.schemeClr
            return self.scheme(str(c.val), (c.lumMod or 100000) / 100000, (c.lumOff or 0) / 100000) if c else None

        return (
            (None, None) if sp is None else (solid(sp.solidFill), solid(sp.ln.solidFill) if sp.ln is not None else None)
        )

    @staticmethod
    def title(t):
        if t is None or t.tx is None:
            return None
        if t.tx.rich is not None:
            return "".join(r.t for p in t.tx.rich.p for r in p.r or [])
        return "=" + t.tx.strRef.f if t.tx.strRef is not None else None

    @staticmethod
    def ref(src):
        """'=Sheet!$A$1:$A$5' of a chart data source, or None."""
        r = next(
            (
                x
                for x in (getattr(src, a, None) for a in ("numRef", "strRef", "multiLvlStrRef"))
                if x is not None and x.f
            ),
            None,
        )
        return "=" + r.f if r is not None else None

    def axis(self, ax, grid):
        """set_x_axis / set_y_axis options of a chart axis that differ from xlsxwriter's defaults."""
        fmt = ax.numFmt
        o = {"name": self.title(ax.title), "min": trim(ax.scaling.min), "max": trim(ax.scaling.max)}
        o |= {"log_base": trim(ax.scaling.logBase), "major_unit": trim(getattr(ax, "majorUnit", None))}
        o |= {"reverse": True if ax.scaling.orientation == "maxMin" else None, "visible": False if ax.delete else None}
        o |= {
            "num_format": fmt.formatCode
            if fmt is not None and not fmt.sourceLinked and fmt.formatCode != "General"
            else None
        }
        o |= {
            "major_gridlines": {"visible": ax.majorGridlines is not None}
            if (ax.majorGridlines is not None) != grid
            else None
        }
        return {k: v for k, v in o.items() if v}

    @staticmethod
    def labels(d):
        if d is None:
            return None
        o: dict[str, Any] = {
            k: True
            for k, v in (
                ("value", d.showVal),
                ("category", d.showCatName),
                ("series_name", d.showSerName),
                ("percentage", d.showPercent),
                ("legend_key", d.showLegendKey),
            )
            if v
        }
        return (
            o | {"position": LABEL_POSITIONS.get(d.dLblPos), "num_format": d.numFmt if d.numFmt != "General" else None}
            if o
            else None
        )

    def series(self, kind, i, s, shared_labels):
        """add_series options of one chart series (explicit colours: xlsxwriter's default palette differs)."""
        ref = s.tx.strRef if s.tx is not None else None
        name = ref.f if ref is not None else s.tx.v if s.tx is not None else None
        d: dict[str, Any] = {"name": ("=" + name if ref is not None else name) if name else None}
        d |= {
            "categories": self.ref(s.xVal if kind == "ScatterChart" else s.cat),
            "values": self.ref(s.yVal if kind == "ScatterChart" else s.val),
        }
        fill, line = self.paint(s.spPr)
        default = self.scheme(f"accent{i % 6 + 1}")
        if kind in ("LineChart", "ScatterChart", "RadarChart"):
            width = s.spPr.ln.w / 12700 if s.spPr is not None and s.spPr.ln is not None and s.spPr.ln.w else None
            d["line"] = (
                {"none": True}
                if s.spPr is not None and s.spPr.ln is not None and s.spPr.ln.noFill
                else {"color": line or fill or default, "width": width}
            )
            if s.marker is not None and s.marker.symbol:
                mf = self.paint(s.marker.spPr)[0] or line or fill or default
                d["marker"] = {"type": s.marker.symbol, "size": trim(s.marker.size), "fill": {"color": mf}}
            d["smooth"] = True if s.smooth else None
        elif kind in ("PieChart", "DoughnutChart"):
            colors = {p.idx: self.paint(p.spPr)[0] for p in s.dPt}
            cells = (self.ref(s.val) or "")[1:].split("!")[-1].replace("$", "")  # points: the cells of the values
            n = CellRange(cells).size
            d["points"] = [
                {"fill": {"color": colors.get(k) or self.scheme(f"accent{k % 6 + 1}")}}
                for k in range(n["rows"] * n["columns"])
            ]
        else:
            d |= {"fill": {"color": fill or default}, "border": {"color": line} if line else None}
        d["invert_if_negative"] = True if s.invertIfNegative else None
        d["data_labels"] = self.labels(s.dLbls) or shared_labels
        return {k: v for k, v in d.items() if v is not None}

    def chart(self, ws, ch):
        kind = ch.__class__.__name__
        if kind not in CHART_TYPES:
            self.lose(f"{kind} on {ws.title!r} (chart type not supported)")
            return
        if len(ch._charts) > 1:
            self.lose(f"combined chart on {ws.title!r}: only the first plot ({kind}) is reproduced")
        o = {"type": "bar" if kind == "BarChart" and ch.barDir == "bar" else CHART_TYPES[kind]}
        grouping = getattr(ch, "grouping", None)
        if kind == "ScatterChart" and any(
            not (s.spPr is not None and s.spPr.ln is not None and s.spPr.ln.noFill) for s in ch.series
        ):
            o["subtype"] = "smooth_with_markers" if ch.scatterStyle == "smoothMarker" else "straight_with_markers"
        if kind == "RadarChart" and ch.radarStyle in ("filled", "marker"):
            o["subtype"] = "filled" if ch.radarStyle == "filled" else "with_markers"
        if grouping in ("stacked", "percentStacked") and kind in ("BarChart", "LineChart", "AreaChart"):
            o["subtype"] = "stacked" if grouping == "stacked" else "percent_stacked"
        title = self.title(ch.title)
        self.lose(
            f"{o['type']} chart {title or ''} on {ws.title!r}: "
            "only series, title, axes, legend, labels and colours are reproduced"
        )
        self.add("", stmt("chart = wb.add_chart", o))
        shared = self.labels(ch.dLbls)
        self.add(*(stmt("chart.add_series", self.series(kind, i, s, shared)) for i, s in enumerate(ch.series)))
        if title:
            self.add(stmt("chart.set_title", {"name": title}))
        elif ch.auto_title_deleted or len(ch.series) != 1:  # Excel titles a one-series chart with its name itself
            self.add('chart.set_title({"none": True})')
        if kind not in ("PieChart", "DoughnutChart"):
            for fn, ax, grid in (("x", ch.x_axis, False), ("y", ch.y_axis, True)):
                if a := self.axis(ax, grid):
                    self.add(stmt(f"chart.set_{fn}_axis", a))
        if ch.legend is None:
            self.add('chart.set_legend({"none": True})')
        elif ch.legend.legendPos in LEGENDS:
            self.add(stmt("chart.set_legend", {"position": LEGENDS[ch.legend.legendPos]}))
        if kind == "DoughnutChart" and ch.holeSize:
            self.add(f"chart.set_hole_size({ch.holeSize})")
        if isinstance(ws, Chartsheet):  # fills the sheet
            self.add("cs.set_chart(chart)")
        elif ch.anchor is not None:
            cell, x, y, w, h = self.box(ws, ch.anchor)
            self.add(stmt("chart.set_size", {"width": w, "height": h}))
            self.add(stmt("ws.insert_chart", cell, Raw("chart"), {"x_offset": x, "y_offset": y} if x or y else None))

    def chartsheet(self, cs):
        self.add(stmt("cs = wb.add_chartsheet", cs.title))
        for ch in cs._charts:
            self.chart(cs, ch)
        self.at_risk_notes(cs.title)

    # ------------------------------------------------------------ print setup
    def print_setup(self, ws):
        ps, m, po = ws.page_setup, ws.page_margins, ws.print_options
        fit = ws.sheet_properties.pageSetUpPr is not None and ws.sheet_properties.pageSetUpPr.fitToPage
        lines = ["ws.set_landscape()" if ps.orientation == "landscape" else None]
        lines += [stmt("ws.set_paper", ps.paperSize) if ps.paperSize else None]
        lines += [
            stmt(
                "ws.fit_to_pages",
                1 if ps.fitToWidth is None else ps.fitToWidth,
                1 if ps.fitToHeight is None else ps.fitToHeight,
            )
            if fit
            else None
        ]
        lines += [stmt("ws.set_print_scale", ps.scale) if ps.scale not in (None, 100) and not fit else None]
        lines += [
            stmt("ws.set_margins", m.left, m.right, m.top, m.bottom)
            if (m.left, m.right, m.top, m.bottom) != (0.7, 0.7, 0.75, 0.75)
            else None
        ]
        for name, part, margin in (("header", ws.oddHeader, m.header), ("footer", ws.oddFooter, m.footer)):
            text = str(part)
            if "&G" in text:
                self.lose(f"picture in the {name} of {ws.title!r} (&G removed)")
                text = text.replace("&G", "")
            lines += [
                stmt(f"ws.set_{name}", text, {"margin": margin} if margin != 0.3 else None)
                if text or margin != 0.3
                else None
            ]
        if any(str(p) for p in (ws.evenHeader, ws.evenFooter, ws.firstHeader, ws.firstFooter)):
            self.lose("first-page / even-page headers and footers")
        areas = [a.split("!")[-1].replace("$", "") for a in str(ws.print_area).split(",")] if ws.print_area else []
        if len(areas) > 1:
            self.lose(f"print area has {len(areas)} ranges: only the first is kept")
        lines += [stmt("ws.print_area", areas[0]) if areas else None]
        if ws.print_title_rows:
            first, last = ws.print_title_rows.replace("$", "").split(":")
            lines += [stmt("ws.repeat_rows", int(first) - 1, int(last) - 1)]
        lines += [stmt("ws.repeat_columns", ws.print_title_cols.replace("$", "")) if ws.print_title_cols else None]
        lines += [
            f"ws.{fn}()" if on else None
            for fn, on in (
                ("center_horizontally", po.horizontalCentered),
                ("center_vertically", po.verticalCentered),
                ("print_across", ps.pageOrder == "overThenDown"),
                ("print_row_col_headers", po.headings),
            )
        ]
        lines += ["ws.hide_gridlines(0)" if po.gridLines else None]
        lines += [f"ws.set_h_pagebreaks({[b.id for b in ws.row_breaks.brk]})" if ws.row_breaks.brk else None]
        lines += [f"ws.set_v_pagebreaks({[b.id for b in ws.col_breaks.brk]})" if ws.col_breaks.brk else None]
        if any(lines):
            self.add("", "# print setup", *(x for x in lines if x))


def decompile(src, out):
    """Write the script (and assets/) next to `out`; returns [(sheet or None, what)] of what is not reproduced."""
    out = Path(out)
    gen = Gen(src, out.parent / "assets")
    script = gen.generate()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(script, encoding="utf-8")
    return gen.lost


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("workbook")
    ap.add_argument("-o", "--output", required=True, help="script to write (assets/ goes next to it)")
    ns = ap.parse_args(argv)
    if Path(ns.workbook).suffix.lower() not in (".xlsx", ".xltx"):
        sys.exit(f"error: only .xlsx/.xltx can be decompiled: {ns.workbook}")
    lost = decompile(ns.workbook, ns.output)
    print(f"wrote {ns.output}")
    if lost:
        print("NOT REPRODUCED:")
        print("\n".join(f"  - {f'[{s}] ' if s else ''}{w}" for s, w in lost))


if __name__ == "__main__":
    main()
