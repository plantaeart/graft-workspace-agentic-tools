#!/usr/bin/env python3
"""Write a Python script that recreates a .pptx/.potx: one readable call per slide element (see pptx_rebuild.py).

The script uses the source file as a TEMPLATE (slide size, masters, layouts, theme, styles, notes master) with its
slides removed and rebuilds every slide from its own calls; pictures go to assets/ next to the script. What the
script cannot reproduce is printed as `NOT REPRODUCED: ...`, listed in the script's docstring and marked where it
belongs.

Usage: python3 pptx_decompile.py source.pptx -o build_from_scratch.py
The script looks for the template under the input's file name next to itself: `just decompile` passes `source.pptx`,
which is where the script then finds it.
"""

import argparse
import copy
import re
import sys
import tempfile
import unicodedata
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pptx_rebuild as rb
from lxml import etree
from pptx import Presentation
from pptx.oxml.ns import qn
from pptx_new import potx_to_pptx

WIDTH = 120
P14 = "{http://schemas.microsoft.com/office/powerpoint/2010/main}"
# extension children that only carry editor bookkeeping; run attributes that are editor state
IGNORED_EXT = {"creationId", "rowId", "colId", "modId", "predecessor", "useLocalDpi", "isCanvas"} | {
    f"hidden{x}" for x in ("Fill", "Line", "Effects", "Scene3d", "Sp3d")
}
IGNORED_RUN_ATTRS = {"dirty", "err", "smtClean", "bmk"}
TABLE_FLAGS = ("firstRow", "lastRow", "firstCol", "lastCol", "bandRow", "bandCol")
BORDERS = ("lnL", "lnR", "lnT", "lnB", "lnTlToBr", "lnBlToTr")
INS = ("lIns", "tIns", "rIns", "bIns")
CELL_INS = ("marL", "marT", "marR", "marB")
PH_ATTRS = ("type", "orient", "sz", "idx")
POOLED = {"geom": "GEOM", "fill": "FILL", "line": "LINE", "effects": "FX", "style": "STYLE", "lst": "LST"}

# ---------------------------------------------------------------- python source: Raw, Call, one(), fmt(), Pool


class Raw(str):
    """Python source emitted as is (a name, an expression, a comment line)."""


def one_line(text):
    """text collapsed to one line: a line break would turn the rest of a generated comment into live code."""
    return " ".join(str(text).split())


def comment(text):
    """A comment line of the script; every comment carrying document text is built here."""
    return Raw(f"# {one_line(text)}")


def ordered(d, order):
    """The entries of d that are set, in the order of the space-separated names."""
    return {k: d[k] for k in order.split() if d.get(k) is not None}


class Call:
    """name(*args, **kw); a keyword named None is a ** spread."""

    def __init__(self, name, /, *args, **kw):
        self.name, self.args = name, list(args)
        self.kw: list[tuple[str | None, Any]] = list(kw.items())

    def add(self, key, value):
        self.kw.append((key, value))

    def put(self, d, order):
        """Add the entries of d that are set, in the order of the space-separated names."""
        self.kw += ordered(d, order).items()
        return self

    def spread(self, value):
        """value: a dict (keywords written inline) or the Raw name of a pooled dict."""
        self.kw.extend(value.items() if isinstance(value, dict) else [(None, value)])


def qstr(s, q=None):
    """Python literal of s; control and invisible characters are escaped (a no-break space shows as \\u00a0)."""
    q = q or ("'" if '"' in s and "'" not in s else '"')
    out = []
    for ch in s:
        if ch in (q, "\\"):
            out.append("\\" + ch)
        elif ch in "\n\t\r":
            out.append({"\n": "\\n", "\t": "\\t", "\r": "\\r"}[ch])
        elif ch != " " and unicodedata.category(ch)[0] in "CZ":
            out.append(f"\\u{ord(ch):04x}" if ord(ch) < 0x10000 else f"\\U{ord(ch):08x}")
        else:
            out.append(ch)
    return q + "".join(out) + q


def one(v):
    """v on a single line."""
    if isinstance(v, Raw):
        return str(v)
    if isinstance(v, Call):
        parts = [one(a) for a in v.args] + [f"**{one(x)}" if k is None else f"{k}={one(x)}" for k, x in v.kw]
        return f"{v.name}({', '.join(parts)})"
    if isinstance(v, float) and v == int(v):
        return repr(int(v))
    if isinstance(v, bool | int | float) or v is None:
        return repr(v)
    if isinstance(v, str):
        return qstr(v)
    if isinstance(v, list):
        return "[" + ", ".join(one(x) for x in v) + "]"
    if isinstance(v, tuple):
        return "(" + ", ".join(one(x) for x in v) + ("," if len(v) == 1 else "") + ")"
    if all(isinstance(k, str) and k.isidentifier() for k in v):
        return "dict(" + ", ".join(f"{k}={one(x)}" for k, x in v.items()) + ")"
    return "{" + ", ".join(f"{one(k)}: {one(x)}" for k, x in v.items()) + "}"


def pieces(s, room):
    """Chunks of a long string: raw XML breaks after '>', text after a space."""
    out = [""]
    for part in re.split("(?<=>)" if s.startswith("<") else "(?<= )", s):
        if out[-1] and len(out[-1]) + len(part) > room:
            out.append("")
        out[-1] += part
    return out


def fmt(v, ind=0, used=0):
    """Source of v for a line starting at column ind, `used` columns already taken: wraps like ruff format."""
    s = one(v)
    if ind + used + len(s) + 1 <= WIDTH or isinstance(v, Raw | bool | int | float) or v is None:
        return s
    pad, inner = " " * ind, " " * (ind + 4)
    if isinstance(v, str):
        q = "'" if '"' in v and "'" not in v else '"'
        return "(\n" + "\n".join(inner + qstr(c, q) for c in pieces(v, WIDTH - ind - 8)) + "\n" + pad + ")"
    if isinstance(v, Call):
        head, tail = v.name + "(", ")"
        items = [("", a) for a in v.args] + [("**" if k is None else f"{k}=", x) for k, x in v.kw]
    elif isinstance(v, list | tuple):
        head, tail = ("[", "]") if isinstance(v, list) else ("(", ")")
        items = [("", x) for x in v]
    else:
        ident = all(isinstance(k, str) and k.isidentifier() for k in v)
        head, tail = ("dict(", ")") if ident else ("{", "}")
        items = [(f"{k}=" if ident else f"{one(k)}: ", x) for k, x in v.items()]
    lines = [head] + [inner + p + fmt(x, ind + 4, len(p) + 1) + "," for p, x in items]
    return "\n".join([*lines, pad + tail])


