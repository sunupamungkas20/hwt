"""Generate the Handwrite Studio application icon (PNG + multi-size ICO)."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "desktop" / "assets"
SIZE = 256


def lerp(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def build() -> Image.Image:
    top = (37, 44, 64)
    bottom = (15, 17, 24)
    image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    pixels = image.load()
    for y in range(SIZE):
        color = lerp(top, bottom, y / (SIZE - 1))
        for x in range(SIZE):
            pixels[x, y] = (*color, 255)

    mask = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, SIZE - 1, SIZE - 1], radius=58, fill=255)
    image.putalpha(mask)

    draw = ImageDraw.Draw(image)
    # Paper card with a soft shadow.
    draw.rounded_rectangle([47, 36, 215, 226], radius=18, fill=(6, 8, 14, 120))
    draw.rounded_rectangle([41, 30, 209, 220], radius=18, fill=(247, 243, 232, 255), outline=(214, 206, 188, 255), width=2)
    draw.rounded_rectangle([41, 30, 209, 220], radius=18, outline=(255, 255, 255, 90), width=1)

    # Ruled paper lines.
    for y in range(78, 212, 30):
        draw.line([(62, y), (188, y)], fill=(196, 210, 238, 190), width=2)

    # Handwritten "hw".
    font_path = ROOT / "ttf" / "ArchitectsDaughter-Regular.ttf"
    font = ImageFont.truetype(str(font_path), 94)
    draw.text((61, 74), "hw", font=font, fill=(38, 58, 99, 255))

    # Ink underline squiggle.
    points = [(64, 176), (84, 170), (104, 178), (126, 168), (148, 176), (168, 168), (190, 174)]
    draw.line(points, fill=(47, 91, 208, 255), width=6, joint="curve")

    # Pen nib accent in the lower-right corner.
    nib = [(168, 196), (212, 156), (222, 166), (182, 206)]
    draw.polygon(nib, fill=(242, 184, 92, 255), outline=(196, 140, 54, 255))
    draw.line([(190, 180), (205, 195)], fill=(16, 18, 24, 255), width=3)
    draw.ellipse([184, 190, 194, 200], fill=(16, 18, 24, 255))
    return image


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    image = build()
    png_path = OUT / "app_icon.png"
    ico_path = OUT / "app_icon.ico"
    image.save(png_path)
    image.save(ico_path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print(png_path)
    print(ico_path)


if __name__ == "__main__":
    main()
