#!/usr/bin/env python3
"""Local live preview for the handwritten-PDF overlay.

Every PDF page can be browsed. The server renders the selected page in memory
and serves a temporary PNG; the writing region, line separators and coordinate
grid are drawn by the browser as a live overlay, so boundary sliders give
immediate feedback. Parameter changes are saved back into the answers JSON in
real time (only defaults/start_y/seed/font; the answer entries are never
modified), and each answer page keeps its own settings. Export the final PDF
with ``handwrite_pdf.py`` as usual.

Example:
    .venv/bin/python live_preview.py homework.pdf examples/multi_page_answers.json
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import fitz  # PyMuPDF
from PIL import Image

from handwrite_pdf import CJK_RE, compose_entry, find_font, load_config


PAGE_NUMERIC_LIMITS = {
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
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")



def available_fonts() -> dict[str, str]:
    """Expose only existing local fonts in the UI, rather than arbitrary paths."""
    project_root = Path(__file__).resolve().parent
    project_fonts = {
        path.relative_to(project_root).as_posix(): str(path)
        for path in sorted((project_root / "ttf").rglob("*"))
        if path.is_file() and path.suffix.lower() in {".ttf", ".otf", ".ttc"}
    }
    system_fonts = {
        "Comic Sans MS": "/System/Library/Fonts/Supplemental/Comic Sans MS.ttf",
        "Bradley Hand Bold": "/System/Library/Fonts/Supplemental/Bradley Hand Bold.ttf",
        "Kailasa": "/System/Library/Fonts/Supplemental/Kailasa.ttc",
        "Fang Zheng Xing Kai": "/Users/nemoyu/Library/Fonts/方正字迹-吕建德行楷简体.ttf",
        "LXGW Neo ZhiSong": "/Users/nemoyu/Library/Fonts/LXGWNeoZhiSongCHS.ttf",
    }
    return project_fonts | {label: str(path) for label, path in system_fonts.items() if Path(path).is_file()}


class PreviewRenderer:
    def __init__(self, input_pdf: Path, answers_json: Path, preview_scale: float) -> None:
        self.input_pdf = input_pdf
        self.answers_json = answers_json
        self.preview_scale = preview_scale
        self.fonts = available_fonts()
        self.lock = threading.Lock()
        self._page_count: int | None = None
        # Snapshot for the reset button: values as they were when the server started.
        self._original_config_text = answers_json.read_text(encoding="utf-8")

    def current_fonts(self) -> dict[str, str]:
        """Rescan project fonts so the picker follows changes to ttf/ immediately."""
        self.fonts = available_fonts()
        return self.fonts

    def config(self) -> dict[str, Any]:
        return load_config(str(self.answers_json))

    def page_count(self) -> int:
        """Total pages in the source PDF, so every page can be previewed."""
        if self._page_count is None:
            with fitz.open(self.input_pdf) as doc:
                self._page_count = len(doc)
        return self._page_count

    def page_numbers(self) -> list[int]:
        return [int(page["page"]) for page in self.config()["pages"]]

    @staticmethod
    def _find_page_config(cfg: dict[str, Any], page_no: int) -> dict[str, Any] | None:
        for page_cfg in cfg["pages"]:
            if int(page_cfg["page"]) == page_no:
                return page_cfg
        return None

    def state(self, page_no: int) -> dict[str, Any]:
        if not 1 <= page_no <= self.page_count():
            raise ValueError(f"Page must be between 1 and {self.page_count()}")
        cfg = self.config()
        page_cfg = self._find_page_config(cfg, page_no) or {}
        has_answers = bool(page_cfg)
        defaults = dict(cfg.get("defaults", {}))
        defaults.update(page_cfg.get("defaults", {}))
        fonts = self.current_fonts()
        with fitz.open(self.input_pdf) as doc:
            page_rect = doc[page_no - 1].rect
        configured_font = Path(str(cfg.get("font", defaults.get("font", "")))).expanduser()
        if not configured_font.is_absolute():
            configured_font = Path(__file__).resolve().parent / configured_font
        font_label = next(
            (label for label, path in fonts.items() if Path(path).resolve() == configured_font.resolve()),
            next(iter(fonts), ""),
        )
        values: dict[str, Any] = {
            "x": defaults.get("x", 54.0),
            "right": defaults.get("right", float(page_rect.width) - 70.0),
            "start_y": page_cfg.get("start_y", defaults.get("start_y", 60.0)),
            "stop_y": defaults.get("stop_y", float(page_rect.height) - 55.0),
            "offset_x": defaults.get("offset_x", 0.0),
            "offset_y": defaults.get("offset_y", 0.0),
            "font_size": defaults.get("font_size", 11.5),
            "line_height": defaults.get("line_height", 20.0),
            "word_gap_scale": defaults.get("word_gap_scale", 1.0),
            "angle_jitter": defaults.get("angle_jitter", 0.55),
            "x_jitter": defaults.get("x_jitter", 0.55),
            "y_jitter": defaults.get("y_jitter", 0.55),
            "size_jitter": defaults.get("size_jitter", 0.018),
            "alpha_jitter": defaults.get("alpha_jitter", 18),
            "line_gap_jitter": defaults.get("line_gap_jitter", 0.18),
            "box_pad": defaults.get("box_pad", 2.2),
            "script_size": defaults.get("script_size", 0.72),
            "sup_shift": defaults.get("sup_shift", 0.42),
            "sub_shift": defaults.get("sub_shift", 0.24),
            "underline": bool(defaults.get("underline", False)),
            "box": bool(defaults.get("box", False)),
            "ink": defaults.get("ink", "#263A63"),
            "seed": int(cfg.get("seed", 20260916)),
        }
        return {
            "pages": list(range(1, self.page_count() + 1)),
            "answer_pages": self.page_numbers(),
            "page_count": self.page_count(),
            "has_answers": has_answers,
            "page": page_no,
            "page_width": float(page_rect.width),
            "page_height": float(page_rect.height),
            "values": values,
            "font": font_label,
            "fonts": list(fonts),
            "font_paths": fonts,
        }

    def clean_overrides(self, raw: dict[str, Any]) -> tuple[int, dict[str, Any], str, str, int]:
        fonts = self.current_fonts()
        page_no = int(raw.get("page", 0))
        if not 1 <= page_no <= self.page_count():
            raise ValueError(f"Page must be between 1 and {self.page_count()}")

        overrides: dict[str, Any] = {}
        for key, (low, high) in PAGE_NUMERIC_LIMITS.items():
            if key not in raw:
                continue
            value = float(raw[key])
            overrides[key] = max(low, min(high, value))

        if overrides.get("right", float("inf")) <= overrides.get("x", float("-inf")) + 20:
            raise ValueError("Right boundary must be at least 20 PDF points beyond the left coordinate")

        for key in BOOLEAN_KEYS:
            if key in raw:
                overrides[key] = bool(raw[key])

        ink = raw.get("ink")
        if isinstance(ink, str) and COLOR_RE.fullmatch(ink):
            overrides["ink"] = ink

        font_label = str(raw.get("font", ""))
        if font_label not in fonts:
            font_label = "Comic Sans MS" if "Comic Sans MS" in fonts else next(iter(fonts))
        seed = int(raw.get("seed", 20260916))
        seed = max(SEED_LIMITS[0], min(SEED_LIMITS[1], seed))
        return page_no, overrides, fonts[font_label], font_label, seed

    def save(self, raw: dict[str, Any]) -> dict[str, Any]:
        """Write the current control values back into the answers JSON.

        Only the page's defaults/start_y and the top-level seed and font are
        touched; the answer entries are never modified. Pages without an
        answer configuration are left alone.
        """
        page_no, overrides, font_path, font_label, seed = self.clean_overrides(raw)
        with self.lock:
            cfg = self.config()
            page_cfg = self._find_page_config(cfg, page_no)
            if page_cfg is None:
                return {"saved": False, "reason": "page has no answer configuration"}
            for key, value in overrides.items():
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    overrides[key] = self._clean_number(value)
            start_y = overrides.pop("start_y", None)
            if start_y is not None:
                page_cfg["start_y"] = start_y
            page_defaults = page_cfg.setdefault("defaults", {})
            page_defaults.update(overrides)
            cfg["seed"] = seed
            if font_label.lower().endswith((".ttf", ".otf", ".ttc")):
                # Project fonts are keyed by their relative path; keep it portable.
                cfg["font"] = font_label
            else:
                cfg["font"] = font_path
            self._write_config(cfg)
            return {"saved": True}

    @staticmethod
    def _clean_number(value: float) -> float | int:
        """Keep saved JSON tidy: two decimals at most, integers without '.0'."""
        rounded = round(float(value), 2)
        return int(rounded) if rounded.is_integer() else rounded

    def reset_page(self, page_no: int) -> None:
        """Restore one page's saved values to the config from server start."""
        if not 1 <= page_no <= self.page_count():
            raise ValueError(f"Page must be between 1 and {self.page_count()}")
        original = json.loads(self._original_config_text)
        with self.lock:
            cfg = self.config()
            original_page = self._find_page_config(original, page_no)
            if original_page is None:
                cfg["pages"] = [p for p in cfg["pages"] if int(p["page"]) != page_no]
            else:
                for index, candidate in enumerate(cfg["pages"]):
                    if int(candidate["page"]) == page_no:
                        cfg["pages"][index] = copy.deepcopy(original_page)
                        break
                else:
                    cfg["pages"].append(copy.deepcopy(original_page))
            self._write_config(cfg)

    def _write_config(self, cfg: dict[str, Any]) -> None:
        """Atomically rewrite the answers JSON, skipping no-op writes."""
        text = json.dumps(cfg, ensure_ascii=False, indent=2) + "\n"
        current = self.answers_json.read_text(encoding="utf-8") if self.answers_json.exists() else ""
        if current == text:
            return
        tmp_path = self.answers_json.with_name(self.answers_json.name + ".tmp")
        tmp_path.write_text(text, encoding="utf-8")
        os.replace(tmp_path, self.answers_json)

    def render(self, raw: dict[str, Any]) -> bytes:
        page_no, overrides, font_path, _font_label, seed = self.clean_overrides(raw)
        with self.lock:
            cfg = self.config()

            doc = fitz.open(self.input_pdf)
            try:
                # The same deterministic sequence used by handwrite_pdf.py.
                import random

                rng = random.Random(seed)
                answer_pages = {int(page["page"]): page for page in cfg["pages"]}
                target_page = doc[page_no - 1]
                target_overlay: Image.Image | None = None
                if page_no in answer_pages:
                    # Render preceding configured pages to invisible overlays as well. This advances
                    # the seeded RNG exactly as a complete export does, so page 4/5/7 previews match.
                    for configured_page in cfg["pages"]:
                        current_page_no = int(configured_page["page"])
                        page = doc[current_page_no - 1]
                        w_pt, h_pt = float(page.rect.width), float(page.rect.height)
                        overlay = Image.new(
                            "RGBA",
                            (round(w_pt * self.preview_scale), round(h_pt * self.preview_scale)),
                            (0, 0, 0, 0),
                        )
                        defaults = dict(cfg.get("defaults", {}))
                        defaults.update(configured_page.get("defaults", {}))
                        if current_page_no == page_no:
                            defaults.update(overrides)
                        cursor_y = float(
                            overrides.get("start_y", configured_page.get("start_y", defaults.get("start_y", 60.0)))
                            if current_page_no == page_no
                            else configured_page.get("start_y", defaults.get("start_y", 60.0))
                        )
                        cursor_y += float(defaults.get("offset_y", 0.0))
                        for entry in configured_page.get("entries", []):
                            cursor_y = compose_entry(
                                overlay,
                                entry,
                                defaults,
                                w_pt,
                                h_pt,
                                self.preview_scale,
                                rng,
                                font_path,
                                cursor_y,
                            )
                        if current_page_no == page_no:
                            target_overlay = overlay
                            break

                pixmap = target_page.get_pixmap(
                    matrix=fitz.Matrix(self.preview_scale, self.preview_scale), alpha=False
                )
                base = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples).convert("RGBA")
                if target_overlay is not None:
                    base.alpha_composite(target_overlay)
                result = BytesIO()
                base.convert("RGB").save(result, format="PNG", optimize=True)
                return result.getvalue()
            finally:
                doc.close()


