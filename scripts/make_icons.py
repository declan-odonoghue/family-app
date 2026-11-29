#!/usr/bin/env python3
"""Draw the app icons (a white house with a heart on the app's green).

Dev-only: needs Pillow, which is not an app dependency. From the repo root:

    python -m uv run --no-project --with pillow python scripts/make_icons.py

Writes PNGs and an SVG into family_app/src/family_app/static/. Commit the
results. Because the manifest refers to icons by plain file name, give the files
new names if the design ever changes, so phones pick up the new icon.
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

GREEN = (47, 111, 94, 255)  # --accent in app.css
WHITE = (255, 255, 255, 255)
OUT = Path(__file__).resolve().parent.parent / "family_app" / "src" / "family_app" / "static"
SS = 4  # draw at 4x and scale down for smooth edges

# The motif on a 100 x 100 grid, centred.
ROOF = [(18, 48), (50, 20), (82, 48)]
BODY = [(27, 43), (27, 80), (73, 80), (73, 43)]


def heart_points(n: int = 120) -> list[tuple[float, float]]:
    """Classic heart curve, about 27 wide, centred inside the house."""
    pts = []
    for i in range(n):
        t = 2 * math.pi * i / n
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((50 + x * 0.84, 59.5 - y * 0.84))
    return pts


def _motif(draw: ImageDraw.ImageDraw, size: int, scale: float) -> None:
    """House outline with a heart inside. `scale` < 1 shrinks it towards the centre."""

    def p(x: float, y: float) -> tuple[float, float]:
        return (size / 2 + (x - 50) / 100 * size * scale, size / 2 + (y - 50) / 100 * size * scale)

    w = max(1, round(7 / 100 * size * scale))
    draw.line([p(*xy) for xy in BODY], fill=WHITE, width=w, joint="curve")
    draw.line([p(*xy) for xy in ROOF], fill=WHITE, width=w, joint="curve")
    for x, y in (*ROOF[::2], *BODY[1:3]):  # round the line ends and corners
        cx, cy = p(x, y)
        r = w / 2
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=WHITE)
    draw.polygon([p(x, y) for x, y in heart_points()], fill=WHITE)


def icon(size: int, *, rounded: bool, scale: float) -> Image.Image:
    big = size * SS
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    if rounded:
        draw.rounded_rectangle([0, 0, big - 1, big - 1], radius=big * 0.22, fill=GREEN)
    else:
        draw.rectangle([0, 0, big, big], fill=GREEN)
    _motif(draw, big, scale)
    return img.resize((size, size), Image.Resampling.LANCZOS)


def svg() -> str:
    heart = " ".join(f"{x:.1f},{y:.1f}" for x, y in heart_points(60))
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
  <rect width="100" height="100" rx="22" fill="#2f6f5e"/>
  <g fill="none" stroke="#fff" stroke-width="7" stroke-linecap="round" stroke-linejoin="round">
    <path d="M18 48 50 20 82 48"/>
    <path d="M27 43v37h46V43"/>
  </g>
  <polygon fill="#fff" points="{heart}"/>
</svg>
"""


def main() -> None:
    # "any" icons have rounded corners; maskable and Apple icons are full-bleed
    # (the phone cuts its own shape), with the motif kept inside the safe zone.
    icon(192, rounded=True, scale=1.0).save(OUT / "icon-192.png", optimize=True)
    icon(512, rounded=True, scale=1.0).save(OUT / "icon-512.png", optimize=True)
    icon(512, rounded=False, scale=0.72).save(OUT / "icon-maskable-512.png", optimize=True)
    icon(180, rounded=False, scale=0.85).save(OUT / "apple-touch-icon.png", optimize=True)
    (OUT / "icon.svg").write_text(svg(), encoding="utf-8", newline="\n")
    for name in sorted(p.name for p in OUT.glob("*icon*")):
        print(name, (OUT / name).stat().st_size, "bytes")


if __name__ == "__main__":
    main()
