from . import component, example


@component
def padlock(k, slide, cx, cy, d, fill="warning", ink="primary"):
    """Closed padlock on a disc, centred on (cx, cy): a prerequisite not available yet (a connector, an access, a
    licence). Drawn with shapes (shackle, body, keyhole), so it recolours with the palette and needs no icon file."""
    u = k.tocm(d)  # drawn for a 1 cm disc, scaled

    def s(v):
        return k.c(v * u)

    k.circle(slide, cx, cy, d, fill=fill)
    k.box(slide, cx - s(0.17), cy - s(0.42), s(0.34), s(0.46), fill=fill, line=ink, line_w=k.pt(2.25 * u), radius=0.5)
    k.box(slide, cx - s(0.28), cy - s(0.08), s(0.56), s(0.42), fill=ink, line=None, radius=0.15)
    k.circle(slide, cx, cy + s(0.13), s(0.1), fill=fill)


@example("padlock")
def _(C, s, x, y, w, h):
    k = C.k
    for i, (name, why) in enumerate(
        [
            ("Connecteur Atlassian", "Lire et écrire Jira et Confluence"),
            ("Outil de questions", "Interviewer la MOA pas à pas"),
        ]
    ):
        by = y + i * k.c(2.0)
        k.box(
            s,
            x,
            by,
            w * 0.5,
            k.c(1.6),
            [[(name, 12, True, k.hex("text"))], [(why, 10, False, k.hex("text"))]],
            fill="white",
            line="warning",
            ins=(k.c(1.6), 0, k.c(0.2), 0),
        )
        C.padlock(s, x + k.c(0.8), by + k.c(0.8), k.c(1.0))
