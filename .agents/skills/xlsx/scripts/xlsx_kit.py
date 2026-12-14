#!/usr/bin/env python3
"""Helpers to edit and extend .xlsx workbooks with openpyxl while keeping the workbook's own style, and to
recalculate them through Excel. openpyxl edits existing files; xlsxwriter (not used here) only creates new ones.

Import from a workbook build script:

    sys.path.insert(0, os.environ["XLSX_KIT"])
    from xlsx_kit import *
    wb = open_workbook("source.xlsx")        # stops with AtRiskError when openpyxl would lose objects
    use_theme("theme.json")                  # palette produced by xlsx_theme.py (optional)

Formulas stay formulas: write "=B2*C2" strings, never the computed number. Colours are 6-hex strings without
'#', or palette keys of T ("primary", "surface"...). Ranges are A1 strings ("B2:E9") on the given sheet.
openpyxl keeps no computed values: always call recalc(path) after wb.save().
"""

import json
import posixpath
import re
import shutil
import subprocess
import tempfile
import time
import warnings
import zipfile
from copy import copy
from pathlib import Path
from typing import Any

import openpyxl
from lxml import etree
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.drawing.line import LineProperties
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter, range_boundaries
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.worksheet.worksheet import Worksheet

# Neutral defaults; use_theme() overrides them with the workbook's palette.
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

SERIES_ROLES = ("primary", "secondary", "accent", "muted", "success", "warning", "danger")


