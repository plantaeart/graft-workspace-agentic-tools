from . import component, example


@component
def kpi_tile(k, slide, x, y, w, h, value, label, sub=None, color="primary"):
    """Key figure: a big value, its label, an optional detail or source line, accent bar on the left. The value size
    is fitted to the tile so a long value ('-25 à -40 %') never wraps. 3-4 tiles in a row, one message each."""
    bar, pad = k.c(0.22), k.c(0.35)
    k.box(slide, x, y, w, h, fill="white", line="border", shape="rect")
    k.box(slide, x, y, bar, h, fill=color, line=None, shape="rect")
    iw, vh = w - bar - 2 * pad, h * 0.5
    vs = k.fit(value, iw, vh, 40, 14, bold=True)
    k.text(slide, x + bar + pad, y + k.c(0.1), iw, vh, [[(value, vs, True, k.hex(color))]], anchor="b")
    rows = [[(label, 12, True, k.hex("text"))]] + ([[(sub, 10, False, k.hex("muted"))]] if sub else [])
    k.text(slide, x + bar + pad, y + vh + k.c(0.2), iw, h - vh - k.c(0.3), rows)


@example("kpi_tile")
def _(C, s, x, y, w, h):
    g = C.k.c(0.4)
    tw = (w - 2 * g) / 3
    tiles = [
        ("−40 %", "temps de rédaction", "hypothèse", "success"),
        ("34", "skills", None, "primary"),
        ("> 85 %", "acceptés au 1er passage", "cible", "secondary"),
    ]
    for i, (v, lab, sub, col) in enumerate(tiles):
        C.kpi_tile(s, x + i * (tw + g), y, tw, h * 0.6, v, lab, sub, color=col)
