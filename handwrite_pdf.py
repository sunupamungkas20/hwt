#!/usr/bin/env python3
"""Overlay handwriting-style text on an existing PDF.

Usage:
  python handwrite_pdf.py input.pdf answers.json [output.pdf] [--font ...] [--seed ...] [--scale ...]

Everything the run needs can come from the answers JSON: "font", "seed",
"scale" and an optional "output" path. Command-line flags override the JSON,
and the output path falls back to "<input>_handwritten.pdf" when neither is set.

Coordinates in the JSON are PDF points measured from the top-left (72 pt = 1 inch).
The script renders text to a transparent page-sized image at high resolution,
adds small word-level jitter/rotation/ink variation, and composites it onto the PDF.
"""
from __future__ import annotations

import argparse
import io
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Iterable

import fitz  # PyMuPDF
from PIL import Image, ImageColor, ImageDraw, ImageFont


CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
TOKEN_RE = re.compile(r"\s+|[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]|[^\s\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+")

FONT_EXTENSIONS = {".ttf", ".otf", ".ttc"}


def resource_root() -> Path:
    """Directory containing bundled read-only assets (works frozen and from source)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return Path(__file__).resolve().parent


def app_root() -> Path:
    """Directory next to the running executable (or script when running from source)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def resolve_font_path(explicit: str | None, search_dirs: Iterable[Path] = ()) -> str | None:
    """Resolve an explicit font path against cwd, caller dirs, app dir, and bundled resources."""
    if not explicit:
        return None
    raw = Path(explicit).expanduser()
    if raw.is_absolute():
        return str(raw) if raw.is_file() else None

    candidates: list[Path] = [Path.cwd() / raw]
    for base in search_dirs:
        candidates.append(Path(base) / raw)
    candidates.extend([app_root() / raw, resource_root() / raw])
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate.resolve())
    return None


