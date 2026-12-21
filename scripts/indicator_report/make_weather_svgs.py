"""Erzeugt die vier Wettersymbole als SVG (Vektor) im Seitenverhältnis der Originale (61 x 44)."""
import math
import sys
from pathlib import Path

W, H = 610, 440
ORANGE = "#f5a313"
OUTLINE = "#3d3d3f"
WHITE = "#f8f9f4"
GREY = "#a3a4a6"
DARK = "#58585a"


def sun(cx, cy, core, long_r, short_r, n=20, swirl=0.10):
    """Sonne mit leicht geschwungenen, spitz zulaufenden Strahlen."""
    parts = [f'<circle cx="{cx}" cy="{cy}" r="{core}" fill="{ORANGE}"/>']
    for i in range(n):
        th = 2 * math.pi * i / n + (0.04 if i % 2 else 0)
        R = long_r if i % 2 == 0 else short_r
        r0 = core - 10
        left, right = [], []
        steps = 14
        for k in range(steps + 1):
            t = k / steps
            r = r0 + (R - r0) * t
            # Mittellinie: leichte S-Kurve plus Drall
            a = th + swirl * t * t + 0.035 * math.sin(t * math.pi * 1.6)
            half = (13 * (1 - t) + 1.5) / r  # Breite in Bogenmaß, verjüngt sich zur Spitze
            left.append((r, a - half))
            right.append((r, a + half))
        pts = left + right[::-1]
        d = " ".join(f"{cx + r * math.cos(a):.1f},{cy + r * math.sin(a):.1f}" for r, a in pts)
        parts.append(f'<polygon points="{d}" fill="{ORANGE}" stroke="{ORANGE}" stroke-width="2" stroke-linejoin="round"/>')
    return "\n".join(parts)


def cloud_shapes(x, y, s):
    """Flache Wolke aus Grundformen in einem Feld von 470 x 220 (skaliert mit s)."""
    def c(cx, cy, r):
        return f'<circle cx="{x + cx * s:.1f}" cy="{y + cy * s:.1f}" r="{r * s:.1f}"/>'

    def e(cx, cy, rx, ry):
        return (f'<ellipse cx="{x + cx * s:.1f}" cy="{y + cy * s:.1f}" '
                f'rx="{rx * s:.1f}" ry="{ry * s:.1f}"/>')
    # alle Formen enden unten genau bei y = 220 (flacher Wolkenboden)
    return "".join([
        f'<rect x="{x + 30 * s:.1f}" y="{y + 160 * s:.1f}" width="{440 * s:.1f}" height="{60 * s:.1f}" rx="{28 * s:.1f}"/>',
        c(92, 158, 62),          # linker Bausch
        e(268, 112, 130, 103),   # großer Bausch
        c(414, 170, 50),         # rechter Bausch
    ])


def cloud(x, y, s, fill, outline=None, stroke=11):
    shapes = cloud_shapes(x, y, s)
    out = []
    if outline:  # Außenkontur: zuerst dick in Konturfarbe, dann Füllung darüber
        out.append(f'<g fill="{outline}" stroke="{outline}" stroke-width="{stroke * 2}" '
                   f'stroke-linejoin="round">{shapes}</g>')
    out.append(f'<g fill="{fill}">{shapes}</g>')
    return "\n".join(out)


def bolt(x, y, s):
    pts = [(0, 0), (70, 0), (95, 85), (125, 75), (170, 270), (95, 120), (65, 132)]
    d = " ".join(f"{x + px * s:.1f},{y + py * s:.1f}" for px, py in pts)
    return (f'<polygon points="{d}" fill="{ORANGE}" stroke="{OUTLINE}" stroke-width="9" '
            f'stroke-linejoin="miter" stroke-miterlimit="6"/>')


def svg(body, title):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
            f'role="img" aria-label="{title}">\n<title>{title}</title>\n{body}\n</svg>\n')


ICONS = {
    "Sonne": svg(sun(305, 220, 118, 212, 190), "Sonne"),
    "Leicht bewölkt": svg(sun(185, 190, 106, 188, 168) + "\n" + cloud(126, 102, 0.98, WHITE, OUTLINE),
                          "Leicht bewölkt"),
    "Wolke": svg(cloud(70, 100, 0.99, GREY, OUTLINE), "Wolke"),
    "Blitz": svg(cloud(66, 6, 1.0, DARK) + "\n" + bolt(262, 160, 1.0), "Blitz"),
}

if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for name, code in ICONS.items():
        (out / f"{name}.svg").write_text(code, encoding="utf-8")
        print(out / f"{name}.svg")
