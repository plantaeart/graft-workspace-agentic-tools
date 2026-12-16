from . import component, example


@component
def card(k, slide, x, y, w, h, title, body=(), color="primary", tag=None, size=12, body_size=11, header_h=None):
    """Card with a header band flush with its edges: title (and an optional tag pill) on the colour, body below.
    Square corners on purpose: a rounded outline leaves the header corners sticking out. body: 'text', a list of
    paragraphs or paragraph specs; or leave it empty and draw inside the returned body area (x, y, w, h)."""
    hh = header_h or k.c(max(0.9, size * 0.075))
    pad = k.c(0.3)
    tw = k.width(tag, 9, True) + k.c(0.6) if tag else 0
    k.box(slide, x, y, w, h, fill="white", line=None, shape="rect")
    k.box(
        slide,
        x,
        y,
        w,
        hh,
        [[(title, size, True, None)]],
        fill=color,
        line=None,
        shape="rect",
        ins=(pad, 0, pad + tw, 0),
    )
    if tag:
        k.pill(
            slide, x + w - tw - k.c(0.2), y + (hh - k.c(0.5)) / 2, tw, k.c(0.5), tag, fill="accent", line=None, size=9
        )
    k.box(slide, x, y, w, h, fill=None, line=color, line_w=k.pt(1.25), shape="rect")  # outline drawn over the header
    bx, by, bw, bh = x, y + hh, w, h - hh
    if body:
        k.text(slide, bx + pad, by + k.c(0.2), bw - 2 * pad, bh - k.c(0.3), k.paras(body, body_size))
    return bx, by, bw, bh


@example("card")
def _(C, s, x, y, w, h):
    g = C.k.c(0.6)
    cw = (w - g) / 2
    C.card(
        s,
        x,
        y,
        cw,
        h * 0.75,
        "KPI 1 · Temps par livrable",
        ["Temps effectif, de la prise en charge à la validation.", "Temps d'attente exclus."],
        color="secondary",
        tag="gain de temps",
    )
    C.card(
        s, x + cw + g, y, cw, h * 0.75, "KPI 2 · Premier passage", "Livrables acceptés sans reprise.", color="success"
    )
