from . import component, example


@component
def code_block(k, slide, x, y, w, h, lines, title=None, dark=True, size=11, font="Consolas", highlight=()):
    """Code or command lines in a monospace font: a dark panel for the new / target state, a light one (dark=False)
    for today. highlight: indices of lines drawn in the accent colour (what changes). title: a tab above the panel
    ('Aujourd'hui', 'Demain', a file name). Keep lines shorter than the panel: a wrapped code line misleads."""
    fill = "primary" if dark else "surface"
    base, acc = k.hex("white" if dark else "text"), k.hex("accent" if dark else "secondary")
    if title:
        tw = k.width(title, 9, True) + k.c(0.6)
        k.pill(slide, x, y - k.c(0.55), tw, k.c(0.5), title, fill=fill, line=None if dark else "border", size=9)
    paras = [[(ln or " ", size, False, acc if i in highlight else base, "l", font)] for i, ln in enumerate(lines)]
    k.box(
        slide,
        x,
        y,
        w,
        h,
        paras,
        fill=fill,
        line=None if dark else "border",
        radius=0.04,
        anchor="t",
        ins=(k.c(0.35), k.c(0.25), k.c(0.25), k.c(0.2)),
    )


@example("code_block")
def _(C, s, x, y, w, h):
    k = C.k
    cw = (w - k.c(1.4)) / 2
    C.code_block(
        s,
        x,
        y + k.c(0.6),
        cw,
        h * 0.6,
        ['SHEET("Signaux", 11)', "COLUMN(1, TRUE, Col_A())", "COLUMN(2, TRUE, Col_B())"],
        title="Aujourd'hui",
        dark=False,
    )
    k.arrow(s, x + cw + k.c(0.2), y + h * 0.4, x + cw + k.c(1.2), y + h * 0.4, color="primary", w=k.pt(2))
    C.code_block(
        s,
        x + cw + k.c(1.4),
        y + k.c(0.6),
        cw,
        h * 0.6,
        ['SHEET("Signaux", 11)', "FOR i = 1 TO n", "    COLUMN(i, TRUE, Col(i))", "END_FOR"],
        title="Demain",
        highlight=(1, 2, 3),
    )
