"""OpenDocument core shared by the odp / odt / ods skills: package I/O, XML namespaces, automatic styles, formulas.

An ODF file is a zip: `mimetype` (first entry, stored), `META-INF/manifest.xml`, `content.xml`, `styles.xml`,
`meta.xml`, optional `settings.xml`, `Pictures/*`, `Object N/` (charts). `Package` opens one (or makes a blank one),
exposes the XML parts as lxml trees and writes everything back; parts nobody touched are copied byte for byte.

    pkg = Package.new("presentation")        # or Package.open(path)
    style = pkg.auto_style("paragraph", {"text": {"fo:font-weight": "bold"}})
    pkg.save(path)
"""

import re
import weakref
import zipfile
from pathlib import Path
from typing import Any

from lxml import etree

NS = {
    "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
    "style": "urn:oasis:names:tc:opendocument:xmlns:style:1.0",
    "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
    "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
    "draw": "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0",
    "presentation": "urn:oasis:names:tc:opendocument:xmlns:presentation:1.0",
    "fo": "urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0",
    "svg": "urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0",
    "xlink": "http://www.w3.org/1999/xlink",
    "dc": "http://purl.org/dc/elements/1.1/",
    "meta": "urn:oasis:names:tc:opendocument:xmlns:meta:1.0",
    "number": "urn:oasis:names:tc:opendocument:xmlns:datastyle:1.0",
    "chart": "urn:oasis:names:tc:opendocument:xmlns:chart:1.0",
    "manifest": "urn:oasis:names:tc:opendocument:xmlns:manifest:1.0",
    "config": "urn:oasis:names:tc:opendocument:xmlns:config:1.0",
    "of": "urn:oasis:names:tc:opendocument:xmlns:of:1.2",
    "script": "urn:oasis:names:tc:opendocument:xmlns:script:1.0",
    "loext": "urn:org:documentfoundation:names:experimental:office:xmlns:loext:1.0",
    "calcext": "urn:org:documentfoundation:names:experimental:calc:xmlns:calcext:1.0",
}

MIME = {
    "presentation": "application/vnd.oasis.opendocument.presentation",
    "text": "application/vnd.oasis.opendocument.text",
    "spreadsheet": "application/vnd.oasis.opendocument.spreadsheet",
}
TEMPLATE_MIME = {k: v + "-template" for k, v in MIME.items()}
KIND_OF_MIME = {v: k for table in (MIME, TEMPLATE_MIME) for k, v in table.items()}
_OWNERS: weakref.WeakValueDictionary[int, Package] = weakref.WeakValueDictionary()  # id(root) -> Package


def pkg_of(node):
    """The Package an element of a parsed part belongs to. The registry is weak: an element only finds its package
    while the Book / Deck / Doc that opened it is still referenced."""
    try:
        return _OWNERS[id(node.getroottree().getroot())]
    except KeyError:
        raise RuntimeError("this element's document is gone: keep the Book / Deck / Doc object alive") from None


def q(name):
    """'draw:frame' -> '{ns}frame' (Clark name)."""
    prefix, local = name.split(":")
    return f"{{{NS[prefix]}}}{local}"


def sub(parent, name, attrs=None, text=None):
    """SubElement with ODF-prefixed name and attributes."""
    node = etree.SubElement(parent, q(name))
    for k, v in (attrs or {}).items():
        node.set(q(k), str(v))
    node.text = text
    return node


def docstring_text(text):
    """text escaped for a generated \"\"\"docstring\"\"\": file names and document text must not close it."""
    return text.replace("\\", "\\\\").replace('"', '\\"')


def get(node, name, default=None) -> Any:
    return node.get(q(name), default)


def xp(node, path) -> Any:
    """XPath with the ODF prefixes bound."""
    return node.xpath(path, namespaces=NS)


def to_cm(text):
    """ODF length ('2.5cm', '1in', '72pt', '10mm', '12px') -> float cm. Raises ValueError on anything else."""
    m = re.fullmatch(r"\s*(-?[\d.]+)\s*(cm|mm|in|pt|pc|px)\s*", text or "")
    if not m:
        raise ValueError(f"not an ODF length: {text!r}")
    n, unit = float(m[1]), m[2]
    return n * {"cm": 1, "mm": 0.1, "in": 2.54, "pt": 2.54 / 72, "pc": 2.54 / 6, "px": 2.54 / 96}[unit]


