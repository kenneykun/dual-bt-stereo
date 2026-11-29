"""Generate the app icon (assets/icon.png + assets/icon.ico)."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ACCENT = (61, 125, 250, 255)
ACCENT_DARK = (32, 74, 168, 255)
WHITE = (255, 255, 255, 255)

SIZE = 512
RADIUS = 116


def build() -> Image.Image:
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # vertical gradient inside a rounded square
    grad = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    for y in range(SIZE):
        t = y / (SIZE - 1)
        col = tuple(int(ACCENT[i] * (1 - t) + ACCENT_DARK[i] * t) for i in range(3)) + (255,)
        gd.line([(0, y), (SIZE, y)], fill=col)

    mask = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [(6, 6), (SIZE - 6, SIZE - 6)], radius=RADIUS, fill=255)
    img.paste(grad, (0, 0), mask)

    # equaliser bars: left/right stereo, centre taller
    bars = [150, 240, 320, 236, 148]
    w, gap = 48, 30
    total = len(bars) * w + (len(bars) - 1) * gap
    x = (SIZE - total) // 2
    for h in bars:
        top = (SIZE - h) // 2
        d.rounded_rectangle([(x, top), (x + w, top + h)], radius=w // 2, fill=WHITE)
        x += w + gap

    return img


def main() -> None:
    out = Path(__file__).resolve().parent / "assets"
    out.mkdir(exist_ok=True)
    img = build()
    img.save(out / "icon.png")
    img.save(out / "icon.ico",
             sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("wrote", out / "icon.png", "and icon.ico")


if __name__ == "__main__":
    main()
