#!/usr/bin/env python3
"""Helpers to edit and build .ods workbooks (OpenDocument Calc) as raw ODF XML while keeping the workbook's own style.
Counterpart of xlsx_kit.py: same names and call shapes where the concept maps.

Import from a workbook build script:

    sys.path.insert(0, os.environ["ODS_KIT"])
    from ods_kit import *
    wb = open_workbook("source.ods")      # Book: wb.sheetnames, wb["Sheet1"], wb.create_sheet(...), wb.save(path)
    use_theme("theme.json")               # palette produced by ods_theme.py (optional)
    ...
    wb.save("out/book.ods"); recalc("out/book.ods")

Formulas stay formulas: write "=B2*C2" strings (A1 syntax, converted to ODF's of:= syntax), never the computed
number. Colours are 6-hex strings without '#', or palette keys of T ("primary", "surface"...). Ranges are A1 strings
("B2:E9") on the given sheet. A sheet is its table:table element; a Cell is a lightweight (sheet, row, col) handle.
Unlike openpyxl nothing is lost on a round trip: parts and elements the kit does not touch are kept as they are.
The file stores no computed values until LibreOffice has seen it: call recalc(path) after wb.save().

Number formats use Excel-style codes: "#,##0", "0.0%", "0.00 €", "yyyy-mm-dd", "dd/mm/yyyy hh:mm".
"""

import copy
import datetime as dt
import itertools
import os
import re
import shutil
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path
from typing import Any

from lxml import etree

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "shared"))
import odf_core as core  # noqa: E402
from odf_chart import add_chart as _add_chart  # noqa: E402
from odf_chart import read_chart  # noqa: E402
from odf_core import Package, a1_to_odf, col_index, col_letter, get, odf_to_a1, pkg_of, prefixed, q, sub, xp  # noqa: E402
from odf_theme import load_palette  # noqa: E402

T = {
    "primary": "1F3A5F",
    "secondary": "2E86C1",
    "accent": "F4B942",
    "surface": "F4F7FA",
    "border": "C8CDD3",
    "text": "1F2A37",
    "muted": "8A94A6",
    "white": "FFFFFF",
    "success": "2E9E5B",
    "warning": "E8A33D",
    "danger": "D64545",
}
SERIES_ROLES = ["primary", "secondary", "accent", "success", "danger", "muted"]
CELL = "table:table-cell | table:covered-table-cell"
VALUE_ATTRS = [
    "office:value-type",
    "office:value",
    "office:string-value",
    "office:boolean-value",
    "office:date-value",
    "office:time-value",
    "office:currency",
    "calcext:value-type",
    "table:formula",
]
MAX_COLS = 1024
# attributes that hold cell or range addresses (and so a sheet name)
_ADDRESS_ATTRS = (
    "table:formula",
    "table:base-cell-address",
    "table:cell-range-address",
    "table:target-range-address",
    "table:condition",
    "table:expression",
    "calcext:target-range-address",
    "calcext:base-cell-address",
    "calcext:value",
    "chart:values-cell-range-address",
    "chart:label-cell-address",
)


def use_theme(path):
    """Load the 'palette' of a theme.json written by ods_theme.py into T (missing keys keep defaults)."""
    return load_palette(T, path)


def color(c: str) -> str:
    """6-hex colour of a palette key or a hex string."""
    return T.get(c, c).lstrip("#").upper()


def _hex(c: str) -> str:
    return "#" + color(c)


# ---------------------------------------------------------------- references


def parse_ref(ref):
    """'B2' -> (col, row), 1-based; '$B$2' works too."""
    m = re.fullmatch(r"\$?([A-Za-z]{1,3})\$?(\d+)", ref.strip())
    if not m:
        raise ValueError(f"not a cell reference: {ref!r}")
    return col_index(m[1]), int(m[2])


def range_bounds(ref):
    """'B2:C9' (or 'B2') -> (col1, row1, col2, row2)."""
    a, _, b = ref.partition(":")
    c1, r1 = parse_ref(a)
    c2, r2 = parse_ref(b or a)
    return min(c1, c2), min(r1, r2), max(c1, c2), max(r1, r2)


def _addr(ws, ref, absolute=True):
    """'Sheet1.$B$2:.$C$9' for an A1 range on ws."""
    c1, r1, c2, r2 = range_bounds(ref)
    d = "$" if absolute else ""
    first = f"{d}{col_letter(c1)}{d}{r1}"
    name = sheet_name(ws)
    name = f"'{name}'" if re.search(r"[^\w]", name) else name
    if (c1, r1) == (c2, r2):
        return f"{name}.{first}"
    return f"{name}.{first}:.{d}{col_letter(c2)}{d}{r2}"


# ---------------------------------------------------------------- workbook


class Book:
    """An open .ods; sheets are the table:table elements of content.xml."""

    def __init__(self, pkg):
        if pkg.kind != "spreadsheet":
            raise ValueError("not a spreadsheet")
        self.pkg = pkg
        pkg.xml("content.xml")  # parse both parts so pkg_of works on their elements
        pkg.xml("styles.xml")

    @property
    def sheets(self):
        return xp(self.pkg.body, "table:table")

    @property
    def sheetnames(self):
        return [get(s, "table:name") for s in self.sheets]

    def __getitem__(self, name):
        for s in self.sheets:
            if get(s, "table:name") == name:
                return s
        raise KeyError(f"no sheet {name!r}; sheets: {self.sheetnames}")

    def create_sheet(self, name, index=None):
        import ods_new

        if name in self.sheetnames:
            raise ValueError(f"sheet {name!r} already exists")
        if not name or re.search(r"[\[\]:*?/\\]", name) or len(name) > 31:
            raise ValueError(f"invalid sheet name {name!r} (max 31 characters, none of []:*?/\\)")
        ws = ods_new.empty_sheet(self.pkg.body, name)
        if index is not None:
            self.pkg.body.remove(ws)
            others = self.sheets
            if index < len(others):
                others[index].addprevious(ws)
            else:
                others[-1].addnext(ws)
        return ws

    def rename_sheet(self, ws, new_name):
        """Rename a sheet and every reference to it: formulas, named ranges, tables, validations, conditional
        formats, chart ranges and the freeze-pane setting."""
        old = sheet_name(ws)
        if new_name in self.sheetnames:
            raise ValueError(f"sheet {new_name!r} already exists")
        pat = re.compile(rf"(?<![\w.])(\$?)(?:'{re.escape(old)}'|{re.escape(old)})\.")
        roots = [self.pkg.content]
        roots += [self.pkg.xml(n) for n in self.pkg.names() if re.fullmatch(r"Object \d+/content\.xml", n)]
        for root in roots:
            for attr in _ADDRESS_ATTRS:
                for el in xp(root, f"//*[@{attr}]"):
                    el.set(q(attr), pat.sub(lambda m: f"{m[1]}{_quote(new_name)}.", el.get(q(attr))))
        if self.pkg.has("settings.xml"):
            for entry in xp(self.pkg.xml("settings.xml"), f'//config:config-item-map-entry[@config:name="{old}"]'):
                entry.set(q("config:name"), new_name)
        ws.set(q("table:name"), new_name)

    def remove_sheet(self, ws):
        if len(self.sheets) == 1:
            raise ValueError("a workbook needs at least one sheet")
        self.pkg.body.remove(ws)

    def save(self, path):
        self.pkg.save(path)


