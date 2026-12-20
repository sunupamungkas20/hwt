"""Reusable widgets: labeled sliders, color picker, preview canvas, empty state."""
from __future__ import annotations

from typing import Any

from PIL import Image
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from .config import clean_number, limits_for_page

MARGIN = 18


def pil_to_pixmap(image: Image.Image) -> QPixmap:
    rgb = image.convert("RGB")
    data = rgb.tobytes("raw", "RGB")
    qimage = QImage(data, rgb.width, rgb.height, rgb.width * 3, QImage.Format_RGB888).copy()
    return QPixmap.fromImage(qimage)


class SliderRow(QWidget):
    """A label + slider + numeric spin box, emitting ``(key, value)``."""

    valueChanged = Signal(str, float)

    def __init__(
        self,
        key: str,
        label: str,
        value: float,
        low: float,
        high: float,
        step: float = 0.1,
        decimals: int = 2,
        suffix: str = " pt",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.key = key
        self._low = float(low)
        self._high = float(high)
        self._step = float(step)
        self._decimals = int(decimals)
        self._syncing = False

        self.label = QLabel(label)
        self.label.setMinimumWidth(112)
        self.label.setMaximumWidth(112)
        self.label.setStyleSheet("color: #b8c0d4; background: transparent;")

        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 1000)
        self.slider.setFocusPolicy(Qt.NoFocus)

        self.spin = QDoubleSpinBox()
        self.spin.setDecimals(self._decimals)
        self.spin.setSingleStep(self._step)
        self.spin.setSuffix(suffix)
        self.spin.setKeyboardTracking(False)
        self.spin.setFixedWidth(88)
        self.spin.setAlignment(Qt.AlignRight)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(self.label)
        layout.addWidget(self.slider, 1)
        layout.addWidget(self.spin)

        self.slider.valueChanged.connect(self._on_slider)
        self.spin.valueChanged.connect(self._on_spin)
        self.setRange(low, high)
        self.setValue(value, emit=False)

    def _round(self, value: float) -> float:
        rounded = round(float(value) / self._step) * self._step if self._step else float(value)
        return round(rounded, self._decimals)

    def _to_slider(self, value: float) -> int:
        span = self._high - self._low
        if span <= 0:
            return 0
        return int(round((float(value) - self._low) / span * 1000))

    def _from_slider(self, position: int) -> float:
        span = self._high - self._low
        return self._low + span * position / 1000.0

    def setRange(self, low: float, high: float) -> None:
        if high <= low:
            high = low + 1.0
        self._low = float(low)
        self._high = float(high)
        self.spin.setRange(self._low, self._high)
        self.setValue(min(max(self.value(), self._low), self._high), emit=False)

    def value(self) -> float:
        return float(self.spin.value())

    def setValue(self, value: float, emit: bool = False) -> None:
        value = min(max(float(value), self._low), self._high)
        value = self._round(value)
        changed = abs(value - self.value()) > 1e-9
        self._syncing = True
        self.spin.setValue(value)
        self.slider.setValue(self._to_slider(value))
        self._syncing = False
        if emit and changed:
            self.valueChanged.emit(self.key, value)

    def _on_slider(self, position: int) -> None:
        if self._syncing:
            return
        self.setValue(self._from_slider(position), emit=True)

    def _on_spin(self, value: float) -> None:
        if self._syncing:
            return
        self.setValue(value, emit=True)

    def setSuffix(self, suffix: str) -> None:
        self.spin.setSuffix(suffix)


