"""Style tokens of any ODF file (odp, odt, ods): colours and font sizes actually used, fonts, and a suggested palette
that the kits' use_theme() loads from theme.json. The palette is a heuristic: check it against the renders.

    data = style_tokens(Package.open(path))   # {'palette': {...}, 'fonts': [...], 'used_fills': {...}, ...}
"""

import colorsys
import json
import re
from collections import Counter
from contextlib import suppress
from pathlib import Path

from odf_core import q, to_cm, xp

DEFAULTS = {"surface": "F4F7FA", "border": "C8CDD3", "text": "1F2A37", "muted": "8A94A6"}
HEX = re.compile(r"^#([0-9a-fA-F]{6})$")


def hsl(h):
    """(hue 0-360, saturation 0-1, lightness 0-1) of a 6-hex colour."""
    r, g, b = (int(h[i : i + 2], 16) / 255 for i in (0, 2, 4))
    hue, light, sat = colorsys.rgb_to_hls(r, g, b)
    return hue * 360, sat, light


def hue_gap(a, b):
    d = abs(hsl(a)[0] - hsl(b)[0])
    return min(d, 360 - d)


def suggest_palette(fills, lines, texts):
    """Map used colours to the kit roles; fall back to neutral defaults."""

    def first(counter, pred):
        return next((c for c, _ in counter.most_common() if pred(c)), None)

    primary = first(fills, lambda c: hsl(c)[2] < 0.35)
    secondary = first(fills, lambda c: c != primary and hsl(c)[1] > 0.35 and 0.3 < hsl(c)[2] < 0.75)
    accent = first(
        fills,
        lambda c: (
            c not in (primary, secondary) and hsl(c)[1] > 0.5 and (secondary is None or hue_gap(c, secondary) > 40)
        ),
    )
    palette = {
        "primary": primary,
        "secondary": secondary,
        "accent": accent,
        "surface": first(fills, lambda c: c != "FFFFFF" and hsl(c)[2] > 0.9),
        "border": first(lines, lambda c: hsl(c)[2] > 0.6),
        "text": first(texts, lambda c: hsl(c)[2] < 0.35),
        "muted": first(texts, lambda c: hsl(c)[1] < 0.2 and 0.4 < hsl(c)[2] < 0.75),
        "white": "FFFFFF",
    }
    return {k: v or DEFAULTS.get(k) for k, v in palette.items()}


def _colors(roots, attrs):
    c = Counter()
    for root in roots:
        for a in attrs:
            for v in xp(root, f"//@{a}"):
                if m := HEX.match(v):
                    c[m[1].upper()] += 1
    return c


def style_tokens(pkg):
    roots = [pkg.content, pkg.styles]
    fills = _colors(roots, ["draw:fill-color", "fo:background-color"])
    lines = _colors(roots, ["svg:stroke-color"])
    texts = _colors(roots, ["fo:color"])
    sizes = Counter()
    for root in roots:
        for v in xp(root, "//@fo:font-size"):
            m = re.fullmatch(r"([\d.]+)pt", v)
            if m:
                sizes[float(m[1])] += 1
    fonts = sorted(
        {*xp(pkg.styles, "//style:font-face/@style:name"), *xp(pkg.content, "//style:font-face/@style:name")}
    )
    return {
        "fonts": fonts,
        "palette": suggest_palette(fills, lines, texts),
        "used_fills": dict(fills.most_common(10)),
        "used_lines": dict(lines.most_common(6)),
        "used_text_colors": dict(texts.most_common(8)),
        "font_sizes_pt": dict(sorted(sizes.most_common(10))),
    }


def lengths_cm(node, *names):
    """Float cm of the named ODF length attributes of node (missing or unparsable ones are skipped)."""
    out = []
    for n in names:
        with suppress(ValueError, TypeError):
            out.append(to_cm(node.get(q(n))))
    return out


def load_palette(T, path):
    """Load the 'palette' of a theme.json into the kit's palette T (missing keys keep their defaults)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    T.update({k: v for k, v in data.get("palette", {}).items() if v})
    return T


def luminance(h):
    r, g, b = (int(h[i : i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def hexcolor(T, c):
    """'#RRGGBB' of a palette key or a hex string."""
    return "#" + T.get(c, c).lstrip("#").upper()


def ink(T, fill):
    """Readable text colour (a palette value) on a given fill."""
    return T["text"] if fill is None or luminance(T.get(fill, fill)) > 0.6 else T["white"]