# --- package -----------------------------------------------------------------------------------


class Package:
    """An ODF zip held in memory: XML parts parsed on demand, the rest kept as bytes."""

    def __init__(self, parts, order):
        self._raw = parts  # name -> bytes, for parts not parsed
        self._order = order  # original member order
        self._xml = {}  # name -> lxml root, for parsed parts
        self.added = set()  # names created by this session (go into the manifest)

    # construction
    @classmethod
    def open(cls, path):
        with zipfile.ZipFile(path) as z:
            names = [i.filename for i in z.infolist() if not i.is_dir()]
            pkg = cls({n: z.read(n) for n in names}, names)
        if "mimetype" not in pkg._raw:
            raise ValueError(f"{path}: not an OpenDocument file (no mimetype entry)")
        if pkg.mimetype not in KIND_OF_MIME:
            raise ValueError(f"{path}: unsupported mimetype {pkg.mimetype}")
        return pkg

    @classmethod
    def new(cls, kind, template=False):
        """Blank package for 'presentation', 'text' or 'spreadsheet'."""
        mime = (TEMPLATE_MIME if template else MIME)[kind]
        pkg = cls({"mimetype": mime.encode()}, ["mimetype"])
        decl = " ".join(f'xmlns:{p}="{u}"' for p, u in NS.items() if p != "manifest")
        body = {"presentation": "presentation", "text": "text", "spreadsheet": "spreadsheet"}[kind]
        pkg.put_xml(
            "content.xml",
            etree.fromstring(
                f'<office:document-content {decl} office:version="1.3"><office:scripts/>'
                "<office:font-face-decls/><office:automatic-styles/>"
                f"<office:body><office:{body}/></office:body></office:document-content>"
            ),
        )
        pkg.put_xml(
            "styles.xml",
            etree.fromstring(
                f'<office:document-styles {decl} office:version="1.3"><office:font-face-decls/>'
                "<office:styles/><office:automatic-styles/><office:master-styles/></office:document-styles>"
            ),
        )
        pkg.put_xml(
            "meta.xml",
            etree.fromstring(
                f'<office:document-meta {decl} office:version="1.3"><office:meta>'
                "<meta:generator>workspace-agentic-tools</meta:generator></office:meta></office:document-meta>"
            ),
        )
        man = etree.fromstring(
            f'<manifest:manifest xmlns:manifest="{NS["manifest"]}" manifest:version="1.3">'
            f'<manifest:file-entry manifest:full-path="/" manifest:version="1.3" manifest:media-type="{mime}"/>'
            "</manifest:manifest>"
        )
        pkg.put_xml("META-INF/manifest.xml", man)
        return pkg

    # properties
    @property
    def mimetype(self):
        return self._raw["mimetype"].decode().strip()

    def set_mimetype(self, mime):
        """Change the document type (a template becomes a plain document)."""
        self._raw["mimetype"] = mime.encode()
        man = self.xml("META-INF/manifest.xml")
        for e in xp(man, 'manifest:file-entry[@manifest:full-path="/"]'):
            e.set(q("manifest:media-type"), mime)

    @property
    def kind(self):
        return KIND_OF_MIME[self.mimetype]

    @property
    def is_template(self):
        return self.mimetype in TEMPLATE_MIME.values()

    @property
    def content(self):
        return self.xml("content.xml")

    @property
    def styles(self):
        return self.xml("styles.xml")

    @property
    def body(self):
        """The office:presentation / office:text / office:spreadsheet element of content.xml."""
        return xp(self.content, "office:body/*")[0]

    @property
    def auto_styles(self):
        return xp(self.content, "office:automatic-styles")[0]

    # parts
    def names(self):
        return list(dict.fromkeys([*self._order, *self._raw, *self._xml]))

    def has(self, name):
        return name in self._raw or name in self._xml

    def xml(self, name):
        """Parsed root of an XML part (created lazily from the raw bytes; modifications are saved)."""
        if name not in self._xml:
            self._xml[name] = etree.fromstring(self._raw.pop(name))
            _OWNERS[id(self._xml[name])] = self
        return self._xml[name]

    def put_xml(self, name, root):
        self._raw.pop(name, None)
        self._xml[name] = root
        _OWNERS[id(root)] = self
        if name not in self._order:
            self._order.append(name)
            self.added.add(name)

    def drop(self, name):
        """Remove a part (and its manifest entry)."""
        self._raw.pop(name, None)
        self._xml.pop(name, None)
        if name in self._order:
            self._order.remove(name)
        man = self.xml("META-INF/manifest.xml")
        for e in xp(man, f'manifest:file-entry[@manifest:full-path="{name}"]'):
            man.remove(e)

    def read(self, name):
        return etree.tostring(self._xml[name]) if name in self._xml else self._raw[name]

    def put(self, name, data, media_type=""):
        """Add or replace a binary part (image, embedded object) and register it in the manifest."""
        self._raw[name] = data
        if name not in self._order:
            self._order.append(name)
        self.add_manifest(name, media_type)

    def add_manifest(self, path, media_type=""):
        man = self.xml("META-INF/manifest.xml")
        if not xp(man, f'manifest:file-entry[@manifest:full-path="{path}"]'):
            sub(man, "manifest:file-entry", {"manifest:full-path": path, "manifest:media-type": media_type})

    def add_picture(self, data, ext):
        """Store image bytes under Pictures/ and return the href for draw:image."""
        ext = ext.lstrip(".").lower()
        n = 1 + sum(1 for x in self.names() if x.startswith("Pictures/"))
        name = f"Pictures/img{n:03d}.{ext}"
        self.put(
            name,
            data,
            {
                "png": "image/png",
                "jpg": "image/jpeg",
                "jpeg": "image/jpeg",
                "svg": "image/svg+xml",
                "gif": "image/gif",
            }.get(ext, ""),
        )
        return name

    # styles
    def auto_style(self, family, props=None, *, parent=None, in_styles=False, prefix=None, attrs=None):
        """Reusable automatic style. props: {'text': {'fo:font-size': '12pt'}, 'paragraph': {...}, ...} become
        style:<kind>-properties children. Same arguments return the same style name. in_styles=True puts it in
        styles.xml (needed for master pages and headers). Returns the style:name."""
        root = self.styles if in_styles else self.content
        holder = xp(root, "office:automatic-styles")[0]
        key = repr(
            (
                family,
                parent,
                sorted((attrs or {}).items()),
                sorted((k, sorted(v.items())) for k, v in (props or {}).items()),
            )
        )
        cache = self.__dict__.setdefault("_style_cache", {})
        if (hit := cache.get((in_styles, key))) is not None:
            return hit
        pre = prefix or {
            "paragraph": "P",
            "text": "T",
            "table": "Tbl",
            "table-cell": "C",
            "table-column": "Col",
            "table-row": "Row",
            "graphic": "gr",
            "presentation": "pr",
            "drawing-page": "dp",
            "chart": "ch",
        }.get(family, "S")
        # names in use are read once; the counter per prefix then only moves forward
        taken = self.__dict__.get("_taken")
        if taken is None:
            taken = self._taken = set(xp(self.content, "//style:style/@style:name")) | set(
                xp(self.styles, "//style:style/@style:name")
            )
        counters = self.__dict__.setdefault("_counters", {})
        n = counters.get(pre, 0) + 1
        while f"{pre}{n}" in taken:
            n += 1
        counters[pre] = n
        name = f"{pre}{n}"
        taken.add(name)
        st = sub(
            holder,
            "style:style",
            {
                "style:name": name,
                "style:family": family,
                **({"style:parent-style-name": parent} if parent else {}),
                **(attrs or {}),
            },
        )
        for kind, kv in (props or {}).items():
            sub(st, f"style:{kind}-properties", kv)
        cache[(in_styles, key)] = name
        return name

    # output
    def save(self, path):
        self.xml("META-INF/manifest.xml")
        for n in self.added:
            if n not in ("mimetype", "META-INF/manifest.xml"):
                self.add_manifest(n, "text/xml")
        mimetype = self.mimetype.encode()
        tmp = Path(f"{path}.tmp")
        with zipfile.ZipFile(tmp, "w") as z:
            z.writestr(zipfile.ZipInfo("mimetype"), mimetype, compress_type=zipfile.ZIP_STORED)
            for name in self.names():
                if name == "mimetype":
                    continue
                data = (
                    etree.tostring(self._xml[name], xml_declaration=True, encoding="UTF-8")
                    if name in self._xml
                    else self._raw[name]
                )
                z.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)
        tmp.replace(path)


