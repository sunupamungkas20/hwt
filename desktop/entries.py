"""Per-page answers/entries editor."""
from __future__ import annotations

import copy
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .config import entry_summary


class EntriesEditor(QWidget):
    """Edit one page's entries: text, math and blank-line spacers."""

    changed = Signal()
    addPageRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._entries: list[dict[str, Any]] = []
        self._defaults: dict[str, Any] = {}
        self._has_page = False
        self._loading = False
        self._current = -1
        self._build_ui()

    # ------------------------------------------------------------------- ui
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("ANSWERS ON THIS PAGE")
        title.setObjectName("SectionLabel")
        self.count_badge = QLabel("0 entries")
        self.count_badge.setObjectName("MutedBadge")
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self.count_badge)
        root.addLayout(header)

        self.prompt = QFrame()
        self.prompt.setObjectName("Card")
        prompt_layout = QVBoxLayout(self.prompt)
        prompt_layout.setContentsMargins(16, 16, 16, 16)
        prompt_layout.setSpacing(8)
        prompt_title = QLabel("No answers configured for this page")
        prompt_title.setStyleSheet("font-weight: 700; background: transparent;")
        prompt_text = QLabel(
            "Add answers to start writing on this page. Style controls on the "
            "left are inherited from the document defaults until you change them."
        )
        prompt_text.setWordWrap(True)
        prompt_text.setObjectName("HintLabel")
        add_button = QPushButton("Add answers to this page")
        add_button.setObjectName("PrimaryButton")
        add_button.setCursor(Qt.PointingHandCursor)
        add_button.clicked.connect(self.addPageRequested.emit)
        prompt_layout.addWidget(prompt_title)
        prompt_layout.addWidget(prompt_text)
        prompt_layout.addSpacing(2)
        prompt_layout.addWidget(add_button, 0, Qt.AlignLeft)
        root.addWidget(self.prompt)

        self.list = QListWidget()
        self.list.setMinimumHeight(150)
        self.list.setMaximumHeight(260)
        self.list.setSelectionMode(QListWidget.SingleSelection)
        self.list.setWordWrap(False)
        self.list.setTextElideMode(Qt.ElideRight)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.currentRowChanged.connect(self._load_row)
        root.addWidget(self.list)

        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        self.add_text_button = self._small_button("+ Text", self._add_text)
        self.add_math_button = self._small_button("+ Math", self._add_math)
        self.add_blank_button = self._small_button("+ Blank", self._add_blank)
        self.up_button = self._small_button("↑", self._move_up)
        self.down_button = self._small_button("↓", self._move_down)
        self.duplicate_button = self._small_button("Duplicate", self._duplicate)
        self.delete_button = self._small_button("Delete", self._delete, danger=True)
        for button in (
            self.add_text_button,
            self.add_math_button,
            self.add_blank_button,
        ):
            buttons.addWidget(button)
        buttons.addStretch(1)
        for button in (self.up_button, self.down_button, self.duplicate_button, self.delete_button):
            buttons.addWidget(button)
        root.addLayout(buttons)

        self.editor_stack = QStackedWidget()
        placeholder = QLabel("Select an entry to edit it.")
        placeholder.setAlignment(Qt.AlignCenter)
        placeholder.setObjectName("HintLabel")
        placeholder.setMinimumHeight(120)
        self.editor_stack.addWidget(placeholder)

        editor = QFrame()
        editor.setObjectName("EntryEditor")
        editor_layout = QVBoxLayout(editor)
        editor_layout.setContentsMargins(12, 12, 12, 12)
        editor_layout.setSpacing(8)

        top = QHBoxLayout()
        self.entry_label = QLabel("Entry")
        self.entry_label.setStyleSheet("font-weight: 700; background: transparent;")
        self.type_combo = QComboBox()
        self.type_combo.addItem("Text", "text")
        self.type_combo.addItem("Math", "math")
        self.type_combo.addItem("Blank line", "blank")
        self.type_combo.setFixedWidth(120)
        top.addWidget(self.entry_label)
        top.addStretch(1)
        top.addWidget(QLabel("Type"))
        top.addWidget(self.type_combo)
        editor_layout.addLayout(top)

        self.text_edit = QPlainTextEdit()
        self.text_edit.setPlaceholderText(
            "Write the answer here. Use ^{…} and _{…} for super/subscripts, "
            "and \\^ / \\_ for literal markers."
        )
        self.text_edit.setMinimumHeight(96)
        editor_layout.addWidget(self.text_edit)

        self.blank_row = QWidget()
        blank_layout = QHBoxLayout(self.blank_row)
        blank_layout.setContentsMargins(0, 0, 0, 0)
        blank_layout.addWidget(QLabel("Blank lines"))
        self.blank_spin = QSpinBox()
        self.blank_spin.setRange(1, 40)
        self.blank_spin.setFixedWidth(80)
        blank_layout.addWidget(self.blank_spin)
        blank_layout.addStretch(1)
        editor_layout.addWidget(self.blank_row)

        options = QHBoxLayout()
        self.box_check = QCheckBox("Box")
        self.underline_check = QCheckBox("Underline")
        options.addWidget(self.box_check)
        options.addWidget(self.underline_check)
        options.addStretch(1)
        editor_layout.addLayout(options)

        overrides = QHBoxLayout()
        self.size_check = QCheckBox("Size")
        self.size_spin = QDoubleSpinBox()
        self.size_spin.setRange(5.0, 24.0)
        self.size_spin.setSingleStep(0.1)
        self.size_spin.setDecimals(1)
        self.size_spin.setSuffix(" pt")
        self.size_spin.setFixedWidth(86)
        self.line_check = QCheckBox("Line height")
        self.line_spin = QDoubleSpinBox()
        self.line_spin.setRange(10.0, 48.0)
        self.line_spin.setSingleStep(0.1)
        self.line_spin.setDecimals(1)
        self.line_spin.setSuffix(" pt")
        self.line_spin.setFixedWidth(86)
        overrides.addWidget(self.size_check)
        overrides.addWidget(self.size_spin)
        overrides.addSpacing(8)
        overrides.addWidget(self.line_check)
        overrides.addWidget(self.line_spin)
        overrides.addStretch(1)
        editor_layout.addLayout(overrides)

        self.hint = QLabel(
            "Entry values override the page style. Leave Size / Line height unchecked to inherit."
        )
        self.hint.setObjectName("HintLabel")
        self.hint.setWordWrap(True)
        editor_layout.addWidget(self.hint)

        self.editor_stack.addWidget(editor)
        root.addWidget(self.editor_stack, 1)

        self.type_combo.currentIndexChanged.connect(self._on_type_changed)
        self.text_edit.textChanged.connect(self._on_text_changed)
        self.blank_spin.valueChanged.connect(self._on_blank_changed)
        self.box_check.toggled.connect(self._on_box_toggled)
        self.underline_check.toggled.connect(self._on_underline_toggled)
        self.size_check.toggled.connect(self._on_size_override)
        self.size_spin.valueChanged.connect(self._on_size_changed)
        self.line_check.toggled.connect(self._on_line_override)
        self.line_spin.valueChanged.connect(self._on_line_changed)

    def _small_button(self, text: str, slot, danger: bool = False) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("DangerButton" if danger else "")
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(slot)
        button.setStyleSheet("padding: 4px 8px; font-size: 8.6pt;")
        return button

    # ------------------------------------------------------------------ data
    def set_context(
        self,
        entries: list[dict[str, Any]],
        page_defaults: dict[str, Any],
        has_page: bool,
    ) -> None:
        self._loading = True
        self._entries = copy.deepcopy(entries) if entries else []
        self._defaults = dict(page_defaults)
        self._has_page = bool(has_page)
        self._current = -1
        self.list.clear()
        for index, entry in enumerate(self._entries):
            item = QListWidgetItem(self._item_text(index, entry))
            item.setToolTip(entry_summary(entry, 400))
            item.setForeground(self._item_color(entry))
            self.list.addItem(item)
        self._set_enabled(self._has_page)
        self.prompt.setVisible(not self._has_page)
        self.count_badge.setText(f"{len(self._entries)} entr{'y' if len(self._entries) == 1 else 'ies'}")
        self._loading = False
        if self._entries:
            self.list.setCurrentRow(0)
        else:
            self._show_placeholder()

    def entries(self) -> list[dict[str, Any]]:
        return copy.deepcopy(self._entries)

    def _set_enabled(self, enabled: bool) -> None:
        for widget in (
            self.list,
            self.add_text_button,
            self.add_math_button,
            self.add_blank_button,
            self.up_button,
            self.down_button,
            self.duplicate_button,
            self.delete_button,
            self.editor_stack,
        ):
            widget.setEnabled(enabled)

    def _item_text(self, index: int, entry: dict[str, Any]) -> str:
        if "blank_lines" in entry:
            icon = "␣"
        elif str(entry.get("type", "text")) == "math":
            icon = "∑"
        else:
            icon = "✎"
        return f"{index + 1:>2}.  {icon}  {entry_summary(entry)}"

    def _item_color(self, entry: dict[str, Any]) -> QColor:
        if "blank_lines" in entry:
            return QColor("#8e97ac")
        if str(entry.get("type", "text")) == "math":
            return QColor("#f2b85c")
        return QColor("#e7eaf2")

    def _refresh_item(self, row: int) -> None:
        if not 0 <= row < self.list.count() or not 0 <= row < len(self._entries):
            return
        item = self.list.item(row)
        entry = self._entries[row]
        item.setText(self._item_text(row, entry))
        item.setToolTip(entry_summary(entry, 400))
        item.setForeground(self._item_color(entry))

    def _show_placeholder(self) -> None:
        self.editor_stack.setCurrentIndex(0)

    def _load_row(self, row: int) -> None:
        if self._loading:
            return
        self._current = row
        if not 0 <= row < len(self._entries):
            self._show_placeholder()
            return
        entry = self._entries[row]
        self._loading = True
        kind = "blank" if "blank_lines" in entry else str(entry.get("type", "text"))
        index = {"text": 0, "math": 1, "blank": 2}.get(kind, 0)
        self.type_combo.setCurrentIndex(index)
        self.entry_label.setText(f"Entry {row + 1}")
        self.text_edit.setPlainText(str(entry.get("text", "")))
        self.blank_spin.setValue(int(entry.get("blank_lines", 1)))
        page_box = bool(self._defaults.get("box", False))
        page_underline = bool(self._defaults.get("underline", False))
        self.box_check.setChecked(bool(entry.get("box", page_box)))
        self.underline_check.setChecked(bool(entry.get("underline", page_underline)))
        has_size = "font_size" in entry
        self.size_check.setChecked(has_size)
        self.size_spin.setValue(float(entry.get("font_size", self._defaults.get("font_size", 11.5))))
        self.size_spin.setEnabled(has_size)
        has_line = "line_height" in entry
        self.line_check.setChecked(has_line)
        self.line_spin.setValue(float(entry.get("line_height", self._defaults.get("line_height", 20.0))))
        self.line_spin.setEnabled(has_line)
        self._apply_type_visibility(kind)
        self._loading = False
        self.editor_stack.setCurrentIndex(1)

    def _apply_type_visibility(self, kind: str) -> None:
        is_blank = kind == "blank"
        self.text_edit.setVisible(not is_blank)
        self.blank_row.setVisible(is_blank)
        self.box_check.setEnabled(not is_blank)
        self.underline_check.setEnabled(not is_blank)
        self.size_check.setEnabled(not is_blank)
        self.line_check.setEnabled(not is_blank)
        self.size_spin.setEnabled(not is_blank and self.size_check.isChecked())
        self.line_spin.setEnabled(not is_blank and self.line_check.isChecked())

    # ---------------------------------------------------------------- events
    def _on_type_changed(self) -> None:
        if self._loading or self._current < 0:
            return
        entry = self._entries[self._current]
        kind = self.type_combo.currentData()
        if kind == "blank":
            self._entries[self._current] = {"blank_lines": int(self.blank_spin.value())}
        elif kind == "math":
            entry.pop("blank_lines", None)
            entry["type"] = "math"
            entry.setdefault("text", "")
        else:
            entry.pop("blank_lines", None)
            entry.pop("type", None)
            entry.setdefault("text", "")
        self._refresh_item(self._current)
        self._load_row(self._current)
        self.changed.emit()

    def _on_text_changed(self) -> None:
        if self._loading or self._current < 0:
            return
        entry = self._entries[self._current]
        if "blank_lines" in entry:
            return
        entry["text"] = self.text_edit.toPlainText()
        self._refresh_item(self._current)
        self.changed.emit()

    def _on_blank_changed(self, value: int) -> None:
        if self._loading or self._current < 0:
            return
        entry = self._entries[self._current]
        if "blank_lines" not in entry:
            return
        entry["blank_lines"] = int(value)
        self._refresh_item(self._current)
        self.changed.emit()

    def _on_box_toggled(self, checked: bool) -> None:
        if self._loading or self._current < 0:
            return
        entry = self._entries[self._current]
        if "blank_lines" in entry:
            return
        entry["box"] = bool(checked)
        self.changed.emit()

    def _on_underline_toggled(self, checked: bool) -> None:
        if self._loading or self._current < 0:
            return
        entry = self._entries[self._current]
        if "blank_lines" in entry:
            return
        entry["underline"] = bool(checked)
        self.changed.emit()

    def _on_size_override(self, checked: bool) -> None:
        if self._loading or self._current < 0:
            return
        entry = self._entries[self._current]
        if "blank_lines" in entry:
            return
        if checked:
            entry["font_size"] = float(self.size_spin.value())
        else:
            entry.pop("font_size", None)
        self.size_spin.setEnabled(bool(checked))
        self.changed.emit()

    def _on_size_changed(self, value: float) -> None:
        if self._loading or self._current < 0:
            return
        entry = self._entries[self._current]
        if "blank_lines" in entry or "font_size" not in entry:
            return
        entry["font_size"] = float(value)
        self.changed.emit()

    def _on_line_override(self, checked: bool) -> None:
        if self._loading or self._current < 0:
            return
        entry = self._entries[self._current]
        if "blank_lines" in entry:
            return
        if checked:
            entry["line_height"] = float(self.line_spin.value())
        else:
            entry.pop("line_height", None)
        self.line_spin.setEnabled(bool(checked))
        self.changed.emit()

    def _on_line_changed(self, value: float) -> None:
        if self._loading or self._current < 0:
            return
        entry = self._entries[self._current]
        if "blank_lines" in entry or "line_height" not in entry:
            return
        entry["line_height"] = float(value)
        self.changed.emit()

    # ----------------------------------------------------------------- edits
    def _add_text(self) -> None:
        self._insert_entry({"text": ""}, focus_text=True)

    def _add_math(self) -> None:
        self._insert_entry({"type": "math", "text": ""})

    def _add_blank(self) -> None:
        self._insert_entry({"blank_lines": 1})

    def _insert_entry(self, entry: dict[str, Any], focus_text: bool = False) -> None:
        if not self._has_page:
            self.addPageRequested.emit()
            return
        self._entries.append(entry)
        item = QListWidgetItem(self._item_text(len(self._entries) - 1, entry))
        item.setForeground(self._item_color(entry))
        self.list.addItem(item)
        self.count_badge.setText(f"{len(self._entries)} entr{'y' if len(self._entries) == 1 else 'ies'}")
        self.list.setCurrentRow(len(self._entries) - 1)
        self.changed.emit()
        if focus_text:
            self.text_edit.setFocus()

    def _move_up(self) -> None:
        row = self.list.currentRow()
        if row <= 0:
            return
        self._entries[row - 1], self._entries[row] = self._entries[row], self._entries[row - 1]
        self._reload_list(select=row - 1)

    def _move_down(self) -> None:
        row = self.list.currentRow()
        if row < 0 or row >= len(self._entries) - 1:
            return
        self._entries[row + 1], self._entries[row] = self._entries[row], self._entries[row + 1]
        self._reload_list(select=row + 1)

    def _duplicate(self) -> None:
        row = self.list.currentRow()
        if not 0 <= row < len(self._entries):
            return
        self._entries.insert(row + 1, copy.deepcopy(self._entries[row]))
        self._reload_list(select=row + 1)

    def _delete(self) -> None:
        row = self.list.currentRow()
        if not 0 <= row < len(self._entries):
            return
        del self._entries[row]
        self._reload_list(select=min(row, len(self._entries) - 1))

    def _reload_list(self, select: int) -> None:
        self._loading = True
        self.list.clear()
        for index, entry in enumerate(self._entries):
            item = QListWidgetItem(self._item_text(index, entry))
            item.setToolTip(entry_summary(entry, 400))
            item.setForeground(self._item_color(entry))
            self.list.addItem(item)
        self.count_badge.setText(f"{len(self._entries)} entr{'y' if len(self._entries) == 1 else 'ies'}")
        self._loading = False
        if self._entries:
            self.list.setCurrentRow(max(0, min(select, len(self._entries) - 1)))
        else:
            self._current = -1
            self._show_placeholder()
        self.changed.emit()