class Pool:
    """Values used several times become named constants. Two passes: the first counts, the second decides."""

    def __init__(self):
        self.seen, self.names, self.defs, self.final, self.n = Counter(), {}, {}, False, Counter()

    def use(self, prefix, value, *, min_uses=3, min_len=0):
        """value, or the Raw name of its constant when it is used min_uses times or is longer than min_len."""
        key = (prefix, one(value))
        if not self.final:
            self.seen[key] += 1
            return value
        if self.seen[key] < min_uses and len(key[1]) <= min_len:
            return value
        if key not in self.names:
            self.n[prefix] += 1
            self.names[key] = f"{prefix}{self.n[prefix]}"
            self.defs[self.names[key]] = value
        return Raw(self.names[key])

    def kw(self, prefix, call, kw):
        """Add the keywords dict kw to call: as **NAME when the same set is used often."""
        call.spread(self.use(prefix, kw) if len(kw) > 1 else kw)

    def raw(self, key, value, min_uses=2):
        """A raw XML string / Ln call of a shape keyword: constant when long or repeated."""
        if isinstance(value, Call):
            return self.use("LN", value)
        if isinstance(value, str) and value.startswith("<"):
            return self.use(POOLED.get(key, "XML"), value, min_uses=min_uses, min_len=90)
        return value


class NoPool:
    """Chart keywords are evaluated on a scratch slide: no named constants in them."""

    @staticmethod
    def kw(prefix, call, kw):
        call.spread(kw)


# ---------------------------------------------------------------- reading XML


def kids(el, *names):
    return [c for c in el if isinstance(c.tag, str) and etree.QName(c).localname in names] if el is not None else []


def kid(el, name):
    return next(iter(kids(el, name)), None)


def need(el, name):
    """The child `name` of el that the file format requires; a clear error when a malformed file lacks it."""
    c = kid(el, name)
    if c is None:
        raise ValueError(f"malformed file: <{name}> missing under <{local(el) if el is not None else '?'}>")
    return c


def local(el):
    return etree.QName(el).localname


def attr(el, name, conv: Callable[[str], Any] = int):
    v = el.get(name) if el is not None else None
    return None if v is None else conv(v)


def num(v):
    f = float(v)
    return int(f) if f == int(f) else f


def flag(v):
    return v in ("1", "true")


def raw_xml(el):
    el = copy.deepcopy(el)
    el.tail = None
    etree.cleanup_namespaces(el)
    return etree.tostring(el, encoding="unicode")


def raw_all(els):
    return "".join(raw_xml(e) for e in els)


def ext_rest(ext_lst):
    """The a:ext elements of an a:extLst that carry more than editor bookkeeping."""
    return [e for e in kids(ext_lst, "ext") if not all(local(c) in IGNORED_EXT for c in e)]


def col(el):
    """Colour element -> spec ('1F3A5F', 'accent1 lumMod=75000'); None when it cannot be written as one."""
    t = local(el)
    head = {
        "srgbClr": el.get("val"),
        "schemeClr": el.get("val"),
        "prstClr": f"prst:{el.get('val')}",
        "sysClr": f"sys:{el.get('val')}" + (f":{el.get('lastClr')}" if el.get("lastClr") else ""),
    }.get(t)
    if head is None or any(len(m) for m in el):
        return None
    return " ".join([head] + [f"{local(m)}={m.get('val')}" if m.get("val") is not None else local(m) for m in el])


class Ctx:
    """State of one deck while it is written: pool, assets folder, what is not reproduced."""

    def __init__(self, prs, assets, pool):
        self.prs, self.assets, self.pool = prs, assets, pool
        self.slides = {s.part: i for i, s in enumerate(prs.slides, 1)}
        self.lost_items, self.where, self.part, self.notes, self.vars, self.glued = [], "", None, [], set(), set()

    def lost(self, what):
        """Record `what` as not reproduced (at the current slide); returns the comment line to put in the script."""
        what = one_line(what)  # also listed in the docstring
        item = f"{self.where}: {what}" if self.where else what
        if item not in self.lost_items:
            self.lost_items.append(item)
        return comment(f"NOT REPRODUCED: {what}")

    def note(self, what):
        """Like lost(), and the comment goes in front of the next call written."""
        self.notes.append(self.lost(what))


# ---------------------------------------------------------------- DrawingML properties


def fill_of(el, ctx, what="fill"):
    """Fill child of el -> 'none' | colour spec | raw XML; None when el has none (or a picture fill)."""
    f = next((c for c in kids(el, *rb.FILLS)), None)
    if f is None:
        return None
    if local(f) == "noFill":
        return "none"
    if local(f) == "blipFill":
        ctx.note(f"{what}: picture fill")
        return None
    if local(f) == "solidFill" and len(f) == 1 and (spec := col(f[0])):
        return spec
    return raw_xml(f)


def ln_of(ln, ctx):
    """a:ln -> Ln(...) call; the raw XML when it holds more than Ln() can say."""
    plain = {*rb.FILLS, "prstDash", "round", "bevel", "headEnd", "tailEnd"}
    ends = {local(c): c for c in kids(ln, "headEnd", "tailEnd")}
    if (
        set(ln.attrib) - {"w", "cap"}
        or {local(c) for c in ln} - plain
        or any(set(e.attrib) - {"type", "w", "len"} for e in ends.values())
    ):
        return raw_xml(ln)
    fill, w = fill_of(ln, ctx, "line fill"), attr(ln, "w")
    call = Call("Ln", *([fill] if fill is not None else []))
    if w is not None:
        call.args.append(w) if fill is not None else call.add("w", w)
    if (dash := kid(ln, "prstDash")) is not None:
        call.add("dash", dash.get("val"))
    if ln.get("cap"):
        call.add("cap", ln.get("cap"))
    if (join := next((local(c) for c in ln if local(c) in ("round", "bevel")), None)) is not None:
        call.add("join", join)
    for tag, key in (("headEnd", "head"), ("tailEnd", "tail")):
        if (e := ends.get(tag)) is not None and e.get("type", "none") != "none":
            end = (e.get("type"), e.get("w", "med"), e.get("len", "med"))
            call.add(key, end[0] if end[1:] == ("med", "med") else end)
    return call


def xfrm_of(x, off="off", ext="ext"):
    """((x, y, w, h), rotation in degrees, flip) of an xfrm element; the first is None when it has no position."""
    o, e = kid(x, off), kid(x, ext)
    at = (
        (int(o.get("x")), int(o.get("y")), int(e.get("cx")), int(e.get("cy")))
        if o is not None and e is not None
        else None
    )
    rot = num(int(x.get("rot")) / 60000) if x.get("rot") else None
    flip = ("h" if flag(x.get("flipH", "0")) else "") + ("v" if flag(x.get("flipV", "0")) else "")
    return at, rot, flip or None


