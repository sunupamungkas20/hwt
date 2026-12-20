# Handwritten PDF Overlay

**English** | [简体中文](README.zh-CN.md)

A small Python toolkit for putting handwriting-style answers on top of an existing
PDF. The original pages stay untouched and act as the paper; the answer layer is
rendered separately with word-level position, rotation, size and ink variation,
then composited onto the page. Everything is driven by a JSON config, and a local
browser preview lets you tune the look and writes your parameters back as you go.

## What it supports

- Existing PDF as the paper/background - the source PDF is never modified.
- English, Chinese or mixed text, depending on the font you choose.
- Superscripts and subscripts in text entries via `^{...}` / `_{...}`.
- Word-level baseline, angle, size and ink-opacity jitter.
- Automatic wrapping inside a left/right boundary.
- Optional underlines and slightly imperfect boxes.
- Optional LaTeX-like math entries through Matplotlib mathtext.
- Deterministic `seed`, so the same config reproduces the same output.
- The export command reads `font`, `seed`, `scale` and an optional `output` path
  straight from the config; flags on the command line override them.
- Per-page parameter blocks: every answer page can be tuned independently.
- Live browser preview: browse every page of the PDF, drag a boundary and see the
  matching guide move instantly, with changes saved straight back into the JSON.
- Coordinate-grid helper to locate PDF coordinates visually.

## Windows desktop app

`handwrite_studio.py` is a native PySide6 front-end for the same toolkit. It runs
fully offline and wraps the CLI workflow in a single window:

![Handwrite Studio](docs/screenshot.png)

- Open a PDF; a sibling `<name>_answers.json` is loaded automatically or created
  on your first edit.
- Browse every page, with a green pencil badge on pages that have answers.
- Live preview with draggable writing boundaries, plus toggleable writing-region,
  line-separator and coordinate-grid overlays.
- Style controls for layout, typography, handwriting jitter, ink and marks; global
  seed, export scale and default output path.
- Per-page entries editor for text, math and blank lines, with per-entry box,
  underline, font-size and line-height overrides.
- Changes are auto-saved to the answers JSON; PDF export and grid PNG export run
  in the background with progress and cancel support.
- Bundled fonts work out of the box; installed Windows fonts and custom `.ttf`
  files can be picked too.

![Content editor](docs/content.png)

### Download for Windows

