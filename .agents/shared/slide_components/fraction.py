from . import component, example, measure


@component
def fraction(k, slide, x, y, w, num, den, lhs=None, size=12, color="text"):
    """A formula drawn as a fraction: optional 'lhs =' on the left, numerator over a rule over the denominator.
    Reads at a glance where 'a / b' in a sentence does not. Returns the height used."""
    col = k.hex(color)
    lh = k.c(size * 1.3 * measure.PT_CM)
    lw = 0
    if lhs:
        t = f"{lhs} ="
        lw = k.width(t, size, True) + k.c(0.3)
        k.text(slide, x, y, lw, 2 * lh + k.c(0.1), [[(t, size, True, col)]], anchor="ctr")
    fw = w - lw
    k.text(slide, x + lw, y, fw, lh, [[(num, size, True, col, "c")]], anchor="b")
    k.arrow(slide, x + lw, y + lh + k.c(0.05), x + w, y + lh + k.c(0.05), color=color, w=k.pt(1.25), head=False)
    k.text(slide, x + lw, y + lh + k.c(0.1), fw, lh, [[(den, size, True, col, "c")]])
    return 2 * lh + k.c(0.1)


@example("fraction")
def _(C, s, x, y, w, h):
    k = C.k
    k.box(s, x, y, w * 0.55, k.c(1.9), fill=k.tint("accent", 0.7), line="accent", radius=0.06)
    C.fraction(s, x + k.c(0.3), y + k.c(0.25), w * 0.55 - k.c(0.6), "T sans − T avec", "T sans", lhs="Gain")