def link_of(h, ctx):
    """a:hlinkClick -> 'https://..' | '#3' (slide 3) | 'action:ppaction://..' | (spec, tooltip); None when untold."""
    rid, action = h.get(qn("r:id")), h.get("action") or ""
    spec = None
    if not rid:
        spec = f"action:{action}" if action else None
    elif (rel := ctx.part.rels[rid]).is_external:
        spec = rel.target_ref if not action else None
    elif action == "ppaction://hlinksldjump" and rel.target_part in ctx.slides:
        spec = f"#{ctx.slides[rel.target_part]}"
    if spec is None:
        ctx.note(f"hyperlink with action {action or 'to a part'} (only URLs, slides and jumps are written)")
        return None
    return (spec, h.get("tooltip")) if h.get("tooltip") else spec


def ph_of(ph):
    return {k: attr(ph, k, int if k == "idx" else str) for k in PH_ATTRS if ph.get(k) is not None}


def sppr_kwargs(spPr, ctx):
    """geom, at, rot, flip, adj, fill, line, effects, sppr of a p:spPr element."""
    d: dict[str, Any] = {"geom": None}
    extra: list = []
    for c in spPr if spPr is not None else ():
        t = local(c)
        if t == "xfrm":
            d["at"], d["rot"], d["flip"] = xfrm_of(c)
        elif t == "prstGeom":
            d["geom"] = c.get("prst")
            gds = {g.get("name"): g.get("fmla") for g in kids(kid(c, "avLst"), "gd")}
            d["adj"] = {k: int(v[4:]) if re.fullmatch(r"val -?\d+", v) else v for k, v in gds.items()} or None
        elif t == "custGeom":
            d["geom"] = raw_xml(c)
        elif t in rb.FILLS:
            d["fill"] = fill_of(spPr, ctx)
        elif t == "ln":
            d["line"] = ln_of(c, ctx)
        elif t == "effectLst":
            d["effects"] = raw_xml(c) if len(c) or c.attrib else "none"
        else:
            extra += ext_rest(c) if t == "extLst" else [c]
    d["sppr"] = raw_all(extra) if extra else None
    return d


def style_kw(el, default):
    """{'style': ..} unless the element has python-pptx's own p:style (or none where that is the default)."""
    st = kid(el, "style")
    if st is None:
        return {} if default is None else {"style": None}
    same = default is not None and etree.tostring(st, method="c14n") == etree.tostring(rb.xml(default), method="c14n")
    return {} if same else {"style": raw_xml(st)}


# ---------------------------------------------------------------- text


def run_attr(k, v):
    if k == "sz":
        return num(int(v) / 100)
    if k in ("b", "i"):
        return flag(v)
    if k in ("u", "strike"):
        return {"sng": True, "sngStrike": True, "none": False, "noStrike": False}.get(v, v)
    return int(v) if k in ("baseline", "spc", "kern") else v


RUN_NAMES = {"sz": "size", "b": "bold", "i": "italic", "u": "underline", "strike": "strike", "cap": "caps"}
RUN_NAMES |= {"baseline": "baseline", "spc": "spacing", "kern": "kern", "lang": "lang"}


def run_props(rPr, ctx):
    """a:rPr / a:endParaRPr / a:defRPr -> keywords of R() and P()."""
    d, attrs, extra = {}, {}, []
    for k, v in rPr.attrib.items() if rPr is not None else ():
        if k in RUN_NAMES:
            d[RUN_NAMES[k]] = run_attr(k, v)
        elif k not in IGNORED_RUN_ATTRS:
            attrs[k] = v
    for c in rPr if rPr is not None else ():
        t = local(c)
        if t in rb.FILLS:
            d["color"] = fill_of(rPr, ctx, "text fill")
        elif t == "highlight" and len(c) == 1 and col(c[0]):
            d["highlight"] = col(c[0])
        elif t in ("latin", "ea", "cs"):
            d["font" if t == "latin" else t] = c.get("typeface")
        elif t == "hlinkClick":
            d["link"] = link_of(c, ctx)
        elif t == "hlinkMouseOver":
            ctx.note("hover hyperlink of a text run")
        else:
            extra += ext_rest(c) if t == "extLst" else [c]
    order = "size bold italic underline strike caps baseline spacing kern color highlight font ea cs link lang"
    out = ordered(d, order)
    return {**out, **({"attrs": attrs} if attrs else {}), **({"extra": raw_all(extra)} if extra else {})}


def spacing(el):
    inner = el[0]
    return f"{num(inner.get('val')) / 1000:g}%" if local(inner) == "spcPct" else num(int(inner.get("val")) / 100)


PARA_ATTRS = {"algn": "align", "lvl": "level", "marL": "marL", "marR": "marR", "indent": "indent"}
PARA_SPACING = {"lnSpc": "leading", "spcBef": "before", "spcAft": "after"}


def ppr_props(pPr):
    """a:pPr -> keywords of P()."""
    d, attrs, extra = {}, {}, []
    for k, v in pPr.attrib.items():
        if k in PARA_ATTRS:
            d[PARA_ATTRS[k]] = v if k == "algn" else int(v)
        elif k == "rtl":
            d["rtl"] = flag(v)
        else:
            attrs[k] = v
    for c in pPr:
        t = local(c)
        if t in PARA_SPACING:
            d[PARA_SPACING[t]] = spacing(c)
        elif t == "buClr" and len(c) == 1 and col(c[0]):
            d["bullet_color"] = col(c[0])
        elif t == "buSzPct":
            d["bullet_size"] = num(int(c.get("val")) / 1000)
        elif t == "buFont":
            d["bullet_font"] = c.get("typeface")
        elif t == "buNone":
            d["bullet"] = "none"
        elif t == "buChar":
            d["bullet"] = c.get("char")
        elif t == "buAutoNum":
            d["bullet"] = f"num:{c.get('type')}" + (f":{c.get('startAt')}" if c.get("startAt") else "")
        else:
            extra += ext_rest(c) if t == "extLst" else [c]
    order = "align level marL marR indent before after leading bullet bullet_font bullet_color bullet_size rtl"
    out = ordered(d, order)
    return {**out, **({"pattrs": attrs} if attrs else {}), **({"ppr": raw_all(extra)} if extra else {})}


