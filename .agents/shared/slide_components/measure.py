"""Text measurement in cm, without rendering: will a text fit its box, will a word be split?

PowerPoint and LibreOffice break a word that is wider than its box in the middle ("Développem-ent"): no hyphen,
just a broken word. These helpers estimate widths from Calibri advance widths (the Office default) so a layout can
pick a size that fits before the first render, and slide_lint can flag what will not.

shortcut: one font table (Calibri, ±8 % on other sans fonts); measure on the render when a fit is tight.
"""

import unicodedata

PT_CM = 2.54 / 72
LINE = 1.2  # single line spacing, in font sizes
BOLD = 1.05  # bold glyphs are about 5 % wider
SAFETY = 0.96  # fits() keeps 4 % spare width: estimates were within ±3 % of PowerPoint on a calibration deck

# Calibri advance widths in em.
_EM = (
    dict(
        zip(
            "abcdefghijklmnopqrstuvwxyz",
            (
                0.479,
                0.525,
                0.423,
                0.525,
                0.498,
                0.305,
                0.471,
                0.525,
                0.229,
                0.239,
                0.455,
                0.229,
                0.799,
                0.525,
                0.527,
                0.525,
                0.525,
                0.349,
                0.391,
                0.335,
                0.525,
                0.452,
                0.715,
                0.433,
                0.453,
                0.395,
            ),
            strict=True,
        )
    )
    | dict(
        zip(
            "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
            (
                0.579,
                0.544,
                0.533,
                0.615,
                0.488,
                0.459,
                0.631,
                0.623,
                0.252,
                0.319,
                0.520,
                0.420,
                0.855,
                0.646,
                0.662,
                0.517,
                0.673,
                0.543,
                0.459,
                0.487,
                0.642,
                0.567,
                0.890,
                0.519,
                0.487,
                0.468,
            ),
            strict=True,
        )
    )
    | {c: 0.507 for c in "0123456789"}
    | {
        " ": 0.226,
        "\u00a0": 0.226,
        "\u202f": 0.15,
        ".": 0.252,
        ",": 0.250,
        ":": 0.268,
        ";": 0.268,
        "'": 0.221,
        "’": 0.25,
        "-": 0.306,
        "–": 0.498,
        "—": 0.905,
        "(": 0.303,
        ")": 0.303,
        "/": 0.386,
        "«": 0.418,
        "»": 0.418,
        "!": 0.326,
        "?": 0.463,
        "%": 0.715,
        "+": 0.498,
        "=": 0.498,
        "·": 0.252,
        "•": 0.498,
        "→": 1.0,
        "€": 0.498,
        "&": 0.682,
        "*": 0.498,
        "#": 0.498,
        "_": 0.498,
        '"': 0.401,
        "[": 0.325,
        "]": 0.325,
        "<": 0.498,
        ">": 0.498,
    }
)


def char_em(ch):
    """Advance width of one character in em (accents ignored, unknown glyphs at a generous 0.55 em)."""
    if ch in _EM:
        return _EM[ch]
    base = unicodedata.normalize("NFD", ch)[0]
    return _EM.get(base, 0.62 if base.isupper() else 0.55)


def text_width(text, size, bold=False, font=None):
    """Width in cm of one line of text at size pt. A monospace font (name containing 'mono', 'consol' or 'courier')
    counts 0.6 em per character."""
    mono = font and any(m in font.lower() for m in ("mono", "consol", "courier"))
    em = 0.6 * len(text) if mono else sum(char_em(c) for c in text)
    return em * size * PT_CM * (BOLD if bold else 1)


def words(text):
    """Words as the renderer breaks them: on plain spaces only (no-break spaces keep 'MCP :' together)."""
    return [w for w in text.replace("\n", " ").split(" ") if w]


def wrap(text, size, width, bold=False, font=None):
    """(lines, widest word in cm) of text wrapped greedily into width cm. A word wider than width is split."""
    space = text_width(" ", size, bold, font)
    lines, cur, widest = 0, None, 0.0
    for para in text.split("\n"):
        lines += 1
        cur = 0.0
        for w in words(para):
            ww = text_width(w, size, bold, font)
            widest = max(widest, ww)
            if cur and cur + space + ww > width:
                lines += 1
                cur = 0.0
            if ww > width:  # the renderer cuts the word: it takes several lines on its own
                extra = int(ww // width)
                lines += extra
                ww -= extra * width
            cur = ww if not cur else cur + space + ww
    return lines, widest


def text_height(paras, width, space_after=2):
    """Height in cm of paragraphs [(text, size, bold[, font]), ...] wrapped into width cm."""
    h = 0.0
    for p in paras:
        text, size, bold = p[:3]
        n, _ = wrap(text, size, width, bold, p[3] if len(p) > 3 else None)
        h += n * size * LINE * PT_CM + space_after * PT_CM
    return h


def fits(paras, width, height, space_after=2):
    """True when the paragraphs fit width x height cm and no word is wider than the box (with SAFETY spare)."""
    width *= SAFETY
    for p in paras:
        text, size, bold = p[:3]
        if wrap(text, size, width, bold, p[3] if len(p) > 3 else None)[1] > width:
            return False
    return text_height(paras, width, space_after) <= height


def fit_size(text, width, height, max_size, min_size=7, bold=False, font=None, step=0.5):
    """Largest size in [min_size, max_size] (step pt) at which text fits width x height cm without splitting a word.
    Returns min_size when nothing fits: the caller should then widen the box or shorten the text."""
    size = max_size
    while size > min_size:
        if fits([(text, size, bold, font)], width, height):
            return size
        size -= step
    return min_size