HTML = r"""<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>手写 PDF 实时预览</title>
<style>
  :root { color-scheme: light; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background:#f4f6fb; color:#17202f; }
  * { box-sizing:border-box; } body { margin:0; min-height:100vh; display:grid; grid-template-columns:600px 1fr; }
  aside { padding:22px 20px 30px; background:#fff; border-right:1px solid #dfe4ee; overflow:auto; }
  h1 { font-size:19px; margin:0 0 7px; } .intro { margin:0 0 18px; font-size:13px; color:#556274; line-height:1.55; }
  label { display:block; font-size:12px; font-weight:650; margin:12px 0 6px; } select, input[type=color], input[type=number] { width:100%; height:34px; border:1px solid #cbd4e2; border-radius:7px; background:#fff; color:#17202f; }
  .section { margin:17px -4px 0; border:1px solid #e0e6ef; border-radius:9px; overflow:hidden; } .section h2 { margin:0; padding:9px 10px; font-size:13px; background:#f7f9fc; color:#263a63; }
  .controls { padding:2px 10px 10px; display:grid; grid-template-columns:1fr 1fr; column-gap:16px; align-items:start; }
  .control { min-width:0; } .controls label { margin:9px 0 4px; }
  .row { display:grid; grid-template-columns:1fr 74px; gap:8px; align-items:center; } input[type=range] { width:100%; accent-color:#263a63; } input[type=number] { font:12px ui-monospace, SFMono-Regular, Menlo, monospace; padding:0 7px; }
  .check { display:flex; align-items:center; gap:8px; margin:12px 0 4px; font-size:12px; font-weight:650; } .check input { width:15px; height:15px; accent-color:#263a63; }
  button { width:100%; margin-top:16px; border:1px solid #bdc9dc; background:#fff; color:#263a63; border-radius:7px; height:36px; font-weight:650; cursor:pointer; }
  .note { margin-top:15px; padding:10px; border-radius:8px; background:#f2f5fa; color:#5a687d; font-size:12px; line-height:1.5; }
  details { margin-top:14px; border:1px solid #dfe4ee; border-radius:8px; padding:8px 10px; } summary { cursor:pointer; color:#263a63; font-size:12px; font-weight:650; } pre { margin:9px 0 0; max-height:260px; overflow:auto; font-size:11px; line-height:1.35; white-space:pre-wrap; }
  main { padding:24px; overflow:auto; } .status { font-size:13px; color:#58677b; margin:0 auto 14px; max-width:1100px; }
  .error { max-width:1100px; margin:0 auto 14px; color:#b42318; white-space:pre-wrap; font-size:13px; } .error[hidden] { display:none; }
  .preview { max-width:1100px; margin:auto; min-height:300px; background:#fff; border:1px solid #dfe4ee; box-shadow:0 8px 30px #22334a12; }
  #stage { position:relative; } #sheet { display:block; width:100%; height:auto; } #sheet:not([src]) { display:none; }
  #guides { position:absolute; inset:0; width:100%; height:100%; pointer-events:none; }
  #guides text { font-family:ui-monospace, SFMono-Regular, Menlo, monospace; }
  @media (max-width: 1000px) { body { grid-template-columns:1fr; } aside { border-right:0; border-bottom:1px solid #dfe4ee; } .controls { grid-template-columns:1fr; } main { padding:14px; } }
</style>
<aside>
  <h1>手写 PDF 实时预览</h1>
  <p class="intro">所有数值单位均为 PDF 点（pt）。页面选择器覆盖 PDF 全部页面，标注“有答案”的页才会叠加手写内容。每个答案页的参数单独记忆并<strong>实时写回答案 JSON</strong>（选择器中以 ✎ 标记）；拖动边界滑杆时，预览会实时高亮对应边界并显示当前数值。原 PDF 与答案条目内容不会被修改。</p>
  <label for="page">页面 / Page</label><select id="page"></select>
  <label for="font">字体 / Font</label><select id="font"></select>
  <label for="ink">墨水颜色 / Ink colour</label><input id="ink" type="color">
  <div id="groups"></div>
  <button id="reset" type="button">恢复本页启动时的值 / Reset page to startup values</button>
  <details><summary>当前参数 JSON（已自动保存）/ Current settings (auto-saved)</summary><pre id="settings"></pre></details>
  <button id="copy" type="button">复制本页 JSON / Copy page JSON</button>
  <div class="note">参数调整会实时写回答案 JSON（只改 defaults / start_y / seed / font，条目内容不受影响）；确认效果后直接运行 <code>handwrite_pdf.py</code> 即可导出正式 PDF。“恢复本页启动时的值”会把当前页的参数还原到本次服务启动时的状态。“预览辅助”的显示区域、行间分割线和坐标网格只是浏览器中的覆盖层，不会写入配置，也不会出现在导出的 PDF 中。</div>
</aside>
<main><p id="status" class="status">正在加载预览 / Loading preview…</p><div id="error" class="error" hidden></div><div id="preview" class="preview"><div id="stage"><img id="sheet" alt="手写 PDF 实时预览"><svg id="guides" preserveAspectRatio="none"></svg></div></div></main>
<script>
const groups = [
  ['layout', '页面位置 / Page layout', [
    ['x', '左侧起点', 'Left coordinate', 0, 540, 1], ['right', '右侧边界', 'Right boundary', 40, 595, 1],
    ['start_y', '起始高度', 'Start Y', 0, 800, 1], ['stop_y', '停止高度', 'Stop Y', 40, 842, 1],
    ['offset_x', '整体左右平移', 'Horizontal offset', -100, 100, 1], ['offset_y', '整体上下平移', 'Vertical offset', -100, 100, 1]
  ]],
  ['type', '文字排版 / Typography', [
    ['font_size', '正文大小', 'Body size', 5, 24, .1], ['line_height', '行高', 'Line height', 10, 48, .1],
    ['word_gap_scale', '词间距倍率', 'Word-gap scale', .4, 2, .01], ['script_size', '上下标字号比例', 'Script size factor', .5, .9, .01],
    ['sup_shift', '上标抬升', 'Superscript raise', .2, .7, .01], ['sub_shift', '下标下沉', 'Subscript drop', .05, .45, .01]
  ]],
  ['hand', '笔迹变化 / Handwriting variation', [
    ['angle_jitter', '旋转抖动', 'Angle jitter', 0, 3, .05], ['x_jitter', '水平抖动', 'Horizontal jitter', 0, 3, .05],
    ['y_jitter', '垂直抖动', 'Vertical jitter', 0, 3, .05], ['size_jitter', '字号抖动', 'Size jitter', 0, .2, .005],
    ['alpha_jitter', '墨色深浅变化', 'Ink opacity jitter', 0, 120, 1], ['line_gap_jitter', '行距抖动', 'Line-gap jitter', 0, 2, .02]
  ]],
  ['deco', '装饰与随机性 / Decoration and randomness', [
    ['box_pad', '方框内边距', 'Box padding', 0, 20, .1], ['seed', '随机种子', 'Random seed', 0, 2147483647, 1, 'number']
  ]]
];
const toggles = [['underline', '所有条目下划线', 'Underline all entries'], ['box', '所有条目方框', 'Box all entries']];
const aidSpecs = [
  ['show_region', '显示区域', 'Writing region', true],
  ['show_lines', '行间分割线', 'Line separators', true],
  ['show_grid', '坐标网格', 'Coordinate grid', false]
];
const state = {}; let debounce; let saveTimer; let saveDirty = false;
const pageStore = {};
const $ = id => document.getElementById(id);
const numericSpecs = groups.flatMap(([, , specs]) => specs);
const EDGE_OF = { x: 'left', offset_x: 'left', right: 'right', start_y: 'top', offset_y: 'top', stop_y: 'bottom' };
function fieldLabel(zh, en) { return zh + ' / ' + en; }
function addRange(spec, container) {
  const [id, zh, en, min, max, step, kind] = spec;
  const wrap = document.createElement('div');
  wrap.className = 'control';
  wrap.innerHTML = '<label for="' + id + '">' + fieldLabel(zh, en) + '</label><div class="row"><input id="' + id + '" type="' + (kind === 'number' ? 'number' : 'range') + '" min="' + min + '" max="' + max + '" step="' + step + '">' + (kind === 'number' ? '<span></span>' : '<input id="' + id + '-number" type="number" min="' + min + '" max="' + max + '" step="' + step + '">') + '</div>';
  container.append(wrap); const input = $(id); const number = $(id + '-number');
  function apply(value) {
    const numeric = Number(value); if (!Number.isFinite(numeric)) return;
    state[id] = numeric; input.value = numeric; if (number) number.value = numeric;
    if (EDGE_OF[id]) state.active_edge = id;
    updateSettings(); savePageSnapshot(); drawGuides(); queueRender(); queueSave();
  }
  input.oninput = () => apply(input.value);
  input.onchange = () => { apply(input.value); state.active_edge = null; drawGuides(); render(); };
  if (number) number.onchange = () => { apply(number.value); state.active_edge = null; drawGuides(); render(); };
}
function buildControls() {
  for (const [, title, specs] of groups) { const section = document.createElement('section'); section.className = 'section'; section.innerHTML = '<h2>' + title + '</h2><div class="controls"></div>'; $('groups').append(section); const controls = section.querySelector('.controls'); specs.forEach(spec => addRange(spec, controls)); }
  const section = document.createElement('section'); section.className = 'section'; section.innerHTML = '<h2>装饰开关 / Decoration switches</h2><div class="controls" id="toggles"></div>'; $('groups').append(section);
  for (const [id, zh, en] of toggles) { const label = document.createElement('label'); label.className = 'check'; label.innerHTML = '<input id="' + id + '" type="checkbox"><span>' + fieldLabel(zh, en) + '</span>'; $('toggles').append(label); $(id).onchange = () => { state[id] = $(id).checked; updateSettings(); savePageSnapshot(); queueRender(); queueSave(); }; }
}
buildControls();
function buildAids() {
  const section = document.createElement('section'); section.className = 'section';
  section.innerHTML = '<h2>预览辅助 / Preview aids</h2><div class="controls" id="aids"></div>';
  $('groups').append(section);
  for (const [id, zh, en, def] of aidSpecs) {
    const label = document.createElement('label'); label.className = 'check';
    label.innerHTML = '<input id="' + id + '" type="checkbox" ' + (def ? 'checked' : '') + '><span>' + fieldLabel(zh, en) + '</span>';
    $('aids').append(label); state[id] = def;
    $(id).onchange = () => { state[id] = $(id).checked; drawGuides(); };
  }
  const wrap = document.createElement('div'); wrap.className = 'control';
  wrap.innerHTML = '<label for="zoom">预览缩放 / Preview zoom</label><div class="row"><input id="zoom" type="range" min="60" max="180" step="10"><input id="zoom-number" type="number" min="60" max="180" step="10"></div>';
  $('aids').append(wrap);
  const zoom = $('zoom'); const zoomNumber = $('zoom-number');
  function applyZoom(value) {
    const z = Math.max(60, Math.min(180, Number(value) || 100));
    zoom.value = z; zoomNumber.value = z;
    $('preview').style.maxWidth = (11 * z) + 'px';
  }
  zoom.oninput = () => applyZoom(zoom.value); zoomNumber.onchange = () => applyZoom(zoomNumber.value);
  applyZoom(100);
}
buildAids();
function updateSettings() {
  const defaults = {}; for (const [id] of numericSpecs) if (id !== 'start_y' && id !== 'seed') defaults[id] = state[id];
  for (const [id] of toggles) defaults[id] = state[id]; defaults.ink = state.ink;
  $('settings').textContent = JSON.stringify({ seed: state.seed, font: state.font_paths && state.font_paths[state.font] || state.font, page: state.page, start_y: state.start_y, defaults: defaults }, null, 2);
}
function pageLabel(p) {
  const marked = state.answer_pages && state.answer_pages.includes(p) ? ' · 有答案' : '';
  return '第 ' + p + ' 页 / Page ' + p + marked + (pageStore[p] ? ' ✎' : '');
}
function refreshPageMarks() { for (const option of $('page').options) option.textContent = pageLabel(Number(option.value)); }
function savePageSnapshot() {
  if (state.page == null || !state.answer_pages) return;
  const values = {};
  for (const [id] of numericSpecs) values[id] = state[id];
  for (const [id] of toggles) values[id] = state[id];
  values.ink = state.ink;
  pageStore[state.page] = { values: values, font: state.font };
  refreshPageMarks();
}
function drawGuides() {
  const svg = $('guides');
  const W = Number(state.page_width); const H = Number(state.page_height);
  if (!W || !H) return;
  svg.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
  const left = Number(state.x) + Number(state.offset_x || 0);
  const right = Number(state.right);
  const top = Number(state.start_y) + Number(state.offset_y || 0);
  const bottom = Number(state.stop_y);
  const lh = Number(state.line_height);
  const regionOk = right > left && bottom > top;
  const out = [];
  if (state.show_region && regionOk) {
    out.push('<rect x="' + left + '" y="' + top + '" width="' + (right - left) + '" height="' + (bottom - top) + '" fill="rgba(38,58,99,0.06)"/>');
  }
  if (state.show_grid) {
    for (let gx = 50; gx <= W; gx += 50) {
      out.push('<line x1="' + gx + '" y1="0" x2="' + gx + '" y2="' + H + '" stroke="rgba(200,40,40,0.35)" stroke-width="0.6"/>');
      out.push('<text x="' + (gx + 1.5) + '" y="6" font-size="5.5" fill="rgba(170,20,20,0.85)">' + gx + '</text>');
    }
    for (let gy = 50; gy <= H; gy += 50) {
      out.push('<line x1="0" y1="' + gy + '" x2="' + W + '" y2="' + gy + '" stroke="rgba(30,90,200,0.3)" stroke-width="0.6"/>');
      out.push('<text x="1.5" y="' + (gy - 1.5) + '" font-size="5.5" fill="rgba(20,70,170,0.85)">' + gy + '</text>');
    }
  }
  if (state.show_region && regionOk) {
    out.push('<rect x="' + left + '" y="' + top + '" width="' + (right - left) + '" height="' + (bottom - top) + '" fill="none" stroke="rgba(208,48,42,0.75)" stroke-width="0.9" stroke-dasharray="5 3.5"/>');
  }
  if (state.show_lines && regionOk && lh > 0) {
    let index = 1;
    for (let y = top; y <= bottom + 1e-6; y += lh, index++) {
      out.push('<line x1="' + left + '" y1="' + y + '" x2="' + right + '" y2="' + y + '" stroke="rgba(28,108,216,0.28)" stroke-width="0.5"/>');
      if (y + lh / 2 <= bottom) out.push('<text x="' + (left - 2.5) + '" y="' + (y + lh / 2 + 2) + '" font-size="6" text-anchor="end" fill="rgba(28,108,216,0.6)">' + index + '</text>');
    }
  }
  const edge = state.active_edge && EDGE_OF[state.active_edge];
  if (edge) {
    const value = Math.round(Number(state[state.active_edge]) * 10) / 10;
    let x1; let y1; let x2; let y2; let bx; let by; let anchor;
    if (edge === 'left' || edge === 'right') {
      const ex = edge === 'left' ? left : right;
      x1 = ex; x2 = ex; y1 = top; y2 = bottom;
      anchor = ex + 70 > W ? 'end' : 'start';
      bx = anchor === 'start' ? ex + 3 : ex - 3;
      by = Math.min(bottom - 3, Math.max(10, top + 10));
    } else {
      const ey = edge === 'top' ? top : bottom;
      y1 = ey; y2 = ey; x1 = left; x2 = right;
      anchor = 'start'; bx = left + 3;
      by = edge === 'top' ? ey + 9 : ey - 3;
    }
    out.push('<line x1="' + x1 + '" y1="' + y1 + '" x2="' + x2 + '" y2="' + y2 + '" stroke="#d92d20" stroke-width="1.6" stroke-opacity="0.85"/>');
    out.push('<text x="' + bx + '" y="' + by + '" font-size="7" text-anchor="' + anchor + '" fill="#d92d20" font-weight="600">' + state.active_edge + ' = ' + value + '</text>');
  }
  svg.innerHTML = out.join('');
}
function setControls(data) {
  state.page = data.page; state.font = data.font; state.font_paths = data.font_paths;
  state.has_answers = data.has_answers; state.answer_pages = data.answer_pages;
  state.page_width = data.page_width; state.page_height = data.page_height;
  state.active_edge = null;
  $('page').replaceChildren(...data.pages.map(p => new Option(pageLabel(p), p, false, p === data.page)));
  $('font').replaceChildren(...data.fonts.map(f => new Option(f, f, false, f === data.font)));
  for (const [id] of numericSpecs) { const value = data.values[id]; state[id] = value; $(id).value = value; if ($(id + '-number')) $(id + '-number').value = value; }
  for (const [id] of toggles) { state[id] = Boolean(data.values[id]); $(id).checked = state[id]; }
  state.ink = data.values.ink || '#263a63'; $('ink').value = state.ink;
  updateSettings(); drawGuides();
}
async function requestState(page) { const r = await fetch('/api/state?page=' + page); if (!r.ok) throw new Error(await r.text()); return r.json(); }
async function render() {
  clearTimeout(debounce); $('error').hidden = true;
  $('status').textContent = '正在渲染临时预览 / Rendering temporary preview…';
  try {
    const r = await fetch('/api/render', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(state) });
    if (!r.ok) throw new Error(await r.text());
    const data = await r.json();
    $('sheet').src = data.image_url;
    $('status').textContent = state.has_answers === false ? '本页无答案配置，显示原始页面 / No answers configured; showing the original page.' : '预览已更新 / Preview is current.';
  } catch (err) {
    $('error').textContent = err.message; $('error').hidden = false;
    $('status').textContent = '预览失败 / Preview failed.';
  }
}
function queueRender() { clearTimeout(debounce); debounce = setTimeout(render, 250); }
async function saveNow() {
  if (!saveDirty || state.has_answers === false) return;
  clearTimeout(saveTimer);
  try {
    const r = await fetch('/api/save', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(state) });
    if (!r.ok) throw new Error(await r.text());
    const data = await r.json();
    if (data.saved) { saveDirty = false; $('status').textContent = '参数已实时保存到答案 JSON / Settings auto-saved to the answers JSON.'; }
  } catch (err) { $('status').textContent = '保存失败 / Save failed: ' + err.message; }
}
function queueSave() {
  if (state.has_answers === false) return;
  saveDirty = true;
  clearTimeout(saveTimer);
  saveTimer = setTimeout(saveNow, 500);
}
window.addEventListener('beforeunload', () => { if (saveDirty && state.has_answers !== false) navigator.sendBeacon('/api/save', JSON.stringify(state)); });
$('page').onchange = async () => {
  try {
    await saveNow();
    const p = Number($('page').value);
    const data = await requestState(p);
    const stored = pageStore[p];
    if (stored) {
      Object.assign(data.values, stored.values);
      if (data.fonts.includes(stored.font)) data.font = stored.font;
    }
    setControls(data); render();
  } catch (err) { $('status').textContent = err.message; }
};
$('font').onchange = () => { state.font = $('font').value; updateSettings(); savePageSnapshot(); queueRender(); queueSave(); };
$('ink').oninput = () => { state.ink = $('ink').value; updateSettings(); savePageSnapshot(); queueRender(); queueSave(); };
$('reset').onclick = async () => {
  clearTimeout(saveTimer); saveDirty = false;
  delete pageStore[state.page];
  try {
    const r = await fetch('/api/reset', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ page: state.page }) });
    if (!r.ok) throw new Error(await r.text());
    setControls(await requestState(state.page)); render();
  } catch (err) { $('status').textContent = err.message; }
};
$('copy').onclick = async () => {
  try { await navigator.clipboard.writeText($('settings').textContent); $('status').textContent = '已复制本页参数 JSON / Copied this page JSON.'; }
  catch (err) { $('status').textContent = '复制失败，请手动复制 / Copy failed; please copy manually.'; }
};
(async () => { try { setControls(await requestState(new URLSearchParams(location.search).get('page') || '')); render(); } catch (err) { $('status').textContent = err.message; } })();
</script>
</html>"""