def para(p, ctx):
    """a:p -> 'plain text' | P(...)."""
    props = ppr_props(kid(p, "pPr")) if kid(p, "pPr") is not None else {}
    items = []  # (kind, text, run keywords)
    for c in kids(p, "r", "br", "fld", "endParaRPr", "pPr"):
        t = local(c)
        if t == "endParaRPr":
            props |= {"end": run_props(c, ctx)} if run_props(c, ctx) else {}
        elif t != "pPr":
            text = (te.text if (te := kid(c, "t")) is not None else "") or ""
            items.append((t, text, run_props(kid(c, "rPr"), ctx) | ({"type": c.get("type")} if t == "fld" else {})))
    if len(items) == 1 and items[0][0] == "r":
        _, text, rprops = items[0]
        if not props and not rprops:
            return text
        call = Call("P", text)
        ctx.pool.kw("PS", call, props | rprops)
        return call
    runs = []
    for kind, text, rprops in items:
        if kind == "r" and not rprops:
            runs.append(text)
            continue
        call = Call(
            {"r": "R", "br": "BR", "fld": "F"}[kind],
            *([rprops.pop("type"), text] if kind == "fld" else [text] if kind == "r" else []),
        )
        ctx.pool.kw("RS", call, rprops)
        runs.append(call)
    call = Call("P", *([runs] if runs else []))
    ctx.pool.kw("PS", call, props)
    return call


def paras(txBody, ctx):
    """The paragraphs of a text body; [] for a body that holds one empty paragraph."""
    ps = kids(txBody, "p")
    only = ps[0] if len(ps) == 1 else None
    if only is not None and all(
        local(c) == "endParaRPr" and not len(c) and not set(c.attrib) - {"lang", "dirty"} for c in only
    ):
        return []
    return [para(p, ctx) for p in ps]


def body_kwargs(txBody, ctx):
    """text, anchor, ins, wrap, autofit, body, lst of a p:txBody."""
    bp = need(txBody, "bodyPr")
    d = {
        "text": paras(txBody, ctx),
        "anchor": bp.get("anchor"),
        "wrap": bp.get("wrap") if bp.get("wrap") != "square" else None,
    }
    d["ins"] = tuple(attr(bp, k) for k in INS) if any(bp.get(k) for k in INS) else None
    for c in bp:
        t = local(c)
        if t in ("noAutofit", "spAutoFit"):
            d["autofit"] = "none" if t == "noAutofit" else "shape"
        elif t == "normAutofit":
            d["autofit"] = (
                ("norm", attr(c, "fontScale") or 100000, attr(c, "lnSpcReduction") or 0) if c.attrib else "norm"
            )
        else:
            ctx.note(f"text body element a:{t} (text warp / 3-D)")
    own = {"wrap", "anchor", *INS}
    d["body"] = {k: v for k, v in bp.attrib.items() if k not in own and rb.BODY_DEFAULTS.get(k) != v} or None
    lst = kid(txBody, "lstStyle")
    d["lst"] = raw_xml(lst) if lst is not None and len(lst) else None
    return d


# ---------------------------------------------------------------- shapes


def title_of(slide):
    t = slide.shapes.title
    return re.sub(r"\s+", " ", t.text_frame.text).strip()[:60] if t is not None and t.has_text_frame else ""


def common(nv, ctx):
    """name, descr, hidden, link of the cNvPr under nv (a p:nv*Pr element)."""
    c = need(nv, "cNvPr")
    d = {"name": c.get("name", ""), "descr": c.get("descr"), "hidden": True if flag(c.get("hidden", "0")) else None}
    if c.get("title"):
        ctx.note(f'alternative-text title of "{d["name"]}"')
    if kid(c, "hlinkHover") is not None:
        ctx.note(f'hover hyperlink of "{d["name"]}"')
    if kid(c, "hlinkClick") is not None:
        d["link"] = link_of(kid(c, "hlinkClick"), ctx)
    return d


def sp_call(el, parent, ctx):
    """shape(...) of a p:sp."""
    nv = kid(el, "nvSpPr")
    ph, txbox = kid(kid(nv, "nvPr"), "ph"), flag(need(nv, "cNvSpPr").get("txBox", "0"))
    d = (
        common(nv, ctx)
        | sppr_kwargs(kid(el, "spPr"), ctx)
        | style_kw(el, None if txbox or ph is not None else rb.STYLE_SHAPE)
    )
    d["ph"], d["txbox"] = ph_of(ph) if ph is not None else None, True if txbox else None
    if (tx := kid(el, "txBody")) is not None:
        d |= body_kwargs(tx, ctx)
    call = Call("shape", Raw(parent))
    if d["geom"] != "rect":
        call.args.append(ctx.pool.raw("geom", d["geom"]))
    call.add("name", d["name"])
    d = {k: ctx.pool.raw(k, v) for k, v in d.items() if k != "geom"}
    return call.put(
        d,
        "ph txbox at adj rot flip fill line effects style text anchor ins wrap autofit body lst descr hidden link sppr",
    )


def cxn_call(el, parent, ctx):
    """connector(...) of a p:cxnSp."""
    nv = kid(el, "nvCxnSpPr")
    d = common(nv, ctx) | sppr_kwargs(kid(el, "spPr"), ctx) | style_kw(el, rb.STYLE_LINE)
    if d.get("fill"):  # a connector has no fill keyword: its spPr child goes through sppr
        d["sppr"] = (d["sppr"] or "") + raw_xml(rb.fill_el(d["fill"]))
    call = Call("connector", Raw(parent), *([d["geom"]] if d["geom"] != "line" else []), name=d["name"])
    d = {k: ctx.pool.raw(k, v) for k, v in d.items()}
    return call.put(d, "at adj rot flip line effects style descr hidden link sppr")


def pic_call(el, parent, ctx):
    """picture(...) of a p:pic; the image goes to assets/."""
    nv = kid(el, "nvPicPr")
    d = common(nv, ctx) | sppr_kwargs(kid(el, "spPr"), ctx)
    name, bf = d["name"], kid(el, "blipFill")
    blip, nvpr = kid(bf, "blip"), kid(nv, "nvPr")
    if kid(nvpr, "videoFile") is not None or kid(nvpr, "audioFile") is not None:
        ctx.note(f'media (audio / video) of "{name}": only its poster picture is kept')
    if blip is None or blip.get(qn("r:embed")) is None:
        return ctx.lost(f'linked or empty picture "{name}"')
    if any(local(c) != "extLst" for c in blip):
        ctx.note(f'picture adjustments (recolour, brightness...) of "{name}"')
    if any(local(x) != "useLocalDpi" for c in kids(blip, "extLst") for e in kids(c, "ext") for x in e):
        ctx.note(f'svg / artistic effect of "{name}": only the bitmap is kept')
    if kid(bf, "tile") is not None:
        ctx.note(f'tiled picture "{name}": stretched instead')
    part = ctx.part.related_part(blip.get(qn("r:embed")))
    fname = Path(str(part.partname)).name
    ctx.assets.mkdir(parents=True, exist_ok=True)
    (ctx.assets / fname).write_bytes(part.blob)
    sr = kid(bf, "srcRect")
    crop = tuple(num((attr(sr, k, int) or 0) / 1000) for k in "ltrb") if sr is not None else None
    d["crop"] = crop if crop and any(crop) else None
    d["ph"] = ph_of(kid(nvpr, "ph")) if kid(nvpr, "ph") is not None else None
    call = Call("picture", Raw(parent), Raw(f"ASSETS / {qstr(fname)}"), at=d.get("at"), name=name)
    d = {k: ctx.pool.raw(k, v) for k, v in d.items()}
    call.put(d, "ph")
    call.add("geom", d["geom"]) if d["geom"] != "rect" else None
    return call.put(d, "crop adj rot flip line effects descr hidden link sppr")