def use_theme(path):
    """Load the 'palette' of a theme.json written by xlsx_theme.py into T (missing keys keep defaults)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    T.update({k: v for k, v in data.get("palette", {}).items() if v})
    return T


def color(c):
    """Palette key or 6-hex -> 6-hex."""
    return T.get(c, c)


# ---------------------------------------------------------------- what openpyxl cannot round-trip

# kind (the names allow_loss accepts) -> what openpyxl does with it. Observed on openpyxl 3.1.5, see the
# openpyxl skill.
KINDS = {
    "charts": "re-written from openpyxl's own chart model: styling, chart styles and extensions it lacks are dropped",
    "shapes": "text boxes, lines, groups, SmartArt and other drawing objects are dropped",
    "form-controls": "buttons, check boxes, combo boxes and ActiveX controls are dropped",
    "slicers": "slicers and timelines are dropped",
    "sparklines": "sparklines are dropped",
    "extensions": "extension content (x14 conditional formats, data validations on other sheets...) is dropped",
    "threaded-comments": "comment threads are dropped (the legacy note text stays)",
    "dynamic-arrays": "dynamic array formulas become legacy {=...} array formulas without spill",
    "macros": "VBA is dropped (macro files are out of scope)",
    "data-model": "Data Model, connections, queries and in-cell pictures are dropped",
    "embedded-objects": "embedded OLE objects are dropped",
    "sheet-settings": "sheet elements openpyxl does not read are dropped (ignored errors, protected ranges, ...)",
    "workbook-settings": "workbook elements openpyxl does not read are dropped (file sharing, custom views, ...)",
}

SHEET_ELEMENTS_LOST = {  # sheet XML elements openpyxl neither reads nor writes -> kind
    "controls": "form-controls",
    "oleObjects": "embedded-objects",
    "ignoredErrors": "sheet-settings",
    "protectedRanges": "sheet-settings",
    "sortState": "sheet-settings",
    "customSheetViews": "sheet-settings",
    "smartTags": "sheet-settings",
    "cellWatches": "sheet-settings",
    "webPublishItems": "sheet-settings",
    "dataConsolidate": "sheet-settings",
    "sheetCalcPr": "sheet-settings",
    "picture": "sheet-settings",
    "customProperties": "sheet-settings",
}
WORKBOOK_ELEMENTS_LOST = {"fileSharing", "oleSize", "customWorkbookViews", "functionGroups"}
# workbook <ext> that Excel writes into files it saves (x15 workbookPr, calc features, x14 workbookPr, window
# context views): losing them changes nothing the user sees
HARMLESS_WORKBOOK_EXT = {
    "{140A7094-0E35-4892-8432-C4D2E57EDEB5}",
    "{B58B0392-4F1F-4190-BB64-5DF3571DCE5F}",
    "{79F54976-1DA5-4618-B147-4CDE4B953A38}",
    "{D14903EA-33C4-47F7-8F05-3474C54BE107}",
}
EXT_URIS = {  # worksheet <ext uri>: kind and label; any other uri is reported as 'extensions'
    "{05C60535-1F16-4FD2-B633-F4F36F0B64E0}": ("sparklines", "sparkline group"),
    "{A8765BA9-456A-4DAB-B4F3-ACF838C121DE}": ("slicers", "slicer list"),
    "{3A4CF648-6AED-40F4-86FF-DC5316D8AED3}": ("slicers", "slicer list"),
    "{7E03D99C-DC04-49D9-9315-930204A7B6E9}": ("slicers", "timeline"),
    "{78C0D931-6437-407D-A8EE-F0AAD7539E65}": ("extensions", "x14 conditional formatting"),
    "{CCE6A557-97BC-4B89-ADB6-D9C93CAAB3DF}": ("extensions", "x14 data validation"),
    "{FC87AEE6-9EDD-4A0A-B7FB-166176984837}": ("extensions", "protected range"),
    "{01252117-D84E-4E92-8308-4BE1C098FCBB}": ("extensions", "ignored errors"),
    "{F7C9EE02-42E1-4005-9D12-6889AFFD525C}": ("extensions", "web extension"),
}
PART_KINDS = [  # workbook-level parts openpyxl drops -> kind
    (re.compile(r"xl/(slicers|slicerCaches|timelines|timelineCaches)/"), "slicers"),
    (re.compile(r"xl/(threadedComments|persons)/"), "threaded-comments"),
    (re.compile(r"xl/(model/|connections\.xml$|queryTables/|richData/)"), "data-model"),
    (re.compile(r"xl/vbaProject\.bin$"), "macros"),
]
DRAWING_OBJECTS = {"pic", "sp", "cxnSp", "grpSp", "contentPart", "graphicFrame"}
DRAWING_ANCHORS = {"twoCellAnchor", "oneCellAnchor", "absoluteAnchor"}
UNSUPPORTED_SUFFIXES = {".xlsm": "macro", ".xltm": "macro", ".xls": "legacy binary", ".xlsb": "binary", ".csv": "text"}


class AtRiskError(RuntimeError):
    """Raised by open_workbook: openpyxl would lose or rewrite objects of the workbook on save."""

    def __init__(self, path, found):
        self.found = found
        lines = [f"{Path(path).name}: openpyxl would lose or rewrite these objects when saving:"]
        for kind, items in found.items():
            lines.append(f"  [{kind}] {KINDS[kind]}")
            lines += [f"      {item}" for item in items]
        lines.append(
            "Do not go on silently: tell the user and agree on a way. If the loss is accepted, name the kinds "
            f"explicitly: open_workbook(path, allow_loss=({', '.join(repr(k) for k in found)},))."
        )
        super().__init__("\n".join(lines))


def _local(el):
    return etree.QName(el).localname


def _rels(z, part):
    """{rId: (relationship type suffix, absolute part name)} of the internal relationships of a part."""
    folder, name = posixpath.split(part)
    rels = posixpath.join(folder, "_rels", f"{name}.rels")
    if rels not in z.namelist():
        return {}
    out = {}
    for r in etree.fromstring(z.read(rels)):
        target = r.get("Target", "")
        if r.get("TargetMode") != "External":
            absolute = (
                target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join(folder, target))
            )
            out[r.get("Id")] = (r.get("Type", "").rsplit("/", 1)[-1], absolute)
    return out


def _sheets(z):
    """[(sheet name, part name, relationship type suffix)] in workbook order."""
    root = etree.fromstring(z.read("xl/workbook.xml"))
    rels = _rels(z, "xl/workbook.xml")
    rid = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    return [
        (s.get("name"), rels[s.get(rid)][1], rels[s.get(rid)][0]) for s in root.iter("{*}sheet") if s.get(rid) in rels
    ]


def _drawing_objects(z, drawing):
    """[(kind, label)] for the objects of one drawing part that openpyxl rewrites or drops (pictures are kept)."""
    found = []
    for anchor in etree.fromstring(z.read(drawing)).iter(*(f"{{*}}{a}" for a in DRAWING_ANCHORS)):
        obj = next(
            (
                e
                for e in anchor.iter()
                if _local(e) in DRAWING_OBJECTS and not any(_local(p) == "Fallback" for p in e.iterancestors())
            ),  # mc:Fallback repeats the object of mc:Choice
            None,
        )
        if obj is None or _local(obj) == "pic":
            continue
        props = next(obj.iter("{*}cNvPr"), None)
        name = props.get("name") if props is not None else "?"
        if (
            props is not None
            and props.get("hidden") == "1"
            and any(_local(p) == "AlternateContent" for p in obj.iterancestors())
        ):
            continue  # shape stand-in of a form control, reported through its VML / ctrlProps
        uri = next((g.get("uri", "") for g in obj.iter("{*}graphicData")), "")
        if _local(obj) != "graphicFrame":
            found.append(("shapes", f"{_local(obj)} {name!r}"))
        elif uri.endswith("/chart") or "chartex" in uri:
            found.append(("charts", name))
        elif "slicer" in uri:
            found.append(("slicers", name))
        else:
            found.append(("shapes", f"{name!r} ({uri.rsplit('/', 1)[-1] or 'graphic frame'})"))
    return found


def _scan_sheet(z, part, has_metadata):
    """(element names of the sheet that openpyxl drops, extension uris, first dynamic-array cell, their count)."""
    dropped, uris, dynamic, first = set(), [], 0, None
    for _, el in etree.iterparse(z.open(part), events=("end",)):
        tag = _local(el)
        if tag in SHEET_ELEMENTS_LOST:
            dropped.add(tag)
        elif tag == "ext":
            uris.append(el.get("uri", "").upper())
        elif tag == "c" and has_metadata and el.get("cm"):
            dynamic += 1
            first = first or el.get("r")
        if tag == "row":
            el.clear()
    return dropped, uris, first, dynamic


def at_risk(path):
    """{kind: [description, ...]} of the objects in the package that openpyxl 3.1 would drop or rewrite on save."""
    found = {}

    def add(kind, where, what):
        line = f"{where}: {what}"
        if line not in found.setdefault(kind, []):
            found[kind].append(line)

    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        for name in names:
            for rx, kind in PART_KINDS:
                if rx.match(name):
                    add(kind, "workbook", name)
        workbook = etree.fromstring(z.read("xl/workbook.xml"))
        for el in workbook:
            if _local(el) in WORKBOOK_ELEMENTS_LOST:
                add("workbook-settings", "workbook", _local(el))
        for ext in workbook.iter("{*}ext"):
            if ext.get("uri", "").upper() not in HARMLESS_WORKBOOK_EXT:
                add("workbook-settings", "workbook", f"extension {ext.get('uri')}")
        for sheet, part, rel_type in _sheets(z):
            dropped, uris, first, dynamic = (
                _scan_sheet(z, part, "xl/metadata.xml" in names) if rel_type == "worksheet" else (set(), [], None, 0)
            )  # chartsheets have no cells
            for tag in sorted(dropped):
                add(SHEET_ELEMENTS_LOST[tag], sheet, f"<{tag}>")
            for uri in uris:
                kind, label = EXT_URIS.get(uri, ("extensions", f"unknown extension {uri}"))
                add(kind, sheet, label)
            if dynamic:
                add("dynamic-arrays", sheet, f"{dynamic} cell(s) with a dynamic array formula, first {first}")
            for typ, target in _rels(z, part).values():
                if typ == "drawing":
                    for kind, label in _drawing_objects(z, target):
                        add(kind, sheet, label)
                elif typ == "vmlDrawing" and "controls" not in dropped:  # <controls> already says it
                    objects = set(re.findall(r'ObjectType="(\w+)"', z.read(target).decode("utf-8", "replace")))
                    if objects - {"Note"}:
                        add("form-controls", sheet, f"legacy form objects {sorted(objects - {'Note'})}")
    return {k: found[k] for k in KINDS if k in found}


# ---------------------------------------------------------------- open, recalculate, read


def open_workbook(path, allow_loss=()):
    """Load a workbook for editing with openpyxl. Raises AtRiskError first when the file contains objects that
    openpyxl would lose or rewrite on save, unless every such kind is named in allow_loss (only after the user
    agreed). Rich text inside cells is kept (CellRichText values)."""
    path = Path(path)
    if path.suffix.lower() in UNSUPPORTED_SUFFIXES:
        raise ValueError(
            f"{path.name}: {UNSUPPORTED_SUFFIXES[path.suffix.lower()]} files are out of scope (.xlsx/.xltx only)"
        )
    unknown = set(allow_loss) - set(KINDS)
    if unknown:
        raise ValueError(f"unknown allow_loss kind(s) {sorted(unknown)}; known: {sorted(KINDS)}")
    found = at_risk(path)
    refused = {k: v for k, v in found.items() if k not in allow_loss}
    if refused:
        raise AtRiskError(path, refused)
    if found:
        warnings.warn(f"{path.name}: accepted loss of {', '.join(found)}", stacklevel=2)
    wb = openpyxl.load_workbook(path, rich_text=True)
    wb.template = False  # a .xltx source must be saved as a plain workbook
    return wb


def _powershell(script, timeout=300):
    """Run a PowerShell script from WSL with UTF-8 output. WSL interop sometimes times out after ~10 s ("accept4
    failed 110") before the script starts, in bursts: the same call works when repeated, so retry up to 6 times."""
    attempts = 6
    while True:
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", f"[Console]::OutputEncoding=[Text.Encoding]::UTF8; {script}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            cwd="/mnt/c",
        )
        attempts -= 1
        if attempts == 0 or "accept4 failed" not in res.stderr:
            return res
        time.sleep(1)


