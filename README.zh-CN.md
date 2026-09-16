# 手写 PDF 覆盖工具

[English](README.md) | **简体中文**

一个把"手写风格答案"叠印到现有 PDF 上的小型 Python 工具集。原始页面保持不动、充当纸面；答案层单独渲染（逐词的位移、旋转、字号与墨色抖动），再与页面合成。全部由一份 JSON 配置驱动，并附带本地浏览器预览，可边调边把参数写回 JSON。

## 功能特性

- 以现有 PDF 作为纸面背景——**源 PDF 永不被修改**。
- 支持英文、中文或中英混排（取决于所选字体）。
- 文本条目支持上标与下标：`^{...}` / `_{...}`。
- 逐词的基线、角度、字号与墨色深浅抖动。
- 在左右边界内自动换行。
- 可选下划线与略带不规则的方框。
- 可选的 LaTeX 风格公式条目（Matplotlib mathtext）。
- 确定性 `seed`：同一份配置可复现同一结果。
- 导出命令会直接从配置中读取 `font`、`seed`、`scale` 以及可选的 `output` 路径，
  命令行参数可覆盖它们。
- 每页独立参数块：每个答题页都可以单独调整。
- 浏览器实时预览：可浏览 PDF 每一页，拖动边界即时看到参考线跟随，参数直接写回 JSON。
- 坐标网格辅助脚本，用于目视定位 PDF 坐标。

## 项目结构

| 文件 | 用途 |
| --- | --- |
| `handwrite_pdf.py` | 渲染手写答案层并输出最终 PDF。 |
| `live_preview.py` | 本地预览服务与中英双语控制面板。 |
| `make_grid_preview.py` | 将 PDF 页面渲染为带坐标标注的网格 PNG。 |
| `examples/minimal_answers.json` | 最小可用配置：文本、空行、方框与公式条目。 |
| `examples/multi_page_answers.json` | 更完整的多页配置：页级默认值、方框与上下标。 |
| `ttf/` | 示例所用的 OFL 许可字体（见下文"字体与许可"）。 |

## 安装

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
```

## 1. 生成坐标预览

```bash
python make_grid_preview.py homework.pdf preview --pages 2,4,5,7
```

坐标单位为 PDF 点（pt），原点在页面**左上角**（72 pt = 1 英寸）。红蓝网格便于快速读出 `x`、`start_y` 与 `right`。

## 2. 编写 `answers.json`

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
        {"text": "a) C) 我的答案……"},
        {"blank_lines": 1},
        {"text": "Final path: A -> D -> G. Total cost = 2.", "box": true},
        {"type": "math", "text": "f(n)=g(n)+h(n)"}
      ]
    }
  ]
}
```

- 顶层：`seed`、可选的 `font`、`scale`、`output`、共享的 `defaults`，以及 `pages` 列表。
  这四个可选键会被 `handwrite_pdf.py` 直接导入（见第 3 步）。
- 页级：`page`、`start_y`、可选的 `defaults`（覆盖顶层同名项），以及该页要绘制的 `entries`。
- 条目级：`{"text": "..."}`（或 `{"type": "math", "text": "..."}`），以及 `{"blank_lines": n}` 用于跳过若干行。

条目可覆盖的参数包括 `font_size`、`line_height`、`x`、`right`、`ink`、`box`、`underline`、`angle_jitter`、`x_jitter`、`y_jitter`、`size_jitter` 与 `stop_y`。

### 上标与下标

文本条目（`type: "math"` 除外，它本身就用 LaTeX）支持一套简短的上下标语法：

| 写法 | 效果 |
| --- | --- |
| `h_{1}(n)` | h 带下标 1 |
| `2^{10}` | 2 带上标 10 |
| `x^2` | 单字符简写：2 作为上标 |
| `h_{i}^{2}` | 同一基字同时带上标与下标 |
| `a\\^b` | 字面量脱字符（用反斜杠转义） |
| `a\\_b` | 字面量下划线 |

花括号用于多字符内容；标记后跟空格、或花括号不闭合时按字面量处理。JSON 中反斜杠需写成双反斜杠，例如 `"text": "h_{1}(n) <= h^{*}(n)"`。

三个页级或条目级参数控制外观：

- `script_size`（默认 `0.72`）——上下标字号相对正文字号的比例。
- `sup_shift`（默认 `0.42`）——上标相对基线的抬升量，按字号比例计。
- `sub_shift`（默认 `0.24`）——下标相对基线的下沉量，按字号比例计。

## 3. 导出 PDF

所需配置都可以写在 JSON 里，因此最短的用法是：

```bash
python handwrite_pdf.py homework.pdf answers.json
```

命令行参数会覆盖 JSON 中的值，也仍然可以显式指定输出路径：

```bash
python handwrite_pdf.py homework.pdf answers.json handwritten.pdf \
  --font /path/to/your/handwriting-font.ttf \
  --seed 20260916 \
  --scale 3
```

每次运行都会打印各参数的取值以及来源：