# ---------------------------------------------------------------- tables


def tbl_call(el, parent, ctx, d, at):
    """grid(...) of the table in a p:graphicFrame."""
    tbl = el.xpath(".//a:tbl")[0]
    pr, trs = kid(tbl, "tblPr"), kids(tbl, "tr")
    if {local(c) for c in (pr if pr is not None else ())} - {"tableStyleId"}:
        ctx.note(f'table "{d["name"]}": fill / effects of the table itself')
    spans = {
        (r, c): (attr(tc, "rowSpan") or 1, attr(tc, "gridSpan") or 1)
        for r, tr in enumerate(trs)
        for c, tc in enumerate(kids(tr, "tc"))
    }
    hidden = rb.covered(spans)
    cells = [
        [cell_call(tc, ctx, hidden.get((r, c))) for c, tc in enumerate(kids(tr, "tc"))] for r, tr in enumerate(trs)
    ]
    call = Call("grid", Raw(parent), at=at, cols=[attr(c, "w") for c in kids(kid(tbl, "tblGrid"), "gridCol")])
    call.add("rows", [attr(tr, "h") for tr in trs])
    call.add("cells", cells)
    call.add("name", d["name"])
    sid = kid(pr, "tableStyleId")
    d |= {
        "style": sid.text if sid is not None else None,
        "flags": tuple(k for k in TABLE_FLAGS if pr is not None and flag(pr.get(k, "0"))) or None,
    }
    return call.put(d, "ph style flags descr link")


def cell_call(tc, ctx, inferred):
    """C(...) of a table cell; None for a plain cell covered by a merged one, as grid() infers it."""
    span = (attr(tc, "rowSpan") or 1, attr(tc, "gridSpan") or 1)
    merge = ("h" if flag(tc.get("hMerge", "0")) else "") + ("v" if flag(tc.get("vMerge", "0")) else "")
    ps = paras(kid(tc, "txBody"), ctx)
    pr = kid(tc, "tcPr")
    d, extra = {}, []
    for c in pr if pr is not None else ():
        t = local(c)
        if t in BORDERS:
            d.setdefault("border", {})[t[2:]] = ln_of(c, ctx) if len(c) or c.attrib else "none"
        elif t in rb.FILLS:
            d["fill"] = fill_of(pr, ctx, "cell fill")
        else:
            extra.append(c)
    if pr is not None:
        d["anchor"], d["vert"] = pr.get("anchor"), pr.get("vert")
        d["ins"] = tuple(attr(pr, k) for k in CELL_INS) if any(pr.get(k) for k in CELL_INS) else None
        own = {*CELL_INS, "anchor", "vert"}
        d["attrs"] = {k: v for k, v in pr.attrib.items() if k not in own} or None
    d["tcpr"] = raw_all(extra) if extra else None
    d = ordered(d, "fill anchor ins vert border attrs tcpr")
    if merge and merge == inferred and span == (1, 1) and not ps and not d:
        return None
    call = Call("C", *([ps[0] if len(ps) == 1 else ps] if ps else []))
    ctx.pool.kw("CS", call, d)
    call.add("span", span) if span != (1, 1) else None
    call.add("merge", merge) if merge else None
    return call


# ---------------------------------------------------------------- charts


def compact(d):
    return {k: v for k, v in d.items() if v is not None}


def val(el, name, conv: Callable[[str], Any] = str):
    return attr(kid(el, name), "val", conv)


def boolval(el, name):
    c = kid(el, name)
    return None if c is None else flag(c.get("val", "1"))


def rich_paras(holder, ctx):
    """Paragraphs of a title: holder/c:tx/c:rich."""
    rich = kid(kid(holder, "tx"), "rich")
    return [para(p, ctx) for p in kids(rich, "p")] if rich is not None else None


def font_of(owner, ctx):
    """Character properties of owner/c:txPr (the default run properties of its text)."""
    d = run_props(kid(kid(kid(kid(owner, "txPr"), "p"), "pPr"), "defRPr"), ctx)
    return d or None


def fill_line(owner, ctx):
    sp = kid(owner, "spPr")
    return (fill_of(sp, ctx) if sp is not None else None), (
        ln_of(kid(sp, "ln"), ctx) if kid(sp, "ln") is not None else None
    )


LABEL_FLAGS = {
    "val": "showVal",
    "cat": "showCatName",
    "ser": "showSerName",
    "pct": "showPercent",
    "key": "showLegendKey",
}


def labels_of(dl, ctx):
    """Data labels (plot or series level): dict(val=True, fmt=.., pos=.., font=..)."""
    d = {k: True for k, n in LABEL_FLAGS.items() if boolval(dl, n)}
    nf = kid(dl, "numFmt")
    if nf is not None and not flag(nf.get("sourceLinked", "0")):
        d["fmt"] = nf.get("formatCode")
    return d | compact({"pos": val(dl, "dLblPos"), "font": font_of(dl, ctx)})


def axis_of(ax, ctx):
    """Axis keywords of chart() (see rb._axis): the booleans always, the rest only when written."""
    sc, mg, nf, title = kid(ax, "scaling"), kid(ax, "majorGridlines"), kid(ax, "numFmt"), kid(ax, "title")
    d = {
        "visible": not boolval(ax, "delete") if kid(ax, "delete") is not None else True,
        "grid": False if mg is None else fill_line(mg, ctx)[1] or True,
        "minor_grid": kid(ax, "minorGridlines") is not None,
        "reverse": val(sc, "orientation") == "maxMin",
    }
    d["fmt"] = nf.get("formatCode") if nf is not None and not flag(nf.get("sourceLinked", "0")) else None
    d |= {
        "min": val(sc, "min", num),
        "max": val(sc, "max", num),
        "major": val(ax, "majorUnit", num),
        "minor": val(ax, "minorUnit", num),
    }
    d |= {
        "title": rich_paras(title, ctx) if title is not None else None,
        "font": font_of(ax, ctx),
        "line": fill_line(ax, ctx)[1],
    }
    d |= {
        "ticks": val(ax, "majorTickMark"),
        "minor_ticks": val(ax, "minorTickMark"),
        "label_pos": val(ax, "tickLblPos"),
    }
    return compact(d)


