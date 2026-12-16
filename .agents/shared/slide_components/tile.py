from . import component, example, measure


@component
def tile(k, slide, x, y, w, h, n, title, caption=None, color="secondary", size=13):
    """Numbered tile of a grid where each idea gets its own small drawing: number disc + title on top, one-line
    caption at the bottom, outline in the tile's colour. Returns the free area (x, y, w, h) between them: draw the
    mini-diagram there (boxes, arrows, pills; 3-6 elements, labels of 1-2 words)."""
    pad, d = k.c(0.25), k.c(0.75)
    k.box(slide, x, y, w, h, fill="white", line=color, line_w=k.pt(1.5), radius=0.05)
    k.circle(slide, x + pad + d / 2, y + pad + d / 2, d, str(n), fill=color, size=12)
    k.text(slide, x + 2 * pad + d, y + pad, w - 3 * pad - d, d, [[(title, size, True, k.hex("text"))]], anchor="ctr")
    ch = 0
    if caption:
        ch = k.c(measure.text_height([(caption, 10, False)], k.tocm(w - 2 * pad)) + 0.1)
        k.text(slide, x + pad, y + h - pad - ch, w - 2 * pad, ch, [[(caption, 10, False, k.hex("text"))]], anchor="b")
    top = y + 2 * pad + d
    return x + pad, top, w - 2 * pad, y + h - pad - ch - k.c(0.1) - top


@example("tile")
def _(C, s, x, y, w, h):
    k = C.k
    g = k.c(0.4)
    tw = (w - g) / 2
    ax, ay, aw, ah = C.tile(s, x, y, tw, h * 0.8, 1, "Une interface", "Tout se met à jour depuis un seul endroit")
    k.box(
        s,
        ax,
        ay + ah / 2 - k.c(0.45),
        aw * 0.3,
        k.c(0.9),
        [[("Interface", 10, True, None, "c")]],
        fill="primary",
        line=None,
    )
    for i, (name, col) in enumerate([("Confluence", "secondary"), ("Jira", "secondary"), ("Xray", "success")]):
        ty = ay + i * ah / 3 + k.c(0.1)
        k.pill(s, ax + aw * 0.6, ty, aw * 0.4, k.c(0.55), name, fill=col, line=None, size=10)
        k.arrow(s, ax + aw * 0.3, ay + ah / 2, ax + aw * 0.6, ty + k.c(0.27), color="primary", w=k.pt(1.5))
    bx, by, bw, bh = C.tile(
        s, x + tw + g, y, tw, h * 0.8, 2, "Source unique", "Toutes les équipes lisent le même dépôt", color="success"
    )
    k.box(
        s,
        bx + bw * 0.3,
        by + bh / 2 - k.c(0.5),
        bw * 0.4,
        k.c(1.0),
        [[("ia-for-test", 11, True, None, "c")]],
        fill="primary",
        line=None,
    )