def _quote(name):
    return f"'{name}'" if re.search(r"[^\w]", name) else name


def sheet_name(ws):
    return get(ws, "table:name")


def open_workbook(path):
    return Book(Package.open(path))


def template(path):
    """A workbook with the sheets, styles and names of path (an .ods or .ots)."""
    import ods_new

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "t.ods"
        ods_new.new_workbook(out, template=path)
        return open_workbook(out)


# ---------------------------------------------------------------- the sparse grid


def _int(el, attr, default=1):
    return int(get(el, attr, str(default)))


def _row_els(ws):
    return xp(ws, "table:table-row | table:table-header-rows/table:table-row | table:table-row-group//table:table-row")


def _split(el, idx, n, target, rep_attr):
    """el repeats n times starting at index idx; make the repetition holding `target` a single element and return
    it (repeats before and after become sibling copies)."""
    before, after = target - idx, idx + n - 1 - target
    if before:
        pre = copy.deepcopy(el)
        _repeat(pre, rep_attr, before)
        el.addprevious(pre)
    if after:
        post = copy.deepcopy(el)
        _repeat(post, rep_attr, after)
        el.addnext(post)
    el.attrib.pop(q(rep_attr), None)
    return el


def _repeat(el, attr, n):
    if n > 1:
        el.set(q(attr), str(n))
    else:
        el.attrib.pop(q(attr), None)


def _empty_cell():
    return etree.Element(q("table:table-cell"))


def _row_at(ws, r, create=True) -> Any:
    """The table:table-row of 1-based row r, split out of a repeated run when needed. The last row found is
    remembered per sheet (rows are only ever appended, so its index stays valid): reading or writing row after
    row costs one step per row instead of a walk from the top."""
    hints = pkg_of(ws).__dict__.setdefault("_row_hints", {})
    idx, start = hints.get(id(ws), (1, None))
    if start is None or idx > r or start.getparent() is not ws:
        idx, rows = 1, _row_els(ws)
    else:
        rows = itertools.chain([start], start.itersiblings(q("table:table-row")))
    last = None
    for tr in rows:
        n = _int(tr, "table:number-rows-repeated")
        if idx <= r < idx + n:
            row = _split(tr, idx, n, r, "table:number-rows-repeated") if n > 1 else tr
            if row.getparent() is ws:
                hints[id(ws)] = (r, row)
            return row
        idx, last = idx + n, tr
    if not create:
        return None
    if last is None:
        anchor = (xp(ws, "table:table-column") or [None])[-1]
        parent = ws
    else:
        anchor, parent = last, last.getparent()
    new = etree.Element(q("table:table-row"))
    if r > idx:
        gap = etree.Element(
            q("table:table-row"), {q("table:number-rows-repeated"): str(r - idx)} if r - idx > 1 else {}
        )
        gap.append(_empty_cell())
        _place_after(parent, anchor, gap)
        anchor = gap
    _place_after(parent, anchor, new)
    return new


def _place_after(parent, anchor, el):
    if anchor is None:
        parent.insert(0, el)
    else:
        anchor.addnext(el)


def _cell_at(tr, c, create=True) -> Any:
    idx, last = 1, None
    for cell in tr.xpath(CELL, namespaces=core.NS):
        n = _int(cell, "table:number-columns-repeated")
        if idx <= c < idx + n:
            return _split(cell, idx, n, c, "table:number-columns-repeated") if n > 1 else cell
        idx, last = idx + n, cell
    if not create:
        return None
    if c > idx:
        gap = etree.Element(
            q("table:table-cell"), {q("table:number-columns-repeated"): str(c - idx)} if c - idx > 1 else {}
        )
        _place_after(tr, last, gap)
        last = gap
    new = _empty_cell()
    _place_after(tr, last, new)
    return new


def _used(ws):
    """(rows, cols) of the used area: the last row and column holding a value, formula, or style-free content."""
    max_r = max_c = 0
    idx = 1
    for tr in _row_els(ws):
        n = _int(tr, "table:number-rows-repeated")
        c_idx, last_c = 1, 0
        for cell in tr.xpath(CELL, namespaces=core.NS):
            m = _int(cell, "table:number-columns-repeated")
            if _has_content(cell):
                last_c = c_idx + m - 1
            c_idx += m
        if last_c:
            max_r, max_c = idx + n - 1, max(max_c, last_c)
        idx += n
    return max_r, max_c


def _has_content(cell):
    return get(cell, "office:value-type") is not None or get(cell, "table:formula") is not None or len(cell) > 0


def dimensions(ws):
    """(last row, last column) holding data, 1-based; (0, 0) for an empty sheet."""
    return _used(ws)


def _iter_cells(ws, styled=False):
    """(row, col, element) of every non-empty cell, row-major; repeated cells are not expanded (first position).
    styled=True also yields empty cells with their own style (small repeats only)."""
    idx = 1
    for tr in _row_els(ws):
        n = _int(tr, "table:number-rows-repeated")
        c_idx = 1
        for cell in tr.xpath(CELL, namespaces=core.NS):
            m = _int(cell, "table:number-columns-repeated")
            own = styled and m <= 50 and get(cell, "table:style-name") not in (None, "Default")
            if _has_content(cell) or own:
                for k in range(m if own and not _has_content(cell) else 1):
                    yield idx, c_idx + k, cell
            c_idx += m
        idx += n


# ---------------------------------------------------------------- cells