def _windows_temp():
    win = _powershell("$env:TEMP", timeout=60).stdout.strip()
    lin = subprocess.run(["wslpath", "-u", win], capture_output=True, text=True).stdout.strip() if win else ""
    if not lin or not Path(lin).is_dir():
        raise RuntimeError("cannot resolve the Windows temp folder")
    return win, Path(lin)


RECALC_PS = """
$ErrorActionPreference = 'Stop'
$app = New-Object -ComObject Excel.Application
try {{
  $app.Visible = $false; $app.DisplayAlerts = $false
  $wb = $app.Workbooks.Open('{src}', 0)
  $app.CalculateFull()
  $wb.SaveCopyAs('{dst}')
  $wb.Close($false)
}} finally {{ $app.Quit() }}
"""


def recalc(path):
    """Recalculate every formula in Excel (COM, from WSL) and store the computed values in the file, so that
    openpyxl data_only, xlsx_check and other tools can read them. Works on a copy in the Windows temp folder.
    Returns True when done; warns and returns False when Excel is not available (never raises)."""
    path = Path(path).resolve()
    try:
        if shutil.which("powershell.exe") is None:
            raise RuntimeError("powershell.exe not found (not running in WSL)")
        win, lin = _windows_temp()
        work = Path(tempfile.mkdtemp(prefix="xlsx-recalc-", dir=lin))
        try:
            shutil.copy(path, work / "doc.xlsx")
            script = RECALC_PS.format(src=f"{win}\\{work.name}\\doc.xlsx", dst=f"{win}\\{work.name}\\done.xlsx")
            run = _powershell(script)
            if run.returncode or not (work / "done.xlsx").exists():
                raise RuntimeError(f"Excel COM failed: {(run.stderr or run.stdout).strip()[:300]}")
            shutil.copy(work / "done.xlsx", path)
        finally:
            shutil.rmtree(work, ignore_errors=True)
    except (OSError, RuntimeError, subprocess.SubprocessError) as e:
        warnings.warn(f"recalc skipped, {path.name} has no computed values: {e}", stacklevel=2)
        return False
    return True