Grab `HandwriteStudio-v1.0.0-win64.zip` from the
[latest release](https://github.com/sunupamungkas20/hwt/releases/latest), unzip
it anywhere and run `HandwriteStudio.exe`. The bundle is portable and needs no
Python installation.

### Run from source

```bash
python -m pip install -r requirements-desktop.txt
python handwrite_studio.py
```

You can also pass a PDF to open on startup:

```bash
python handwrite_studio.py homework.pdf --answers answers.json
```

### Build a portable Windows app

```powershell
.\build_windows.ps1
```

This produces `dist\HandwriteStudio\HandwriteStudio.exe`. The whole
`dist\HandwriteStudio` folder is portable - copy it to another PC and run the
executable; no Python installation is required. The build is a PyInstaller
one-folder bundle (`hwt_studio.spec`).

### Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| `Ctrl+O` | Open PDF |
| `Ctrl+Shift+O` | Open answers JSON |
| `Ctrl+N` | New answers for the current PDF |
| `Ctrl+S` | Save answers as… |
| `Ctrl+E` | Export handwritten PDF |
| `Ctrl+G` | Export coordinate grid PNGs |
| `Ctrl++` / `Ctrl+-` / `Ctrl+0` | Zoom in / out / fit page |
| `Alt+Left` / `Alt+Right` | Previous / next page |
| `F5` | Refresh the preview |

## Project layout

| File | Purpose |
| --- | --- |
| `handwrite_pdf.py` | Renders the handwriting overlay and writes the final PDF. |
| `live_preview.py` | Local preview server and bilingual control panel. |
| `make_grid_preview.py` | Renders PDF pages to PNG with a labelled coordinate grid. |
| `handwrite_studio.py` | Desktop app entry point. |
| `desktop/` | PySide6 UI, preview renderer, config and font helpers. |
| `hwt_studio.spec`, `build_windows.ps1` | Portable Windows build. |
| `examples/minimal_answers.json` | Smallest useful config: text, blank lines, a box and a math entry. |
| `examples/multi_page_answers.json` | A fuller multi-page config with per-page defaults, boxes and scripts. |
| `ttf/` | OFL-licensed fonts used by the examples (see Fonts below). |

## Install

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
```

## 1. Make a coordinate preview

```bash
python make_grid_preview.py homework.pdf preview --pages 2,4,5,7
```

Coordinates are PDF points measured from the **top-left** (72 pt = 1 inch). The
red/blue grid lets you read `x`, `start_y` and `right` values quickly.

## 2. Prepare `answers.json`

```json
{
  "seed": 20260916,
  "font": "ttf/ArchitectsDaughter-Regular.ttf",
  "defaults": {
    "x": 70,
    "right": 500,
    "font_size": 12,
    "line_height": 21,
    "ink": "#263A63"
  },
  "pages": [
    {
      "page": 2,
      "start_y": 80,
      "entries": [
        {"text": "a) C) My answer..."},
        {"blank_lines": 1},
        {"text": "Final path: A -> D -> G. Total cost = 2.", "box": true},
        {"type": "math", "text": "f(n)=g(n)+h(n)"}
      ]
    }
  ]
}
```

- Top level: `seed`, optional `font`, `scale`, `output`, shared `defaults`, and
  the `pages` list. The four optional keys are imported directly by
  `handwrite_pdf.py` (see step 3).
- Per page: `page`, `start_y`, optional `defaults` that override the shared ones,
  and the `entries` to draw.
- Per entry: `{"text": "..."}` (or `{"type": "math", "text": "..."}`) and
  `{"blank_lines": n}` to skip lines.

Per-entry overrides include `font_size`, `line_height`, `x`, `right`, `ink`,
`box`, `underline`, `angle_jitter`, `x_jitter`, `y_jitter`, `size_jitter` and
`stop_y`.

### Superscripts and subscripts

Text entries (not `type: "math"`, which already uses LaTeX) understand a small
script syntax:

| Written | Rendered |
| --- | --- |
| `h_{1}(n)` | h with subscript 1 |
| `2^{10}` | 2 with superscript 10 |
| `x^2` | single-character shorthand: 2 as superscript |
| `h_{i}^{2}` | both scripts on one base |
| `a\\^b` | a literal caret (escape with a backslash) |
| `a\\_b` | a literal underscore |

Use braces for anything longer than one character; a marker followed by a space
or an unmatched `{` stays literal. In JSON the backslash must be doubled, e.g.
`"text": "h_{1}(n) <= h^{*}(n)"`.

Three page- or entry-level settings control the look:

- `script_size` (default `0.72`) - script glyph size as a fraction of the body size.
- `sup_shift` (default `0.42`) - how far superscripts rise above the baseline,
  as a fraction of the font size.
- `sub_shift` (default `0.24`) - how far subscripts drop below the baseline.

## 3. Generate the PDF

The run can take everything it needs from the config, so the shortest form is:

```bash
python handwrite_pdf.py homework.pdf answers.json
```

Command-line flags override the JSON, and an explicit output path is still
allowed:

```bash
python handwrite_pdf.py homework.pdf answers.json handwritten.pdf \
  --font /path/to/your/handwriting-font.ttf \
  --seed 20260916 \
  --scale 3
```

Resolved values and where they came from are printed on every run:

```text
Wrote:  output/pdf/homework_handwritten.pdf  [answers.json]
Font:   ttf/ArchitectsDaughter-Regular.ttf  [answers.json]
Seed:   20260916  [answers.json]
Scale:  3.0  [default]
Pages:  2, 4, 7
```

| Setting | From the JSON | Flag | Fallback |
| --- | --- | --- | --- |
| Output path | `output` | 3rd positional argument | `<input>_handwritten.pdf` |
| Font | `font` | `--font` | locally installed fonts (Comic Neue, common CJK fonts, ...) |
| Seed | `seed` | `--seed` | `20260916` |
| Raster scale | `scale` | `--scale` | `3.0` |

Relative paths in the JSON (`font`, `output`) are resolved against the directory
you run the command from.

## Live preview while adjusting the effect

Run the local preview server with the same input PDF and answers JSON:

```bash
.venv/bin/python live_preview.py homework.pdf answers.json
```

Open the printed `http://127.0.0.1:8766` URL. The bilingual, two-column control
panel exposes every page-level visual parameter: coordinates and boundaries,
start/stop height, offsets, font and ink, body size, line height, word gap, the
script controls, all handwriting jitter controls, underline/box toggles, box
padding and the random seed.

**Parameter changes are saved back to the answers JSON in real time** (debounced
~0.5 s, atomic write): each answer page gets its own `defaults` block plus
`start_y`, while `seed` and `font` stay global. Only parameters are written - the
answer `entries`, the source PDF and the exported PDF are never touched, and
pages without an answer configuration are skipped. Per-page settings are
independent, and the page selector marks adjusted pages with a ✎.
**恢复本页启动时的值 / Reset page to startup values** restores the current page's
parameters as they were when the server started. When the preview looks right,
just run `handwrite_pdf.py` - no manual copying needed (a "copy page JSON"
button is still available).

The page selector covers **every page of the PDF**, so the whole document can be
proofread in the browser. Pages with an answer configuration are marked
"有答案 / answers"; the other pages render the original sheet with the same guide
overlays, which helps when planning new answer pages.

The **预览辅助 / Preview aids** section draws three toggleable guide layers as a
live browser overlay (never in the exported PDF, never in the answers JSON):

- **显示区域 / Writing region** - a tinted rectangle with a dashed boundary at
  the current `x`/`right`/`start_y`/`stop_y` values (offsets included), so the
  writable area is visible at a glance.
- **行间分割线 / Line separators** - numbered ruled lines across the region at
  every `line_height` step, making it easy to align the handwriting with the
  worksheet blanks.
- **坐标网格 / Coordinate grid** - a 50 pt coordinate grid with labels, the same
  reference system `make_grid_preview.py` produces.

The overlay follows the controls with no server round-trip: while you drag a
boundary slider (`x`, `right`, `start_y`, `stop_y` or the offsets), the matching
edge is highlighted in real time with its current value, and the handwriting
re-renders when you pause or release. A zoom slider (60-180 %) magnifies the
preview for fine alignment; raise `--scale` for sharper pixels at high zoom.

## Fonts and licensing

The code in this repository is MIT licensed (see `LICENSE`); the fonts are not.
The repository ships a few OFL-licensed fonts under `ttf/` that the examples use
(Architects Daughter, Patrick Hand, Heebo, Montserrat). Large CJK handwriting
fonts such as Yozai or Xiaolai are deliberately **not** bundled: download one
yourself and point `--font`, or the preview's font picker, at the file. Licensing
of any font you use is your responsibility - check it before redistributing.

## What the tools touch

- `handwrite_pdf.py` reads the input PDF and the config and writes only the PDF
  you ask for.
- `live_preview.py` renders previews in memory; its auto-save rewrites the answers
  JSON with parameters only (`defaults`, `start_y`, `seed`, `font`). Keep the
  config under version control if you want history - the only undo in the UI is
  "重置/恢复本页启动时的值".

## Tips for a more natural result

- Keep `angle_jitter` around 0.3-0.8 degrees; more usually looks artificial.
- Keep `y_jitter` under about 1 pt so the writing still follows ruled lines.
- Use dark blue/black ink with a little alpha variation rather than pure `#000000`.
- If the same character still looks too repetitive, make 2-4 variants of your own
  handwriting font and generate different sections with different font files.
- Use `seed` while adjusting layout; change the seed only after the positions fit.
- For scripts, `sub_shift` around 0.24 and `sup_shift` around 0.42 match typical
  typography; raise `script_size` if the marker is hard to read at small sizes.

## License

MIT - see [LICENSE](LICENSE). That covers the code only: the bundled fonts in
`ttf/` are distributed under the SIL Open Font License, and any font you supply
yourself keeps its own license.

## Notes on math

`type: "math"` uses Matplotlib's math renderer and then applies the same small
placement/rotation variation. It is useful for equations, but it will not look as
handwritten as text rendered with a real handwriting font. For the most natural
math, use a font containing the required math symbols and keep it as
`type: "text"` with the script notation when possible.
