"""Application entry point."""
from __future__ import annotations

import argparse
import ctypes
import os
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QLocale, Qt
from PySide6.QtGui import QFont, QGuiApplication, QIcon
from PySide6.QtWidgets import QApplication

from . import __version__
from .app import APP_TITLE, MainWindow, asset_path
from .theme import STYLESHEET


def _set_app_id() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("sunupamungkas20.HandwriteStudio")
    except Exception:
        pass


def _smoke_test(window: MainWindow, app: QApplication) -> int:
    import fitz

    from .config import ensure_page, new_config, save_answers, set_entries
    from .renderer import export_pdf, resolve_font

    work = Path(tempfile.mkdtemp(prefix="hwt_smoke_"))
    pdf_path = work / "sample.pdf"
    doc = fitz.open()
    for index in range(3):
        page = doc.new_page(width=612, height=792)
        page.draw_rect(fitz.Rect(54, 60, 558, 732), color=(0.82, 0.84, 0.92), width=1)
        page.insert_text((72, 100), f"Worksheet page {index + 1}", fontsize=18)
    doc.save(str(pdf_path))
    doc.close()

    cfg = new_config(612, 792)
    ensure_page(cfg, 1, 612, 792)
    set_entries(
        cfg,
        1,
        [
            {"text": "a) This is a smoke-test answer written in a handwriting font."},
            {"blank_lines": 1},
            {"text": "Final path: A -> D -> G. Total cost = 2.", "box": True},
        ],
        612,
        792,
    )
    answers_path = work / "sample_answers.json"
    save_answers(answers_path, cfg)

    window.load_pdf(pdf_path, answers_path)
    window.show()
    app.processEvents()
    window.render_now()
    app.processEvents()
    if window.preview_canvas._pixmap is None:
        print("SMOKE FAIL: preview did not render", file=sys.stderr)
        return 1
    screenshot = work / "window.png"
    window.grab().save(str(screenshot))

    font_path, warning = resolve_font(window.cfg, answers_path.parent)
    if warning:
        print(f"SMOKE WARNING: {warning}", file=sys.stderr)
    output = work / "sample_handwritten.pdf"
    rendered = export_pdf(pdf_path, window.cfg, output, font_path, 2.0)
    if not output.exists() or output.stat().st_size == 0:
        print("SMOKE FAIL: export produced no file", file=sys.stderr)
        return 1
    with fitz.open(str(output)) as check:
        if len(check) != 3:
            print("SMOKE FAIL: exported PDF has the wrong page count", file=sys.stderr)
            return 1
    print(f"SMOKE OK rendered={rendered} workdir={work}")
    print(f"SMOKE SCREENSHOT {screenshot}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=f"{APP_TITLE} - handwritten PDF overlay editor")
    parser.add_argument("pdf", nargs="?", help="Optional PDF to open on startup")
    parser.add_argument("--answers", help="Optional answers JSON to open on startup")
    parser.add_argument("--smoke-test", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--version", action="version", version=f"{APP_TITLE} {__version__}")
    args, qt_args = parser.parse_known_args(argv)

    if args.smoke_test:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    _set_app_id()
    QLocale.setDefault(QLocale("C"))
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication([sys.argv[0], *qt_args])
    app.setApplicationName(APP_TITLE)
    app.setApplicationDisplayName(APP_TITLE)
    app.setOrganizationName("HandwriteStudio")
    app.setApplicationVersion(__version__)
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 9))
    app.setWindowIcon(QIcon(str(asset_path("app_icon.png"))))
    app.setStyleSheet(STYLESHEET)

    window = MainWindow()
    if args.pdf:
        window.load_pdf(Path(args.pdf), Path(args.answers) if args.answers else None)
    elif args.answers:
        print("--answers requires a PDF path", file=sys.stderr)
        return 2

    if args.smoke_test:
        return _smoke_test(window, app)

    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
