"""Font discovery for the desktop font picker.

Bundled fonts ship under ``ttf/`` and are referenced by their relative path so
an answers file stays portable.  System fonts are referenced by absolute path.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from handwrite_pdf import resource_root

FONT_EXTENSIONS = {".ttf", ".otf", ".ttc"}


def _pretty(stem: str) -> str:
    text = stem.replace("_", " ").replace("-", " ").strip()
    # Split CamelCase into words, keeping acronyms readable.
    out: list[str] = []
    for index, char in enumerate(text):
        if index and char.isupper() and text[index - 1].islower():
            out.append(" ")
        out.append(char)
    return "".join(out).strip()


@lru_cache(maxsize=1)
def bundled_fonts() -> dict[str, str]:
    """Map a friendly label to a path relative to the resource root."""
    root = resource_root()
    ttf_dir = root / "ttf"
    result: dict[str, str] = {}
    if not ttf_dir.is_dir():
        return result
    for path in sorted(ttf_dir.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in FONT_EXTENSIONS:
            continue
        relative = path.relative_to(root).as_posix()
        label = _pretty(path.stem)
        result[label] = relative
    return result


@lru_cache(maxsize=1)
def system_fonts() -> dict[str, str]:
    result: dict[str, str] = {}
    bases = [
        Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts",
    ]
    for base in bases:
        if not base.is_dir():
            continue
        for path in sorted(base.iterdir()):
            if not path.is_file() or path.suffix.lower() not in FONT_EXTENSIONS:
                continue
            label = f"System · {_pretty(path.stem)}"
            # Keep the first spelling if the same font exists twice.
            result.setdefault(label, str(path))
    return result


def available_fonts() -> dict[str, str]:
    """All pickable fonts: bundled first, then installed system fonts."""
    return bundled_fonts() | system_fonts()


def label_for_path(font_setting: str) -> str | None:
    """Find the picker label for a config value (relative bundled path or absolute)."""
    if not font_setting:
        return None
    root = resource_root()
    candidate = Path(font_setting)
    if not candidate.is_absolute():
        candidate = root / candidate
    try:
        target = candidate.resolve()
    except OSError:
        target = candidate
    for label, value in available_fonts().items():
        value_path = Path(value)
        if not value_path.is_absolute():
            value_path = root / value_path
        try:
            if value_path.resolve() == target:
                return label
        except OSError:
            continue
    return None
