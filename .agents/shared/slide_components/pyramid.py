from . import component, example


@component
def pyramid(k, slide, x, y, w, h, levels, notes=(), note_w=None, size=13):
    """Pyramid of levels, top (narrow: the goal, the few) to bottom (wide: the foundation, the many).
    levels: (label, color), top first. notes: (title, body) per level, written on the right with a thin leader line
    from the level, so the explanation sits beside its level instead of in a separate list. Returns level rects."""
    n = len(levels)
    nw = (note_w or w * 0.45) if notes else 0
    pw = w - nw - (k.c(0.6) if notes else 0)
    gap = k.c(0.12)
    lh = (h - gap * (n - 1)) / n
    cx = x + pw / 2
    ls = min(
        k.fit(lab, pw * (0.22 + 0.78 * i / n) * 0.8 + k.c(0.4), lh, size, 8, bold=True)
        for i, (lab, _) in enumerate(levels)
    )
    rects = []
    for i, (label, color) in enumerate(levels):
        ty = y + i * (lh + gap)
        top, bot = pw * (0.22 + 0.78 * i / n), pw * (0.22 + 0.78 * (i + 1) / n)
        k.poly(
            slide,
            [(cx - top / 2, ty), (cx + top / 2, ty), (cx + bot / 2, ty + lh), (cx - bot / 2, ty + lh)],
            fill=color,
            line=None,
        )
        k.text(slide, cx - top / 2, ty, top, lh, [[(label, ls, True, k.ink(k.hex(color)), "c")]], anchor="ctr")
        rects.append((cx - bot / 2, ty, bot, lh))
        if i < len(notes) and notes[i]:
            title, body = notes[i]
            nx, my = x + w - nw, ty + lh / 2
            k.arrow(
                slide, cx + (top + bot) / 4 + k.c(0.1), my, nx - k.c(0.15), my, color="border", w=k.pt(1), head=False
            )
            k.text(
                slide,
                nx,
                ty,
                nw,
                lh,
                [[(title, 12, True, k.hex("primary"))], [(body, 10, False, k.hex("text"))]],
                anchor="ctr",
            )
    return rects


@example("pyramid")
def _(C, s, x, y, w, h):
    C.pyramid(
        s,
        x,
        y,
        w,
        h,
        [
            ("Recette", "accent"),
            ("Tests fonctionnels", "secondary"),
            ("Tests unitaires", "secondary"),
            ("Qualité de code", "primary"),
        ],
        notes=[
            ("Recette outillée", "L'utilisateur rejoue les scénarios"),
            ("Robot Framework", "De bout en bout"),
            ("Tests unitaires", "Toutes les primitives"),
            ("Sonar", "Découper les fonctions complexes"),
        ],
    )
