"""Answers-config helpers shared by the desktop UI and renderer.

The on-disk format is the same JSON used by ``handwrite_pdf.py``:

* top level: ``seed``, optional ``font`` / ``scale`` / ``output``, ``defaults`` and ``pages``
* per page: ``page``, ``start_y``, optional ``defaults`` and the ``entries`` list
* per entry: ``text`` (or ``type: math``), ``blank_lines`` and optional overrides

The UI writes only the values the user touched.  Page defaults are therefore
kept sparse and continue to inherit from the top-level defaults.
"""
from __future__ import annotations

import copy
import json
import os
import re
from pathlib import Path
from typing import Any

NUMERIC_LIMITS: dict[str, tuple[float, float]] = {
    "x": (0.0, 540.0),
    "right": (40.0, 595.0),
    "start_y": (0.0, 800.0),
    "stop_y": (40.0, 842.0),
    "offset_x": (-100.0, 100.0),
    "offset_y": (-100.0, 100.0),
    "font_size": (5.0, 24.0),
    "line_height": (10.0, 48.0),
    "word_gap_scale": (0.4, 2.0),
    "angle_jitter": (0.0, 3.0),
    "x_jitter": (0.0, 3.0),
    "y_jitter": (0.0, 3.0),
    "size_jitter": (0.0, 0.2),
    "alpha_jitter": (0.0, 120.0),
    "line_gap_jitter": (0.0, 2.0),
    "box_pad": (0.0, 20.0),
    "script_size": (0.5, 0.9),
    "sup_shift": (0.2, 0.7),
    "sub_shift": (0.05, 0.45),
}

BOOLEAN_KEYS = ("underline", "box")
SEED_LIMITS = (0, 2_147_483_647)
SCALE_LIMITS = (1.0, 6.0)
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

DEFAULT_FONT = "ttf/ArchitectsDaughter-Regular.ttf"
DEFAULT_SEED = 20260916
DEFAULT_SCALE = 3.0

# Human readable labels for the numeric controls.
VALUE_LABELS: dict[str, str] = {
    "x": "Left (x)",
    "right": "Right boundary",
    "start_y": "Start (y)",
    "stop_y": "Stop (y)",
    "offset_x": "X offset",
    "offset_y": "Y offset",
    "font_size": "Font size",
    "line_height": "Line height",
    "word_gap_scale": "Word spacing",
    "angle_jitter": "Angle jitter",
    "x_jitter": "X jitter",
    "y_jitter": "Y jitter",
    "size_jitter": "Size jitter",
    "alpha_jitter": "Ink opacity jitter",
    "line_gap_jitter": "Line gap jitter",
    "box_pad": "Box padding",
    "script_size": "Script size",
    "sup_shift": "Superscript shift",
    "sub_shift": "Subscript shift",
}

VALUE_SUFFIXES: dict[str, str] = {
    "x": " pt",
    "right": " pt",
    "start_y": " pt",
    "stop_y": " pt",
    "offset_x": " pt",
    "offset_y": " pt",
    "font_size": " pt",
    "line_height": " pt",
    "box_pad": " pt",
    "angle_jitter": "°",
}

VALUE_STEPS: dict[str, float] = {
    "font_size": 0.1,
    "line_height": 0.1,
    "word_gap_scale": 0.01,
    "angle_jitter": 0.01,
    "x_jitter": 0.01,
    "y_jitter": 0.01,
    "size_jitter": 0.001,
    "alpha_jitter": 1.0,
    "line_gap_jitter": 0.01,
    "box_pad": 0.1,
    "script_size": 0.01,
    "sup_shift": 0.01,
    "sub_shift": 0.01,
}


def clean_number(value: float, decimals: int = 2) -> float | int:
    rounded = round(float(value), decimals)
    return int(rounded) if rounded.is_integer() else rounded


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, float(value)))


def limits_for_page(key: str, page_w: float, page_h: float) -> tuple[float, float]:
    """Return sensible limits for layout values on a concrete page size."""
    if key == "x":
        return 0.0, max(1.0, page_w - 20.0)
    if key == "right":
        return 20.0, max(21.0, page_w)
    if key == "start_y":
        return 0.0, max(1.0, page_h - 20.0)
    if key == "stop_y":
        return 20.0, max(21.0, page_h)
    return NUMERIC_LIMITS.get(key, (0.0, 100.0))


