from . import component, example

KINDS = {"ok": ("success", "✓"), "ko": ("danger", "✕"), "warn": ("warning", "!"), "todo": ("muted", "…")}


@component
def status(k, slide, cx, cy, d, kind="ok"):
    """Status dot centred on (cx, cy): ok ✓ green, ko ✕ red, warn ! orange, todo … grey. Keep one meaning per
    colour for the whole deck; pair the dot with a short label, never use it alone to carry the message."""
    fill, glyph = KINDS[kind]
    return k.circle(slide, cx, cy, d, glyph, fill=fill, size=max(7, round(k.tocm(d) * 28.35 * 0.55)))


@example("status")
def _(C, s, x, y, w, h):
    k = C.k
    for i, (kind, label) in enumerate(
        [("ok", "Réalisé"), ("ko", "Bloquant"), ("warn", "À investiguer"), ("todo", "Plus tard")]
    ):
        cy = y + k.c(0.5) + i * k.c(1.0)
        C.status(s, x + k.c(0.35), cy, k.c(0.6), kind)
        k.text(s, x + k.c(0.9), cy - k.c(0.3), k.c(6), k.c(0.6), [[(label, 12, False, k.hex("text"))]], anchor="ctr")