class Cell:
    """Handle on one cell (1-based row and column) of a sheet; the XML element is resolved on demand."""

    __slots__ = ("_el", "col", "row", "ws")

    def __init__(self, ws, row, col, el=None):
        self.ws, self.row, self.col, self._el = ws, row, col, el

    @property
    def coordinate(self):
        return f"{col_letter(self.col)}{self.row}"

    ref = coordinate

    def __repr__(self):
        return f"<Cell {sheet_name(self.ws)}!{self.coordinate}>"

    def element(self, create=False) -> Any:
        if self._el is not None:
            return self._el
        tr = _row_at(self.ws, self.row, create)
        return _cell_at(tr, self.col, create) if tr is not None else None

    def offset(self, row=0, column=0):
        return Cell(self.ws, self.row + row, self.col + column)

    @property
    def is_merged_child(self):
        el = self.element()
        return el is not None and el.tag == q("table:covered-table-cell")

    @property
    def value(self) -> Any:
        """Python value (float, str, bool, date, datetime, time) or None; '=...' text for a formula never calculated."""
        el = self.element()
        return None if el is None else _read(el)

    @value.setter
    def value(self, v):
        _write(self.element(create=True), v)

    @property
    def formula(self):
        """'=B2*C2' (A1 syntax) or None."""
        el = self.element()
        f = get(el, "table:formula") if el is not None else None
        return odf_to_a1(f) if f else None

    @property
    def text(self):
        el = self.element()
        return "\n".join("".join(p.itertext()) for p in xp(el, "text:p")) if el is not None else ""


def cell(ws, ref):
    c, r = parse_ref(ref)
    return Cell(ws, r, c)


def cells(ws, ref):
    """Flat list of the cells of an A1 range ("B2:C9") or single cell, row-major."""
    c1, r1, c2, r2 = range_bounds(ref)
    return [Cell(ws, r, c) for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)]


def _read(el):
    vt = get(el, "office:value-type")
    if get(el, "calcext:value-type") == "error":
        return "".join(el.itertext())
    if vt in ("float", "percentage", "currency"):
        v = float(get(el, "office:value"))
        return int(v) if v.is_integer() else v
    if vt == "boolean":
        return get(el, "office:boolean-value") == "true"
    if vt == "date":
        raw = get(el, "office:date-value")
        return dt.datetime.fromisoformat(raw) if "T" in raw else dt.date.fromisoformat(raw)
    if vt == "time":
        return get(el, "office:time-value")
    if vt == "string":
        sv = get(el, "office:string-value")
        return sv if sv is not None else "\n".join("".join(p.itertext()) for p in xp(el, "text:p"))
    if get(el, "table:formula"):
        return odf_to_a1(get(el, "table:formula"))
    return "\n".join("".join(p.itertext()) for p in xp(el, "text:p")) or None


def _clear(el):
    for a in VALUE_ATTRS:
        el.attrib.pop(q(a), None)
    for child in list(el):
        if child.tag in (q("text:p"), q("text:h")):
            el.remove(child)


def _write(el, value):
    _clear(el)
    if value is None:
        return
    if isinstance(value, bool):
        el.set(q("office:value-type"), "boolean")
        el.set(q("calcext:value-type"), "boolean")
        el.set(q("office:boolean-value"), "true" if value else "false")
        shown = "TRUE" if value else "FALSE"
    elif isinstance(value, int | float):
        el.set(q("office:value-type"), "float")
        el.set(q("calcext:value-type"), "float")
        el.set(q("office:value"), repr(value))
        shown = str(value)
    elif isinstance(value, dt.datetime | dt.date):
        el.set(q("office:value-type"), "date")
        el.set(q("calcext:value-type"), "date")
        el.set(q("office:date-value"), value.isoformat())
        shown = value.isoformat()
    elif isinstance(value, str) and value.startswith("="):
        el.set(q("table:formula"), a1_to_odf(value))  # no cached value: recalc() fills it
        return
    else:
        text = str(value)
        el.set(q("office:value-type"), "string")
        el.set(q("calcext:value-type"), "string")
        for line in text.split("\n"):
            sub(el, "text:p", text=line)
        return
    sub(el, "text:p", text=shown)


def norm(s):
    """Text as compared by find_cell(): no-break spaces (U+00A0, U+202F) become plain spaces, runs of blanks one."""
    return " ".join(str(s).replace("\u00a0", " ").replace("\u202f", " ").split())


def iter_cells(ws):
    """Cell handles of every non-empty cell of the sheet, row-major."""
    for r, c, el in list(_iter_cells(ws)):
        # a cell inside a repeated run shares its element with the others: only single ones are safe to keep
        single = (
            _int(el, "table:number-columns-repeated") == 1 and _int(el.getparent(), "table:number-rows-repeated") == 1
        )
        yield Cell(ws, r, c, el if single else None)


def find_all(ws, prefix):
    p = norm(prefix)
    return [c for c in iter_cells(ws) if isinstance(c.value, str) and norm(c.value).startswith(p)]


def find_cell(ws, prefix, nth=0):
    """Cell whose text starts with prefix (row-major order). The label is the stable key, not the address."""
    hits = find_all(ws, prefix)
    if len(hits) <= nth:
        seen = [str(c.value)[:30] for c in iter_cells(ws) if isinstance(c.value, str)][:25]
        raise KeyError(f"no cell #{nth} starting with {prefix!r} on {sheet_name(ws)!r}; first texts: {seen}")
    return hits[nth]


def right_of(c, n=1):
    return c.offset(column=n)


def below(c, n=1):
    return c.offset(row=n)


def value_right_of(c, n=1):
    return right_of(c, n).value


def value_below(c, n=1):
    return below(c, n).value


def set_value(c, value):
    """Set a cell's value keeping its style. Refuses to overwrite a formula with a constant (write a formula
    string, or clear the formula deliberately with cell.value = None) and to write into a merged range."""
    if c.is_merged_child:
        raise ValueError(f"{c.coordinate} is inside a merged range: write to its top-left cell")
    if c.formula and not (isinstance(value, str) and value.startswith("=")) and value is not None:
        raise ValueError(
            f"{c.coordinate} holds the formula {c.formula}: keep a formula, or set cell.value = None first"
        )
    c.value = value
    return c


