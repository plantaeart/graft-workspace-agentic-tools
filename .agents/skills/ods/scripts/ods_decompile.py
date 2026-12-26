#!/usr/bin/env python3
"""Write a Python script that recreates an .ods from nothing but ods_kit calls: sheets, values and formulas, cell
styles (grouped into ranges), number formats, column widths, merged cells, freeze panes, named ranges, drop-down
lists, conditional fills, tables and charts. Lossy by design: what the kit cannot express is listed in the script
header.

Usage: python3 ods_decompile.py book.ods -o build_from_scratch.py
"""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "shared"))
import ods_kit as kit  # noqa: E402
from odf_core import col_letter, docstring_text, get, to_cm, xp  # noqa: E402


def hexc(v):
    return v.lstrip("#").upper() if v and v.startswith("#") else None


def style_args(pkg, el):
    """restyle() keyword arguments of a cell's style (only what is set)."""
    st = kit._state(pkg, el)
    cp, tp, pp = (st["props"].get(k, {}) for k in ("table-cell", "text", "paragraph"))
    args = {}
    if (v := hexc(cp.get("fo:background-color"))) and v != "FFFFFF":
        args["fill"] = v
    if v := hexc(tp.get("fo:color")):
        args["color_"] = v
    if tp.get("fo:font-weight") == "bold":
        args["bold"] = True
    if tp.get("fo:font-style") == "italic":
        args["italic"] = True
    if tp.get("fo:font-size", "").endswith("pt"):
        args["size"] = float(tp["fo:font-size"][:-2])
    if pp.get("fo:text-align") in ("start", "center", "end"):
        args["align"] = {"start": "left", "center": "center", "end": "right"}[pp["fo:text-align"]]
    if cp.get("style:vertical-align") in ("top", "middle"):
        args["valign"] = "center" if cp["style:vertical-align"] == "middle" else "top"
    if cp.get("fo:wrap-option") == "wrap":
        args["wrap"] = True
    border = cp.get("fo:border")
    if border and border != "none" and (m := re.search(r"#[0-9a-fA-F]{6}", border)):
        args["border"] = hexc(m[0])
    if fmt := kit.format_code(pkg, st["data"]):
        args["fmt"] = fmt
    return args


def fmt_args(args):
    return ", ".join(f"{k}={v!r}" for k, v in args.items())