class ColorRow(QWidget):
    colorChanged = Signal(str)

    def __init__(self, color: str = "#263A63", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._color = color
        self.label = QLabel("Ink color")
        self.label.setMinimumWidth(112)
        self.label.setMaximumWidth(112)
        self.label.setStyleSheet("color: #b8c0d4; background: transparent;")
        self.swatch = QPushButton()
        self.swatch.setFixedSize(38, 24)
        self.swatch.setCursor(Qt.PointingHandCursor)
        self.hex_label = QLabel(color.upper())
        self.hex_label.setStyleSheet("color: #8e97ac; background: transparent;")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(self.label)
        layout.addWidget(self.swatch)
        layout.addWidget(self.hex_label)
        layout.addStretch(1)
        self.swatch.clicked.connect(self._pick)
        self.setColor(color, emit=False)

    def setColor(self, color: str, emit: bool = False) -> None:
        if not QColor(color).isValid():
            return
        changed = color.lower() != self._color.lower()
        self._color = color
        self.swatch.setStyleSheet(
            f"background-color: {color}; border: 1px solid #3a4255; border-radius: 6px;"
        )
        self.hex_label.setText(color.upper())
        if emit and changed:
            self.colorChanged.emit(color)

    def color(self) -> str:
        return self._color

    def _pick(self) -> None:
        chosen = QColorDialog.getColor(QColor(self._color), self, "Choose ink color")
        if chosen.isValid():
            self.setColor(chosen.name(), emit=True)


class CheckRow(QWidget):
    toggled = Signal(str, bool)

    def __init__(self, key: str, label: str, checked: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.key = key
        self.checkbox = QCheckBox(label)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.checkbox)
        layout.addStretch(1)
        self.checkbox.setChecked(bool(checked))
        self.checkbox.toggled.connect(lambda value: self.toggled.emit(self.key, bool(value)))

    def setChecked(self, checked: bool) -> None:
        self.checkbox.blockSignals(True)
        self.checkbox.setChecked(bool(checked))
        self.checkbox.blockSignals(False)

    def isChecked(self) -> bool:
        return self.checkbox.isChecked()


class PreviewCanvas(QWidget):
    """Page image plus vector guides and draggable writing boundaries."""

    boundaryEdited = Signal(str, float)
    dragFinished = Signal()
    zoomStep = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pixmap: QPixmap | None = None
        self._page_w = 612.0
        self._page_h = 792.0
        self._values: dict[str, Any] = {}
        self._guides = {"region": True, "lines": False, "grid": False}
        self._display_scale = 1.0
        self._error = ""
        self._drag_key: str | None = None
        self._hover_key: str | None = None
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setCursor(Qt.ArrowCursor)

    # ------------------------------------------------------------------ data
    def set_page(
        self,
        image: Image.Image | None,
        page_w: float,
        page_h: float,
        values: dict[str, Any],
        guides: dict[str, bool],
    ) -> None:
        self._page_w = float(page_w)
        self._page_h = float(page_h)
        self._values = dict(values)
        self._guides = dict(guides)
        self._error = ""
        self._pixmap = pil_to_pixmap(image) if image is not None else None
        self._update_geometry()

    def update_values(self, values: dict[str, Any]) -> None:
        self._values = dict(values)
        self.update()

    def set_guides(self, guides: dict[str, bool]) -> None:
        self._guides = dict(guides)
        self.update()

    def set_error(self, message: str) -> None:
        self._error = message
        self._pixmap = None
        self._update_geometry()
        self.update()

    def set_display_scale(self, scale: float) -> None:
        self._display_scale = max(0.05, float(scale))
        self._update_geometry()

    def _update_geometry(self) -> None:
        width = int(round(self._page_w * self._display_scale)) + 2 * MARGIN
        height = int(round(self._page_h * self._display_scale)) + 2 * MARGIN
        self.setFixedSize(max(40, width), max(40, height))
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(
            int(round(self._page_w * self._display_scale)) + 2 * MARGIN,
            int(round(self._page_h * self._display_scale)) + 2 * MARGIN,
        )

    def _page_rect(self) -> QRectF:
        return QRectF(
            MARGIN,
            MARGIN,
            self._page_w * self._display_scale,
            self._page_h * self._display_scale,
        )

    # ----------------------------------------------------------------- paint
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        page = self._page_rect()

        # Soft drop shadow inside the margin.
        painter.setPen(Qt.NoPen)
        for offset, alpha in ((6, 24), (3, 36), (1, 48)):
            painter.setBrush(QColor(0, 0, 0, alpha))
            painter.drawRoundedRect(page.adjusted(-offset, -offset + 3, offset, offset + 3), 5, 5)

        painter.setBrush(QColor("#ffffff"))
        painter.drawRoundedRect(page, 3, 3)

        path = QPainterPath()
        path.addRoundedRect(page, 3, 3)
        painter.save()
        painter.setClipPath(path)
        if self._pixmap is not None and not self._pixmap.isNull():
            painter.drawPixmap(page.toRect(), self._pixmap)
        elif not self._error:
            painter.fillRect(page, QColor("#ffffff"))
        if self._error:
            painter.fillRect(page, QColor("#fff7f7"))
            painter.setPen(QColor("#b3263a"))
            font = QFont("Segoe UI", 10)
            painter.setFont(font)
            text_rect = page.adjusted(28, 28, -28, -28)
            painter.drawText(text_rect, Qt.AlignTop | Qt.TextWordWrap, self._error)
        painter.restore()

        painter.setPen(QPen(QColor("#3a4255"), 1))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(page, 3, 3)

        if not self._error and self._values:
            self._paint_guides(painter)

        painter.end()

    def _paint_guides(self, painter: QPainter) -> None:
        scale = self._display_scale
        ox, oy = MARGIN, MARGIN
        x = float(self._values.get("x", 54.0))
        right = float(self._values.get("right", self._page_w - 70.0))
        start_y = float(self._values.get("start_y", 60.0))
        stop_y = float(self._values.get("stop_y", self._page_h - 55.0))
        line_height = max(1.0, float(self._values.get("line_height", 20.0)))

        if self._guides.get("grid"):
            painter.setPen(QPen(QColor(255, 107, 122, 60), 1))
            for gx in range(0, int(self._page_w) + 1, 50):
                px = ox + gx * scale
                painter.drawLine(QPointF(px, oy), QPointF(px, oy + self._page_h * scale))
            painter.setPen(QPen(QColor(109, 140, 255, 60), 1))
            for gy in range(0, int(self._page_h) + 1, 50):
                py = oy + gy * scale
                painter.drawLine(QPointF(ox, py), QPointF(ox + self._page_w * scale, py))
            painter.setFont(QFont("Segoe UI", 7))
            painter.setPen(QColor(255, 107, 122, 170))
            for gx in range(0, int(self._page_w) + 1, 100):
                painter.drawText(QPointF(ox + gx * scale + 2, oy + 10), str(gx))
            painter.setPen(QColor(109, 140, 255, 170))
            for gy in range(100, int(self._page_h) + 1, 100):
                painter.drawText(QPointF(ox + 2, oy + gy * scale - 2), str(gy))

        region = QRectF(
            ox + x * scale,
            oy + start_y * scale,
            max(1.0, (right - x) * scale),
            max(1.0, (stop_y - start_y) * scale),
        )
        if self._guides.get("region"):
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(109, 140, 255, 22))
            painter.drawRect(region)
            pen = QPen(QColor(109, 140, 255, 150), 1, Qt.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(region)

        if self._guides.get("lines"):
            pen = QPen(QColor(109, 140, 255, 85), 1, Qt.DotLine)
            painter.setPen(pen)
            painter.setFont(QFont("Segoe UI", 7))
            y = start_y
            index = 1
            guard = 0
            while y <= stop_y + 0.01 and guard < 500:
                py = oy + y * scale
                painter.drawLine(QPointF(ox + x * scale, py), QPointF(ox + right * scale, py))
                if line_height * scale >= 11:
                    painter.setPen(QColor(109, 140, 255, 150))
                    painter.drawText(QPointF(ox + x * scale + 2, py - 2), str(index))
                    painter.setPen(pen)
                y += line_height
                index += 1
                guard += 1

        # Boundary handles.
        handles = [
            ("x", x, QColor("#6d8cff"), True),
            ("right", right, QColor("#43d19e"), True),
            ("start_y", start_y, QColor("#f2b85c"), False),
            ("stop_y", stop_y, QColor("#ff6b7a"), False),
        ]
        painter.setFont(QFont("Segoe UI", 7, QFont.DemiBold))
        for key, value, color, vertical in handles:
            active = key in (self._drag_key, self._hover_key)
            pen = QPen(color, 2 if active else 1)
            if not active:
                pen.setStyle(Qt.DashLine)
            painter.setPen(pen)
            if vertical:
                px = ox + value * scale
                painter.drawLine(QPointF(px, oy), QPointF(px, oy + self._page_h * scale))
            else:
                py = oy + value * scale
                painter.drawLine(QPointF(ox, py), QPointF(ox + self._page_w * scale, py))

        # Value chips sit just outside the writing region so they never cover text.
        chips = [
            (f"x {x:g}", ox + x * scale - 5, oy + start_y * scale + 3, QColor("#6d8cff"), True),
            (f"right {right:g}", ox + right * scale + 5, oy + start_y * scale + 3, QColor("#43d19e"), False),
            (f"start {start_y:g}", ox + x * scale - 5, oy + start_y * scale - 18, QColor("#f2b85c"), True),
            (f"stop {stop_y:g}", ox + x * scale - 5, oy + stop_y * scale - 18, QColor("#ff6b7a"), True),
        ]
        for text, cx, cy, color, align_right in chips:
            self._paint_chip(painter, text, cx, cy, color, align_right=align_right)

    def _paint_chip(self, painter: QPainter, text: str, x: float, y: float, color: QColor, align_right: bool = False) -> None:
        metrics = QFontMetrics(painter.font())
        width = metrics.horizontalAdvance(text) + 10
        height = metrics.height() + 2
        left = x - width if align_right else x
        rect = QRectF(left, y, width, height)
        painter.setPen(QPen(QColor(color.red(), color.green(), color.blue(), 120), 1))
        painter.setBrush(QColor(16, 18, 24, 215))
        painter.drawRoundedRect(rect, 4, 4)
        painter.setPen(color)
        painter.drawText(rect, Qt.AlignCenter, text)

    # ----------------------------------------------------------------- mouse
    def _hit_test(self, pos: QPointF) -> str | None:
        if not self._values or self._display_scale <= 0:
            return None
        page = self._page_rect().adjusted(-8, -8, 8, 8)
        if not page.contains(pos):
            return None
        scale = self._display_scale
        ox, oy = MARGIN, MARGIN
        x = float(self._values.get("x", 54.0))
        right = float(self._values.get("right", self._page_w - 70.0))
        start_y = float(self._values.get("start_y", 60.0))
        stop_y = float(self._values.get("stop_y", self._page_h - 55.0))
        candidates = [
            ("x", abs(pos.x() - (ox + x * scale))),
            ("right", abs(pos.x() - (ox + right * scale))),
            ("start_y", abs(pos.y() - (oy + start_y * scale))),
            ("stop_y", abs(pos.y() - (oy + stop_y * scale))),
        ]
        key, distance = min(candidates, key=lambda item: item[1])
        return key if distance <= 7 else None

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            key = self._hit_test(event.position())
            if key:
                self._drag_key = key
                self._set_cursor_for(key)
                self.update()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_key:
            scale = self._display_scale
            if self._drag_key in ("x", "right"):
                value = (event.position().x() - MARGIN) / scale
            else:
                value = (event.position().y() - MARGIN) / scale
            self.boundaryEdited.emit(self._drag_key, value)
            event.accept()
            return
        key = self._hit_test(event.position())
        if key != self._hover_key:
            self._hover_key = key
            if key:
                self._set_cursor_for(key)
            else:
                self.setCursor(Qt.ArrowCursor)
            self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._drag_key:
            self._drag_key = None
            self.setCursor(Qt.ArrowCursor)
            self.update()
            self.dragFinished.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hover_key:
            self._hover_key = None
            self.setCursor(Qt.ArrowCursor)
            self.update()
        super().leaveEvent(event)

    def _set_cursor_for(self, key: str) -> None:
        if key in ("x", "right"):
            self.setCursor(Qt.SizeHorCursor)
        else:
            self.setCursor(Qt.SizeVerCursor)

    def wheelEvent(self, event) -> None:  # noqa: N802
        if event.modifiers() & Qt.ControlModifier:
            self.zoomStep.emit(1 if event.angleDelta().y() > 0 else -1)
            event.accept()
            return
        super().wheelEvent(event)


class EmptyState(QWidget):
    openRequested = Signal()

    def __init__(self, icon: QPixmap | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 40, 40, 40)
        layout.setSpacing(14)
        layout.addStretch(1)

        if icon is not None:
            icon_label = QLabel()
            icon_label.setAlignment(Qt.AlignCenter)
            icon_label.setPixmap(icon.scaled(128, 128, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            icon_label.setStyleSheet("background: transparent;")
            layout.addWidget(icon_label)

        title = QLabel("Open a PDF to get started")
        title.setObjectName("EmptyTitle")
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)

        subtitle = QLabel(
            "Pick the worksheet PDF, then add handwriting answers page by page.\n"
            "Your answers JSON is saved next to the PDF automatically."
        )
        subtitle.setObjectName("EmptySubtitle")
        subtitle.setAlignment(Qt.AlignCenter)
        layout.addWidget(subtitle)

        button = QPushButton("Open PDF…")
        button.setObjectName("PrimaryButton")
        button.setFixedWidth(180)
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(self.openRequested.emit)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button)
        row.addStretch(1)
        layout.addLayout(row)
        layout.addStretch(1)


def separator() -> QFrame:
    line = QFrame()
    line.setObjectName("Separator")
    line.setFrameShape(QFrame.HLine)
    line.setFixedHeight(1)
    return line