class Handler(BaseHTTPRequestHandler):
    renderer: PreviewRenderer

    def send_bytes(self, content: bytes, content_type: str, status: int = HTTPStatus.OK) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def send_json(self, payload: dict[str, Any], status: int = HTTPStatus.OK) -> None:
        self.send_bytes(json.dumps(payload).encode("utf-8"), "application/json; charset=utf-8", status)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        try:
            if parsed.path == "/":
                self.send_bytes(HTML.encode("utf-8"), "text/html; charset=utf-8")
                return
            if parsed.path == "/api/state":
                requested = parse_qs(parsed.query).get("page", [""])[0]
                answer_pages = self.renderer.page_numbers()
                page_no = int(requested) if requested else (answer_pages[0] if answer_pages else 1)
                self.send_json(self.renderer.state(page_no))
                return
            self.send_error(HTTPStatus.NOT_FOUND)
        except (ValueError, OSError, json.JSONDecodeError) as error:
            self.send_bytes(str(error).encode("utf-8"), "text/plain; charset=utf-8", HTTPStatus.BAD_REQUEST)

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path not in {"/api/render", "/api/save", "/api/reset"}:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 16_000:
                raise ValueError("Request body must be a small JSON settings object")
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError("Settings must be a JSON object")
            if path == "/api/render":
                image = self.renderer.render(body)
                self.send_json({"image_url": "data:image/png;base64," + __import__("base64").b64encode(image).decode("ascii")})
            elif path == "/api/save":
                self.send_json(self.renderer.save(body))
            else:
                self.renderer.reset_page(int(body.get("page", 0)))
                self.send_json({"reset": True})
        except (ValueError, OSError, RuntimeError, json.JSONDecodeError) as error:
            self.send_bytes(str(error).encode("utf-8"), "text/plain; charset=utf-8", HTTPStatus.BAD_REQUEST)

    def log_message(self, _format: str, *_args: Any) -> None:
        # Browser polling and slider interactions should not flood the terminal.
        return


def main() -> int:
    parser = argparse.ArgumentParser(description="Local live preview for handwritten PDF answers")
    parser.add_argument("input_pdf", type=Path)
    parser.add_argument("answers_json", type=Path)
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--scale", type=float, default=1.7, help="Preview resolution scale (1..3)")
    args = parser.parse_args()
    if not args.input_pdf.is_file() or not args.answers_json.is_file():
        parser.error("input_pdf and answers_json must both be existing files")
    if not 1.0 <= args.scale <= 3.0:
        parser.error("--scale must be between 1 and 3")

    Handler.renderer = PreviewRenderer(args.input_pdf, args.answers_json, args.scale)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"Live preview: http://127.0.0.1:{args.port}")
    print("Parameter changes are saved back to the answers JSON in real time; entries are never modified.")
    print("Press Ctrl-C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
