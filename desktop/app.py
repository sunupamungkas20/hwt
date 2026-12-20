"""Main window for Handwrite Studio."""
from __future__ import annotations

import copy
import os
import random
import time
from pathlib import Path
from typing import Any

from PySide6.QtCore import QEvent, QSettings, QSignalBlocker, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QIcon, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressDialog,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .config import (
    COLOR_RE,
    DEFAULT_SEED,
    SCALE_LIMITS,
    SEED_LIMITS,
    VALUE_LABELS,
    VALUE_STEPS,
    VALUE_SUFFIXES,
    answer_pages,
    clean_number,
    clear_page_overrides,
    config_text_blob,
    copy_style_to_all_pages,
    entries_for,
    ensure_page,
    find_page_config,
    limits_for_page,
    load_answers,
    new_config,
    pretty_json,
    resolved_values,
    save_answers,
    set_entries,
    set_page_value,
    validate_against_pdf,
)
from .controls import CheckRow, ColorRow, EmptyState, PreviewCanvas, SliderRow, separator
from .entries import EntriesEditor
from .fonts import available_fonts, label_for_path
from .renderer import (
    PREVIEW_SCALE,
    ExportCancelled,
    PdfInfo,
    PreviewRenderer,
    export_grid,
    export_pdf,
    load_pdf_info,
    parse_page_spec,
    resolve_font,
    suggested_output,
)
from .theme import MUTED

APP_TITLE = "Handwrite Studio"
ASSETS = Path(__file__).resolve().parent / "assets"


def asset_path(name: str) -> Path:
    return ASSETS / name


def _open_path(path: Path) -> None:
    try:
        os.startfile(str(path))  # type: ignore[attr-defined]
    except Exception:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


class ExportWorker(QThread):
    progress = Signal(int, int, int)
    done = Signal(list)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(
        self,
        pdf_path: Path,
        cfg: dict[str, Any],
        output: Path,
        font_path: str,
        scale: float,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._pdf_path = pdf_path
        self._cfg = cfg
        self._output = output
        self._font_path = font_path
        self._scale = scale
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:  # noqa: D401
        try:
            pages = export_pdf(
                self._pdf_path,
                self._cfg,
                self._output,
                self._font_path,
                self._scale,
                progress=self.progress.emit,
                is_cancelled=lambda: self._cancel,
            )
            if self._cancel:
                self.cancelled.emit()
            else:
                self.done.emit(pages)
        except ExportCancelled:
            self.cancelled.emit()
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))


class GridWorker(QThread):
    progress = Signal(int, int, int)
    done = Signal(list)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(
        self,
        pdf_path: Path,
        pages: list[int],
        output_dir: Path,
        dpi: int,
        step: int,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._pdf_path = pdf_path
        self._pages = pages
        self._output_dir = output_dir
        self._dpi = dpi
        self._step = step
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:  # noqa: D401
        try:
            written = export_grid(
                self._pdf_path,
                self._pages,
                self._output_dir,
                self._dpi,
                self._step,
                progress=self.progress.emit,
                is_cancelled=lambda: self._cancel,
            )
            if self._cancel:
                self.cancelled.emit()
            else:
                self.done.emit([str(path) for path in written])
        except ExportCancelled:
            self.cancelled.emit()
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))


