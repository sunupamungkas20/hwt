"""PDF preview and export helpers for the desktop app.

Preview rendering deliberately follows the same deterministic RNG sequence as
``export_handwritten_pdf``: pages are composed in config order, and the random
state after every configured page is cached so jumping to page 7 does not
re-render pages 2 and 4 on every change.
"""
from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import fitz  # PyMuPDF
from PIL import Image

from handwrite_pdf import (
    CJK_RE,
    export_handwritten_pdf,
    find_font,
    render_page_overlay,
    resolve_font_path as resolve_configured_font,
)
from make_grid_preview import render_grid_page

from .config import answer_pages, find_page_config

PREVIEW_SCALE = 1.75
MAX_OVERLAY_CACHE = 12


class ExportCancelled(Exception):
    """Raised from a progress callback when the user cancels an export."""


@dataclass(frozen=True)
class PdfInfo:
    path: Path
    page_count: int
    sizes: list[tuple[float, float]]


def load_pdf_info(path: Path | str) -> PdfInfo:
    pdf_path = Path(path)
    with fitz.open(str(pdf_path)) as doc:
        sizes = [(float(page.rect.width), float(page.rect.height)) for page in doc]
        count = len(doc)
    if count == 0:
        raise ValueError("The PDF has no pages.")
    return PdfInfo(pdf_path, count, sizes)


def resolve_font(
    cfg: dict[str, Any],
    answers_dir: Path,
) -> tuple[str, str | None]:
    """Resolve the config's font, falling back to a bundled/system handwriting font.

    Returns ``(path, warning)``.  A warning is set when the configured font is
    missing and the fallback is used.
    """
    configured = str(cfg.get("font", "") or "").strip()
    warning: str | None = None
    if configured:
        resolved = resolve_configured_font(configured, search_dirs=[answers_dir])
        if resolved:
            return resolved, None
        warning = f"Font not found: {configured}. Using a fallback font."
    text_blob = json.dumps(cfg, ensure_ascii=False)
    try:
        fallback = find_font(None, bool(CJK_RE.search(text_blob)), search_dirs=[answers_dir])
    except Exception as exc:  # pragma: no cover - depends on the machine
        raise RuntimeError(f"No usable font was found: {exc}") from exc
    return fallback, warning


def _fit_overlay(overlay: Image.Image, size: tuple[int, int]) -> Image.Image:
    if overlay.size == size:
        return overlay
    canvas = Image.new("RGBA", size, (0, 0, 0, 0))
    canvas.alpha_composite(overlay)
    return canvas


class PreviewRenderer:
    """Render a single page with its handwriting overlay, with RNG-state caching."""

    def __init__(self, scale: float = PREVIEW_SCALE) -> None:
        self.scale = scale
        self._pdf_path: Path | None = None
        self._overlays: dict[int, Image.Image] = {}
        self._end_states: dict[int, tuple] = {}

    def invalidate(self) -> None:
        self._overlays.clear()
        self._end_states.clear()

    def _store_overlay(self, page_no: int, overlay: Image.Image) -> None:
        self._overlays[page_no] = overlay
        while len(self._overlays) > MAX_OVERLAY_CACHE:
            self._overlays.pop(next(iter(self._overlays)))

    def set_scale(self, scale: float) -> None:
        if abs(scale - self.scale) > 1e-6:
            self.scale = scale
            self.invalidate()

    def _compose(self, doc: fitz.Document, page_cfg: dict[str, Any], cfg: dict[str, Any], rng: random.Random, font_path: str) -> Image.Image:
        page_no = int(page_cfg["page"])
        page = doc[page_no - 1]
        width_pt = float(page.rect.width)
        height_pt = float(page.rect.height)
        return render_page_overlay(
            width_pt,
            height_pt,
            page_cfg,
            cfg.get("defaults", {}),
            self.scale,
            rng,
            font_path,
        )

    def _state_before(self, doc: fitz.Document, cfg: dict[str, Any], page_no: int, font_path: str) -> random.Random | None:
        """Advance the RNG through every configured page before ``page_no``."""
        rng = random.Random(int(cfg.get("seed", 20260916)))
        for page_cfg in cfg.get("pages", []):
            current = int(page_cfg["page"])
            if current == page_no:
                return rng
            if current in self._end_states:
                rng.setstate(self._end_states[current])
                continue
            overlay = self._overlays.get(current)
            if overlay is None:
                overlay = self._compose(doc, page_cfg, cfg, rng, font_path)
                self._store_overlay(current, overlay)
            self._end_states[current] = rng.getstate()
        return None

    def render_page(self, cfg: dict[str, Any], page_no: int, font_path: str) -> Image.Image:
        if self._pdf_path is None:
            raise RuntimeError("No PDF has been assigned to the preview renderer.")
        with fitz.open(str(self._pdf_path)) as doc:
            if not 1 <= page_no <= len(doc):
                raise ValueError(f"Page {page_no} is outside the PDF (1-{len(doc)}).")
            page = doc[page_no - 1]
            width_pt = float(page.rect.width)
            height_pt = float(page.rect.height)
            pixmap = page.get_pixmap(matrix=fitz.Matrix(self.scale, self.scale), alpha=False)
            base = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples).convert("RGBA")

            page_cfg = find_page_config(cfg, page_no)
            if page_cfg is not None and page_cfg.get("entries"):
                rng = self._state_before(doc, cfg, page_no, font_path)
                if rng is None:  # pragma: no cover - config order guarantees a match
                    raise RuntimeError(f"Page {page_no} is missing from the page list.")
                overlay = self._overlays.get(page_no)
                if overlay is None:
                    overlay = self._compose(doc, page_cfg, cfg, rng, font_path)
                    self._store_overlay(page_no, overlay)
                    self._end_states[page_no] = rng.getstate()
                base.alpha_composite(_fit_overlay(overlay, base.size))

            return base.convert("RGB")

    def set_pdf(self, pdf_path: Path | str) -> None:
        self._pdf_path = Path(pdf_path)
        self.invalidate()