def base_defaults(page_w: float = 612.0, page_h: float = 792.0) -> dict[str, Any]:
    return {
        "x": 54.0,
        "right": clean_number(max(120.0, page_w - 70.0)),
        "start_y": 60.0,
        "stop_y": clean_number(max(120.0, page_h - 55.0)),
        "offset_x": 0.0,
        "offset_y": 0.0,
        "font_size": 11.5,
        "line_height": 20.0,
        "word_gap_scale": 1.0,
        "angle_jitter": 0.55,
        "x_jitter": 0.55,
        "y_jitter": 0.55,
        "size_jitter": 0.018,
        "alpha_jitter": 18.0,
        "line_gap_jitter": 0.18,
        "box_pad": 2.2,
        "underline": False,
        "box": False,
        "ink": "#263A63",
        "script_size": 0.72,
        "sup_shift": 0.42,
        "sub_shift": 0.24,
    }


def new_config(page_w: float = 612.0, page_h: float = 792.0) -> dict[str, Any]:
    return {
        "seed": DEFAULT_SEED,
        "font": DEFAULT_FONT,
        "scale": DEFAULT_SCALE,
        "defaults": base_defaults(page_w, page_h),
        "pages": [],
    }


def find_page_config(cfg: dict[str, Any], page_no: int) -> dict[str, Any] | None:
    for page_cfg in cfg.get("pages", []):
        try:
            if int(page_cfg.get("page", -1)) == int(page_no):
                return page_cfg
        except (TypeError, ValueError):
            continue
    return None


def answer_pages(cfg: dict[str, Any]) -> list[int]:
    pages: list[int] = []
    for page_cfg in cfg.get("pages", []):
        try:
            pages.append(int(page_cfg["page"]))
        except (KeyError, TypeError, ValueError):
            continue
    return pages


def resolved_values(
    cfg: dict[str, Any],
    page_no: int,
    page_w: float,
    page_h: float,
) -> dict[str, Any]:
    """Merge global + page defaults into the values shown by the controls."""
    page_cfg = find_page_config(cfg, page_no)
    defaults = dict(cfg.get("defaults", {}))
    if page_cfg:
        defaults.update(page_cfg.get("defaults", {}))

    fallback = base_defaults(page_w, page_h)
    values: dict[str, Any] = {}
    for key in NUMERIC_LIMITS:
        raw = defaults.get(key, fallback.get(key, 0.0))
        try:
            values[key] = float(raw)
        except (TypeError, ValueError):
            values[key] = float(fallback.get(key, 0.0))
    values["start_y"] = float(
        page_cfg.get("start_y", defaults.get("start_y", fallback["start_y"]))
        if page_cfg
        else defaults.get("start_y", fallback["start_y"])
    )
    for key in BOOLEAN_KEYS:
        values[key] = bool(defaults.get(key, fallback.get(key, False)))
    ink = str(defaults.get("ink", fallback["ink"]))
    values["ink"] = ink if COLOR_RE.fullmatch(ink) else fallback["ink"]
    try:
        values["seed"] = int(cfg.get("seed", DEFAULT_SEED))
    except (TypeError, ValueError):
        values["seed"] = DEFAULT_SEED
    try:
        values["scale"] = clamp(float(cfg.get("scale", DEFAULT_SCALE)), *SCALE_LIMITS)
    except (TypeError, ValueError):
        values["scale"] = DEFAULT_SCALE
    values["font"] = str(cfg.get("font") or DEFAULT_FONT)
    values["output"] = str(cfg.get("output") or "")
    values["has_answers"] = page_cfg is not None
    return values


def ensure_page(cfg: dict[str, Any], page_no: int, page_w: float, page_h: float) -> dict[str, Any]:
    page_cfg = find_page_config(cfg, page_no)
    if page_cfg is not None:
        return page_cfg
    defaults = dict(cfg.get("defaults", {}))
    page_cfg = {
        "page": int(page_no),
        "start_y": clean_number(defaults.get("start_y", 60.0)),
        "defaults": {},
        "entries": [],
    }
    cfg.setdefault("pages", []).append(page_cfg)
    cfg["pages"].sort(key=lambda p: int(p.get("page", 0)))
    return page_cfg


def _page_number(page_cfg: dict[str, Any], default: int = -1) -> int:
    try:
        return int(page_cfg.get("page", default))
    except (TypeError, ValueError):
        return default


def remove_page(cfg: dict[str, Any], page_no: int) -> None:
    cfg["pages"] = [p for p in cfg.get("pages", []) if _page_number(p) != int(page_no)]