def read_values(path, sheet=None):
    """Cached values of a saved workbook as a list of row tuples (formulas show their last calculated result;
    None when never calculated: call recalc() first)."""
    wb = open_workbook(path)
    ws = wb[sheet] if sheet else wb.sheets[0]
    rows, cols = _used(ws)
    grid: list[list[Any]] = [[None] * cols for _ in range(rows)]
    for r, c, el in _iter_cells(ws):
        vt = get(el, "office:value-type")
        if get(el, "table:formula") and vt is None:
            continue
        grid[r - 1][c - 1] = _read(el) if not get(el, "table:formula") else _cached(el)
    return [tuple(row) for row in grid]


def _cached(el):
    saved = get(el, "table:formula")
    el.attrib.pop(q("table:formula"))
    try:
        return _read(el)
    finally:
        el.set(q("table:formula"), saved)


# ---------------------------------------------------------------- styles and number formats


def copy_style(src, dst):
    """Copy the whole cell style (font, fill, border, alignment, number format) from one cell to another."""
    se = src.element()
    name = get(se, "table:style-name") if se is not None else None
    de = dst.element(create=True)
    if name:
        de.set(q("table:style-name"), name)
    else:
        de.attrib.pop(q("table:style-name"), None)
    return dst


_DATE_TOKENS = [
    ("yyyy", ("number:year", {"number:style": "long"})),
    ("yy", ("number:year", {})),
    ("mmmm", ("number:month", {"number:textual": "true", "number:style": "long"})),
    ("mmm", ("number:month", {"number:textual": "true"})),
    ("mm", ("number:month", {"number:style": "long"})),
    ("m", ("number:month", {})),
    ("dddd", ("number:day-of-week", {"number:style": "long"})),
    ("ddd", ("number:day-of-week", {})),
    ("dd", ("number:day", {"number:style": "long"})),
    ("d", ("number:day", {})),
    ("hh", ("number:hours", {"number:style": "long"})),
    ("h", ("number:hours", {})),
    ("ss", ("number:seconds", {"number:style": "long"})),
    ("s", ("number:seconds", {})),
]
_NUM_RE = re.compile(
    r'^(?P<pre>(?:"[^"]*"|[^#0,.%])*?)(?P<num>#,##0|#,###|0|#)(?:\.(?P<dec>0+))?(?P<pct>%?)(?P<post>.*)$'
)


def _literal(text):
    return text.replace('"', "")


def data_style(pkg, fmt):
    """Name of the number style (in content.xml automatic styles) for an Excel-like format code; reused per code."""
    cache = pkg.__dict__.setdefault("_numfmt", {})
    if fmt in cache:
        return cache[fmt]
    if re.search(r"[\[\];@*_\\]", re.sub(r'"[^"]*"', "", fmt)):
        raise ValueError(f"unsupported number format {fmt!r}: use #,##0 / 0.00 / 0.0% / 0.00 € / yyyy-mm-dd")
    auto = xp(pkg.content, "office:automatic-styles")[0]
    name = f"N{len(cache) + 100}"
    if re.search(r"[ymdhs]", fmt.replace('"', ""), re.I) and not re.search(r"[#0]", fmt):
        st = sub(
            auto,
            "number:date-style" if "h" not in fmt.lower() or "y" in fmt.lower() else "number:time-style",
            {"style:name": name},
        )
        _date_parts(st, fmt)
    else:
        m = _NUM_RE.match(fmt)
        if not m:
            raise ValueError(f"unsupported number format {fmt!r}: use #,##0 / 0.00 / 0.0% / 0.00 € / yyyy-mm-dd")
        pct = bool(m["pct"])
        st = sub(auto, "number:percentage-style" if pct else "number:number-style", {"style:name": name})
        if m["pre"]:
            sub(st, "number:text", text=_literal(m["pre"]))
        num = {
            "number:decimal-places": str(len(m["dec"] or "")),
            "number:min-integer-digits": "1" if m["num"] != "#" else "0",
        }
        if "," in m["num"]:
            num["number:grouping"] = "true"
        sub(st, "number:number", num)
        if pct:
            sub(st, "number:text", text="%")
        if m["post"]:
            sub(st, "number:text", text=_literal(m["post"]))
    cache[fmt] = name
    return name


def _date_parts(st, fmt):
    i, fmt = 0, fmt.replace('"', "")
    prev_hours = False
    while i < len(fmt):
        for tok, (tag, attrs) in _DATE_TOKENS:
            if fmt[i : i + len(tok)].lower() == tok:
                a = dict(attrs)
                if tok == "mm" and prev_hours or (tok in ("mm", "m") and fmt[i + len(tok) : i + len(tok) + 1] == ":"):
                    tag, a = "number:minutes", ({"number:style": "long"} if tok == "mm" else {})
                sub(st, tag, a)
                prev_hours = tok in ("h", "hh")
                i += len(tok)
                break
        else:
            sub(st, "number:text", text=fmt[i])
            i += 1


_DATE_BACK = {
    ("number:year", "long"): "yyyy",
    ("number:year", None): "yy",
    ("number:month", "long"): "mm",
    ("number:month", None): "m",
    ("number:day", "long"): "dd",
    ("number:day", None): "d",
    ("number:hours", "long"): "hh",
    ("number:hours", None): "h",
    ("number:minutes", "long"): "mm",
    ("number:minutes", None): "m",
    ("number:seconds", "long"): "ss",
    ("number:seconds", None): "s",
}


def format_code(pkg, name):
    """Excel-style code of a number/percentage/date style by its style:name (None when it has no equivalent)."""
    if not name:
        return None
    for root in (pkg.content, pkg.styles):
        hit = xp(
            root,
            f'//*[@style:name="{name}"][starts-with(local-name(), "number") or local-name() = "date-style"'
            ' or local-name() = "time-style" or local-name() = "percentage-style" or local-name() = "currency-style"]',
        )
        if hit:
            st = hit[0]
            break
    else:
        return None
    out = ""
    for part in st:
        tag = part.tag.split("}")[1]
        if tag == "text":
            out += part.text or ""
        elif tag == "number":
            dec = int(get(part, "number:decimal-places", "0"))
            out += ("#,##0" if get(part, "number:grouping") == "true" else "0") + (("." + "0" * dec) if dec else "")
        elif tag == "currency-symbol":
            out += part.text or ""
        elif tag == "month" and get(part, "number:textual") == "true":
            out += "mmmm" if get(part, "number:style") == "long" else "mmm"
        elif tag == "day-of-week":
            out += "dddd" if get(part, "number:style") == "long" else "ddd"
        elif (f"number:{tag}", get(part, "number:style")) in _DATE_BACK:
            out += _DATE_BACK[(f"number:{tag}", get(part, "number:style"))]
        elif tag == "fraction" or tag == "scientific-number":
            return None
    return out


