from . import component, example


@component
def flow(k, slide, x, y, w, h, steps, labels=(), size=13, body_size=10, gap=None):
    """Chain of steps left to right; each arrow carries the action that leads to the next step (labels: one per
    arrow, a verb: 'génère', 'déposer'). step: (title, body, fill) with body '' when the title says it all.
    One title size and one body size for all steps, the largest that fits every box. Returns the step rects."""
    n = len(steps)
    gap = gap or k.c(2.2 if labels else 0.8)
    sw = (w - gap * (n - 1)) / n
    iw = sw - k.c(0.3)
    ts = min(k.fit(t, iw, h * 0.45, size, 9, bold=True) for t, _, _ in steps)
    bs = min((k.fit(b, iw, h * 0.5, body_size, 7.5) for _, b, _ in steps if b), default=body_size)
    rects = []
    for i, (title, body, fill) in enumerate(steps):
        sx = x + i * (sw + gap)
        rows = [[(title, ts, True, None, "c")]] + ([[(body, bs, False, None, "c")]] if body else [])
        k.box(slide, sx, y, sw, h, rows, fill=fill, line=None, radius=0.08, ins=(k.c(0.15), 0, k.c(0.15), 0))
        rects.append((sx, y, sw, h))
        if i < n - 1:
            ax0, ax1, ay = sx + sw + k.c(0.05), sx + sw + gap - k.c(0.05), y + h / 2
            k.arrow(slide, ax0, ay, ax1, ay, color="primary", w=k.pt(2))
            if i < len(labels) and labels[i]:
                lw, lh = gap - k.c(0.1), k.c(1.2)
                ls = k.fit(labels[i], lw, lh, 10, 7.5)
                k.text(
                    slide, ax0, ay - lh - k.c(0.08), lw, lh, [[(labels[i], ls, False, k.hex("text"), "c")]], anchor="b"
                )
    return rects


@example("flow")
def _(C, s, x, y, w, h):
    C.flow(
        s,
        x,
        y + C.k.c(1.2),
        w,
        h * 0.45,
        [
            ("ia-for-test", "dépôt source", "primary"),
            ("just mistral build", "commande", "accent"),
            ("Agent Vibe", "artefact généré", "secondary"),
            ("Agent MOA prêt", "", "success"),
        ],
        labels=["lancer en local", "génère l'agent", "déposer l'artefact"],
    )