def full_calc_on_load(path):
    """True when the file asks Excel to recalculate on open: its stored formula results are missing or stale
    (openpyxl and xlsxwriter always set it; an Excel save clears it). openpyxl's own flag defaults to True."""
    with zipfile.ZipFile(path) as z:
        calc = re.search(rb"<calcPr[^>]*>", z.read("xl/workbook.xml"))
    return bool(calc and re.search(rb'fullCalcOnLoad="(1|true)"', calc.group()))


def read_values(path, sheet=None) -> list[tuple[Any, ...]]:
    """Rows (tuples) of a sheet with the values Excel computed (data_only), for use in another document.
    sheet=None reads the active sheet. The workbook must have been recalculated (recalc)."""
    wb = openpyxl.load_workbook(path, data_only=True)
    if full_calc_on_load(path):
        warnings.warn(f"{Path(path).name} was not recalculated: formula results may be missing", stacklevel=2)
    ws = wb[sheet] if sheet else wb.active
    if not isinstance(ws, Worksheet):
        raise ValueError(f"{Path(path).name}: {sheet or 'the active sheet'} is not a worksheet")
    rows = [tuple(r) for r in ws.iter_rows(values_only=True)]
    while rows and all(v is None for v in rows[-1]):
        rows.pop()
    return rows


