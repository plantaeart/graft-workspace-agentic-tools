from . import component, example


@component
def legend(k, slide, x, y, items, size=9, sample=(0.9, 0.45), gap=0.6, color="muted"):
    """One-line legend: a sample of each visual code, then its meaning. item: (label, fill, line[, style]) with style
    'dash' (dashed outline) or 'pill' (rounded label); fill/line are palette keys, hex or None. Draw every sample
    exactly like the slide draws that code; a coloured word alone ('Vert : ...') is ambiguous. Place it where the
    eye ends (bottom, or top right), on one line. Returns the x after the last item."""
    sw, sh = k.c(sample[0]), k.c(sample[1])
    for item in items:
        label, fill, line = item[:3]
        style = item[3] if len(item) > 3 else None
        if style == "pill":
            k.pill(slide, x, y, sw, sh, "", fill=fill, line=line)
        else:
            k.box(slide, x, y, sw, sh, fill=fill, line=line, dash=style == "dash", radius=0.15, line_w=k.pt(1.25))
        lw = k.width(label, size) * 1.15 + k.c(0.15)  # LibreOffice substitutes Calibri with a wider font
        k.text(slide, x + sw + k.c(0.15), y, lw, sh, [[(label, size, False, k.hex(color))]], anchor="ctr")
        x += sw + k.c(0.15) + lw + k.c(gap)
    return x - k.c(gap)


@example("legend")
def _(C, s, x, y, w, h):
    C.legend(
        s,
        x,
        y + h / 2,
        [
            ("Couvert par le POC", "success", None, "pill"),
            ("Étape avec agent", "primary", "accent"),
            ("Étape sans agent", "surface", "border"),
            ("Plus tard", "white", "muted", "dash"),
        ],
    )