# --- formulas -----------------------------------------------------------------------------------

_REF = re.compile(
    r"(?<![\w.$'])((?:'[^']+'|[A-Za-z_][\w.]*)!)?(\$?[A-Z]{1,3}\$?\d+)(?::(\$?[A-Z]{1,3}\$?\d+))?(?![\w(])"
)
_STR = re.compile(r'("[^"]*")')


def a1_to_odf(formula):
    """'=SUM(A1:B2, Sheet2!C3)' -> 'of:=SUM([.A1:.B2];[Sheet2.C3])'. Strings in double quotes are kept."""
    if not formula.startswith("="):
        raise ValueError(f"formula must start with '=': {formula!r}")

    def ref(m):
        sheet, a, b = m.groups()
        s = sheet[:-1] if sheet else ""
        if s and " " in s and not s.startswith("'"):
            s = f"'{s}'"
        return f"[{s}.{a}{':.' + b if b else ''}]"

    parts = _STR.split(formula[1:])
    out = [p if i % 2 else _REF.sub(ref, p).replace(",", ";") for i, p in enumerate(parts)]
    return "of:=" + "".join(out)


_ODFREF = re.compile(r"\[(\$?(?:'[^']+'|[^.\]]*))\.(\$?[A-Z]{1,3}\$?\d+)(?::\.(\$?[A-Z]{1,3}\$?\d+))?\]")


