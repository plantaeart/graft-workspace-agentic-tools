from . import component, example


@component
def layers(k, slide, x, y, w, h, layers, links=(), label_w=None, size=14, chip_size=11):
    """Stacked layers (an architecture, or an analogy with one: front / back / data): each band is a coloured label
    block plus a pale band of the same hue holding chips (the parts of that layer) and an optional tag (a property:
    'interchangeable'). links: the label of the two-way arrow between consecutive layers ('l'agent charge le back').
    layer: (name, sub, color, chips[, tag]); chips wrap to a second line when needed. Returns the band rects."""
    n = len(layers)
    lk = k.c(0.75) if links else k.c(0.25)
    bh = (h - lk * (n - 1)) / n
    lw = label_w or k.c(4.2)
    chh, cg = k.c(0.65), k.c(0.2)
    rects = []
    for i, layer in enumerate(layers):
        name, sub, color, chips = layer[:4]
        tag = layer[4] if len(layer) > 4 else None
        by = y + i * (bh + lk)
        k.box(slide, x, by, w, bh, fill=k.tint(color, 0.85), line=None, radius=0.05)
        rows = [[(name, size, True, None, "c")]] + ([[(sub, 10, False, None, "c")]] if sub else [])
        k.box(slide, x, by, lw, bh, rows, fill=color, line=None, radius=0.08)
        if tag:
            tw = k.width(tag, 9) + k.c(0.6)
            k.pill(
                slide,
                x + w - tw - k.c(0.2),
                by + k.c(0.15),
                tw,
                k.c(0.5),
                tag,
                fill="white",
                line=color,
                size=9,
                color=k.hex("text"),
                bold=False,
            )
        x0, x1 = x + lw + k.c(0.3), x + w - k.c(0.3)
        lines, cur = [[]], x0
        for c in chips:
            cw = k.width(c, chip_size) + k.c(0.8)
            if lines[-1] and cur + cw > x1:
                lines.append([])
                cur = x0
            lines[-1].append((c, cur, cw))
            cur += cw + cg
        top = by + (bh - len(lines) * chh - (len(lines) - 1) * cg) / 2 + (k.c(0.2) if tag else 0)
        for j, line in enumerate(lines):
            for c, cx, cw in line:
                k.pill(
                    slide,
                    cx,
                    top + j * (chh + cg),
                    cw,
                    chh,
                    c,
                    fill="white",
                    line=color,
                    size=chip_size,
                    color=k.hex("text"),
                    bold=False,
                )
        rects.append((x, by, w, bh))
        if i < n - 1 and i < len(links) and links[i]:
            ax, ly = x + lw + k.c(1.2), by + bh
            k.arrow(
                slide, ax - k.c(0.2), ly + k.c(0.08), ax - k.c(0.2), ly + lk - k.c(0.08), color="primary", w=k.pt(1.5)
            )
            k.arrow(
                slide, ax + k.c(0.2), ly + lk - k.c(0.08), ax + k.c(0.2), ly + k.c(0.08), color="primary", w=k.pt(1.5)
            )
            k.text(
                slide, ax + k.c(0.5), ly, w - lw - k.c(2), lk, [[(links[i], 10, False, k.hex("muted"))]], anchor="ctr"
            )
    return rects


@example("layers")
def _(C, s, x, y, w, h):
    C.layers(
        s,
        x,
        y,
        w,
        h,
        [
            ("FRONT", "harness", "accent", ["Vibe", "opencode", "omp", "Claude Code"], "interchangeable"),
            ("BACK", "dépôt", "primary", ["skills", "MCP Atlassian", "scripts", "logique agentique"], "agnostique"),
            ("DB", "LLM", "secondary", ["Local", "Anthropic", "Gemini", "Mistral"], "interchangeable"),
        ],
        links=["l'agent du front charge le back", "le back appelle le modèle"],
    )