```text
Wrote:  output/pdf/homework_handwritten.pdf  [answers.json]
Font:   ttf/ArchitectsDaughter-Regular.ttf  [answers.json]
Seed:   20260916  [answers.json]
Scale:  3.0  [default]
Pages:  2, 4, 7
```

| 设置项 | JSON 中的键 | 命令行参数 | 兜底值 |
| --- | --- | --- | --- |
| 输出路径 | `output` | 第 3 个位置参数 | `<输入文件名>_handwritten.pdf` |
| 字体 | `font` | `--font` | 本机已安装字体（Comic Neue、常见中文字体等） |
| 随机种子 | `seed` | `--seed` | `20260916` |
| 栅格缩放 | `scale` | `--scale` | `3.0` |

JSON 中的相对路径（`font`、`output`）以你执行命令时所在的目录为基准解析。

## 实时预览

用同一份输入 PDF 与答案 JSON 启动本地预览服务：

```bash
.venv/bin/python live_preview.py homework.pdf answers.json
```

打开终端打印的 `http://127.0.0.1:8766`。中英双语、两栏排布的控制面板覆盖了所有页面级视觉参数：坐标与边界、起始/停止高度、整体偏移、字体与墨色、正文字号、行高、词间距、上下标参数、全部笔迹抖动、下划线与方框开关、方框内边距，以及随机种子。

**参数改动会实时写回答案 JSON**（约 0.5 s 防抖、原子写入）：每个答题页写入自己的 `defaults` 与 `start_y`，而 `seed` 与 `font` 保持全局。**只写参数**——答案 `entries`、源 PDF、导出的 PDF 都不会被改动；没有答案配置的页面会被跳过。每页参数互相独立，页面选择器用 ✎ 标记已调整过的页。**"恢复本页启动时的值"** 会把当前页参数还原到服务启动时的状态。效果满意后直接运行 `handwrite_pdf.py` 即可，无需手工复制（面板仍保留"复制本页 JSON"按钮）。

页面选择器覆盖 **PDF 的全部页面**，可以在浏览器里通读整份文档。有答案配置的页标注"有答案 / answers"，其余页渲染原始页面并叠加同样的参考线，便于规划新的答题页。

**预览辅助**区域提供三层可开关的参考线，以浏览器覆盖层实时绘制（不会进入导出的 PDF，也不会写入答案 JSON）：

- **显示区域**——按当前 `x`/`right`/`start_y`/`stop_y`（含偏移）绘制的淡色矩形与红色虚线边界，一眼看清可书写范围。
- **行间分割线**——在区域内按 `line_height` 逐行绘制带编号的横线，便于把字迹对齐作业本上的横线。
- **坐标网格**——50 pt 间隔、带坐标标注的网格，与 `make_grid_preview.py` 使用同一套参考系。

覆盖层不经过服务器往返：拖动边界滑杆（`x`、`right`、`start_y`、`stop_y` 或两个偏移）时，对应边界会实时高亮并显示当前数值，手写内容在停顿或松开后重新渲染。缩放滑杆（60–180%）可放大预览做精细对齐；需要更清晰的像素时提高 `--scale`。

## 字体与许可

本仓库的代码采用 MIT 许可（见 `LICENSE`），**字体不适用该许可**。仓库在 `ttf/` 下附带示例所用的几个 OFL 字体（Architects Daughter、Patrick Hand、Heebo、Montserrat）。Yozai、Xiaolai 等大体积中文手写字体**不随仓库分发**：请自行下载后用 `--font` 或预览中的字体选择器指向该文件。使用任何字体前，请自行确认其许可条款。

## 工具会改动什么

- `handwrite_pdf.py`：读取输入 PDF 与配置，只写出你指定的输出 PDF。
- `live_preview.py`：预览在内存中渲染；自动保存只会把参数（`defaults`、`start_y`、`seed`、`font`）写回答案 JSON。若想保留修改历史，请对配置使用版本控制——界面里唯一的撤销手段是"重置/恢复本页启动时的值"。

## 让笔迹更自然的小技巧

- `angle_jitter` 保持在 0.3–0.8 度之间；再大通常显得做作。
- `y_jitter` 控制在 1 pt 以内，字迹才不会脱离横线。
- 使用深蓝/黑墨并带一点透明度变化，避免纯 `#000000`。
- 若同一字符重复感太强，可自制 2–4 个手写体变体，分段使用不同字体文件。
- 调整版面时先固定 `seed`，位置确定后再改种子。
- 上下标方面：`sub_shift` 约 0.24、`sup_shift` 约 0.42 接近常规排版；字号很小时可适当调大 `script_size`。

## 许可

MIT 许可——详见 [LICENSE](LICENSE)。该许可只覆盖代码：`ttf/` 中随仓库分发的字体
采用 SIL Open Font License，你自己提供的字体则沿用其各自许可。

## 关于数学公式

`type: "math"` 使用 Matplotlib 的数学渲染器，并施加同样的小幅位移/旋转变化。它适合公式，但不会像真正手写体渲染的文本那样自然。若要最自然的效果，请使用包含所需数学符号的字体，并尽量改用 `type: "text"` 配合上下标语法。