def odf_to_a1(formula):
    """'of:=SUM([.A1:.B2];[Sheet2.C3])' -> '=SUM(A1:B2,Sheet2!C3)'."""
    body = formula.removeprefix("of:").removeprefix("=")

    def ref(m):
        sheet, a, b = m.groups()
        sheet = sheet.lstrip("$")
        return f"{sheet + '!' if sheet else ''}{a}{':' + b if b else ''}"

    parts = _STR.split(body)
    return "=" + "".join(p if i % 2 else _ODFREF.sub(ref, p).replace(";", ",") for i, p in enumerate(parts))


def col_letter(n):
    """1 -> 'A', 27 -> 'AA'."""
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def col_index(letters):
    """'A' -> 1, 'AA' -> 27."""
    n = 0
    for ch in letters.upper():
        n = n * 26 + ord(ch) - 64
    return n


# --- shared helpers of the kits ------------------------------------------------------------------


def prefixed(clark):
    """'{uri}local' -> 'prefix:local' for the ODF namespaces."""
    uri, local = clark[1:].split("}")
    return f"{next(p for p, u in NS.items() if u == uri)}:{local}"


def fill_text(parent, text):
    """Append text to a text:p / text:span, turning newlines, tabs and runs of spaces into ODF markup."""
    last = None
    for i, line in enumerate(text.split("\n")):
        if i:
            last = sub(parent, "text:line-break")
        for tok in re.split(r"( {2,}|\t)", line):
            if not tok:
                continue
            if tok == "\t":
                last = sub(parent, "text:tab")
            elif tok.strip(" ") == "" and len(tok) > 1:
                last = sub(parent, "text:s", {"text:c": len(tok)})
            elif last is None:
                parent.text = (parent.text or "") + tok
            else:
                last.tail = (last.tail or "") + tok


def style_props(pkg, name, kind):
    """Merged attributes (local names) of a style's <kind>-properties along its parent chain (child wins)."""
    chain = []
    while name:
        hit = xp(pkg.content, f'//style:style[@style:name="{name}"]') or xp(
            pkg.styles, f'//style:style[@style:name="{name}"]'
        )
        if not hit:
            break
        chain.append(hit[0])
        name = get(hit[0], "style:parent-style-name")
    out = {}
    for st in reversed(chain):
        for props in xp(st, f"style:{kind}-properties"):
            out.update({k.split("}")[1]: v for k, v in props.attrib.items()})
    return out