STACKS = {"clustered": "CLUSTERED", "stacked": "STACKED", "percentStacked": "STACKED_100", "standard": ""}


def plot_kind(plot):
    """python-pptx XL_CHART_TYPE name of a plot element, None when chart() cannot write it."""
    t, stack = local(plot), STACKS.get(val(plot, "grouping") or "standard", "")
    if t == "barChart":
        return f"{'BAR' if val(plot, 'barDir') == 'bar' else 'COLUMN'}_{stack}"
    if t == "lineChart":
        plain = all(val(kid(s, "marker"), "symbol") == "none" for s in kids(plot, "ser"))
        return "_".join(x for x in ("LINE", "" if plain else "MARKERS", stack) if x)
    if t == "areaChart":
        return "_".join(x for x in ("AREA", stack) if x)
    return {"pieChart": "PIE", "doughnutChart": "DOUGHNUT"}.get(t)


def points_of(cache, conv):
    pts = {int(p.get("idx")): need(p, "v").text for p in kids(cache, "pt")}
    count = attr(kid(cache, "ptCount"), "val")  # optional: without it, the points written are all there is
    return [conv(pts[i]) if i in pts else None for i in range(max(pts, default=-1) + 1 if count is None else count)]


def chart_data(plot):
    """(categories, [(series name, values, number format)]) of a plot; None when there is nothing to write."""
    sers = kids(plot, "ser")
    cat = kid(sers[0], "cat") if sers else None
    ref = kid(cat, "strRef") if kid(cat, "strRef") is not None else kid(cat, "numRef")
    if ref is None:
        return None
    is_str = local(ref) == "strRef"
    cats = points_of(kid(ref, "strCache" if is_str else "numCache"), str if is_str else num)
    data = []
    for s in sers:
        tx, cache = kid(kid(s, "tx"), "strRef"), kid(kid(kid(s, "val"), "numRef"), "numCache")
        code = kid(cache, "formatCode")
        data.append(
            (
                points_of(kid(tx, "strCache"), str)[0] if tx is not None else "",
                points_of(cache, num),
                code.text if code is not None and code.text != "General" else None,
            )
        )
    return cats, data


def series_spec(s, ctx):
    fill, line = fill_line(s, ctx)
    points = {}
    for p in kids(s, "dPt"):
        pf, pl = fill_line(p, ctx)
        points[val(p, "idx", int)] = pf if pl is None else (pf, pl)
    mk, dl = kid(s, "marker"), kid(s, "dLbls")
    mf, ml = fill_line(mk, ctx) if mk is not None else (None, None)
    marker = compact({"symbol": val(mk, "symbol"), "size": val(mk, "size", int), "fill": mf, "line": ml})
    return compact(
        {
            "fill": fill,
            "line": line,
            "points": points or None,
            "labels": labels_of(dl, ctx) if dl is not None else None,
            "marker": marker or None,
            "smooth": boolval(s, "smooth"),
            "invert": boolval(s, "invertIfNegative"),
        }
    )


def chart_spec(cs, ctx):
    """The keywords chart() can set, as written in a chart part: ({keyword: value}, [series keywords])."""
    chart = need(cs, "chart")
    pa = need(chart, "plotArea")
    plot = next(c for c in pa if local(c).endswith("Chart"))
    d = {}
    if kid(chart, "title") is not None:
        d["title"] = rich_paras(kid(chart, "title"), ctx)
    elif val(chart, "autoTitleDeleted") == "1":
        d["title"] = False
    if (lg := kid(chart, "legend")) is not None:
        d["legend"] = compact(
            {"pos": val(lg, "legendPos"), "overlay": boolval(lg, "overlay"), "font": font_of(lg, ctx)}
        )
    if (dl := kid(plot, "dLbls")) is not None:
        d["labels"] = labels_of(dl, ctx)
    d |= compact(
        {
            "font": font_of(cs, ctx),
            "gap": val(plot, "gapWidth", int),
            "overlap": val(plot, "overlap", int),
            "vary": boolval(plot, "varyColors"),
        }
    )
    for key, tag in (("cat_axis", "catAx"), ("val_axis", "valAx")):
        if kid(pa, tag) is not None:
            d[key] = axis_of(kid(pa, tag), ctx)
    return d, [series_spec(s, ctx) for s in kids(plot, "ser")]


def spec_sig(cs):
    """Comparable signature of a chart part: what it writes, minus data references and axis ids."""
    out = Counter()

    def walk(el, path):
        t = local(el)
        if t not in ("externalData", "f", "userShapes"):
            attrs = tuple(sorted((k, v) for k, v in el.attrib.items() if not (t in ("axId", "crossAx") and k == "val")))
            out[path + "/" + t, attrs, (el.text or "").strip() if not len(el) else ""] += 1
            for c in el:
                if isinstance(c.tag, str):
                    walk(c, path + "/" + t)

    walk(cs, "")
    return out


class Scratch:
    """A throw-away slide to run chart() calls on: python-pptx writes the XML the call stands for."""

    slide = None

    @classmethod
    def chart_part(cls, call):
        if cls.slide is None:
            prs = Presentation()
            cls.slide = prs.slides.add_slide(prs.slide_layouts[6])
        return eval(one(call), {**vars(rb), "s": cls.slide}).chart._chartSpace  # noqa: S307 (our own call)


