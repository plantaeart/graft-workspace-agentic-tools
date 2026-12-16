from . import component, example


def _num(v):
    return f"{v:g}".replace(".", ",")  # French decimal comma; pass fmt= for another convention


@component
def stacked_bar(k, slide, x, y, w, h, segments, max_value, size=11, fmt=_num):
    """Horizontal stacked bar on a shared scale: max_value fills w, so give every bar of a comparison the same
    max_value. segment: (value, color). A value goes inside its segment when it fits, else right after the bar in
    the segment's colour (a thin segment stays readable). Drawn shapes, so the figures are not editable as a chart:
    use kit.bar_chart for data the audience may reuse. Returns the x of the bar end."""
    sx, outside = x, []
    for value, color in segments:
        sw = w * value / max_value
        k.box(slide, sx, y, sw, h, fill=color, line=None, shape="rect")
        lab = fmt(value)
        if k.width(lab, size, True) + k.c(0.2) <= sw:
            k.text(slide, sx, y, sw, h, [[(lab, size, True, k.ink(k.hex(color)), "c")]], anchor="ctr")
        else:
            outside.append((lab, color))
        sx += sw
    ox = sx + k.c(0.15)
    for lab, color in outside:
        lw = k.width(lab, size, True) + k.c(0.1)
        k.text(slide, ox, y, lw, h, [[(lab, size, True, k.hex(color))]], anchor="ctr")
        ox += lw + k.c(0.2)
    return sx


@example("stacked_bar")
def _(C, s, x, y, w, h):
    k = C.k
    lw = k.c(3.2)
    for i, (label, segs) in enumerate(
        [
            ("Sans agent", [(4.3, "accent"), (2.3, "secondary"), (1.2, "success")]),
            ("Avec l'agent", [(2.8, "accent"), (1.6, "secondary"), (0.2, "success")]),
        ]
    ):
        by = y + k.c(0.4) + i * k.c(1.2)
        k.text(s, x, by, lw - k.c(0.2), k.c(0.8), [[(label, 12, True, k.hex("text"), "r")]], anchor="ctr")
        C.stacked_bar(s, x + lw, by, w * 0.6, k.c(0.8), segs, 8)