def cell_format(c):
    """Excel-style number format code of a cell, or None for General."""
    el = c.element() if isinstance(c, Cell) else c
    pkg = pkg_of(el)
    st = xp(pkg.content, f'//style:style[@style:name="{get(el, "table:style-name")}"]') if el is not None else []
    return format_code(pkg, get(st[0], "style:data-style-name")) if st else None


def _state(pkg, el):
    """Properties of a cell's automatic style: {'props': {kind: {attr: value}}, 'data': name, 'parent': name}."""
    name = get(el, "table:style-name") if el is not None else None
    st = xp(pkg.content, f'//style:style[@style:name="{name}"]') if name else []
    if not st:
        return {"props": {}, "data": None, "parent": name or "Default"}
    st = st[0]
    props = {
        k: dict(xp(st, f"style:{k}-properties")[0].attrib)
        for k in ("table-cell", "text", "paragraph")
        if xp(st, f"style:{k}-properties")
    }
    props = {k: {prefixed(a): v for a, v in d.items()} for k, d in props.items()}
    return {
        "props": props,
        "data": get(st, "style:data-style-name"),
        "parent": get(st, "style:parent-style-name") or "Default",
    }


def restyle(
    c,
    fill=None,
    color_=None,
    bold=None,
    italic=None,
    size=None,
    align=None,
    valign=None,
    wrap=None,
    fmt=None,
    border=None,
    font=None,
):
    """Merge style properties into a cell's style (None leaves a property unchanged). fill/color_/border take
    palette keys or hex; align is left|center|right; border is a colour for a thin box (or 'none')."""
    el = c.element(create=True)
    pkg = pkg_of(c.ws)
    s = _state(pkg, el)
    cp, tp, pp = (s["props"].setdefault(k, {}) for k in ("table-cell", "text", "paragraph"))
    if fill is not None:
        cp["fo:background-color"] = _hex(fill)
    if color_ is not None:
        tp["fo:color"] = _hex(color_)
    if bold is not None:
        tp["fo:font-weight"] = "bold" if bold else "normal"
    if italic is not None:
        tp["fo:font-style"] = "italic" if italic else "normal"
    if size is not None:
        tp["fo:font-size"] = f"{size}pt"
    if font is not None:
        tp["style:font-name"] = font
    if align is not None:
        pp["fo:text-align"] = {"left": "start", "center": "center", "right": "end"}[align]
    if valign is not None:
        cp["style:vertical-align"] = {"top": "top", "center": "middle", "bottom": "bottom"}[valign]
    if wrap is not None:
        cp["fo:wrap-option"] = "wrap" if wrap else "no-wrap"
    if border is not None:
        cp["fo:border"] = "none" if border == "none" else f"0.05pt solid {_hex(border)}"
    if fmt is not None:
        s["data"] = data_style(pkg, fmt)
    props = {k: v for k, v in s["props"].items() if v}
    attrs = {"style:data-style-name": s["data"]} if s["data"] else {}
    el.set(q("table:style-name"), pkg.auto_style("table-cell", props, parent=s["parent"], prefix="ce", attrs=attrs))
    return c


def set_values(ws, mapping):
    """Write {"A1": value, "B2": "=A1*2"} in one call."""
    for ref, v in mapping.items():
        cell(ws, ref).value = v


def style_range(ws, ref, **kw):
    """restyle() every cell of a range with the same properties."""
    for c in cells(ws, ref):
        restyle(c, **kw)


def blank_workbook():
    """A new in-memory workbook with one empty sheet (what `just blank` starts from)."""
    import ods_new

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "b.ods"
        ods_new.new_workbook(out)
        return open_workbook(out)


def set_number_format(ws, ref, fmt):
    for c in cells(ws, ref):
        restyle(c, fmt=fmt)


def style_header(ws, ref):
    """Header row look from the palette: bold, light text on the primary fill, thin bottom border."""
    for c in cells(ws, ref):
        restyle(c, fill="primary", color_="white", bold=True, valign="center", wrap=True)
        el = c.element()
        s = _state(pkg_of(ws), el)
        s["props"].setdefault("table-cell", {})["fo:border-bottom"] = f"0.05pt solid {_hex('border')}"
        attrs = {"style:data-style-name": s["data"]} if s["data"] else {}
        el.set(
            q("table:style-name"),
            pkg_of(ws).auto_style("table-cell", s["props"], parent=s["parent"], prefix="ce", attrs=attrs),
        )


def write_table(ws, top_left, rows, header_style=True):
    """Write rows (first row = headers) from top_left; strings starting with '=' are formulas. Returns the range."""
    if not rows:
        raise ValueError("write_table: no rows")
    first = cell(ws, top_left)
    for i, row in enumerate(rows):
        for j, v in enumerate(row):
            if v is not None:
                first.offset(row=i, column=j).value = v
    last = first.offset(row=len(rows) - 1, column=max(map(len, rows)) - 1)
    if header_style:
        style_header(ws, f"{first.coordinate}:{first.offset(column=len(rows[0]) - 1).coordinate}")
    return f"{first.coordinate}:{last.coordinate}"


def merge_cells(ws, ref):
    """Merge a range into its top-left cell (the others become covered cells and lose their content)."""
    c1, r1, c2, r2 = range_bounds(ref)
    if (c1, r1) == (c2, r2):
        raise ValueError("merge_cells needs at least two cells")
    top = Cell(ws, r1, c1).element(create=True)
    for r in range(r1, r2 + 1):
        for c in range(c1, c2 + 1):
            if (r, c) != (r1, c1):
                el = Cell(ws, r, c).element(create=True)
                cov = etree.Element(q("table:covered-table-cell"))
                el.addprevious(cov)
                el.getparent().remove(el)
    if c2 > c1:
        top.set(q("table:number-columns-spanned"), str(c2 - c1 + 1))
    if r2 > r1:
        top.set(q("table:number-rows-spanned"), str(r2 - r1 + 1))


# ---------------------------------------------------------------- columns, rows, freeze panes


def _col_els(ws):
    return xp(
        ws,
        "table:table-column | table:table-columns/table:table-column"
        " | table:table-header-columns/table:table-column | table:table-column-group//table:table-column",
    )