class Writer:
    def __init__(self, wb, out):
        self.wb, self.pkg, self.lines, self.lost = wb, wb.pkg, [], set()
        self.out = Path(out)

    def emit(self, line):
        self.lines.append(line)

    def sheet(self, i, ws):
        name = kit.sheet_name(ws)
        self.emit(f"\n# --- sheet {name!r} ---")
        self.emit("ws = wb['Sheet1']" if i == 0 else f"ws = wb.create_sheet({name!r})")
        if i == 0 and name != "Sheet1":
            self.emit(f"wb.rename_sheet(ws, {name!r})")
        values, styles = {}, {}
        for r, c, el in kit._iter_cells(ws, styled=True):
            ref = f"{col_letter(c)}{r}"
            cell = kit.Cell(ws, r, c)
            if get(el, "table:formula"):
                values[ref] = cell.formula
            elif kit._has_content(el):
                v = cell.value
                values[ref] = v.isoformat() if hasattr(v, "isoformat") else v
                if hasattr(v, "isoformat"):
                    self.lost.add("dates are written as ISO text")
            if get(el, "table:style-name") not in (None, "Default") and (a := style_args(self.pkg, el)):
                styles.setdefault(tuple(a.items()), []).append((r, c))
        if values:
            self.emit(f"set_values(ws, {values!r})")
        for key, positions in styles.items():
            for ref in self.runs(positions):
                self.emit(f"style_range(ws, {ref!r}, {fmt_args(dict(key))})")
        for r, c, el in kit._iter_cells(ws):
            if get(el, "table:number-columns-spanned") or get(el, "table:number-rows-spanned"):
                c2 = c + int(get(el, "table:number-columns-spanned", "1")) - 1
                r2 = r + int(get(el, "table:number-rows-spanned", "1")) - 1
                self.emit(f"merge_cells(ws, '{col_letter(c)}{r}:{col_letter(c2)}{r2}')")
        last_r, last_c = kit.dimensions(ws)
        for c in range(1, max(last_c, 1) + 1):
            if abs(kit.column_width(ws, c) - 2.26) > 0.01:
                self.emit(f"set_column_width(ws, {col_letter(c)!r}, {round(kit.column_width(ws, c), 2)})")
        if frozen := kit.frozen_cell(ws):
            self.emit(f"freeze(ws, {frozen!r})")
        self.validations(ws)
        self.conditionals(ws)
        self.charts(ws)

    def runs(self, positions):
        """Contiguous horizontal runs of (row, col) as A1 ranges."""
        out, pos = [], sorted(set(positions))
        i = 0
        while i < len(pos):
            r, c = pos[i]
            j = i
            while j + 1 < len(pos) and pos[j + 1] == (r, pos[j][1] + 1):
                j += 1
            out.append(f"{col_letter(c)}{r}" + (f":{col_letter(pos[j][1])}{r}" if j > i else ""))
            i = j + 1
        return out

    def validations(self, ws):
        groups = {}
        for c in kit.iter_cells(ws):
            if n := get(c.element(), "table:content-validation-name"):
                groups.setdefault(n, []).append((c.row, c.col))
        for n, pos in groups.items():
            v = xp(self.pkg.body, f'table:content-validations/table:content-validation[@table:name="{n}"]')
            m = re.fullmatch(r'of:cell-content-is-in-list\((".*")\)', get(v[0], "table:condition")) if v else None
            if m:
                options = re.findall(r'"([^"]*)"', m[1])
                for ref in self.runs(pos):
                    self.emit(f"add_validation_list(ws, {ref!r}, {options!r})")
            else:
                self.lost.add("data validations other than inline drop-down lists")

    def conditionals(self, ws):
        for cf in xp(ws, "calcext:conditional-formats/calcext:conditional-format"):
            cond = xp(cf, "calcext:condition")[0]
            m = re.fullmatch(r"formula-is\((.*)\)", get(cond, "calcext:value"))
            style = xp(self.pkg.styles, f'//style:style[@style:display-name="{get(cond, "calcext:apply-style-name")}"]')
            bg = hexc(get(xp(style[0], "style:table-cell-properties")[0], "fo:background-color")) if style else None
            target = re.sub(r"[^.:]+\.", "", get(cf, "calcext:target-range-address"))
            if m and bg:
                self.emit(f"add_conditional_fill(ws, {target!r}, {kit.odf_to_a1('of:=' + m[1])[1:]!r}, {bg!r})")
            else:
                self.lost.add("conditional formats other than a formula with a fill")

    def charts(self, ws):
        for fr, kind, _cats, _series in kit.charts(ws):
            info = kit.chart_cells(self.pkg, fr)
            if info is None:
                self.lost.add("charts whose data is not a contiguous block of cells")
                continue
            cats, series, title = info
            x, y = to_cm(get(fr, "svg:x")), to_cm(get(fr, "svg:y"))
            w, h = to_cm(get(fr, "svg:width")), to_cm(get(fr, "svg:height"))
            anchor = kit.cell_at_xy(ws, x, y)
            fn = "add_line_chart" if kind == "line" else "add_bar_chart"
            extra = ", horizontal=True" if kind == "bar" else ""
            self.emit(
                f"{fn}(ws, {anchor!r}, {cats!r}, {series!r}, title={title!r}, size=({round(w, 2)}, {round(h, 2)}){extra})"
            )
            self.lost.add("chart colours, labels and axes are reset to the kit's defaults")

    def run(self, source):
        for i, ws in enumerate(self.wb.sheets):
            self.sheet(i, ws)
        for n in xp(self.pkg.body, "table:named-expressions/table:named-range"):
            ref = kit.odf_to_a1("of:=[" + get(n, "table:cell-range-address").replace("$", "").lstrip("'") + "]")
            sheet, _, cells = ref[1:].partition("!")
            self.emit(f"add_named_range(wb[{sheet.strip(chr(39))!r}], {get(n, 'table:name')!r}, {cells!r})")
        for d in xp(self.pkg.body, "table:database-ranges/table:database-range"):
            sheet, _, rng = get(d, "table:target-range-address").partition(".")
            self.emit(
                f"add_excel_table(wb[{sheet.strip(chr(39))!r}], {rng.replace('.', '')!r}, {get(d, 'table:name')!r})"
            )
        head = [
            f'"""Recreates {docstring_text(source.name)} from nothing but ods_kit calls (written by ods_decompile.py): edit freely.',
            "",
            "Not reproduced: " + (docstring_text("; ".join(sorted(self.lost))) if self.lost else "nothing known"),
            '"""',
            "",
            "import os",
            "import sys",
            "from pathlib import Path",
            "",
            "HERE = Path(__file__).resolve().parent",
            'sys.path.insert(0, os.environ.get("ODS_KIT", str(HERE.parents[2] / ".agents/skills/ods/scripts")))',
            "",
            "from ods_kit import *  # noqa: E402",
            "",
            "wb = blank_workbook()",
        ]
        tail = [
            "",
            'out = HERE / "out" / f"{HERE.name}.ods"',
            "out.parent.mkdir(exist_ok=True)",
            "wb.save(out)",
            "recalc(out)",
            'print(f"built {out}")',
        ]
        self.out.write_text("\n".join(head + self.lines + tail) + "\n", encoding="utf-8")


def decompile(path, out):
    path = Path(path)
    Writer(kit.open_workbook(path), out).run(path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("book")
    ap.add_argument("-o", "--out", required=True)
    args = ap.parse_args(argv)
    decompile(args.book, args.out)
    print(f"decompiled: {args.out}")


if __name__ == "__main__":
    main()