def set_page_value(
    cfg: dict[str, Any],
    page_no: int,
    key: str,
    value: Any,
    page_w: float,
    page_h: float,
) -> None:
    """Write one control value into the config in its canonical location."""
    if key == "seed":
        cfg["seed"] = int(clamp(float(value), *SEED_LIMITS))
        return
    if key == "scale":
        cfg["scale"] = clean_number(clamp(float(value), *SCALE_LIMITS))
        return
    if key == "font":
        cfg["font"] = str(value)
        return
    if key == "output":
        cfg["output"] = str(value)
        return

    page_cfg = ensure_page(cfg, page_no, page_w, page_h)
    if key in BOOLEAN_KEYS:
        page_cfg.setdefault("defaults", {})[key] = bool(value)
        return
    if key == "ink":
        text = str(value)
        if COLOR_RE.fullmatch(text):
            page_cfg.setdefault("defaults", {})[key] = text
        return
    if key == "start_y":
        low, high = limits_for_page("start_y", page_w, page_h)
        page_cfg["start_y"] = clean_number(clamp(float(value), low, high))
        return
    if key in NUMERIC_LIMITS:
        low, high = limits_for_page(key, page_w, page_h)
        page_cfg.setdefault("defaults", {})[key] = clean_number(clamp(float(value), low, high))
        return


def set_entries(cfg: dict[str, Any], page_no: int, entries: list[dict[str, Any]], page_w: float, page_h: float) -> None:
    page_cfg = ensure_page(cfg, page_no, page_w, page_h)
    page_cfg["entries"] = copy.deepcopy(entries)


def entries_for(cfg: dict[str, Any], page_no: int) -> list[dict[str, Any]]:
    page_cfg = find_page_config(cfg, page_no)
    if page_cfg is None:
        return []
    entries = page_cfg.get("entries", [])
    return copy.deepcopy(entries) if isinstance(entries, list) else []


def clear_page_overrides(cfg: dict[str, Any], page_no: int) -> None:
    page_cfg = find_page_config(cfg, page_no)
    if page_cfg is None:
        return
    page_cfg["defaults"] = {}
    page_cfg.pop("start_y", None)


def copy_style_to_all_pages(cfg: dict[str, Any], source_page: int) -> int:
    source = find_page_config(cfg, source_page)
    if source is None:
        return 0
    style = copy.deepcopy(source.get("defaults", {}))
    start_y = source.get("start_y")
    count = 0
    for page_cfg in cfg.get("pages", []):
        if _page_number(page_cfg) == int(source_page):
            continue
        page_cfg["defaults"] = copy.deepcopy(style)
        if start_y is not None:
            page_cfg["start_y"] = start_y
        count += 1
    return count


def load_answers(path: Path | str) -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as handle:
        cfg = json.load(handle)
    if not isinstance(cfg, dict):
        raise ValueError("The answers file must contain a JSON object.")
    if not isinstance(cfg.get("pages"), list):
        raise ValueError("The answers file must contain a 'pages' list.")
    return cfg


def save_answers(path: Path | str, cfg: dict[str, Any]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(cfg, ensure_ascii=False, indent=2) + "\n"
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, target)


def pretty_json(cfg: dict[str, Any]) -> str:
    return json.dumps(cfg, ensure_ascii=False, indent=2)


def config_text_blob(cfg: dict[str, Any]) -> str:
    return json.dumps(cfg, ensure_ascii=False)


def validate_against_pdf(cfg: dict[str, Any], page_count: int) -> list[str]:
    """Return human-readable warnings for pages that do not fit the PDF."""
    warnings: list[str] = []
    seen: set[int] = set()
    for page_cfg in cfg.get("pages", []):
        try:
            page_no = int(page_cfg.get("page"))
        except (TypeError, ValueError):
            warnings.append("A page entry has no valid 'page' number and will be skipped.")
            continue
        if page_no in seen:
            warnings.append(f"Page {page_no} is configured more than once.")
        seen.add(page_no)
        if not 1 <= page_no <= page_count:
            warnings.append(f"Page {page_no} is outside this PDF (1-{page_count}).")
    return warnings


def entry_summary(entry: dict[str, Any], limit: int = 64) -> str:
    if "blank_lines" in entry:
        count = entry.get("blank_lines", 1)
        return f"Blank space × {count}"
    text = str(entry.get("text", "")).replace("\n", " ").strip()
    if len(text) > limit:
        text = text[: limit - 1] + "…"
    if str(entry.get("type", "text")) == "math":
        return f"Math · {text or '(empty)'}"
    return text or "(empty text)"