def _col_at(ws, c):
    idx = 1
    for col in _col_els(ws):
        n = _int(col, "table:number-columns-repeated")
        if idx <= c < idx + n:
            return _split(col, idx, n, c, "table:number-columns-repeated") if n > 1 else col
        idx += n
    raise ValueError(f"column {col_letter(c)} is beyond the {MAX_COLS} columns of the sheet")


def column_width(ws, col):
    """Width in cm of a column letter or 1-based index."""
    c = col_index(col) if isinstance(col, str) else col
    st = xp(
        pkg_of(ws).content,
        f'//style:style[@style:name="{get(_col_at(ws, c), "table:style-name")}"]/style:table-column-properties',
    )
    return core.to_cm(get(st[0], "style:column-width")) if st else 2.26


def set_column_width(ws, col, width_cm):
    c = col_index(col) if isinstance(col, str) else col
    el = _col_at(ws, c)
    pkg = pkg_of(ws)
    el.set(
        q("table:style-name"),
        pkg.auto_style(
            "table-column",
            {"table-column": {"style:column-width": f"{width_cm}cm", "fo:break-before": "auto"}},
            prefix="co",
        ),
    )


def autofit_columns(ws, min_width=8, max_width=60):
    """Approximate column widths (Excel character units) from the text length of constants and cached results;
    check the render. Columns with an explicit width in a source workbook are overwritten."""
    widths = {}
    for c in iter_cells(ws):
        v = c.value
        if v is None or (isinstance(v, str) and v.startswith("=")):
            continue
        n = 10 if hasattr(v, "year") else len(str(v))
        widths[c.col] = max(widths.get(c.col, 0), n)
    for col, n in widths.items():
        chars = max(min_width, min(max_width, n + 2))
        set_column_width(ws, col, round(chars * 0.19 + 0.2, 2))


def row_height(ws, row):
    st = xp(
        pkg_of(ws).content,
        f'//style:style[@style:name="{get(_row_at(ws, row), "table:style-name")}"]/style:table-row-properties',
    )
    return core.to_cm(get(st[0], "style:row-height")) if st else 0.45


def freeze(ws, c):
    """Freeze the rows above and the columns left of cell c ("B2" keeps row 1 and column A in view)."""
    col, row = parse_ref(c) if isinstance(c, str) else (c.col, c.row)
    pkg = pkg_of(ws)
    items = _view_items(pkg, sheet_name(ws))
    vals = {
        "HorizontalSplitMode": ("short", 2 if col > 1 else 0),
        "VerticalSplitMode": ("short", 2 if row > 1 else 0),
        "HorizontalSplitPosition": ("int", col - 1),
        "VerticalSplitPosition": ("int", row - 1),
        "ActiveSplitRange": ("short", 2 if row > 1 else 1),
        "PositionLeft": ("int", 0),
        "PositionRight": ("int", col - 1),
        "PositionTop": ("int", 0),
        "PositionBottom": ("int", row - 1),
    }
    for item in list(items):
        items.remove(item)
    for k, (typ, v) in vals.items():
        sub(items, "config:config-item", {"config:name": k, "config:type": typ}, text=str(v))


def _view_items(pkg, sheet):
    """The config:config-item-map-entry of a sheet in settings.xml (created on demand)."""
    if not pkg.has("settings.xml"):
        decl = " ".join(f'xmlns:{p}="{u}"' for p, u in core.NS.items() if p in ("office", "config"))
        pkg.put_xml(
            "settings.xml",
            etree.fromstring(
                f'<office:document-settings {decl} office:version="1.3"><office:settings>'
                '<config:config-item-set config:name="ooo:view-settings">'
                '<config:config-item-map-indexed config:name="Views"><config:config-item-map-entry>'
                '<config:config-item config:name="ViewId" config:type="string">view1</config:config-item>'
                '<config:config-item-map-named config:name="Tables"/></config:config-item-map-entry>'
                "</config:config-item-map-indexed></config:config-item-set></office:settings></office:document-settings>"
            ),
        )
    root = pkg.xml("settings.xml")
    tables = xp(root, '//config:config-item-map-named[@config:name="Tables"]')[0]
    entry = xp(tables, f'config:config-item-map-entry[@config:name="{sheet}"]')
    return entry[0] if entry else sub(tables, "config:config-item-map-entry", {"config:name": sheet})


def frozen_cell(ws):
    """'B2' style reference of the frozen panes of a sheet, or None."""
    pkg = pkg_of(ws)
    if not pkg.has("settings.xml"):
        return None
    root = pkg.xml("settings.xml")
    entry = xp(root, f'//config:config-item-map-entry[@config:name="{sheet_name(ws)}"]')
    if not entry:
        return None
    pos = {get(i, "config:name"): i.text for i in xp(entry[0], "config:config-item")}
    h, v = int(pos.get("HorizontalSplitPosition") or 0), int(pos.get("VerticalSplitPosition") or 0)
    return f"{col_letter(h + 1)}{v + 1}" if h or v else None


# ---------------------------------------------------------------- names, tables, validation, conditional formats


def _check_name(name):
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]*", name) or re.fullmatch(r"[A-Za-z]{1,3}\d+|[Rr]\d*[Cc]\d*", name):
        raise ValueError(f"invalid name {name!r} (letters, digits, _ and .; must not look like a cell address)")


def _spreadsheet_part(pkg, tag, before=()):
    """Child of office:spreadsheet `tag`, created in schema order: after the sheets, before any tag in `before`."""
    body = pkg.body
    found = xp(body, tag)
    if found:
        return found[0]
    el = etree.Element(q(tag))
    nxt = next((e for b in before for e in xp(body, b)), None)
    if nxt is not None:
        nxt.addprevious(el)
    else:
        body.append(el)
    return el


def add_named_range(ws, name, ref, local=False):
    """Name a cell or range: workbook-wide by default, or only on this sheet (local=True). Formulas then use the
    name instead of a magic number or an address."""
    _check_name(name)
    pkg = pkg_of(ws)
    names = (
        _spreadsheet_part(pkg, "table:named-expressions", ("table:database-ranges", "table:data-pilot-tables"))
        if not local
        else (xp(ws, "table:named-expressions") or [sub(ws, "table:named-expressions")])[0]
    )
    if xp(names, f'table:named-range[@table:name="{name}"]'):
        raise ValueError(f"name {name!r} already exists")
    c1, r1, c2, r2 = range_bounds(ref)
    base = f"${_quote(sheet_name(ws))}.${col_letter(c1)}${r1}"
    rng = base if (c1, r1) == (c2, r2) else f"{base}:.${col_letter(c2)}${r2}"
    sub(
        names,
        "table:named-range",
        {"table:name": name, "table:base-cell-address": base, "table:cell-range-address": rng},
    )