@lru_cache(maxsize=256)
def _load_font(font_path: str, font_px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(font_path, font_px)


def parse_color(value: Any) -> tuple[int, int, int, int]:
    if isinstance(value, str):
        rgb = ImageColor.getrgb(value)
        return (*rgb[:3], 255)
    if isinstance(value, list) and len(value) in (3, 4):
        vals = [int(max(0, min(255, v))) for v in value]
        if len(vals) == 3:
            vals.append(255)
        return tuple(vals)  # type: ignore[return-value]
    raise ValueError(f"Invalid color: {value!r}")


def _windows_font_candidates(contains_cjk: bool) -> list[Path]:
    windir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    local_fonts = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts"
    names = (
        ["simkai.ttf", "STKAITI.TTF", "msyh.ttc", "msyhl.ttc", "simsun.ttc", "simhei.ttf"]
        if contains_cjk
        else ["Inkfree.ttf", "segoepr.ttf", "segoesc.ttf", "comic.ttf", "COMIC.TTF", "arial.ttf"]
    )
    out: list[Path] = []
    for base in (local_fonts, windir):
        if not str(base):
            continue
        for name in names:
            out.append(base / name)
    return out


def find_font(
    explicit: str | None,
    contains_cjk: bool = False,
    search_dirs: Iterable[Path] = (),
) -> str:
    if explicit:
        resolved = resolve_font_path(explicit, search_dirs=search_dirs)
        if resolved:
            return resolved
        raise FileNotFoundError(f"Font not found: {explicit}")

    # Prefer bundled handwriting fonts for non-CJK text so CLI/desktop runs work offline out of the box.
    if not contains_cjk:
        for rel in (
            "ttf/ArchitectsDaughter-Regular.ttf",
            "ttf/PatrickHand-Regular.ttf",
            "ttf/Heebo-VariableFont_wght.ttf",
            "ttf/Montserrat-VariableFont_wght.ttf",
        ):
            for base in (app_root(), resource_root()):
                candidate = base / rel
                if candidate.is_file():
                    return str(candidate.resolve())

    # Try locally installed fontconfig choices (Linux/macOS with fontconfig).
    candidates = (
        ["Kaiti SC", "STKaiti", "KaiTi", "AR PL KaitiM GB", "Noto Sans CJK SC"]
        if contains_cjk
        else ["Comic Neue", "Comic Sans MS", "Bradley Hand", "Chalkboard", "DejaVu Sans"]
    )
    fc_match = shutil.which("fc-match")
    if fc_match:
        for name in candidates:
            try:
                out = subprocess.check_output(
                    [fc_match, "-f", "%{file}", name], text=True, stderr=subprocess.DEVNULL
                ).strip()
                if out and Path(out).exists():
                    return out
            except Exception:
                pass

    # Common Windows, macOS, and Linux fallback paths.
    fallback_paths: list[Path] = []
    if sys.platform == "win32" or os.environ.get("WINDIR"):
        fallback_paths.extend(_windows_font_candidates(contains_cjk))
    fallback_paths.extend(
        Path(p)
        for p in [
            "/System/Library/Fonts/Supplemental/Comic Sans MS.ttf",
            "/System/Library/Fonts/STHeiti Light.ttc",
            "/System/Library/Fonts/PingFang.ttc",
            "/usr/share/fonts/opentype/comic-neue/ComicNeue-Regular.otf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for p in fallback_paths:
        if p.is_file():
            return str(p)

    # Last resort: any bundled font (even for mixed text).
    for base in (app_root(), resource_root()):
        ttf_dir = base / "ttf"
        if ttf_dir.is_dir():
            for p in sorted(ttf_dir.rglob("*")):
                if p.is_file() and p.suffix.lower() in FONT_EXTENSIONS:
                    return str(p.resolve())

    raise RuntimeError(
        "No suitable local font was found. Pass --font /path/to/your-handwriting-font.ttf"
    )


def tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall(text)


def parse_scripts(text: str) -> list[tuple[str, str]]:
    """Split text into (segment, script) runs; script is normal / sup / sub.

    '^{...}' and '_{...}' mark multi-character super-/subscripts, '^x' and '_x'
    mark single-character ones, and backslash-^ / backslash-_ render the literal
    character. A marker followed by a space or an unmatched '{' stays literal.
    """
    out: list[tuple[str, str]] = []
    buf: list[str] = []

    def flush() -> None:
        if buf:
            out.append(("".join(buf), "normal"))
            buf.clear()

    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n and text[i + 1] in "^_":
            buf.append(text[i + 1])
            i += 2
            continue
        if ch in "^_":
            script = "sup" if ch == "^" else "sub"
            if i + 1 < n and text[i + 1] == "{":
                end = text.find("}", i + 2)
                if end != -1:
                    flush()
                    out.append((text[i + 2 : end], script))
                    i = end + 1
                    continue
                buf.append(ch)  # unmatched brace -> literal marker
                i += 1
                continue
            if i + 1 < n and not text[i + 1].isspace():
                flush()
                out.append((text[i + 1], script))
                i += 2
                continue
            buf.append(ch)  # marker before space/end -> literal
            i += 1
            continue
        buf.append(ch)
        i += 1
    flush()
    return out


def tokenize_scripts(text: str) -> list[tuple[str, str]]:
    """Tokenize text into (token, script) pairs honouring ^/_ markers."""
    tokens: list[tuple[str, str]] = []
    for segment, script in parse_scripts(text):
        tokens.extend((tok, script) for tok in tokenize(segment))
    return tokens


def text_width(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> float:
    if not text:
        return 0.0
    try:
        return float(draw.textlength(text, font=font))
    except Exception:
        box = draw.textbbox((0, 0), text, font=font)
        return float(box[2] - box[0])


def wrap_tokens(
    text: str,
    width_of: Any,
    max_width_px: float,
) -> list[list[tuple[str, str]]]:
    """Wrap text into lines of (token, script) pairs.

    width_of(token, script) must return the token width in pixels, so script
    tokens can be measured with their smaller font.
    """
    out: list[list[tuple[str, str]]] = []
    for paragraph in text.split("\n"):
        if paragraph == "":
            out.append([])
            continue
        toks = tokenize_scripts(paragraph)
        line: list[tuple[str, str]] = []
        width = 0.0
        for tok, script in toks:
            if tok.isspace() and not line:
                continue
            w = width_of(tok, script)
            if line and width + w > max_width_px:
                while line and line[-1][0].isspace():
                    line.pop()
                out.append(line)
                line = []
                width = 0.0
                if tok.isspace():
                    continue
            # Extremely long Latin token: split character-by-character.
            if not line and w > max_width_px and len(tok) > 1:
                buf = ""
                bw = 0.0
                for ch in tok:
                    cw = width_of(ch, script)
                    if buf and bw + cw > max_width_px:
                        out.append([(buf, script)])
                        buf = ch
                        bw = cw
                    else:
                        buf += ch
                        bw += cw
                if buf:
                    line = [(buf, script)]
                    width = bw
                continue
            line.append((tok, script))
            width += w
        while line and line[-1][0].isspace():
            line.pop()
        out.append(line)
    return out


def render_word(
    text: str,
    font_path: str,
    font_px: int,
    color: tuple[int, int, int, int],
    angle_deg: float,
) -> tuple[Image.Image, float, float]:
    """Render one token with a stable baseline rather than a token-specific top edge.

    A cropped dot or comparison operator has a much smaller bounding box than a
    word. Top-aligning those cropped images makes punctuation float above the
    writing line, so the image keeps a full font line box and reports its
    baseline position to the caller.
    """
    font = _load_font(font_path, font_px)
    dummy = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
    d = ImageDraw.Draw(dummy)
    bbox = d.textbbox((0, 0), text, font=font, stroke_width=0, anchor="ls")
    reference_bbox = d.textbbox((0, 0), "Ag", font=font, stroke_width=0, anchor="ls")
    ascent, descent = font.getmetrics()
    pad = max(6, int(font_px * 0.35))
    w = max(1, bbox[2] - bbox[0] + 2 * pad)
    h = max(1, ascent + descent + 2 * pad)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    di = ImageDraw.Draw(im)
    baseline_y = float(pad + ascent)
    di.text((pad - bbox[0], baseline_y), text, font=font, fill=color, anchor="ls")
    # Preserve the previous ordinary-text line placement while sharing it with
    # short symbols such as <=, >, commas and full stops.
    target_baseline_offset = float(-0.13 * font_px + pad - reference_bbox[1])
    if abs(angle_deg) > 1e-4:
        im = im.rotate(angle_deg, resample=Image.Resampling.BICUBIC, expand=True)
        baseline_y += (im.height - h) / 2
    return im, baseline_y, target_baseline_offset


def render_math(expr: str, font_size_pt: float, color_hex: str, scale: float) -> Image.Image:
    try:
        os.environ.setdefault("MPLBACKEND", "Agg")
        from matplotlib import mathtext
        from matplotlib.font_manager import FontProperties
    except Exception as e:  # pragma: no cover
        raise RuntimeError("Math entries require matplotlib. Install it or use type='text'.") from e
    buf = io.BytesIO()
    prop = FontProperties(size=font_size_pt)
    mathtext.math_to_image(
        f"${expr}$",
        buf,
        prop=prop,
        dpi=72 * scale,
        format="png",
        color=color_hex,
    )
    buf.seek(0)
    return Image.open(buf).convert("RGBA")


def jitter_line(draw: ImageDraw.ImageDraw, xy1, xy2, fill, width, rng: random.Random, scale: float):
    # Two-segment slightly imperfect line rather than a perfectly geometric stroke.
    x1, y1 = xy1
    x2, y2 = xy2
    midx = (x1 + x2) / 2 + rng.uniform(-0.7, 0.7) * scale
    midy = (y1 + y2) / 2 + rng.uniform(-0.45, 0.45) * scale
    draw.line([(x1, y1), (midx, midy)], fill=fill, width=width)
    draw.line([(midx, midy), (x2, y2)], fill=fill, width=width)


def compose_entry(
    overlay: Image.Image,
    entry: dict[str, Any],
    defaults: dict[str, Any],
    page_w_pt: float,
    page_h_pt: float,
    scale: float,
    rng: random.Random,
    font_path: str,
    cursor_y_pt: float,
) -> float:
    settings = dict(defaults)
    settings.update({k: v for k, v in entry.items() if k not in {"text", "type", "blank_lines"}})

    if "y" in entry:
        cursor_y_pt = float(entry["y"])
    line_height = float(settings.get("line_height", 20.0))
    if "blank_lines" in entry:
        return cursor_y_pt + float(entry["blank_lines"]) * line_height

    text = str(entry.get("text", ""))
    if not text:
        return cursor_y_pt

    # Page-level offsets move every entry together without destroying the
    # individually measured answer coordinates in the configuration.
    x_pt = float(settings.get("x", 54.0)) + float(settings.get("offset_x", 0.0))
    right_pt = float(settings.get("right", page_w_pt - 70.0))
    font_size_pt = float(settings.get("font_size", 11.5))
    stop_y_pt = float(settings.get("stop_y", page_h_pt - 55.0))
    ink = parse_color(settings.get("ink", "#263A63"))
    angle_jitter = float(settings.get("angle_jitter", 0.55))
    x_jitter = float(settings.get("x_jitter", 0.55))
    y_jitter = float(settings.get("y_jitter", 0.55))
    size_jitter = float(settings.get("size_jitter", 0.018))
    alpha_jitter = int(settings.get("alpha_jitter", 18))
    word_gap_scale = float(settings.get("word_gap_scale", 1.0))
    line_gap_jitter = float(settings.get("line_gap_jitter", 0.18))
    underline = bool(settings.get("underline", False))
    box = bool(settings.get("box", False))
    entry_type = str(entry.get("type", "text"))

    if entry_type == "math":
        color_hex = "#%02x%02x%02x" % ink[:3]
        math_im = render_math(text, font_size_pt, color_hex, scale)
        ang = rng.uniform(-angle_jitter, angle_jitter)
        if abs(ang) > 1e-4:
            math_im = math_im.rotate(ang, resample=Image.Resampling.BICUBIC, expand=True)
        x = int((x_pt + rng.uniform(-x_jitter, x_jitter)) * scale)
        y = int((cursor_y_pt + rng.uniform(-y_jitter, y_jitter)) * scale)
        overlay.alpha_composite(math_im, (x, y))
        return cursor_y_pt + line_height

    base_font_px = max(7, int(round(font_size_pt * scale)))
    base_font = _load_font(font_path, base_font_px)
    script_size_factor = float(settings.get("script_size", 0.72))
    sup_shift = float(settings.get("sup_shift", 0.42))
    sub_shift = float(settings.get("sub_shift", 0.24))
    script_font_px = max(6, int(round(base_font_px * script_size_factor)))
    script_font = _load_font(font_path, script_font_px)
    dummy = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
    dd = ImageDraw.Draw(dummy)
    ref_bbox = dd.textbbox((0, 0), "Ag", font=base_font, stroke_width=0, anchor="ls")
    base_pad = max(6, int(base_font_px * 0.35))
    # Same baseline anchor render_word uses, but measured with the base font, so
    # a script token lands on the line baseline (plus its own shift) instead of
    # floating according to its smaller metrics.
    base_target_offset = float(-0.13 * base_font_px + base_pad - ref_bbox[1])
    max_width_px = max(1.0, (right_pt - x_pt) * scale)

    def width_of(tok: str, script: str) -> float:
        return text_width(dd, tok, script_font if script != "normal" else base_font)

    lines = wrap_tokens(text, width_of, max_width_px)

    entry_top = cursor_y_pt
    max_line_right_pt = x_pt
    for tokens in lines:
        if cursor_y_pt + line_height > stop_y_pt:
            raise RuntimeError(
                f"Text overflow near y={cursor_y_pt:.1f} pt; increase page space or split the entry."
            )
        if not tokens:
            cursor_y_pt += line_height
            continue

        x_cursor_px = x_pt * scale
        line_y_px = cursor_y_pt * scale
        for tok, script in tokens:
            if tok.isspace():
                space_w = text_width(dd, tok, base_font) * word_gap_scale
                x_cursor_px += space_w
                continue

            local_size = font_size_pt * (1.0 + rng.uniform(-size_jitter, size_jitter))
            if script != "normal":
                local_size *= script_size_factor
            font_px = max(7, int(round(local_size * scale)))
            fnt = _load_font(font_path, font_px)
            advance = text_width(dd, tok, fnt)
            alpha = max(80, min(255, ink[3] + rng.randint(-alpha_jitter, alpha_jitter)))
            rgba = (ink[0], ink[1], ink[2], alpha)
            ang = rng.uniform(-angle_jitter, angle_jitter)
            word_im, baseline_y, target_baseline_offset = render_word(tok, font_path, font_px, rgba, ang)
            pad_px = 0.0
            if script == "sup":
                target_baseline_offset = base_target_offset - sup_shift * font_size_pt * scale
                pad_px = base_pad - max(6, int(font_px * 0.35))
            elif script == "sub":
                target_baseline_offset = base_target_offset + sub_shift * font_size_pt * scale
                pad_px = base_pad - max(6, int(font_px * 0.35))
            px = int(x_cursor_px + rng.uniform(-x_jitter, x_jitter) * scale + pad_px)
            py = int(
                line_y_px
                + rng.uniform(-y_jitter, y_jitter) * scale
                + target_baseline_offset
                - baseline_y
            )
            overlay.alpha_composite(word_im, (px, py))
            x_cursor_px += advance

        max_line_right_pt = max(max_line_right_pt, x_cursor_px / scale)
        cursor_y_pt += line_height + rng.uniform(-line_gap_jitter, line_gap_jitter)

    draw = ImageDraw.Draw(overlay)
    stroke = max(1, int(round(0.7 * scale)))
    line_color = (ink[0], ink[1], ink[2], max(130, ink[3] - 25))
    if underline:
        y = (cursor_y_pt - line_height * 0.20) * scale
        jitter_line(draw, (x_pt * scale, y), (max_line_right_pt * scale, y), line_color, stroke, rng, scale)
    if box:
        pad_pt = float(settings.get("box_pad", 2.2))
        x1, x2 = (x_pt - pad_pt) * scale, (max_line_right_pt + pad_pt) * scale
        y1, y2 = (entry_top - pad_pt) * scale, (cursor_y_pt - 0.12 * line_height + pad_pt) * scale
        jitter_line(draw, (x1, y1), (x2, y1), line_color, stroke, rng, scale)
        jitter_line(draw, (x2, y1), (x2, y2), line_color, stroke, rng, scale)
        jitter_line(draw, (x2, y2), (x1, y2), line_color, stroke, rng, scale)
        jitter_line(draw, (x1, y2), (x1, y1), line_color, stroke, rng, scale)

    return cursor_y_pt


def load_config(path: str) -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    if "pages" not in cfg or not isinstance(cfg["pages"], list):
        raise ValueError("answers.json must contain a 'pages' list")
    return cfg


def resolve_output(args: argparse.Namespace, cfg: dict[str, Any]) -> tuple[Path, str]:
    """Output path from the command line, else the JSON "output", else a default."""
    if args.output_pdf:
        return Path(args.output_pdf), "command line"
    configured = cfg.get("output")
    if configured:
        return Path(str(configured)).expanduser(), "answers.json"
    source = Path(args.input_pdf)
    return source.with_name(f"{source.stem}_handwritten.pdf"), "default"


def render_page_overlay(
    page_w_pt: float,
    page_h_pt: float,
    page_cfg: dict[str, Any],
    global_defaults: dict[str, Any],
    scale: float,
    rng: random.Random,
    font_path: str,
) -> Image.Image:
    """Render one configured page's handwriting entries to a transparent RGBA overlay."""
    overlay = Image.new(
        "RGBA",
        (int(math.ceil(page_w_pt * scale)), int(math.ceil(page_h_pt * scale))),
        (0, 0, 0, 0),
    )
    page_defaults = dict(global_defaults)
    page_defaults.update(page_cfg.get("defaults", {}))
    cursor_y = float(page_cfg.get("start_y", page_defaults.get("start_y", 60.0)))
    cursor_y += float(page_defaults.get("offset_y", 0.0))
    for entry in page_cfg.get("entries", []):
        cursor_y = compose_entry(
            overlay,
            entry,
            page_defaults,
            page_w_pt,
            page_h_pt,
            scale,
            rng,
            font_path,
            cursor_y,
        )
    return overlay


def export_handwritten_pdf(
    input_pdf: Path | str,
    cfg: dict[str, Any],
    output_pdf: Path | str,
    font_path: str,
    seed: int,
    scale: float = 3.0,
    progress_callback: Callable[[int, int, int], None] | None = None,
) -> list[int]:
    """Composite handwriting overlays onto a PDF and write output_pdf.

    progress_callback(current_index, total_pages, page_no) is invoked before each page.
    Returns the list of rendered 1-based page numbers.
    """
    if scale < 1.0 or scale > 6.0:
        raise ValueError(f"scale ({scale}) should be between 1 and 6")

    out = Path(output_pdf)
    defaults = cfg.get("defaults", {})
    pages_cfg = cfg.get("pages", [])
    rng = random.Random(int(seed))
    rendered_pages: list[int] = []

    doc = fitz.open(str(input_pdf))
    try:
        total = len(pages_cfg)
        for idx, page_cfg in enumerate(pages_cfg, start=1):
            page_no = int(page_cfg["page"])
            if page_no < 1 or page_no > len(doc):
                raise ValueError(f"Page {page_no} is outside the PDF (1..{len(doc)})")
            if progress_callback:
                progress_callback(idx, total, page_no)
            page = doc[page_no - 1]
            w_pt, h_pt = float(page.rect.width), float(page.rect.height)
            try:
                overlay = render_page_overlay(w_pt, h_pt, page_cfg, defaults, scale, rng, font_path)
            except RuntimeError as exc:
                raise RuntimeError(f"Page {page_no}: {exc}") from exc
            png = io.BytesIO()
            overlay.save(png, format="PNG", optimize=True)
            page.insert_image(page.rect, stream=png.getvalue(), overlay=True)
            rendered_pages.append(page_no)

        out.parent.mkdir(parents=True, exist_ok=True)
        doc.save(str(out), garbage=4, deflate=True)
    finally:
        doc.close()
    return rendered_pages


def main() -> int:
    ap = argparse.ArgumentParser(description="Overlay handwriting-style answers on a PDF")
    ap.add_argument("input_pdf")
    ap.add_argument(
        "answers_json",
        help="Config with pages/entries plus optional font, seed, scale and output",
    )
    ap.add_argument(
        "output_pdf",
        nargs="?",
        default=None,
        help="Optional; falls back to \"output\" in the JSON, then <input>_handwritten.pdf",
    )
    ap.add_argument("--font", help="Overrides \"font\" in the JSON.")
    ap.add_argument("--seed", type=int, default=None, help="Overrides \"seed\" in the JSON")
    ap.add_argument("--scale", type=float, default=None, help="Overrides \"scale\" in the JSON (default 3.0)")
    args = ap.parse_args()

    cfg = load_config(args.answers_json)
    json_dir = Path(args.answers_json).resolve().parent

    if args.seed is not None:
        seed, seed_source = int(args.seed), "command line"
    elif "seed" in cfg:
        seed, seed_source = int(cfg["seed"]), "answers.json"
    else:
        seed, seed_source = 20260916, "default"

    if args.font:
        font_setting, font_source = args.font, "command line"
    elif cfg.get("font"):
        font_setting, font_source = str(cfg["font"]), "answers.json"
    else:
        font_setting, font_source = None, "auto-detected"
    all_text = json.dumps(cfg, ensure_ascii=False)
    font_path = find_font(font_setting, bool(CJK_RE.search(all_text)), search_dirs=[json_dir])

    if args.scale is not None:
        scale, scale_source = float(args.scale), "command line"
    elif "scale" in cfg:
        scale, scale_source = float(cfg["scale"]), "answers.json"
    else:
        scale, scale_source = 3.0, "default"
    if scale < 1.0 or scale > 6.0:
        raise ValueError(f"scale ({scale}, from {scale_source}) should be between 1 and 6")

    out, out_source = resolve_output(args, cfg)
    rendered_pages = export_handwritten_pdf(args.input_pdf, cfg, out, font_path, seed, scale)
    pages = ", ".join(str(page_no) for page_no in rendered_pages)
    print(f"Wrote:  {out}  [{out_source}]")
    print(f"Font:   {font_path}  [{font_source}]")
    print(f"Seed:   {seed}  [{seed_source}]")
    print(f"Scale:  {scale}  [{scale_source}]")
    print(f"Pages:  {pages}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