class GridExportDialog(QDialog):
    def __init__(self, page_count: int, current_page: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Export coordinate grid")
        self.setMinimumWidth(440)
        self.page_count = page_count

        self.pages_edit = QLineEdit(str(current_page))
        self.pages_edit.setPlaceholderText("e.g. 1,3-5")
        self.dpi_spin = QSpinBox()
        self.dpi_spin.setRange(72, 600)
        self.dpi_spin.setValue(144)
        self.dpi_spin.setSuffix(" dpi")
        self.step_spin = QSpinBox()
        self.step_spin.setRange(10, 200)
        self.step_spin.setValue(50)
        self.step_spin.setSuffix(" pt")
        self.folder_edit = QLineEdit()
        self.folder_edit.setPlaceholderText("Choose an output folder")
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        folder_row = QHBoxLayout()
        folder_row.addWidget(self.folder_edit, 1)
        folder_row.addWidget(browse)

        form = QFormLayout()
        form.setSpacing(10)
        form.addRow("Pages", self.pages_edit)
        form.addRow("Resolution", self.dpi_spin)
        form.addRow("Grid step", self.step_spin)
        form.addRow("Output folder", folder_row)

        note = QLabel(
            f"This PDF has {page_count} page{'s' if page_count != 1 else ''}. "
            "Each page is written as page-N-grid.png with a labelled coordinate grid."
        )
        note.setWordWrap(True)
        note.setObjectName("HintLabel")

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)
        layout.addLayout(form)
        layout.addWidget(note)
        layout.addWidget(buttons)

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose output folder", self.folder_edit.text())
        if folder:
            self.folder_edit.setText(folder)

    def _accept(self) -> None:
        try:
            pages = parse_page_spec(self.pages_edit.text(), self.page_count)
        except ValueError:
            QMessageBox.warning(self, "Invalid pages", "Use page numbers like 1,3-5.")
            return
        if not pages:
            QMessageBox.warning(self, "Invalid pages", "No valid pages were selected.")
            return
        if not self.folder_edit.text().strip():
            QMessageBox.warning(self, "Output folder", "Choose an output folder first.")
            return
        self.accept()

    def values(self) -> tuple[list[int], int, int, Path]:
        pages = parse_page_spec(self.pages_edit.text(), self.page_count)
        return pages, self.dpi_spin.value(), self.step_spin.value(), Path(self.folder_edit.text().strip())


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.settings = QSettings("HandwriteStudio", "HandwriteStudio")
        self.pdf_path: Path | None = None
        self.pdf_info: PdfInfo | None = None
        self.answers_path: Path | None = None
        self.cfg: dict[str, Any] | None = None
        self.page_no = 1
        self.renderer = PreviewRenderer(PREVIEW_SCALE)
        self._loading = False
        self._guides = {"region": True, "lines": False, "grid": False}
        self._zoom_percent = 100
        self._export_worker: ExportWorker | None = None
        self._grid_worker: GridWorker | None = None
        self._recent: list[str] = []

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(650)
        self._save_timer.timeout.connect(self._save_now)

        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.setInterval(260)
        self._render_timer.timeout.connect(self._render_preview)

        self._build_ui()
        self._build_actions()
        self._restore_settings()
        self._update_actions()
        self.preview_scroll.viewport().installEventFilter(self)

    # ------------------------------------------------------------------- ui
    def _build_ui(self) -> None:
        self.setWindowTitle(APP_TITLE)
        self.setMinimumSize(1120, 720)
        self.resize(1500, 940)
        icon = QIcon(str(asset_path("app_icon.png")))
        self.setWindowIcon(icon)

        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_sidebar())
        root.addWidget(self._build_center(), 1)
        root.addWidget(self._build_right_panel())
        self.setCentralWidget(central)

        self.file_status = QLabel("No PDF loaded")
        self.file_status.setStyleSheet(f"color: {MUTED}; background: transparent;")
        self.message_status = QLabel("")
        self.message_status.setStyleSheet(f"color: {MUTED}; background: transparent;")
        self.save_status = QLabel("")
        self.save_status.setStyleSheet(f"color: {MUTED}; background: transparent;")
        self.statusBar().addWidget(self.file_status, 1)
        self.statusBar().addPermanentWidget(self.message_status, 2)
        self.statusBar().addPermanentWidget(self.save_status)
        self._message_timer = QTimer(self)
        self._message_timer.setSingleShot(True)
        self._message_timer.setInterval(6000)
        self._message_timer.timeout.connect(lambda: self.message_status.setText(""))

    def _build_sidebar(self) -> QWidget:
        sidebar = QWidget()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(278)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(16, 18, 16, 16)
        layout.setSpacing(12)

        header = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(QPixmap(str(asset_path("app_icon.png"))).scaled(38, 38, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        logo.setStyleSheet("background: transparent;")
        titles = QVBoxLayout()
        titles.setSpacing(0)
        title = QLabel(APP_TITLE)
        title.setObjectName("AppTitle")
        subtitle = QLabel("Handwritten PDF overlay editor")
        subtitle.setObjectName("AppSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        header.addWidget(logo)
        header.addSpacing(4)
        header.addLayout(titles, 1)
        layout.addLayout(header)

        layout.addWidget(separator())

        source = QFrame()
        source.setObjectName("Card")
        source_layout = QVBoxLayout(source)
        source_layout.setContentsMargins(12, 11, 12, 12)
        source_layout.setSpacing(6)
        source_label = QLabel("SOURCE PDF")
        source_label.setObjectName("SectionLabel")
        self.pdf_label = QLabel("No PDF loaded")
        self.pdf_label.setObjectName("CardPath")
        self.pdf_label.setWordWrap(True)
        self.open_pdf_button = QPushButton("Open PDF…")
        self.open_pdf_button.setCursor(Qt.PointingHandCursor)
        self.open_pdf_button.clicked.connect(self.open_pdf)
        source_layout.addWidget(source_label)
        source_layout.addWidget(self.pdf_label)
        source_layout.addWidget(self.open_pdf_button)
        layout.addWidget(source)

        answers = QFrame()
        answers.setObjectName("Card")
        answers_layout = QVBoxLayout(answers)
        answers_layout.setContentsMargins(12, 11, 12, 12)
        answers_layout.setSpacing(6)
        answers_label = QLabel("ANSWERS JSON")
        answers_label.setObjectName("SectionLabel")
        self.answers_label = QLabel("Not created yet")
        self.answers_label.setObjectName("CardPath")
        self.answers_label.setWordWrap(True)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.new_answers_button = QPushButton("New")
        self.open_answers_button = QPushButton("Open…")
        self.new_answers_button.clicked.connect(self.new_answers)
        self.open_answers_button.clicked.connect(self.open_answers)
        for button in (self.new_answers_button, self.open_answers_button):
            button.setCursor(Qt.PointingHandCursor)
            button.setStyleSheet("padding: 4px 8px; font-size: 8.6pt;")
        row.addWidget(self.new_answers_button)
        row.addWidget(self.open_answers_button)
        row.addStretch(1)
        answers_layout.addWidget(answers_label)
        answers_layout.addWidget(self.answers_label)
        answers_layout.addLayout(row)
        layout.addWidget(answers)

        pages_header = QHBoxLayout()
        pages_label = QLabel("PAGES")
        pages_label.setObjectName("SectionLabel")
        self.page_count_label = QLabel("—")
        self.page_count_label.setObjectName("MutedBadge")
        pages_header.addWidget(pages_label)
        pages_header.addStretch(1)
        pages_header.addWidget(self.page_count_label)
        layout.addLayout(pages_header)

        self.page_list = QListWidget()
        self.page_list.currentRowChanged.connect(self._on_page_selected)
        layout.addWidget(self.page_list, 1)

        self.export_button = QPushButton("Export PDF…")
        self.export_button.setObjectName("PrimaryButton")
        self.export_button.setCursor(Qt.PointingHandCursor)
        self.export_button.clicked.connect(self.export_pdf)
        self.grid_button = QPushButton("Coordinate grid PNGs…")
        self.grid_button.setCursor(Qt.PointingHandCursor)
        self.grid_button.clicked.connect(self.export_grid_dialog)
        self.json_button = QPushButton("Open answers in editor")
        self.json_button.setObjectName("GhostButton")
        self.json_button.setCursor(Qt.PointingHandCursor)
        self.json_button.clicked.connect(self.open_json_in_editor)
        layout.addWidget(self.export_button)
        layout.addWidget(self.grid_button)
        layout.addWidget(self.json_button)
        return sidebar

    def _build_center(self) -> QWidget:
        center = QWidget()
        layout = QVBoxLayout(center)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        toolbar = QFrame()
        toolbar.setObjectName("Toolbar")
        bar = QHBoxLayout(toolbar)
        bar.setContentsMargins(12, 7, 12, 7)
        bar.setSpacing(6)

        self.prev_button = QToolButton()
        self.prev_button.setText("‹")
        self.prev_button.setToolTip("Previous page (Alt+Left)")
        self.prev_button.clicked.connect(lambda: self._step_page(-1))
        self.next_button = QToolButton()
        self.next_button.setText("›")
        self.next_button.setToolTip("Next page (Alt+Right)")
        self.next_button.clicked.connect(lambda: self._step_page(1))
        self.page_label = QLabel("Page 1 / 1")
        self.page_label.setStyleSheet("font-weight: 700; background: transparent;")
        self.page_badge = QLabel("No answers")
        self.page_badge.setObjectName("MutedBadge")

        self.zoom_out_button = QToolButton()
        self.zoom_out_button.setText("−")
        self.zoom_out_button.setToolTip("Zoom out (Ctrl+-)")
        self.zoom_out_button.clicked.connect(lambda: self._zoom_by(-10))
        self.zoom_in_button = QToolButton()
        self.zoom_in_button.setText("+")
        self.zoom_in_button.setToolTip("Zoom in (Ctrl++)")
        self.zoom_in_button.clicked.connect(lambda: self._zoom_by(10))
        self.zoom_label = QLabel("100%")
        self.zoom_label.setStyleSheet(f"color: {MUTED}; background: transparent; min-width: 40px;")
        self.fit_button = QToolButton()
        self.fit_button.setText("Fit")
        self.fit_button.setToolTip("Fit page in the window (Ctrl+0)")
        self.fit_button.clicked.connect(self._fit_page)

        self.guide_buttons: dict[str, QToolButton] = {}
        for key, label, tip in (
            ("region", "Region", "Show the writing region"),
            ("lines", "Lines", "Show line separators"),
            ("grid", "Grid", "Show the 50 pt coordinate grid"),
        ):
            button = QToolButton()
            button.setText(label)
            button.setCheckable(True)
            button.setChecked(self._guides[key])
            button.setToolTip(tip)
            button.toggled.connect(lambda checked, k=key: self._on_guide_toggled(k, checked))
            self.guide_buttons[key] = button

        self.refresh_button = QToolButton()
        self.refresh_button.setText("↻")
        self.refresh_button.setToolTip("Re-render the preview (F5)")
        self.refresh_button.clicked.connect(self._render_preview)

        self.render_status = QLabel("Ready")
        self.render_status.setObjectName("RenderStatus")

        bar.addWidget(self.prev_button)
        bar.addWidget(self.next_button)
        bar.addSpacing(4)
        bar.addWidget(self.page_label)
        bar.addWidget(self.page_badge)
        bar.addSpacing(12)
        bar.addWidget(self.zoom_out_button)
        bar.addWidget(self.zoom_label)
        bar.addWidget(self.zoom_in_button)
        bar.addWidget(self.fit_button)
        bar.addStretch(1)
        bar.addWidget(self.render_status)
        bar.addSpacing(8)
        for button in self.guide_buttons.values():
            bar.addWidget(button)
        bar.addWidget(self.refresh_button)
        layout.addWidget(toolbar)

        self.center_stack = QStackedWidget()
        self.empty_state = EmptyState(QPixmap(str(asset_path("app_icon.png"))))
        self.empty_state.openRequested.connect(self.open_pdf)
        self.center_stack.addWidget(self.empty_state)

        self.preview_scroll = QScrollArea()
        self.preview_scroll.setWidgetResizable(True)
        self.preview_scroll.setAlignment(Qt.AlignCenter)
        self.preview_scroll.viewport().setStyleSheet("background-color: #0b0d12;")
        self.preview_canvas = PreviewCanvas()
        self.preview_canvas.boundaryEdited.connect(self._on_boundary_edited)
        self.preview_canvas.dragFinished.connect(self._on_drag_finished)
        self.preview_canvas.zoomStep.connect(self._zoom_by)
        self.preview_scroll.setWidget(self.preview_canvas)
        self.center_stack.addWidget(self.preview_scroll)
        layout.addWidget(self.center_stack, 1)
        return center

    def _build_right_panel(self) -> QWidget:
        panel = QWidget()
        panel.setObjectName("RightPanel")
        panel.setFixedWidth(408)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(0)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(self._build_style_tab(), "Style")
        self.tabs.addTab(self._build_content_tab(), "Content")
        self.tabs.addTab(self._build_config_tab(), "Config")
        layout.addWidget(self.tabs)
        return panel

    def _build_style_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 12, 16, 18)
        layout.setSpacing(12)

        page_card = QFrame()
        page_card.setObjectName("Card")
        page_layout = QVBoxLayout(page_card)
        page_layout.setContentsMargins(12, 10, 12, 12)
        page_layout.setSpacing(6)
        top = QHBoxLayout()
        self.style_page_title = QLabel("Page 1")
        self.style_page_title.setStyleSheet("font-weight: 700; font-size: 11pt; background: transparent;")
        self.style_page_badge = QLabel("No answers")
        self.style_page_badge.setObjectName("MutedBadge")
        top.addWidget(self.style_page_title)
        top.addStretch(1)
        top.addWidget(self.style_page_badge)
        page_layout.addLayout(top)
        self.no_page_hint = QLabel(
            "Add answers to this page to edit its page-level style. "
            "Global settings below always apply."
        )
        self.no_page_hint.setObjectName("HintLabel")
        self.no_page_hint.setWordWrap(True)
        page_layout.addWidget(self.no_page_hint)
        self.add_page_button = QPushButton("Add answers to this page")
        self.add_page_button.setCursor(Qt.PointingHandCursor)
        self.add_page_button.clicked.connect(self.add_answers_to_page)
        page_layout.addWidget(self.add_page_button)
        layout.addWidget(page_card)

        # Global settings.
        global_group = self._group("GLOBAL")
        global_layout = global_group.layout()
        seed_row = QHBoxLayout()
        seed_label = QLabel("Random seed")
        seed_label.setMinimumWidth(112)
        seed_label.setStyleSheet("color: #b8c0d4; background: transparent;")
        self.seed_spin = QSpinBox()
        self.seed_spin.setRange(*SEED_LIMITS)
        self.seed_spin.setKeyboardTracking(False)
        self.seed_spin.setFixedWidth(140)
        self.seed_spin.valueChanged.connect(self._on_seed_changed)
        random_button = QToolButton()
        random_button.setText("⟳")
        random_button.setToolTip("Pick a random seed")
        random_button.clicked.connect(self._randomize_seed)
        seed_row.addWidget(seed_label)
        seed_row.addWidget(self.seed_spin)
        seed_row.addWidget(random_button)
        seed_row.addStretch(1)
        global_layout.addLayout(seed_row)

        scale_row = QHBoxLayout()
        scale_label = QLabel("Export scale")
        scale_label.setMinimumWidth(112)
        scale_label.setStyleSheet("color: #b8c0d4; background: transparent;")
        self.scale_spin = QDoubleSpinBox()
        self.scale_spin.setRange(*SCALE_LIMITS)
        self.scale_spin.setSingleStep(0.25)
        self.scale_spin.setDecimals(2)
        self.scale_spin.setSuffix(" ×")
        self.scale_spin.setFixedWidth(100)
        self.scale_spin.valueChanged.connect(self._on_scale_changed)
        scale_row.addWidget(scale_label)
        scale_row.addWidget(self.scale_spin)
        scale_row.addStretch(1)
        global_layout.addLayout(scale_row)

        output_row = QHBoxLayout()
        output_label = QLabel("Output PDF")
        output_label.setMinimumWidth(112)
        output_label.setStyleSheet("color: #b8c0d4; background: transparent;")
        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText("Default: <pdf>_handwritten.pdf")
        self.output_edit.editingFinished.connect(self._on_output_changed)
        output_browse = QPushButton("…")
        output_browse.setFixedWidth(32)
        output_browse.clicked.connect(self._browse_output)
        output_row.addWidget(output_label)
        output_row.addWidget(self.output_edit, 1)
        output_row.addWidget(output_browse)
        global_layout.addLayout(output_row)
        layout.addWidget(global_group)

        # Page-level controls (disabled until the page has answers).
        self.page_style_widget = QWidget()
        page_style_layout = QVBoxLayout(self.page_style_widget)
        page_style_layout.setContentsMargins(0, 0, 0, 0)
        page_style_layout.setSpacing(12)

        layout_group = self._group("LAYOUT")
        layout_layout = layout_group.layout()
        self.rows: dict[str, SliderRow] = {}
        for key in ("x", "right", "start_y", "stop_y", "offset_x", "offset_y"):
            row = self._make_row(key)
            self.rows[key] = row
            layout_layout.addWidget(row)
        page_style_layout.addWidget(layout_group)

        typography_group = self._group("TYPOGRAPHY")
        typography_layout = typography_group.layout()
        font_row = QHBoxLayout()
        font_label = QLabel("Font")
        font_label.setMinimumWidth(112)
        font_label.setStyleSheet("color: #b8c0d4; background: transparent;")
        self.font_combo = QComboBox()
        self.font_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.font_combo.setMinimumContentsLength(18)
        self.font_combo.currentIndexChanged.connect(self._on_font_changed)
        font_browse = QPushButton("…")
        font_browse.setFixedWidth(32)
        font_browse.setToolTip("Choose a font file")
        font_browse.clicked.connect(self._browse_font)
        font_row.addWidget(font_label)
        font_row.addWidget(self.font_combo, 1)
        font_row.addWidget(font_browse)
        typography_layout.addLayout(font_row)
        for key in ("font_size", "line_height", "word_gap_scale", "script_size", "sup_shift", "sub_shift"):
            row = self._make_row(key)
            self.rows[key] = row
            typography_layout.addWidget(row)
        self.color_row = ColorRow()
        self.color_row.colorChanged.connect(lambda value: self._on_value_changed("ink", value))
        typography_layout.addWidget(self.color_row)
        page_style_layout.addWidget(typography_group)

        handwriting_group = self._group("HANDWRITING FEEL")
        handwriting_layout = handwriting_group.layout()
        for key in ("angle_jitter", "x_jitter", "y_jitter", "size_jitter", "alpha_jitter", "line_gap_jitter"):
            row = self._make_row(key)
            self.rows[key] = row
            handwriting_layout.addWidget(row)
        page_style_layout.addWidget(handwriting_group)

        marks_group = self._group("MARKS")
        marks_layout = marks_group.layout()
        self.check_rows: dict[str, CheckRow] = {}
        for key, label in (("underline", "Underline entries"), ("box", "Draw a box around entries")):
            row = CheckRow(key, label)
            row.toggled.connect(self._on_value_changed)
            self.check_rows[key] = row
            marks_layout.addWidget(row)
        box_pad_row = self._make_row("box_pad")
        self.rows["box_pad"] = box_pad_row
        marks_layout.addWidget(box_pad_row)
        page_style_layout.addWidget(marks_group)

        actions_row = QHBoxLayout()
        self.clear_overrides_button = QPushButton("Clear page overrides")
        self.clear_overrides_button.setObjectName("GhostButton")
        self.clear_overrides_button.clicked.connect(self.clear_page_style)
        self.apply_all_button = QPushButton("Apply style to all pages")
        self.apply_all_button.clicked.connect(self.apply_style_to_all)
        actions_row.addWidget(self.clear_overrides_button)
        actions_row.addWidget(self.apply_all_button)
        page_style_layout.addLayout(actions_row)
        layout.addWidget(self.page_style_widget)

        layout.addStretch(1)
        scroll.setWidget(content)
        return scroll

    def _group(self, title: str) -> QWidget:
        from PySide6.QtWidgets import QGroupBox

        group = QGroupBox(title)
        box_layout = QVBoxLayout(group)
        box_layout.setContentsMargins(0, 14, 0, 0)
        box_layout.setSpacing(7)
        return group

    def _make_row(self, key: str) -> SliderRow:
        step = VALUE_STEPS.get(key, 0.5)
        decimals = 2
        if key in ("alpha_jitter",):
            decimals = 0
        elif step >= 0.5:
            decimals = 1
        elif step >= 0.01:
            decimals = 2
        else:
            decimals = 3
        low, high = limits_for_page(key, 612.0, 792.0)
        row = SliderRow(
            key,
            VALUE_LABELS.get(key, key),
            0.0,
            low,
            high,
            step=step,
            decimals=decimals,
            suffix=VALUE_SUFFIXES.get(key, ""),
        )
        row.valueChanged.connect(self._on_value_changed)
        return row

    def _build_content_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 12, 16, 16)
        layout.setSpacing(10)
        self.entries_editor = EntriesEditor()
        self.entries_editor.changed.connect(self._on_entries_changed)
        self.entries_editor.addPageRequested.connect(self.add_answers_to_page)
        layout.addWidget(self.entries_editor, 1)
        return page

    def _build_config_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 12, 16, 16)
        layout.setSpacing(8)
        hint = QLabel(
            "This is the live answers JSON. The app writes only the values you touch; "
            "entries and comments stay intact."
        )
        hint.setObjectName("HintLabel")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.config_view = QPlainTextEdit()
        self.config_view.setReadOnly(True)
        self.config_view.setLineWrapMode(QPlainTextEdit.NoWrap)
        font = self.config_view.font()
        font.setFamily("Cascadia Mono")
        font.setPointSize(9)
        self.config_view.setFont(font)
        layout.addWidget(self.config_view, 1)
        row = QHBoxLayout()
        self.copy_config_button = QPushButton("Copy JSON")
        self.copy_config_button.clicked.connect(self._copy_config)
        self.open_json_button = QPushButton("Open in default editor")
        self.open_json_button.clicked.connect(self.open_json_in_editor)
        row.addWidget(self.copy_config_button)
        row.addWidget(self.open_json_button)
        row.addStretch(1)
        layout.addLayout(row)
        return page

    # -------------------------------------------------------------- actions
    def _build_actions(self) -> None:
        menu = self.menuBar()

        file_menu = menu.addMenu("&File")
        self.open_action = QAction("Open PDF…", self)
        self.open_action.setShortcut(QKeySequence("Ctrl+O"))
        self.open_action.triggered.connect(self.open_pdf)
        file_menu.addAction(self.open_action)

        self.open_answers_action = QAction("Open answers JSON…", self)
        self.open_answers_action.setShortcut(QKeySequence("Ctrl+Shift+O"))
        self.open_answers_action.triggered.connect(self.open_answers)
        file_menu.addAction(self.open_answers_action)

        self.new_answers_action = QAction("New answers for this PDF", self)
        self.new_answers_action.setShortcut(QKeySequence("Ctrl+N"))
        self.new_answers_action.triggered.connect(self.new_answers)
        file_menu.addAction(self.new_answers_action)

        self.save_as_action = QAction("Save answers as…", self)
        self.save_as_action.setShortcut(QKeySequence("Ctrl+S"))
        self.save_as_action.triggered.connect(self.save_as)
        file_menu.addAction(self.save_as_action)

        file_menu.addSeparator()
        self.recent_menu = file_menu.addMenu("Recent PDFs")
        self._refresh_recent_menu()

        file_menu.addSeparator()
        self.export_action = QAction("Export handwritten PDF…", self)
        self.export_action.setShortcut(QKeySequence("Ctrl+E"))
        self.export_action.triggered.connect(self.export_pdf)
        file_menu.addAction(self.export_action)

        self.grid_action = QAction("Export coordinate grid PNGs…", self)
        self.grid_action.setShortcut(QKeySequence("Ctrl+G"))
        self.grid_action.triggered.connect(self.export_grid_dialog)
        file_menu.addAction(self.grid_action)

        file_menu.addSeparator()
        exit_action = QAction("Exit", self)
        exit_action.setShortcut(QKeySequence("Alt+F4"))
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        view_menu = menu.addMenu("&View")
        zoom_in = QAction("Zoom in", self)
        zoom_in.setShortcut(QKeySequence("Ctrl++"))
        zoom_in.triggered.connect(lambda: self._zoom_by(10))
        view_menu.addAction(zoom_in)
        zoom_out = QAction("Zoom out", self)
        zoom_out.setShortcut(QKeySequence("Ctrl+-"))
        zoom_out.triggered.connect(lambda: self._zoom_by(-10))
        view_menu.addAction(zoom_out)
        fit = QAction("Fit page", self)
        fit.setShortcut(QKeySequence("Ctrl+0"))
        fit.triggered.connect(self._fit_page)
        view_menu.addAction(fit)
        refresh = QAction("Refresh preview", self)
        refresh.setShortcut(QKeySequence("F5"))
        refresh.triggered.connect(self._render_preview)
        view_menu.addAction(refresh)
        view_menu.addSeparator()
        prev_action = QAction("Previous page", self)
        prev_action.setShortcut(QKeySequence("Alt+Left"))
        prev_action.triggered.connect(lambda: self._step_page(-1))
        view_menu.addAction(prev_action)
        next_action = QAction("Next page", self)
        next_action.setShortcut(QKeySequence("Alt+Right"))
        next_action.triggered.connect(lambda: self._step_page(1))
        view_menu.addAction(next_action)

        help_menu = menu.addMenu("&Help")
        about = QAction("About Handwrite Studio", self)
        about.triggered.connect(self.show_about)
        help_menu.addAction(about)

    # -------------------------------------------------------------- state
    def _restore_settings(self) -> None:
        geometry = self.settings.value("geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        recent = self.settings.value("recent", [])
        if isinstance(recent, str):
            recent = [recent]
        self._recent = [str(item) for item in (recent or []) if item]
        self._refresh_recent_menu()

    def _save_settings(self) -> None:
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("recent", self._recent)

    def _add_recent(self, path: Path) -> None:
        text = str(path)
        self._recent = [item for item in self._recent if item.lower() != text.lower()]
        self._recent.insert(0, text)
        self._recent = self._recent[:8]
        self._refresh_recent_menu()

    def _refresh_recent_menu(self) -> None:
        self.recent_menu.clear()
        if not self._recent:
            empty = self.recent_menu.addAction("No recent PDFs")
            empty.setEnabled(False)
            return
        for item in self._recent:
            action = self.recent_menu.addAction(Path(item).name)
            action.setToolTip(item)
            action.triggered.connect(lambda checked=False, p=item: self.load_pdf(Path(p)))

    def _page_size(self, page_no: int) -> tuple[float, float]:
        if not self.pdf_info:
            return 612.0, 792.0
        index = max(0, min(page_no - 1, len(self.pdf_info.sizes) - 1))
        return self.pdf_info.sizes[index]

    def _set_status(self, message: str, timeout: int = 6000) -> None:
        self.message_status.setText(message)
        self._message_timer.start(max(1000, timeout))

    def _update_title(self) -> None:
        if self.pdf_path:
            self.setWindowTitle(f"{APP_TITLE} — {self.pdf_path.name}")
        else:
            self.setWindowTitle(APP_TITLE)

    def _update_file_labels(self) -> None:
        if self.pdf_path and self.pdf_info:
            self.pdf_label.setText(f"{self.pdf_path.name}\n{self.pdf_info.page_count} pages")
            self.pdf_label.setToolTip(str(self.pdf_path))
            self.file_status.setText(f"{self.pdf_path.name} · {self.pdf_info.page_count} pages")
            self.file_status.setToolTip(str(self.pdf_path))
        else:
            self.pdf_label.setText("No PDF loaded")
            self.pdf_label.setToolTip("")
            self.file_status.setText("No PDF loaded")
            self.file_status.setToolTip("")

        if self.answers_path:
            suffix = "" if self.answers_path.exists() else "  (unsaved)"
            self.answers_label.setText(self.answers_path.name + suffix)
            self.answers_label.setToolTip(str(self.answers_path))
        else:
            self.answers_label.setText("Not created yet")
            self.answers_label.setToolTip("")

    def _update_actions(self) -> None:
        has_pdf = self.pdf_info is not None
        has_answers = bool(self.cfg and answer_pages(self.cfg))
        self.export_action.setEnabled(has_pdf and has_answers)
        self.export_button.setEnabled(has_pdf and has_answers)
        self.grid_action.setEnabled(has_pdf)
        self.grid_button.setEnabled(has_pdf)
        self.open_answers_action.setEnabled(has_pdf)
        self.new_answers_action.setEnabled(has_pdf)
        self.save_as_action.setEnabled(has_pdf)
        self.open_json_button.setEnabled(bool(self.answers_path and self.answers_path.exists()))
        self.json_button.setEnabled(bool(self.answers_path and self.answers_path.exists()))
        self.add_page_button.setEnabled(has_pdf)
        self.prev_button.setEnabled(has_pdf and self.page_no > 1)
        self.next_button.setEnabled(has_pdf and self.pdf_info is not None and self.page_no < self.pdf_info.page_count)

    # ---------------------------------------------------------------- open
    def open_pdf(self) -> None:
        start = str(self.pdf_path.parent) if self.pdf_path else str(Path.home())
        path, _ = QFileDialog.getOpenFileName(self, "Open PDF", start, "PDF files (*.pdf);;All files (*.*)")
        if path:
            self.load_pdf(Path(path))

    def load_pdf(self, path: Path, answers_path: Path | None = None) -> None:
        try:
            info = load_pdf_info(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Cannot open PDF", f"{path}\n\n{exc}")
            return

        self.pdf_path = path
        self.pdf_info = info
        self.cfg = None
        self.answers_path = None
        self.renderer = PreviewRenderer(PREVIEW_SCALE)
        self.renderer.set_pdf(path)

        loaded = False
        if answers_path is not None:
            loaded = self._load_answers_file(answers_path)
        else:
            sibling = path.with_name(f"{path.stem}_answers.json")
            if sibling.exists():
                loaded = self._load_answers_file(sibling)
            else:
                width, height = info.sizes[0]
                self.cfg = new_config(width, height)
                self.answers_path = sibling
                self._set_status(f"New answers file will be saved to {sibling.name} on your first edit.")
        if not loaded and self.cfg is None:
            width, height = info.sizes[0]
            self.cfg = new_config(width, height)
            self.answers_path = path.with_name(f"{path.stem}_answers.json")

        pages = answer_pages(self.cfg) if self.cfg else []
        self.page_no = pages[0] if pages else 1
        self.page_no = max(1, min(self.page_no, info.page_count))
        self._add_recent(path)
        self._update_title()
        self._update_file_labels()
        self._refresh_all(render=True)
        self.center_stack.setCurrentIndex(1)
        self._update_actions()
        self._set_status(f"Opened {path.name} ({info.page_count} pages)")

    def _load_answers_file(self, path: Path) -> bool:
        try:
            cfg = load_answers(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Cannot open answers JSON", f"{path}\n\n{exc}")
            return False
        if self.pdf_info is not None:
            warnings = validate_against_pdf(cfg, self.pdf_info.page_count)
            if warnings:
                QMessageBox.warning(
                    self,
                    "Answers file warnings",
                    "\n".join(warnings[:8]) + ("\n…" if len(warnings) > 8 else ""),
                )
        self.cfg = cfg
        self.answers_path = path
        self._update_file_labels()
        return True

    def open_answers(self) -> None:
        if not self.pdf_info:
            QMessageBox.information(self, "Open a PDF first", "Choose the source PDF before loading its answers.")
            return
        start = str(self.answers_path.parent) if self.answers_path else str(self.pdf_path.parent)
        path, _ = QFileDialog.getOpenFileName(self, "Open answers JSON", start, "JSON files (*.json);;All files (*.*)")
        if path and self._load_answers_file(Path(path)):
            pages = answer_pages(self.cfg) if self.cfg else []
            self.page_no = pages[0] if pages else 1
            self._refresh_all(render=True)
            self._set_status(f"Loaded {Path(path).name}")

    def new_answers(self) -> None:
        if not self.pdf_info or not self.pdf_path:
            return
        if self.cfg and answer_pages(self.cfg):
            answer = QMessageBox.question(
                self,
                "New answers file",
                "Replace the current answers for this PDF with a new, empty configuration?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return
        width, height = self.pdf_info.sizes[0]
        self.cfg = new_config(width, height)
        self.answers_path = self.pdf_path.with_name(f"{self.pdf_path.stem}_answers.json")
        self.page_no = 1
        self._update_file_labels()
        self._save_now()
        self._refresh_all(render=True)
        self._set_status("Created a new answers file")

    def save_as(self) -> None:
        if not self.cfg or not self.pdf_path:
            return
        start = str(self.answers_path or self.pdf_path.with_name(f"{self.pdf_path.stem}_answers.json"))
        path, _ = QFileDialog.getSaveFileName(self, "Save answers JSON", start, "JSON files (*.json)")
        if not path:
            return
        self.answers_path = Path(path)
        self._update_file_labels()
        self._save_now()
        self._refresh_all(render=False)
        self._set_status(f"Saved {Path(path).name}")

    # --------------------------------------------------------------- edits
    def _after_change(self, render: bool = True, save: bool = True) -> None:
        self.renderer.invalidate()
        if render:
            self._schedule_render()
        if save:
            self._schedule_save()
        self._refresh_page_list()
        self._refresh_config_view()
        self._update_actions()

    def _schedule_render(self) -> None:
        self.render_status.setText("Rendering…")
        self._render_timer.start()

    def _schedule_save(self) -> None:
        if self.answers_path is not None:
            self._save_timer.start()

    def _save_now(self) -> None:
        if not self.cfg or self.answers_path is None:
            return
        try:
            save_answers(self.answers_path, self.cfg)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Cannot save answers", f"{self.answers_path}\n\n{exc}")
            return
        self.save_status.setText(f"Saved {time.strftime('%H:%M')}")
        self._update_file_labels()
        self._update_actions()

    def _ensure_answers(self) -> bool:
        if not self.pdf_info or not self.cfg:
            return False
        values = resolved_values(self.cfg, self.page_no, *self._page_size(self.page_no))
        if values["has_answers"]:
            return True
        self.add_answers_to_page()
        return True

    def add_answers_to_page(self) -> None:
        if not self.pdf_info or not self.cfg:
            return
        width, height = self._page_size(self.page_no)
        ensure_page(self.cfg, self.page_no, width, height)
        self._refresh_all(render=True)
        if self.answers_path is not None:
            self._save_now()
        self._set_status(f"Added answers to page {self.page_no}")

    def _on_page_selected(self, row: int) -> None:
        if self._loading or row < 0 or not self.pdf_info:
            return
        item = self.page_list.item(row)
        if item is None:
            return
        page_no = int(item.data(Qt.UserRole))
        if page_no == self.page_no:
            return
        self.page_no = page_no
        self._load_page_ui()
        self._update_preview_scale()
        self._schedule_render()
        self._update_actions()

    def _step_page(self, delta: int) -> None:
        if not self.pdf_info:
            return
        target = max(1, min(self.pdf_info.page_count, self.page_no + delta))
        if target != self.page_no:
            self.page_no = target
            self._refresh_page_list()
            self._load_page_ui()
            self._update_preview_scale()
            self._schedule_render()
            self._update_actions()

    def _on_value_changed(self, key: str, value: Any) -> None:
        if self._loading or not self.cfg or not self.pdf_info:
            return
        width, height = self._page_size(self.page_no)
        set_page_value(self.cfg, self.page_no, key, value, width, height)
        self._after_change(render=True, save=True)

    def _on_seed_changed(self, value: int) -> None:
        if self._loading or not self.cfg:
            return
        self.cfg["seed"] = int(value)
        self._after_change(render=True, save=True)

    def _on_scale_changed(self, value: float) -> None:
        if self._loading or not self.cfg:
            return
        self.cfg["scale"] = clean_number(value)
        self._after_change(render=False, save=True)

    def _on_output_changed(self) -> None:
        if self._loading or not self.cfg:
            return
        self.cfg["output"] = self.output_edit.text().strip()
        self._after_change(render=False, save=True)

    def _browse_output(self) -> None:
        if not self.pdf_path:
            return
        start = str(suggested_output(self.pdf_path, self.cfg or {}))
        path, _ = QFileDialog.getSaveFileName(self, "Default output PDF", start, "PDF files (*.pdf)")
        if path:
            self.output_edit.setText(path)
            self._on_output_changed()

    def _on_font_changed(self, index: int) -> None:
        if self._loading or not self.cfg or index < 0:
            return
        value = self.font_combo.itemData(index)
        if not value:
            return
        self.cfg["font"] = str(value)
        self._after_change(render=True, save=True)

    def _browse_font(self) -> None:
        start = str(Path.home())
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Choose a handwriting font",
            start,
            "Font files (*.ttf *.otf *.ttc);;All files (*.*)",
        )
        if not path or not self.cfg:
            return
        self.cfg["font"] = path
        self._load_page_ui()
        self._after_change(render=True, save=True)

    def _randomize_seed(self) -> None:
        self.seed_spin.setValue(random.randint(1, 2_147_483_647))

    def _on_entries_changed(self) -> None:
        if self._loading or not self.cfg or not self.pdf_info:
            return
        entries = self.entries_editor.entries()
        width, height = self._page_size(self.page_no)
        set_entries(self.cfg, self.page_no, entries, width, height)
        self._after_change(render=True, save=True)

    def clear_page_style(self) -> None:
        if not self.cfg:
            return
        clear_page_overrides(self.cfg, self.page_no)
        self._load_page_ui()
        self._after_change(render=True, save=True)
        self._set_status(f"Cleared page {self.page_no} overrides")

    def apply_style_to_all(self) -> None:
        if not self.cfg:
            return
        pages = answer_pages(self.cfg)
        if len(pages) <= 1:
            self._set_status("There are no other answer pages to update.")
            return
        answer = QMessageBox.question(
            self,
            "Apply style to all pages",
            f"Copy this page's style (and start height) to the other {len(pages) - 1} answer page(s)?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        count = copy_style_to_all_pages(self.cfg, self.page_no)
        self._after_change(render=True, save=True)
        self._set_status(f"Applied this style to {count} page(s)")

    def _on_guide_toggled(self, key: str, checked: bool) -> None:
        self._guides[key] = bool(checked)
        self.preview_canvas.set_guides(self._guides)

    # -------------------------------------------------------------- render
    def _refresh_all(self, render: bool = True) -> None:
        self._refresh_page_list()
        self._load_page_ui()
        self._refresh_config_view()
        self._update_title()
        self._update_actions()
        self._update_preview_scale()
        if render:
            self._schedule_render()

    def render_now(self) -> None:
        """Synchronous preview refresh (used by the smoke test)."""
        self._render_timer.stop()
        self._render_preview()

    def _refresh_page_list(self) -> None:
        if not self.pdf_info or not self.cfg:
            self.page_list.clear()
            self.page_count_label.setText("—")
            return
        answers = set(answer_pages(self.cfg))
        with QSignalBlocker(self.page_list):
            self.page_list.clear()
            for page_no in range(1, self.pdf_info.page_count + 1):
                text = f"Page {page_no}"
                if page_no in answers:
                    text += "    ✎"
                item = QListWidgetItem(text)
                item.setData(Qt.UserRole, page_no)
                item.setSizeHint(QSize(0, 30))
                if page_no in answers:
                    item.setForeground(QColor("#43d19e"))
                    item.setToolTip("This page has answers")
                self.page_list.addItem(item)
            self.page_list.setCurrentRow(self.page_no - 1)
        self.page_count_label.setText(f"{self.pdf_info.page_count} pages")

    def _load_page_ui(self) -> None:
        if not self.cfg or not self.pdf_info:
            return
        self._loading = True
        try:
            width, height = self._page_size(self.page_no)
            values = resolved_values(self.cfg, self.page_no, width, height)
            has_answers = bool(values["has_answers"])

            for key, row in self.rows.items():
                low, high = limits_for_page(key, width, height)
                row.setRange(low, high)
                row.setValue(float(values.get(key, 0.0)), emit=False)
            self.color_row.setColor(str(values["ink"]), emit=False)
            for key, row in self.check_rows.items():
                row.setChecked(bool(values.get(key, False)))
            self.seed_spin.blockSignals(True)
            self.seed_spin.setValue(int(values["seed"]))
            self.seed_spin.blockSignals(False)
            self.scale_spin.blockSignals(True)
            self.scale_spin.setValue(float(values["scale"]))
            self.scale_spin.blockSignals(False)
            self.output_edit.setText(str(values["output"]))

            self._refresh_font_combo(str(values["font"]))
            self.page_label.setText(f"Page {self.page_no} / {self.pdf_info.page_count}")
            self.style_page_title.setText(f"Page {self.page_no}")
            if has_answers:
                self.page_badge.setText("Answers")
                self.page_badge.setObjectName("AnswerBadge")
                self.style_page_badge.setText("Answers")
                self.style_page_badge.setObjectName("AnswerBadge")
            else:
                self.page_badge.setText("No answers")
                self.page_badge.setObjectName("MutedBadge")
                self.style_page_badge.setText("No answers")
                self.style_page_badge.setObjectName("MutedBadge")
            self.page_badge.style().unpolish(self.page_badge)
            self.page_badge.style().polish(self.page_badge)
            self.style_page_badge.style().unpolish(self.style_page_badge)
            self.style_page_badge.style().polish(self.style_page_badge)

            self.page_style_widget.setEnabled(has_answers)
            self.no_page_hint.setVisible(not has_answers)
            self.add_page_button.setVisible(not has_answers)
            self.clear_overrides_button.setEnabled(has_answers)
            self.apply_all_button.setEnabled(has_answers)

            page_defaults = dict(self.cfg.get("defaults", {}))
            page_cfg = find_page_config(self.cfg, self.page_no)
            if page_cfg:
                page_defaults.update(page_cfg.get("defaults", {}))
            self.entries_editor.set_context(
                entries_for(self.cfg, self.page_no),
                {**page_defaults, **values},
                has_answers,
            )
        finally:
            self._loading = False

    def _refresh_font_combo(self, font_setting: str) -> None:
        with QSignalBlocker(self.font_combo):
            self.font_combo.clear()
            fonts = available_fonts()
            for label, value in fonts.items():
                self.font_combo.addItem(label, value)
            label = label_for_path(font_setting)
            if label is None and font_setting:
                name = Path(font_setting).name
                self.font_combo.addItem(f"Custom · {name}", font_setting)
                label = f"Custom · {name}"
            if label:
                index = self.font_combo.findText(label)
                if index >= 0:
                    self.font_combo.setCurrentIndex(index)

    def _refresh_config_view(self) -> None:
        if not self.cfg:
            self.config_view.clear()
            return
        self.config_view.setPlainText(pretty_json(self.cfg))

    def _render_preview(self) -> None:
        if not self.pdf_path or not self.cfg or not self.pdf_info:
            return
        started = time.perf_counter()
        try:
            font_path, warning = resolve_font(self.cfg, self.answers_path.parent if self.answers_path else self.pdf_path.parent)
            if warning:
                self.render_status.setText(warning)
                self.render_status.setToolTip(warning)
            image = self.renderer.render_page(self.cfg, self.page_no, font_path)
            width, height = self._page_size(self.page_no)
            values = resolved_values(self.cfg, self.page_no, width, height)
            self.preview_canvas.set_page(image, width, height, values, self._guides)
            elapsed = (time.perf_counter() - started) * 1000
            if not warning:
                self.render_status.setText(f"Rendered in {elapsed:.0f} ms")
                self.render_status.setToolTip("")
            self._update_preview_scale()
        except Exception as exc:  # noqa: BLE001
            self.preview_canvas.set_error(str(exc))
            self.render_status.setText("Preview error")
            self.render_status.setToolTip(str(exc))
            self._set_status(f"Preview error: {exc}", 8000)

    # --------------------------------------------------------------- preview
    def _update_preview_scale(self) -> None:
        if not self.pdf_info:
            return
        width, height = self._page_size(self.page_no)
        viewport = self.preview_scroll.viewport()
        available = max(120, viewport.width() - 36)
        fit_scale = available / max(1.0, width)
        scale = fit_scale * (self._zoom_percent / 100.0)
        self.preview_canvas.set_display_scale(scale)
        self.zoom_label.setText(f"{self._zoom_percent}%")

    def _zoom_by(self, delta: int) -> None:
        self._zoom_percent = max(40, min(250, self._zoom_percent + delta))
        self._update_preview_scale()

    def _fit_page(self) -> None:
        if not self.pdf_info:
            return
        width, height = self._page_size(self.page_no)
        viewport = self.preview_scroll.viewport()
        available_w = max(120, viewport.width() - 36)
        available_h = max(120, viewport.height() - 36)
        fit_w = available_w / max(1.0, width)
        fit_h = available_h / max(1.0, height)
        if fit_w <= 0:
            return
        percent = min(100.0, fit_h / fit_w * 100.0)
        self._zoom_percent = max(40, int(percent))
        self._update_preview_scale()

    def _on_boundary_edited(self, key: str, value: float) -> None:
        if not self.cfg or not self.pdf_info:
            return
        width, height = self._page_size(self.page_no)
        values = resolved_values(self.cfg, self.page_no, width, height)
        if key == "x":
            value = min(value, float(values["right"]) - 20.0)
        elif key == "right":
            value = max(value, float(values["x"]) + 20.0)
        elif key == "start_y":
            value = min(value, float(values["stop_y"]) - 20.0)
        elif key == "stop_y":
            value = max(value, float(values["start_y"]) + 20.0)
        set_page_value(self.cfg, self.page_no, key, value, width, height)
        values = resolved_values(self.cfg, self.page_no, width, height)
        self.preview_canvas.update_values(values)
        if key in self.rows:
            self.rows[key].setValue(float(values[key]), emit=False)

    def _on_drag_finished(self) -> None:
        self._after_change(render=True, save=True)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self.preview_scroll.viewport() and event.type() == QEvent.Resize:
            self._update_preview_scale()
        return super().eventFilter(obj, event)

    # ---------------------------------------------------------------- export
    def export_pdf(self) -> None:
        if not self.pdf_path or not self.cfg:
            return
        pages = answer_pages(self.cfg)
        if not pages:
            QMessageBox.information(self, "Nothing to export", "Add answers to at least one page first.")
            return
        try:
            font_path, warning = resolve_font(self.cfg, self.answers_path.parent if self.answers_path else self.pdf_path.parent)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Font error", str(exc))
            return
        if warning:
            self._set_status(warning, 8000)
        default = suggested_output(self.pdf_path, self.cfg)
        path, _ = QFileDialog.getSaveFileName(self, "Export handwritten PDF", str(default), "PDF files (*.pdf)")
        if not path:
            return
        self._start_export(Path(path), font_path)

    def _start_export(self, output: Path, font_path: str) -> None:
        if not self.pdf_path or not self.cfg:
            return
        snapshot = copy.deepcopy(self.cfg)
        pages = answer_pages(snapshot)
        scale = float(snapshot.get("scale", 3.0))
        progress = QProgressDialog("Preparing export…", "Cancel", 0, max(1, len(pages)), self)
        progress.setWindowTitle("Exporting handwritten PDF")
        progress.setWindowModality(Qt.WindowModal)
        progress.setMinimumDuration(0)
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        worker = ExportWorker(self.pdf_path, snapshot, output, font_path, scale, self)
        self._export_worker = worker

        progress.canceled.connect(worker.cancel)
        worker.progress.connect(
            lambda index, total, page_no: (
                progress.setMaximum(total),
                progress.setValue(max(0, index - 1)),
                progress.setLabelText(f"Rendering page {page_no}…"),
            )
        )

        def on_done(rendered: list) -> None:
            progress.setValue(progress.maximum())
            progress.close()
            self.cfg["output"] = str(output)
            self._schedule_save()
            self._set_status(f"Exported {len(rendered)} page(s) to {output.name}")
            box = QMessageBox(self)
            box.setWindowTitle("Export complete")
            box.setIcon(QMessageBox.Information)
            box.setText(f"Wrote {len(rendered)} page(s) to:\n{output}")
            open_button = box.addButton("Open PDF", QMessageBox.AcceptRole)
            folder_button = box.addButton("Show folder", QMessageBox.ActionRole)
            box.addButton("Close", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is open_button:
                _open_path(output)
            elif box.clickedButton() is folder_button:
                _open_path(output.parent)

        def on_failed(message: str) -> None:
            progress.close()
            QMessageBox.critical(self, "Export failed", message)

        def on_cancelled() -> None:
            progress.close()
            self._set_status("Export cancelled")

        worker.done.connect(on_done)
        worker.failed.connect(on_failed)
        worker.cancelled.connect(on_cancelled)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def export_grid_dialog(self) -> None:
        if not self.pdf_info or not self.pdf_path:
            return
        dialog = GridExportDialog(self.pdf_info.page_count, self.page_no, self)
        dialog.folder_edit.setText(str(self.pdf_path.parent / "preview"))
        if dialog.exec() != QDialog.Accepted:
            return
        pages, dpi, step, folder = dialog.values()
        progress = QProgressDialog("Rendering grid…", "Cancel", 0, max(1, len(pages)), self)
        progress.setWindowTitle("Exporting coordinate grids")
        progress.setWindowModality(Qt.WindowModal)
        progress.setMinimumDuration(0)
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        worker = GridWorker(self.pdf_path, pages, folder, dpi, step, self)
        self._grid_worker = worker
        progress.canceled.connect(worker.cancel)
        worker.progress.connect(
            lambda index, total, page_no: (
                progress.setMaximum(total),
                progress.setValue(max(0, index - 1)),
                progress.setLabelText(f"Rendering page {page_no}…"),
            )
        )

        def on_done(written: list) -> None:
            progress.setValue(progress.maximum())
            progress.close()
            self._set_status(f"Wrote {len(written)} grid PNG(s) to {folder}")
            box = QMessageBox(self)
            box.setWindowTitle("Grid export complete")
            box.setIcon(QMessageBox.Information)
            box.setText(f"Wrote {len(written)} PNG(s) to:\n{folder}")
            folder_button = box.addButton("Show folder", QMessageBox.ActionRole)
            box.addButton("Close", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is folder_button:
                _open_path(folder)

        def on_failed(message: str) -> None:
            progress.close()
            QMessageBox.critical(self, "Grid export failed", message)

        def on_cancelled() -> None:
            progress.close()
            self._set_status("Grid export cancelled")

        worker.done.connect(on_done)
        worker.failed.connect(on_failed)
        worker.cancelled.connect(on_cancelled)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    # ----------------------------------------------------------------- misc
    def open_json_in_editor(self) -> None:
        if not self.answers_path:
            return
        if not self.answers_path.exists():
            self._save_now()
        if self.answers_path.exists():
            _open_path(self.answers_path)

    def _copy_config(self) -> None:
        if not self.cfg:
            return
        from PySide6.QtGui import QGuiApplication

        QGuiApplication.clipboard().setText(pretty_json(self.cfg))
        self._set_status("Copied answers JSON to the clipboard")

    def show_about(self) -> None:
        QMessageBox.about(
            self,
            f"About {APP_TITLE}",
            f"<h3>{APP_TITLE}</h3>"
            "<p>A native Windows front-end for the handwritten PDF overlay toolkit.</p>"
            "<p>Open a PDF, add answers page by page, tune the handwriting, and export a "
            "PDF whose original pages are left untouched.</p>"
            "<p>Based on <a href='https://github.com/sunupamungkas20/hwt'>sunupamungkas20/hwt</a>. "
            "Code MIT licensed; bundled fonts keep their OFL licenses.</p>",
        )

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._save_timer.isActive():
            self._save_now()
        self._save_settings()
        super().closeEvent(event)
