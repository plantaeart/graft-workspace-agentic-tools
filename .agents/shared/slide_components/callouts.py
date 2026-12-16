from . import component, example


@component
def callouts(k, slide, x, y, w, h, points, d=None, fill="accent"):
    """Numbered markers on a picture (a screenshot) placed at (x, y, w, h). point: (fx, fy[, label]) in fractions of
    the picture, so markers stay right when the picture moves or is resized. Put each marker next to what it
    designates, never over the text it explains, and repeat the numbers in a list beside the picture.
    Returns the marker centres."""
    d = d or k.c(0.6)
    size = max(7, round(k.tocm(d) * 28.35 * 0.5))
    out = []
    for i, p in enumerate(points, 1):
        mx, my = x + p[0] * w, y + p[1] * h
        k.circle(slide, mx, my, d, str(p[2]) if len(p) > 2 else str(i), fill=fill, size=size)
        out.append((mx, my))
    return out


@example("callouts")
def _(C, s, x, y, w, h):
    k = C.k
    pw, ph = w * 0.5, h * 0.8
    k.box(s, x, y, pw, ph, fill="surface", line="border", shape="rect")  # stands for a screenshot
    for j in range(6):
        k.box(
            s,
            x + k.c(0.5),
            y + k.c(0.5 + j * 0.9),
            pw * (0.5 if j % 2 else 0.8),
            k.c(0.3),
            fill="border",
            line=None,
            shape="rect",
        )
    C.callouts(s, x, y, pw, ph, [(0.03, 0.1), (0.03, 0.4), (0.6, 0.7)])
    items = ["Récit utilisateur", "Règles liées à la spec", "Critères Gherkin"]
    for i, t in enumerate(items):
        cy = y + k.c(0.4) + i * k.c(1.0)
        k.circle(s, x + pw + k.c(0.8), cy, k.c(0.6), str(i + 1), fill="accent", size=10)
        k.text(
            s,
            x + pw + k.c(1.3),
            cy - k.c(0.3),
            w - pw - k.c(1.3),
            k.c(0.6),
            [[(t, 12, False, k.hex("text"))]],
            anchor="ctr",
        )