def chart_call(parent, ctx, d, at, rid):
    """chart(...): keywords when python-pptx writes the same chart part back, else the formatting as raw XML."""
    cs = ctx.part.related_part(rid).chart._chartSpace
    plots = [c for c in need(need(cs, "chart"), "plotArea") if local(c).endswith("Chart")]
    kind = plot_kind(plots[0]) if len(plots) == 1 else None
    data = chart_data(plots[0]) if kind else None
    if data is None:
        return ctx.lost(f'chart "{d["name"]}" (unsupported chart type, combined plots or no data)')
    cats, series = data
    real, ctx.pool = ctx.pool, NoPool
    try:
        spec, sers = chart_spec(cs, ctx)
        probe = Call("chart", Raw("s"), kind, (0, 0, 1, 1), ["a"], [Call("Ser", "s", [1])], name="d")
        default, _ = chart_spec(Scratch.chart_part(probe), ctx)
    finally:
        ctx.pool = real
    kw = {k: v for k, v in spec.items() if v != default.get(k)}
    for k in ("cat_axis", "val_axis"):
        kw[k] = {a: b for a, b in kw.get(k, {}).items() if b != default.get(k, {}).get(a)}
    kw = {k: v for k, v in kw.items() if v != {}}
    kw |= {"legend": False} if "legend" in default and "legend" not in spec else {}
    sers = [
        Call("Ser", n, vals, **s, **({"fmt": nf} if nf else {})) for (n, vals, nf), s in zip(series, sers, strict=True)
    ]
    call = Call("chart", Raw(parent), kind, at, cats, sers, name=d["name"], **kw).put(d, "ph descr link")
    try:
        kwargs = {}
        for k, v in call.kw:  # a None key is a ** spread: its dict is merged (a pooled name fails: XML is kept)
            kwargs |= v if k is None else {k: v}
        same = spec_sig(Scratch.chart_part(Call(call.name, Raw("s"), *call.args[1:], **kwargs))) == spec_sig(cs)
    except Exception:  # noqa: BLE001 (any failure to write the chart back means: keep its XML)
        same = False
    if same:
        return call
    bare = copy.deepcopy(cs)  # the formatting without the data, which chart() writes from cats and series
    for x in list(bare.iter(qn("c:tx"), qn("c:cat"), qn("c:val"), qn("c:externalData"), qn("c:userShapes"))):
        if x.getparent().tag == qn("c:ser") or x.getparent() is bare:
            x.getparent().remove(x)
    ctx.notes.append(
        Raw("# the formatting of this chart is kept as raw XML (CHART constant); its data is editable here")
    )
    plain = [Call("Ser", n, v, **({"fmt": nf} if nf else {})) for n, v, nf in series]
    return Call(
        "chart",
        Raw(parent),
        kind,
        at,
        cats,
        plain,
        name=d["name"],
        xml=ctx.pool.use("CHART", raw_xml(bare), min_uses=1),
    ).put(d, "ph descr link")


# ---------------------------------------------------------------- slides


def frame_call(el, parent, ctx):
    """chart / grid of a p:graphicFrame, else a NOT REPRODUCED comment."""
    nv, gd = kid(el, "nvGraphicFramePr"), need(need(el, "graphic"), "graphicData")
    d, at = common(nv, ctx), xfrm_of(kid(el, "xfrm"))[0]
    d["ph"] = ph_of(kid(kid(nv, "nvPr"), "ph")) if kid(kid(nv, "nvPr"), "ph") is not None else None
    kind = gd.get("uri", "").rsplit("/", 1)[-1]
    if kind == "table":
        return comment(f'table "{d["name"]}"'), tbl_call(el, parent, ctx, d, at)
    if kind == "chart":
        return comment(f'chart "{d["name"]}"'), chart_call(parent, ctx, d, at, need(gd, "chart").get(qn("r:id")))
    what = {"diagram": "SmartArt", "ole": "OLE / embedded object"}.get(kind, f"graphic frame ({gd.get('uri')})")
    return None, ctx.lost(f'{what} "{d["name"]}"')


def grp_call(el, parent, ctx):
    nv, xf = kid(el, "nvGrpSpPr"), kid(kid(el, "grpSpPr"), "xfrm")
    d = common(nv, ctx)
    (at, rot, flip), child = xfrm_of(xf), xfrm_of(xf, "chOff", "chExt")[0]
    if {local(c) for c in need(el, "grpSpPr")} - {"xfrm"}:
        ctx.note(f'group "{d["name"]}": fill / effects of the group itself')
    call = Call("group", Raw(parent), at=at, **({"child": child} if child != at else {}), name=d["name"])
    return call.put(d | {"rot": rot, "flip": flip}, "rot flip descr hidden link")


def tree(container, parent, ctx, depth, glue):
    """Statements for the shapes of a p:spTree / p:grpSp: comments, `var = call(...)` lines."""
    out = []
    for el in kids(container, "sp", "cxnSp", "pic", "graphicFrame", "grpSp", "contentPart", "AlternateContent"):
        t, ctx.notes, var, head = local(el), [], None, None
        nv = next((c for c in kids(el, "nvSpPr", "nvCxnSpPr", "nvPicPr", "nvGraphicFramePr", "nvGrpSpPr")), None)
        sid = attr(kid(nv, "cNvPr"), "id")
        if t == "sp":
            call = sp_call(el, parent, ctx)
        elif t == "cxnSp":
            call, cnv = cxn_call(el, parent, ctx), kid(nv, "cNvCxnSpPr")
            if kid(cnv, "stCxn") is not None or kid(cnv, "endCxn") is not None:
                glue.append((sid, kid(cnv, "stCxn"), kid(cnv, "endCxn")))
                var = f"cx{sid}"
        elif t == "pic":
            call, head = pic_call(el, parent, ctx), comment(f'picture "{need(nv, "cNvPr").get("name")}"')
        elif t == "grpSp":
            call = grp_call(el, parent, ctx)
            var, head = f"g{depth + 1}", comment(f'group "{need(nv, "cNvPr").get("name")}"')
        elif t == "graphicFrame":
            head, call = frame_call(el, parent, ctx)
        else:
            call = ctx.lost(f"element {t}")
        out += ([head] if head else []) + ctx.notes
        if isinstance(call, Raw):
            out.append(call)
            continue
        var = var or (f"sh{sid}" if sid in ctx.glued and t != "grpSp" else None)
        ctx.vars.add(var)
        out.append(f"{var} = {fmt(call, 0, len(var) + 3)}" if var else fmt(call))
        out += tree(el, var, ctx, depth + 1, glue) if t == "grpSp" else []
    return out


def bg_spec(bg, ctx):
    """Colour spec of a plain fill background (p:bgPr: a fill and an empty effect list), else the raw p:bg."""
    pr = kid(bg, "bgPr")
    plain = pr is not None and [local(c) for c in pr][1:] == ["effectLst"] and not len(need(pr, "effectLst"))
    return fill_of(pr, ctx, "slide background") if plain else raw_xml(bg)


