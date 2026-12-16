"""Graphical slide components that work on both formats: a card, a flow, workflow lanes, a legend, layers ...
Each one draws with the primitives that pptx_kit and odp_kit share (box, text, pill, circle, arrow, poly), so one
implementation serves .pptx and .odp.

Use from a build script (positions and sizes in the kit's own units, as everywhere else in the script):

    import pptx_kit                              # or odp_kit
    from slide_components import bind
    C = bind(pptx_kit)
    body = C.card(slide, x, y, w, h, "Title", ["First line", "Second line"], color="secondary")
    C.legend(slide, x, y, [("Done", "success", None), ("Later", None, "muted", "dash")])
    C.measure.fit_size("Développement", 2.0, 0.8, 12)   # text measurement, in cm and pt

One component per file, named after it: card() lives in card.py, flow() in flow.py. measure.py holds the text
measurement helpers; files starting with '_' are private helpers.

Add a component: create <name>.py here with a function `name(k, slide, ...)` decorated with @component and an
@example("name") that draws it in a given area. The gallery (`just gallery`) and the tests pick it up from the
registry; document it in slide-visual-design/references/components.md ("Adding a component" in that file).
"""

import functools
import importlib
import pkgutil
from types import SimpleNamespace

from . import measure

REGISTRY = {}  # name -> function(k, slide, ...)
EXAMPLES = {}  # name -> function(C, slide, x, y, w, h): draws the component in that area, for the gallery and tests


def component(fn):
    """Register fn as a component. First argument: the Kit wrapper (k), second: the slide."""
    name = fn.__name__
    if fn.__module__.rsplit(".", 1)[-1] != name:
        raise ValueError(f"one component per file: define {name}() in slide_components/{name}.py")
    if name in REGISTRY:
        raise ValueError(f"component {name!r} is defined twice")
    REGISTRY[name] = fn
    return fn


def example(name):
    """Register the example of component `name`: fn(C, slide, x, y, w, h) draws it inside that area."""

    def deco(fn):
        EXAMPLES[name] = fn
        return fn

    return deco


class Kit:
    """A kit module (pptx_kit or odp_kit) with the unit helpers components need. Every other attribute (box, text,
    pill, circle, arrow, poly, T, ink ...) is the kit's own."""

    def __init__(self, mod):
        self.mod = mod
        self.U = mod.cm(1)  # kit units per cm: 360000 EMU for pptx, 1.0 for odp

    def __getattr__(self, name):
        return getattr(self.mod, name)

    def c(self, v):
        """cm -> kit units."""
        return self.mod.cm(v)

    def tocm(self, v):
        """kit units -> cm (what measure.* expects)."""
        return v / self.U

    def hex(self, color):
        """Palette key or hex -> hex."""
        return self.mod.T.get(color, color)

    def tint(self, color, share):
        """color mixed with white (share of white 0..1): a pale zone or band in the same hue."""
        h = self.hex(color)
        return "".join(f"{round(c + (255 - c) * share):02X}" for c in (int(h[i : i + 2], 16) for i in (0, 2, 4)))

    def fit(self, text, w, h, max_size, min_size=7, bold=False, font=None):
        """Largest font size at which text fits w x h (kit units) without splitting a word."""
        return measure.fit_size(text, self.tocm(w), self.tocm(h), max_size, min_size, bold, font)

    def width(self, text, size, bold=False, font=None):
        """Width of one line of text, in kit units."""
        return self.c(measure.text_width(text, size, bold, font))

    def paras(self, items, size, color="text", bold=False, align="l"):
        """'text' or ['para', ...] -> paragraph specs, one paragraph per string; specs pass through unchanged.
        Run colours must be hex in pptx_kit: this resolves palette keys."""
        if isinstance(items, str):
            items = [items]
        if items and not isinstance(items[0], str):
            return items
        return [[(t, size, bold, self.hex(color), align)] for t in items]


def bind(kit):
    """Components bound to a kit module: C.card(slide, ...), C.flow(slide, ...); C.k is the Kit, C.measure the
    measurement helpers."""
    k = kit if isinstance(kit, Kit) else Kit(kit)
    ns = SimpleNamespace(**{name: functools.partial(fn, k) for name, fn in REGISTRY.items()})
    ns.k, ns.measure = k, measure
    return ns


for _m in pkgutil.iter_modules(__path__):
    if _m.name != "measure" and not _m.name.startswith("_"):
        importlib.import_module(f"{__name__}.{_m.name}")
