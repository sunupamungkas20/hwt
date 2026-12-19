#!/usr/bin/env python3
"""Render PDF pages to PNGs with a coordinate grid (PDF points, top-left origin)."""
from __future__ import annotations

import argparse
from pathlib import Path

import fitz
from PIL import Image, ImageDraw, ImageFont


def parse_pages(spec: str | None, n: int):
    if not spec:
        return list(range(1, n + 1))
    out = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = [int(x) for x in part.split("-", 1)]
            out.update(range(a, b + 1))
        else:
            out.add(int(part))
    return [p for p in sorted(out) if 1 <= p <= n]


def render_grid_page(
    page: fitz.Page,
    step: int = 50,
    dpi: int = 144,
) -> Image.Image:
    """Render one PyMuPDF page with a translucent red/blue PDF-point coordinate grid."""
    scale = dpi / 72.0
    font = ImageFont.load_default()
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
    im = Image.frombytes("RGB", [pix.width, pix.height], pix.samples).convert("RGBA")
    # Draw on a transparent layer and composite, so translucent grid colors
    # blend with the page instead of replacing pixels (alpha would be dropped).
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    w_pt, h_pt = page.rect.width, page.rect.height
    for x in range(0, int(w_pt) + 1, step):
        px = int(x * scale)
        d.line([(px, 0), (px, im.height)], fill=(200, 40, 40, 80), width=1)
        d.text((px + 2, 2), str(x), fill=(170, 20, 20, 180), font=font)
    for y in range(0, int(h_pt) + 1, step):
        py = int(y * scale)
        d.line([(0, py), (im.width, py)], fill=(30, 90, 200, 70), width=1)
        d.text((2, py + 2), str(y), fill=(20, 70, 170, 180), font=font)
    im.alpha_composite(layer)
    return im.convert("RGB")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input_pdf")
    ap.add_argument("out_dir")
    ap.add_argument("--pages", help="e.g. 2,4-7")
    ap.add_argument("--step", type=int, default=50, help="grid spacing in PDF points")
    ap.add_argument("--dpi", type=int, default=144)
    args = ap.parse_args()

    doc = fitz.open(args.input_pdf)
    try:
        pages = parse_pages(args.pages, len(doc))
        out = Path(args.out_dir)
        out.mkdir(parents=True, exist_ok=True)
        for pno in pages:
            img = render_grid_page(doc[pno - 1], step=args.step, dpi=args.dpi)
            target = out / f"page-{pno}-grid.png"
            img.save(target, quality=92)
            print(target)
    finally:
        doc.close()


if __name__ == "__main__":
    main()
