"""Native ODF charts shared by odp, odt and ods: an embedded `Object N/` sub-document holding chart XML.

    frame = add_chart(pkg, parent, x, y, w, h, "bar", cats, [("Revenue", [1, 2, 3])], colors=["1F3A5F"])

`parent` is the element that receives the draw:frame (draw:page, text:p, table:shapes ...). Sizes are cm. The data
table lives inside the chart (`local-table`), so the chart stays editable in LibreOffice without a spreadsheet.
read_chart(pkg, frame) is the inverse: (kind, cats, series) for inventories.
"""

from lxml import etree
from odf_core import NS, q, sub, xp

CHART_MIME = "application/vnd.oasis.opendocument.chart"
KINDS = {"bar": "chart:bar", "column": "chart:bar", "line": "chart:line", "area": "chart:area", "pie": "chart:circle"}
PALETTE = ["2E86C1", "1F3A5F", "F4B942", "2E9E5B", "D64545", "8A94A6"]


def _decl():
    return " ".join(f'xmlns:{p}="{u}"' for p, u in NS.items() if p not in ("manifest", "config"))


def _next_object(pkg):
    n = 1
    while pkg.has(f"Object {n}/content.xml"):
        n += 1
    return f"Object {n}"


def add_chart(
    pkg,
    parent,
    x,
    y,
    w,
    h,
    kind,
    cats,
    series,
    colors=None,
    labels=True,
    legend=None,
    font=11,
    point_colors=None,
    anchor_attrs=None,
    title=None,
    x_title=None,
    y_title=None,
    stacked=False,
    ranges=None,
):
    """Embed a chart and return its draw:frame. kind: bar (horizontal) | column | line | area | pie.
    series: [(name, [values...]), ...]; colors: one hex per series (default palette);
    point_colors: one hex per category, single-series charts only (bar/column/pie).
    ranges: link the chart to spreadsheet cells instead of its own data: {'plot': 'Sheet1.$A$1:.$C$5',
    'cats': 'Sheet1.$A$2:.$A$5', 'series': [('Sheet1.$B$1', 'Sheet1.$B$2:.$B$5'), ...]}. The values given in
    cats/series stay in the chart as a cache for readers that do not resolve the ranges."""
    if kind not in KINDS:
        raise ValueError(f"chart kind must be one of {', '.join(KINDS)}: {kind!r}")
    if any(len(v) != len(cats) for _, v in series):
        raise ValueError("every series needs one value per category")
    horizontal = kind == "bar"
    colors = colors or PALETTE
    legend = len(series) > 1 or kind == "pie" if legend is None else legend
    name = _next_object(pkg)
    doc = etree.fromstring(
        f'<office:document-content {_decl()} office:version="1.3"><office:automatic-styles/>'
        f'<office:body><office:chart><chart:chart chart:class="{KINDS[kind]}" svg:width="{w}cm" svg:height="{h}cm"'
        ' chart:style-name="ch1"/></office:chart></office:body></office:document-content>'
    )
    styles = xp(doc, "office:automatic-styles")[0]
    chart = xp(doc, "//chart:chart")[0]
    st = sub(styles, "style:style", {"style:name": "ch1", "style:family": "chart"})
    sub(st, "style:graphic-properties", {"draw:stroke": "none", "draw:fill": "none"})
    txt = {"fo:font-size": f"{font}pt", "fo:color": "#1F2A37"}
    if title:
        t = sub(chart, "chart:title", {"chart:style-name": "chTitle"})
        sub(t, "text:p", text=title)
        tst = sub(styles, "style:style", {"style:name": "chTitle", "style:family": "chart"})
        sub(
            tst,
            "style:text-properties",
            {"fo:font-size": f"{font + 3}pt", "fo:font-weight": "bold", "fo:color": "#1F2A37"},
        )
    ranges = ranges or {}
    if legend:
        sub(
            chart,
            "chart:legend",
            {"chart:legend-position": "bottom", "style:legend-expansion": "wide", "chart:style-name": "chLegend"},
        )
        lst = sub(styles, "style:style", {"style:name": "chLegend", "style:family": "chart"})
        sub(lst, "style:text-properties", txt)
    plot_attrs = {
        "chart:style-name": "chPlot",
        "chart:data-source-has-labels": "both",
        "table:cell-range-address": ranges.get("plot", f"local-table.A1:.{_col(len(series) + 1)}{len(cats) + 1}"),
    }
    plot = sub(chart, "chart:plot-area", plot_attrs)
    pst = sub(styles, "style:style", {"style:name": "chPlot", "style:family": "chart"})
    cp = {"chart:include-hidden-cells": "false"}
    if stacked:
        cp["chart:stacked"] = "true"
    if kind in ("bar", "column"):
        cp.update({"chart:vertical": "true" if horizontal else "false", "chart:deep": "false"})
    sub(pst, "style:chart-properties", cp)
    if kind != "pie":
        for dim, nm, sty in (("x", "primary-x", "chAxX"), ("y", "primary-y", "chAxY")):
            ax = sub(plot, "chart:axis", {"chart:dimension": dim, "chart:name": nm, "chart:style-name": sty})
            ast = sub(styles, "style:style", {"style:name": sty, "style:family": "chart"})
            props = {"chart:display-label": "true", "chart:axis-position": "start"}
            if dim == "x" and horizontal:
                props["chart:reverse-direction"] = "true"  # first category on top, like a table
            if axis_title := x_title if dim == "x" else y_title:
                sub(sub(ax, "chart:title"), "text:p", text=axis_title)
            if dim == "x":
                cat_range = ranges.get("cats", f"local-table.A2:.A{len(cats) + 1}")
                sub(ax, "chart:categories", {"table:cell-range-address": cat_range})
            else:
                # with data labels the value axis is noise, like in the pptx kit
                props["chart:display-label"] = "false" if labels else "true"
                if not labels:
                    sub(ax, "chart:grid", {"chart:style-name": "chGrid", "chart:class": "major"})
            sub(ast, "style:chart-properties", props)
            sub(ast, "style:graphic-properties", {"svg:stroke-color": "#C8CDD3"})
            sub(ast, "style:text-properties", txt)
        gst = sub(styles, "style:style", {"style:name": "chGrid", "style:family": "chart"})
        sub(gst, "style:graphic-properties", {"svg:stroke-color": "#E4E7EB"})
    wst = sub(styles, "style:style", {"style:name": "chWall", "style:family": "chart"})
    sub(wst, "style:graphic-properties", {"draw:stroke": "none", "draw:fill": "none"})
    cols = len(series)
    for i in range(len(series)):
        col = _col(i + 2)
        sty = f"chS{i + 1}"
        color = "#" + colors[i % len(colors)].lstrip("#")
        sst = sub(styles, "style:style", {"style:name": sty, "style:family": "chart"})
        if kind == "line":
            sub(
                sst,
                "style:graphic-properties",
                {"draw:stroke": "solid", "svg:stroke-width": "0.07cm", "svg:stroke-color": color},
            )
        else:
            sub(
                sst, "style:graphic-properties", {"draw:stroke": "none", "draw:fill": "solid", "draw:fill-color": color}
            )
        cprops = {"chart:data-label-number": "value" if labels else "none"}
        if labels:
            sub(sst, "style:text-properties", txt)
        sub(sst, "style:chart-properties", cprops)
        s = sub(
            plot,
            "chart:series",
            {
                "chart:style-name": sty,
                "chart:values-cell-range-address": (
                    ranges["series"][i][1] if ranges else f"local-table.{col}2:.{col}{len(cats) + 1}"
                ),
                "chart:label-cell-address": ranges["series"][i][0] if ranges else f"local-table.{col}1",
                "chart:class": KINDS[kind],
            },
        )
        if point_colors and cols == 1 and kind in ("bar", "column", "pie"):
            for j, pc in enumerate(point_colors[: len(cats)]):
                pst2 = sub(styles, "style:style", {"style:name": f"chP{j + 1}", "style:family": "chart"})
                sub(
                    pst2,
                    "style:graphic-properties",
                    {"draw:stroke": "none", "draw:fill": "solid", "draw:fill-color": "#" + pc.lstrip("#")},
                )
                sub(s, "chart:data-point", {"chart:style-name": f"chP{j + 1}"})
        elif kind == "pie":
            for j in range(len(cats)):
                pst2 = sub(styles, "style:style", {"style:name": f"chP{j + 1}", "style:family": "chart"})
                sub(
                    pst2,
                    "style:graphic-properties",
                    {"draw:stroke": "none", "draw:fill": "solid", "draw:fill-color": "#" + PALETTE[j % len(PALETTE)]},
                )
                sub(s, "chart:data-point", {"chart:style-name": f"chP{j + 1}"})
    sub(plot, "chart:wall", {"chart:style-name": "chWall"})
    if kind == "pie":
        sub(
            plot,
            "chart:categories",
            {"table:cell-range-address": ranges.get("cats", f"local-table.A2:.A{len(cats) + 1}")},
        )
    # data table
    tbl = sub(chart, "table:table", {"table:name": "local-table"})
    hc = sub(tbl, "table:table-header-columns")
    sub(hc, "table:table-column")
    sub(sub(tbl, "table:table-columns"), "table:table-column", {"table:number-columns-repeated": str(len(series))})
    hr = sub(sub(tbl, "table:table-header-rows"), "table:table-row")
    sub(hr, "table:table-cell")
    for sname, _vals in series:
        _cell(hr, sname)
    body = sub(tbl, "table:table-rows")
    for i, c in enumerate(cats):
        r = sub(body, "table:table-row")
        _cell(r, c)
        for _name, vals in series:
            _cell(r, vals[i])
    pkg.put(f"{name}/content.xml", etree.tostring(doc, xml_declaration=True, encoding="UTF-8"), "text/xml")
    pkg.add_manifest(f"{name}/", CHART_MIME)
    frame = sub(
        parent,
        "draw:frame",
        {"svg:x": f"{x}cm", "svg:y": f"{y}cm", "svg:width": f"{w}cm", "svg:height": f"{h}cm", **(anchor_attrs or {})},
    )
    sub(
        frame,
        "draw:object",
        {"xlink:href": f"./{name}", "xlink:type": "simple", "xlink:show": "embed", "xlink:actuate": "onLoad"},
    )
    return frame