# ---------------------------------------------------------------- finding & editing cells


def norm(s):
    """Text as compared by find_cell(): no-break spaces (U+00A0, U+202F) become plain spaces, runs of blanks one."""
    return " ".join(str(s).replace("\u00a0", " ").replace("\u202f", " ").split())


def find_all(ws, prefix):
    p = norm(prefix)
    return [c for row in ws.iter_rows() for c in row if isinstance(c.value, str | list) and norm(c.value).startswith(p)]


def find_cell(ws, prefix, nth=0):
    """Cell whose text starts with prefix (row-major order). The label is the stable key, not the address."""
    hits = find_all(ws, prefix)
    if len(hits) <= nth:
        seen = [str(c.value)[:30] for row in ws.iter_rows() for c in row if isinstance(c.value, str)][:25]
        raise KeyError(f"no cell #{nth} starting with {prefix!r} on {ws.title!r}; first texts: {seen}")
    return hits[nth]


def right_of(cell, n=1):
    return cell.offset(column=n)


def below(cell, n=1):
    return cell.offset(row=n)


def value_right_of(cell, n=1):
    return right_of(cell, n).value


def value_below(cell, n=1):
    return below(cell, n).value


def set_value(cell, value):
    """Set a cell's value keeping its style. Refuses to overwrite a formula with a constant (write a formula
    string, or clear the formula deliberately with cell.value = None) and to write into a merged range."""
    if type(cell).__name__ == "MergedCell":
        raise ValueError(f"{cell.coordinate} is inside a merged range: write to its top-left cell")
    if (
        isinstance(cell.value, str)
        and cell.value.startswith("=")
        and not (isinstance(value, str) and value.startswith("="))
    ):
        raise ValueError(
            f"{cell.coordinate} holds the formula {cell.value}: keep a formula, or set cell.value = None first"
        )
    cell.value = value
    return cell


def copy_style(src, dst):
    """Copy font, fill, border, alignment, number format and protection from one cell to another."""
    for attr in ("font", "fill", "border", "alignment", "number_format", "protection"):
        setattr(dst, attr, copy(getattr(src, attr)))
    return dst


def cells(ws, ref):
    """Flat list of the cells of an A1 range ("B2:C9") or single cell."""
    box = ws[ref]
    return (
        [box] if not isinstance(box, tuple) else [c for row in box for c in (row if isinstance(row, tuple) else (row,))]
    )