def slide_call(s, ctx):
    """slide(...): layout, name, hidden, background; notes for the slide-level parts that are not written."""
    lay, root = s.slide_layout, s._element
    same_name = [x for x in lay.slide_master.slide_layouts if x.name == lay.name]
    if same_name[0] is not lay:
        ctx.note(f'layout name "{lay.name}" is not unique: the first layout of that name is used')
    call = Call("slide", Raw("prs"), lay.name)
    master = list(ctx.prs.slide_masters).index(lay.slide_master)
    call.add("master", master) if master else None
    call.put({"name": root.cSld.get("name"), "hidden": True if root.get("show") == "0" else None}, "name hidden")
    if (bg := kid(root.cSld, "bg")) is not None:
        if qn("r:embed") in {k for e in bg.iter() for k in e.attrib}:
            ctx.note("slide background picture")
        else:
            call.add("bg", ctx.pool.raw("bg", bg_spec(bg, ctx)))
    for c in root:
        t = local(c)
        if t in ("transition", "AlternateContent"):
            ctx.note("slide transition" if t == "transition" else "alternate content (a transition or a newer feature)")
        elif t == "timing":
            ctx.note("animations")
        elif t == "clrMapOvr" and kid(c, "overrideClrMapping") is not None:
            ctx.note("colour map override of the slide")
        elif t == "extLst" and ext_rest(c):
            ctx.note("slide extension " + ", ".join(sorted({local(x[0]) for x in ext_rest(c)})))
    handled = {"slideLayout", "notesSlide", "chart", "image", "hyperlink", "slide", "slideMaster", "theme"}
    handled |= {"oleObject", "package", "video", "audio", "media", "diagramData", "diagramLayout", "diagramQuickStyle"}
    handled |= {"diagramColors", "diagramDrawing"}  # their elements are reported where they stand
    for kind in sorted({r.reltype.rsplit("/", 1)[-1] for r in s.part.rels.values()} - handled):
        ctx.note(f"{kind} part of the slide")
    return call


def slide_lines(s, i, ctx):
    ctx.where, ctx.part, ctx.notes, ctx.vars = (
        f'slide {i} "{title_of(s)}"' if title_of(s) else f"slide {i}",
        s.part,
        [],
        set(),
    )
    ctx.glued = {attr(e, "id") for e in s._element.iter(qn("a:stCxn"), qn("a:endCxn"))}
    call = slide_call(s, ctx)
    out = [
        comment(f"--- slide {i}" + (f': "{title_of(s)}"' if title_of(s) else "") + " " + "-" * 20),
        *ctx.notes,
        f"s = {fmt(call, 0, 4)}",
    ]
    glue = []
    out += tree(s._element.cSld.spTree, "s", ctx, 0, glue)
    for cid, st, en in glue:
        refs = {
            k: f"({'sh' + x.get('id')}, {attr(x, 'idx')})"  # int: emitted as source
            for k, x in (("begin", st), ("end", en))
            if x is not None and f"sh{x.get('id')}" in ctx.vars
        }
        out += [f"glue(cx{cid}, {', '.join(f'{k}={v}' for k, v in refs.items())})"] if refs else []
    if s.has_notes_slide and s.notes_slide.notes_text_frame is not None and s.notes_slide.notes_text_frame.text.strip():
        ctx.part = s.notes_slide.part
        out.append(f"notes(s, {fmt(paras(s.notes_slide.notes_text_frame._txBody, ctx), 0, 10)})")
    return out + [""]


def sections_of(prs):
    """[(name, [slide numbers])] of the deck's sections."""
    nums = {s.slide_id: i for i, s in enumerate(prs.slides, 1)}
    return [
        (sec.get("name"), [nums[attr(x, "id")] for x in sec.iter(f"{P14}sldId") if attr(x, "id") in nums])
        for sec in prs.part._element.iter(f"{P14}section")
    ]


HEAD = '''"""{doc}"""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, os.environ.get("PPTX_KIT", str(HERE.parents[2] / ".agents/skills/pptx/scripts")))

from pptx_rebuild import *  # noqa: E402, F403
'''


def generate(prs, assets, pool):
    """(ctx, statements of all slides) of one pass over the deck."""
    ctx = Ctx(prs, assets, pool)
    lines = [ln for i, s in enumerate(prs.slides, 1) for ln in slide_lines(s, i, ctx)]
    ctx.where = ""
    if prs.part._element.find(qn("p:custShowLst")) is not None:
        ctx.lost("custom slide shows")
    return ctx, lines


def decompile(src, out):
    """Write the script (and assets/) for deck src to out; returns the NOT REPRODUCED list."""
    src, out = Path(src), Path(out)
    with tempfile.TemporaryDirectory() as tmp:
        path = src
        if src.suffix.lower() == ".potx":
            path = Path(tmp) / "t.pptx"
            potx_to_pptx(src, path)
        prs = Presentation(str(path))
    pool = Pool()
    generate(prs, out.parent / "assets", pool)  # pass 1: count the values used several times
    pool.final = True
    ctx, lines = generate(prs, out.parent / "assets", pool)
    lost = ctx.lost_items
    doc = [f"Build script of this deck, recreated from {src.name} by pptx_decompile.py ({len(prs.slides)} slides).", ""]
    doc += [f"It does not edit the original: {src.name} is used as a TEMPLATE (slide size, masters, layouts, theme,"]
    doc += ["styles, notes master, document properties) with its slides removed, and every slide is re-created by"]
    doc += ["the calls below, one call per shape, in z-order. Edit the values and run `python3 build_from_scratch.py`;"]
    doc += ["to make it the build of this deck: `cp build_from_scratch.py build.py`. Pictures are in assets/.", ""]
    doc += ["NOT REPRODUCED:", *[f"  - {x}" for x in lost]] if lost else ["Nothing was left out."]
    consts = [f"{name} = {fmt(v, 0, len(name) + 3)}" for name, v in pool.defs.items()]
    body = [HEAD.format(doc="\n".join(doc).replace("\\", "\\\\").replace('"', '\\"'))]
    body += ["", "# --- values used several times " + "-" * 34, *consts, ""] if consts else []
    body += ['ASSETS = HERE / "assets"', f"prs = template(HERE / {qstr(src.name)})", "", *lines]
    body += [f"sections(prs, {fmt(sections_of(prs), 0, 10)})", ""] if sections_of(prs) else []
    body += ["finish(prs)", 'out = HERE / "out" / f"{HERE.name}.pptx"', "out.parent.mkdir(exist_ok=True)"]
    body += ["prs.save(str(out))", 'print(f"built {out} ({len(prs.slides)} slides)")', ""]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(body), encoding="utf-8")
    return lost


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("-o", "--out", required=True)
    args = ap.parse_args(argv)
    if not Path(args.file).is_file():
        sys.exit(f"error: no such file: {args.file}")
    lost = decompile(args.file, args.out)
    print(f"script: {args.out}")
    for item in lost:
        print(f"NOT REPRODUCED: {item}")


if __name__ == "__main__":
    main()