def add_excel_table(ws, ref, name, style=None):
    """Turn a range into a named database range with filter buttons (the ODF counterpart of an Excel table). The
    first row must hold unique, non-empty text headers. style is accepted for call parity and ignored."""
    headers = [
        c.value for c in cells(ws, f"{ref.split(':')[0]}:{col_letter(range_bounds(ref)[2])}{range_bounds(ref)[1]}")
    ]
    if not all(isinstance(h, str) and h.strip() for h in headers) or len(set(headers)) != len(headers):
        raise ValueError(f"table headers of {ref} must be unique non-empty text, got {headers}")
    _check_name(name)
    pkg = pkg_of(ws)
    dbs = _spreadsheet_part(pkg, "table:database-ranges", ("table:data-pilot-tables",))
    if xp(dbs, f'table:database-range[@table:name="{name}"]'):
        raise ValueError(f"table {name!r} already exists")
    return sub(
        dbs,
        "table:database-range",
        {
            "table:name": name,
            "table:target-range-address": _addr(ws, ref).replace("$", ""),
            "table:display-filter-buttons": "true",
            "table:contains-header": "true",
        },
    )


def add_validation_list(ws, ref, options, prompt=None):
    """Drop-down list on a range: options is a list of texts, or a range string "=Lists!$A$2:$A$9"."""
    pkg = pkg_of(ws)
    vals = _spreadsheet_part(pkg, "table:content-validations", ("table:label-ranges", "table:table"))
    if isinstance(options, str):
        c1, r1, c2, r2 = range_bounds(options.rsplit("!", 1)[-1].replace("$", ""))
        sheet = options.lstrip("=").rsplit("!", 1)[0].strip("'") if "!" in options else sheet_name(ws)
        cond = f"of:cell-content-is-in-list([{_quote(sheet)}.${col_letter(c1)}${r1}:.${col_letter(c2)}${r2}])"
    else:
        if any(";" in o or '"' in o for o in options):
            raise ValueError("inline list: no semicolons or double quotes in items")
        cond = "of:cell-content-is-in-list(" + ";".join(f'"{o}"' for o in options) + ")"
    name = f"val{len(xp(vals, 'table:content-validation')) + 1}"
    v = sub(
        vals,
        "table:content-validation",
        {
            "table:name": name,
            "table:condition": cond,
            "table:allow-empty-cell": "true",
            "table:display-list": "unsorted",
            "table:base-cell-address": f"{_quote(sheet_name(ws))}.{ref.split(':')[0]}",
        },
    )
    if prompt:
        sub(sub(v, "table:help-message", {"table:display": "true"}), "text:p", text=prompt)
    sub(v, "table:error-message", {"table:message-type": "stop", "table:display": "true"})
    for c in cells(ws, ref):
        c.element(create=True).set(q("table:content-validation-name"), name)
    return v


def add_conditional_fill(ws, ref, condition, fill="warning"):
    """Fill cells of ref when condition holds. condition is a formula without '=', written for the top-left
    cell of ref: add_conditional_fill(ws, "C2:C20", "$C2>100", "danger"); fill is a palette key or 6-hex."""
    pkg = pkg_of(ws)
    # LibreOffice resolves the style of a conditional format among the named cell styles
    named = xp(pkg.styles, "office:styles")[0]
    style = f"Fill_20_{color(fill)}"
    if not xp(named, f'style:style[@style:name="{style}"]'):
        attrs = {"style:name": style, "style:display-name": f"Fill {color(fill)}", "style:family": "table-cell"}
        st = sub(named, "style:style", {**attrs, "style:parent-style-name": "Default"})
        sub(st, "style:table-cell-properties", {"fo:background-color": _hex(fill)})
    holder = (xp(ws, "calcext:conditional-formats") or [None])[0]
    if holder is None:
        holder = etree.Element(q("calcext:conditional-formats"))
        ws.append(holder)  # LibreOffice writes them after the rows
    c1, r1, c2, r2 = range_bounds(ref)
    name = _quote(sheet_name(ws))
    target = f"{name}.{col_letter(c1)}{r1}:{name}.{col_letter(c2)}{r2}"  # LibreOffice names the sheet twice
    cf = sub(holder, "calcext:conditional-format", {"calcext:target-range-address": target})
    base = _addr(ws, ref.split(":")[0], absolute=False)
    cond = a1_to_odf("=" + condition)[len("of:=") :]
    sub(
        cf,
        "calcext:condition",
        {
            "calcext:apply-style-name": style.replace("_20_", " "),
            "calcext:value": f"formula-is({cond})",
            "calcext:base-cell-address": base,
        },
    )
    return cf


# ---------------------------------------------------------------- charts


def _anchor_xy(ws, anchor):
    """Absolute (x, y) in cm of a cell anchor, from the column widths and row heights."""
    c, r = parse_ref(anchor)
    return sum(column_width(ws, i) for i in range(1, c)), sum(row_height(ws, i) for i in range(1, r))


def _values(ws, ref):
    return [c.value for c in cells(ws, ref)]


def _category_chart(kind, ws, anchor, cats, series, title, x_title, y_title, stacked, source, size, labels):
    src = source or ws
    c1, r1, c2, r2 = range_bounds(series)
    k1, kr1, _, kr2 = range_bounds(cats)
    cat_vals = [("" if v is None else str(v)) for v in _values(src, f"{col_letter(k1)}{kr1}:{col_letter(k1)}{kr2}")]
    data = []
    ranges = []
    for c in range(c1, c2 + 1):
        name = Cell(src, r1, c).value
        vals = [Cell(src, r, c).value for r in range(r1 + 1, r2 + 1)]
        data.append((str(name), [float(v) if isinstance(v, int | float) else 0.0 for v in vals]))
        ranges.append((_addr(src, f"{col_letter(c)}{r1}"), _addr(src, f"{col_letter(c)}{r1 + 1}:{col_letter(c)}{r2}")))
    plot = f"{_addr(src, f'{col_letter(k1)}{r1}:{col_letter(c2)}{r2}').split(':')[0]}:.${col_letter(c2)}${r2}"
    ranges_d = {"plot": plot, "cats": _addr(src, f"{col_letter(k1)}{kr1}:{col_letter(k1)}{kr2}"), "series": ranges}
    shapes = (xp(ws, "table:shapes") or [None])[0]
    if shapes is None:
        shapes = etree.Element(q("table:shapes"))
        ws.insert(0, shapes)
    x, y = _anchor_xy(ws, anchor)
    colors = [color(T[r]) for r in SERIES_ROLES]
    pkg = pkg_of(ws)
    plain = pkg.auto_style("graphic", {"graphic": {"draw:fill": "none", "draw:stroke": "none"}})
    frame = _add_chart(
        pkg, shapes, round(x, 3), round(y, 3), size[0], size[1], kind, cat_vals, data,
        colors=colors, labels=labels, legend=None if len(data) > 1 else False,
        title=title, x_title=x_title, y_title=y_title, stacked=stacked, ranges=ranges_d,
        anchor_attrs={"draw:z-index": "0", "draw:style-name": plain},
    )  # fmt: skip
    return frame


