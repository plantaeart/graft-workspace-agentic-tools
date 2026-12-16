from . import component, example

KINDS = {  # fill, line, bold label
    "agent": ("primary", "accent", True),
    "plain": ("surface", "border", False),
    "later": ("white", "muted", False),
}


@component
def lanes(k, slide, x, y, w, rows, card_h=None, gap=None, title_size=12, cap_fill="success"):
    """Workflow lanes: one row of step cards per workflow, columns aligned across rows so the same step sits in the
    same column; None leaves a column empty (the arrow jumps it). step: (label, kind[, cap]) with kind 'agent'
    (dark card, accent border) | 'plain' (no agent) | 'later' (dashed). cap: what the tool does at that step, as a
    band inside the card, not as a second row of pills. One label size per kind, the largest at which every label
    fits its card without splitting a word. Rows are separated by a dashed rule; add a legend() under them.
    Returns the y under the last row."""
    ncol = max(len(steps) for _, steps in rows)
    gap = gap or k.c(0.25)
    cw = (w - gap * (ncol - 1)) / ncol
    ch, caph, th = card_h or k.c(2.1), k.c(0.7), k.c(0.6)
    pitch = th + ch + k.c(0.55)
    cards = [st for _, steps in rows for st in steps if st]

    def label_h(st):
        return ch - caph - k.c(0.3) if len(st) > 2 and st[2] else ch - k.c(0.15)

    sizes = {
        kind: min(
            (k.fit(st[0], cw - k.c(0.1), label_h(st), 10, 7, bold=b) for st in cards if st[1] == kind), default=10
        )
        for kind, (_, _, b) in KINDS.items()
    }
    caps = [st[2] for st in cards if len(st) > 2 and st[2]]
    cap_size = min((k.fit(c, cw - k.c(0.35), caph, 9, 7, bold=True) for c in caps), default=9)
    for r, (title, steps) in enumerate(rows):
        ry = y + r * pitch
        if r:
            k.arrow(slide, x, ry - k.c(0.25), x + w, ry - k.c(0.25), color="border", w=k.pt(1), dash=True, head=False)
        k.text(slide, x, ry, w, th, [[(title, title_size, True, k.hex("secondary"))]], anchor="ctr")
        cy, prev = ry + th, None
        for i, st in enumerate(steps):
            if st is None:
                continue
            label, kind = st[:2]
            cap = st[2] if len(st) > 2 else None
            fill, line, bold = KINDS[kind]
            cx = x + i * (cw + gap)
            k.box(
                slide,
                cx,
                cy,
                cw,
                ch,
                [[(label, sizes[kind], bold, None, "c")]],
                fill=fill,
                line=line,
                line_w=k.pt(2.25 if kind == "agent" else 1),
                dash=kind == "later",
                radius=0.1,
                anchor="t" if cap else "ctr",
                ins=(k.c(0.05), k.c(0.1), k.c(0.05), 0),
            )
            if cap:
                k.box(
                    slide,
                    cx + k.c(0.1),
                    cy + ch - caph - k.c(0.1),
                    cw - k.c(0.2),
                    caph,
                    [[(cap, cap_size, True, None, "c")]],
                    fill=cap_fill,
                    line=None,
                    radius=0.3,
                    ins=(k.c(0.05), 0, k.c(0.05), 0),
                )
            if prev is not None:
                k.arrow(slide, prev, cy + ch / 2, cx - k.c(0.02), cy + ch / 2, color="muted", w=k.pt(1))
            prev = cx + cw + k.c(0.02)
    return y + len(rows) * pitch - k.c(0.55)


@example("lanes")
def _(C, s, x, y, w, h):
    end = C.lanes(
        s,
        x,
        y,
        w,
        [
            (
                "DSC · Demande sans cadrage",
                [
                    ("Demande client", "agent", "Audit"),
                    None,
                    ("Epic de la demande", "plain"),
                    ("Création des US", "agent", "Spec → US"),
                    ("Développement", "plain"),
                    ("Relance des tests", "later"),
                ],
            ),
            (
                "RUN · Spec mise à jour",
                [
                    ("Ticket reçu", "plain"),
                    ("Mise à jour de la spec", "agent", "US → Spec"),
                    ("Relecture MOA", "plain"),
                ],
            ),
        ],
        card_h=C.k.c(1.9),
    )
    C.legend(
        s,
        x,
        end + C.k.c(0.2),
        [("Couvert par le POC", "success", None, "pill"), ("Étape avec agent", "primary", "accent")],
    )