def set_number_format(ws, ref, fmt):
    for c in cells(ws, ref):
        c.number_format = fmt


def style_header(ws, ref):
    """Header row look from the palette: bold, light text on the primary fill, thin bottom border."""
    for c in cells(ws, ref):
        c.font = Font(bold=True, color=T["white"])
        c.fill = PatternFill("solid", start_color=T["primary"], end_color=T["primary"])
        c.alignment = Alignment(vertical="center", wrap_text=True)
        c.border = Border(bottom=Side(style="thin", color=T["border"]))


def write_table(ws, top_left, rows, header_style=True):
    """Write rows (first row = headers) from top_left; strings starting with '=' are formulas. Returns the range."""
    if not rows:
        raise ValueError("write_table: no rows")
    first = ws[top_left]
    for i, row in enumerate(rows):
        for j, v in enumerate(row):
            if v is not None:
                first.offset(row=i, column=j).value = v
    ref = f"{first.coordinate}:{first.offset(row=len(rows) - 1, column=max(map(len, rows)) - 1).coordinate}"
    if header_style:
        style_header(ws, f"{first.coordinate}:{first.offset(column=len(rows[0]) - 1).coordinate}")
    return ref


def add_excel_table(ws, ref, name, style="TableStyleMedium2"):
    """Turn a range into an Excel table (ListObject). The first row must hold unique, non-empty text headers."""
    headers = [c.value for c in ws[ref][0]]
    if not all(isinstance(h, str) and h.strip() for h in headers) or len(set(headers)) != len(headers):
        raise ValueError(f"table headers of {ref} must be unique non-empty text, got {headers}")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]*", name):
        raise ValueError(f"invalid table name {name!r}")
    table = Table(displayName=name, ref=ref)
    table.tableStyleInfo = TableStyleInfo(name=style, showRowStripes=True)
    ws.add_table(table)
    return table


def autofit_columns(ws, min_width=8, max_width=60):
    """Approximate column widths from the text length of constants (formula results are unknown to openpyxl):
    check the render. Columns with an explicit width in a source workbook are overwritten."""
    widths = {}
    for row in ws.iter_rows():
        for c in row:
            if c.value is None or (isinstance(c.value, str) and c.value.startswith("=")):
                continue
            n = 10 if hasattr(c.value, "year") else len(str(c.value)) + (2 if c.font.bold else 0)
            widths[c.column_letter] = max(widths.get(c.column_letter, 0), n)
    for letter, n in widths.items():
        ws.column_dimensions[letter].width = max(min_width, min(max_width, n + 2))


def freeze(ws, cell):
    """Freeze rows above and columns left of cell ("B2" keeps row 1 and column A visible, "A2" only row 1)."""
    ws.freeze_panes = cell


def _box(ref):
    """(min_col, min_row, max_col, max_row) of a bounded A1 range such as 'B2:C9'."""
    c1, r1, c2, r2 = range_boundaries(ref)
    if c1 is None or r1 is None or c2 is None or r2 is None:
        raise ValueError(f"{ref!r}: give a bounded range like 'B2:C9', not whole columns or rows")
    return c1, r1, c2, r2


def _absolute(ws, ref):
    c1, r1, c2, r2 = _box(ref)
    a = f"${get_column_letter(c1)}${r1}"
    return f"'{ws.title}'!{a}" + (f":${get_column_letter(c2)}${r2}" if (c1, r1) != (c2, r2) else "")


def add_named_range(ws, name, ref, local=False):
    """Name a cell or range: workbook-wide by default, or only on this sheet (local=True). Formulas then use the
    name instead of a magic number or an address."""
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]*", name) or re.fullmatch(r"[A-Za-z]{1,3}\d+|[Rr]\d*[Cc]\d*", name):
        raise ValueError(f"invalid name {name!r} (letters, digits, _ and .; must not look like a cell address)")
    target = ws if local else ws.parent
    target.defined_names[name] = DefinedName(name, attr_text=_absolute(ws, ref))