def add_bar_chart(
    ws, anchor, cats, series, title=None, x_title=None, y_title=None, horizontal=False, stacked=False,
    source=None, size=(16, 8), labels=False,
):  # fmt: skip
    """Native bar/column chart linked to the cells. cats: category labels range ("A2:A6"); series: value columns
    including their header row ("B1:C6", header = series name). source: sheet holding the data (default ws);
    size in cm."""
    return _category_chart(
        "bar" if horizontal else "column",
        ws,
        anchor,
        cats,
        series,
        title,
        x_title,
        y_title,
        stacked,
        source,
        size,
        labels,
    )


def add_line_chart(
    ws, anchor, cats, series, title=None, x_title=None, y_title=None, source=None, size=(16, 8), labels=False,
):  # fmt: skip
    """Native line chart; arguments as add_bar_chart."""
    return _category_chart("line", ws, anchor, cats, series, title, x_title, y_title, False, source, size, labels)


def cell_at_xy(ws, x, y):
    """A1 reference of the cell under the point (x, y) cm of the sheet."""
    col = row = 1
    acc = column_width(ws, 1)
    while acc <= x and col < MAX_COLS:
        col += 1
        acc += column_width(ws, col)
    acc = row_height(ws, 1)
    while acc <= y and row < 1000:
        row += 1
        acc += row_height(ws, row)
    return f"{col_letter(col)}{row}"


def _plain_range(address):
    """'Sheet1.$B$2:.$B$9' -> (sheet, 'B2:B9')."""
    sheet, _, rest = address.replace("$", "").partition(".")
    return sheet.strip("'"), rest.replace(":.", ":")


def chart_cells(pkg, frame):
    """(categories range, series range incl. header row, title) of a chart linked to a contiguous block of cells,
    or None. Ranges are A1 strings on the chart's own sheet."""
    href = get(xp(frame, "draw:object")[0], "xlink:href").removeprefix("./").rstrip("/")
    doc = pkg.xml(f"{href}/content.xml")
    cats = xp(doc, "//chart:categories/@table:cell-range-address")
    series = xp(doc, "//chart:series")
    if (
        not cats
        or not series
        or any("local-table" in a for a in (cats[0], get(series[0], "chart:values-cell-range-address")))
    ):
        return None
    _, cat_range = _plain_range(cats[0])
    boxes = []
    for s in series:
        _, vals = _plain_range(get(s, "chart:values-cell-range-address"))
        c1, r1, c2, r2 = range_bounds(vals)
        boxes.append((c1, r1 - 1, c2, r2))
    if len({b[1] for b in boxes}) != 1 or len({b[3] for b in boxes}) != 1:
        return None
    cols = sorted(b[0] for b in boxes)
    if cols != list(range(cols[0], cols[0] + len(cols))):
        return None
    top = boxes[0][1]
    title = " ".join(xp(doc, "//chart:chart/chart:title//text()")) or None
    return cat_range, f"{col_letter(cols[0])}{top}:{col_letter(cols[-1])}{boxes[0][3]}", title


def charts(ws):
    """[(frame, kind, categories, series)] of the charts on a sheet."""
    out = []
    for fr in xp(ws, "table:shapes/draw:frame"):
        info = read_chart(pkg_of(ws), fr)
        if info:
            out.append((fr, *info))
    return out


# ---------------------------------------------------------------- recalculation


def _soffice():
    if shutil.which("soffice"):
        return ["soffice"]
    root = os.environ.get("WORKSPACE_ROOT") or str(Path(__file__).resolve().parents[4])
    if shutil.which("nix"):
        return ["nix", "develop", f"{root}#render", "--command", "soffice"]
    return None


def recalc(path):
    """Let LibreOffice calculate the workbook and store the results as the cached values of the formula cells, in
    place (the rest of the file is untouched). Returns True when done; warns and returns False without LibreOffice."""
    cmd = _soffice()
    if cmd is None:
        warnings.warn("recalc: LibreOffice (soffice) not found, cached values not written", stacklevel=2)
        return False
    path = Path(path)
    with tempfile.TemporaryDirectory() as tmp:
        run = subprocess.run(
            [
                *cmd,
                f"-env:UserInstallation=file://{tmp}/profile",
                "--headless",
                "--convert-to",
                "ods",
                "--outdir",
                f"{tmp}/out",
                str(path),
            ],
            capture_output=True,
            text=True,
        )
        done = Path(tmp) / "out" / path.name
        if run.returncode or not done.exists():
            warnings.warn(f"recalc: LibreOffice failed: {run.stderr[-300:]}", stacklevel=2)
            return False
        calc = open_workbook(done)
        wb = open_workbook(path)
        for ws in wb.sheets:
            theirs = (
                {(r, c): el for r, c, el in _iter_cells(calc[sheet_name(ws)])}
                if sheet_name(ws) in calc.sheetnames
                else {}
            )
            for r, c, el in list(_iter_cells(ws)):
                if get(el, "table:formula") and (src := theirs.get((r, c))) is not None:
                    _copy_result(src, el)
        wb.save(path)
    return True


def _copy_result(src, dst):
    for a in VALUE_ATTRS:
        if a != "table:formula":
            dst.attrib.pop(q(a), None)
            if (v := src.get(q(a))) is not None:
                dst.set(q(a), v)
    for child in list(dst):
        if child.tag == q("text:p"):
            dst.remove(child)
    for p in xp(src, "text:p"):
        dst.append(copy.deepcopy(p))