def render_preview(
    pdf_path: Path | str,
    cfg: dict[str, Any],
    page_no: int,
    font_path: str,
    scale: float = PREVIEW_SCALE,
) -> Image.Image:
    renderer = PreviewRenderer(scale)
    renderer.set_pdf(pdf_path)
    return renderer.render_page(cfg, page_no, font_path)


def export_pdf(
    pdf_path: Path | str,
    cfg: dict[str, Any],
    output_pdf: Path | str,
    font_path: str,
    scale: float,
    progress: Callable[[int, int, int], None] | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> list[int]:
    seed = int(cfg.get("seed", 20260916))

    def callback(index: int, total: int, page_no: int) -> None:
        if is_cancelled and is_cancelled():
            raise ExportCancelled()
        if progress:
            progress(index, total, page_no)

    return export_handwritten_pdf(
        pdf_path,
        cfg,
        output_pdf,
        font_path,
        seed,
        scale,
        progress_callback=callback,
    )


def export_grid(
    pdf_path: Path | str,
    pages: list[int],
    output_dir: Path | str,
    dpi: int = 144,
    step: int = 50,
    progress: Callable[[int, int, int], None] | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> list[Path]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    with fitz.open(str(pdf_path)) as doc:
        total = len(pages)
        for index, page_no in enumerate(pages, start=1):
            if is_cancelled and is_cancelled():
                raise ExportCancelled()
            if not 1 <= page_no <= len(doc):
                raise ValueError(f"Page {page_no} is outside the PDF (1-{len(doc)}).")
            if progress:
                progress(index, total, page_no)
            image = render_grid_page(doc[page_no - 1], step=step, dpi=dpi)
            target = out / f"page-{page_no}-grid.png"
            image.save(target, quality=92)
            written.append(target)
    return written


def parse_page_spec(spec: str, page_count: int) -> list[int]:
    """Parse '1,3-5' into a sorted list of valid 1-based page numbers."""
    pages: set[int] = set()
    for part in spec.replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start_text, end_text = part.split("-", 1)
            start = int(start_text.strip())
            end = int(end_text.strip())
            if start > end:
                start, end = end, start
            pages.update(range(start, end + 1))
        else:
            pages.add(int(part))
    return sorted(page for page in pages if 1 <= page <= page_count)


def suggested_output(pdf_path: Path, cfg: dict[str, Any]) -> Path:
    configured = str(cfg.get("output", "") or "").strip()
    if configured:
        return Path(configured).expanduser()
    return pdf_path.with_name(f"{pdf_path.stem}_handwritten.pdf")