def add_validation_list(ws, ref, options, prompt=None):
    """Drop-down list on a range: options is a list of texts, or a range string "=Lists!$A$2:$A$9"."""
    if isinstance(options, str):
        formula = options
    else:
        formula = '"' + ",".join(options) + '"'
        if any("," in o for o in options) or len(formula) > 257:
            raise ValueError("inline list: no commas in items and at most 255 characters; use a range instead")
    dv = DataValidation(type="list", formula1=formula, allow_blank=True, showErrorMessage=True)
    if prompt:
        dv.prompt, dv.showInputMessage = prompt, True
    ws.add_data_validation(dv)
    dv.add(ref)
    return dv


def add_conditional_fill(ws, ref, condition, fill="warning"):
    """Fill cells of ref when condition holds. condition is a formula without '=', written for the top-left
    cell of ref: add_conditional_fill(ws, "C2:C20", "$C2>100", "danger"); fill is a palette key or 6-hex."""
    c = color(fill)
    ws.conditional_formatting.add(
        ref, FormulaRule(formula=[condition], fill=PatternFill("solid", start_color=c, end_color=c))
    )


# ---------------------------------------------------------------- charts


def _category_chart(chart, ws, anchor, cats, series, title, x_title, y_title, source, size, labels):
    src = source or ws
    c1, r1, c2, r2 = _box(series)
    chart.add_data(Reference(src, min_col=c1, min_row=r1, max_col=c2, max_row=r2), titles_from_data=True)
    k1, kr1, k2, kr2 = _box(cats)
    chart.set_categories(Reference(src, min_col=k1, min_row=kr1, max_col=k2, max_row=kr2))
    chart.title, chart.x_axis.title, chart.y_axis.title = title, x_title, y_title
    for t in (chart.title, chart.x_axis.title, chart.y_axis.title):
        if t is not None:
            t.overlay = False  # otherwise Excel draws titles over the plot
    chart.x_axis.delete = chart.y_axis.delete = False  # openpyxl 3.1 charts otherwise open without axes
    chart.y_axis.majorGridlines.spPr = GraphicalProperties(ln=LineProperties(solidFill=T["border"]))
    chart.roundedCorners = False
    chart.width, chart.height = size
    if len(chart.series) == 1:
        chart.legend = None
    if labels:  # Excel shows series and category names too unless each flag is explicitly off
        chart.dataLabels = DataLabelList(
            showVal=True, showSerName=False, showCatName=False, showLegendKey=False, showPercent=False
        )
    ws.add_chart(chart, anchor)
    return chart


def add_bar_chart(
    ws, anchor, cats, series, title=None, x_title=None, y_title=None, horizontal=False, stacked=False,
    source=None, size=(16, 8), labels=False,
):  # fmt: skip
    """Native bar/column chart. cats: category labels range ("A2:A6"); series: value columns including their
    header row ("B1:C6", header = series name). source: sheet holding the data (default ws)."""
    chart = BarChart()
    chart.type = "bar" if horizontal else "col"
    if stacked:
        chart.grouping, chart.overlap = "stacked", 100
    if horizontal:
        chart.x_axis.scaling.orientation = "maxMin"  # categories read top-down
    _category_chart(chart, ws, anchor, cats, series, title, x_title, y_title, source, size, labels)
    for s, role in zip(chart.series, SERIES_ROLES, strict=False):
        s.graphicalProperties.solidFill = T[role]
    return chart


def add_line_chart(
    ws, anchor, cats, series, title=None, x_title=None, y_title=None, source=None, size=(16, 8), labels=False
):  # fmt: skip
    """Native line chart; arguments as add_bar_chart."""
    chart = LineChart()
    _category_chart(chart, ws, anchor, cats, series, title, x_title, y_title, source, size, labels)
    for s, role in zip(chart.series, SERIES_ROLES, strict=False):
        s.graphicalProperties.line.solidFill = T[role]
        s.graphicalProperties.line.width = 28575
        s.smooth = False
    return chart