def _col(n):
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _cell(row, value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        c = sub(row, "table:table-cell", {"office:value-type": "string"})
        sub(c, "text:p", text=str(value))
    else:
        c = sub(
            row,
            "table:table-cell",
            {"office:value-type": "float", "office:value": repr(value)},
        )
        sub(c, "text:p", text=str(value))


def read_chart(pkg, frame):
    """(kind, categories, [(series name, values)]) of an embedded chart frame, or None when it is not a chart."""
    obj = xp(frame, "draw:object/@xlink:href")
    if not obj:
        return None
    base = obj[0].removeprefix("./").rstrip("/")
    if not pkg.has(f"{base}/content.xml"):
        return None
    doc = pkg.xml(f"{base}/content.xml")
    chart = xp(doc, "//chart:chart")
    if not chart:
        return None
    cls = chart[0].get(q("chart:class"), "")
    vertical = xp(doc, "//style:chart-properties/@chart:vertical") == ["true"]
    kind = {
        "chart:bar": "bar" if vertical else "column",
        "chart:line": "line",
        "chart:area": "area",
        "chart:circle": "pie",
    }.get(cls, cls)
    rows = xp(doc, "//table:table-rows/table:table-row")
    cats = ["".join(xp(r, "table:table-cell[1]//text()")) for r in rows]
    heads = [
        ("".join(xp(c, ".//text()"))) for c in xp(doc, "//table:table-header-rows/table:table-row/table:table-cell")[1:]
    ]
    series = []
    for i, h in enumerate(heads):
        vals = []
        for r in rows:
            cell = xp(r, f"table:table-cell[{i + 2}]")
            vals.append(float(cell[0].get(q("office:value"), "nan")) if cell else float("nan"))
        series.append((h, vals))
    return kind, cats, series
