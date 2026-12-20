"""Dark theme for Handwrite Studio."""

BG = "#101218"
PANEL = "#171a22"
CARD = "#1e222d"
CARD_HOVER = "#242936"
BORDER = "#2b3140"
BORDER_LIGHT = "#3a4255"
TEXT = "#e7eaf2"
MUTED = "#8e97ac"
ACCENT = "#6d8cff"
ACCENT_HOVER = "#829cff"
ACCENT_DARK = "#4e6ae0"
SUCCESS = "#43d19e"
WARNING = "#f2b85c"
DANGER = "#ff6b7a"

STYLESHEET = f"""
* {{
    outline: none;
}}
QWidget {{
    background-color: {BG};
    color: {TEXT};
    font-family: "Segoe UI", "Segoe UI Variable", sans-serif;
    font-size: 9.5pt;
}}
QMainWindow, QDialog {{
    background-color: {BG};
}}
QMenuBar {{
    background-color: {PANEL};
    border-bottom: 1px solid {BORDER};
    padding: 2px 6px;
}}
QMenuBar::item {{
    background: transparent;
    padding: 5px 10px;
    border-radius: 5px;
}}
QMenuBar::item:selected {{
    background-color: {CARD_HOVER};
}}
QMenu {{
    background-color: {CARD};
    border: 1px solid {BORDER_LIGHT};
    border-radius: 8px;
    padding: 5px;
}}
QMenu::item {{
    padding: 6px 26px 6px 12px;
    border-radius: 5px;
}}
QMenu::item:selected {{
    background-color: {ACCENT_DARK};
}}
QMenu::separator {{
    height: 1px;
    background: {BORDER};
    margin: 5px 8px;
}}
QStatusBar {{
    background-color: {PANEL};
    border-top: 1px solid {BORDER};
    color: {MUTED};
    padding: 2px 8px;
}}
QStatusBar::item {{
    border: none;
}}
#Sidebar {{
    background-color: {PANEL};
    border-right: 1px solid {BORDER};
}}
#RightPanel {{
    background-color: {PANEL};
    border-left: 1px solid {BORDER};
}}
#AppTitle {{
    font-size: 17pt;
    font-weight: 700;
    color: {TEXT};
    background: transparent;
}}
#AppSubtitle {{
    color: {MUTED};
    font-size: 8.5pt;
    background: transparent;
}}
#SectionLabel {{
    color: {MUTED};
    font-size: 7.8pt;
    font-weight: 700;
    letter-spacing: 1.2px;
    background: transparent;
}}
#Card {{
    background-color: {CARD};
    border: 1px solid {BORDER};
    border-radius: 10px;
}}
#Card QLabel {{
    background: transparent;
}}
#CardPath {{
    color: {MUTED};
    font-size: 8.4pt;
}}
#PrimaryButton {{
    background-color: {ACCENT};
    color: #0d1020;
    border: none;
    border-radius: 8px;
    padding: 9px 14px;
    font-weight: 700;
}}
#PrimaryButton:hover {{
    background-color: {ACCENT_HOVER};
}}
#PrimaryButton:pressed {{
    background-color: {ACCENT_DARK};
}}
#PrimaryButton:disabled {{
    background-color: {BORDER};
    color: {MUTED};
}}
QPushButton {{
    background-color: {CARD};
    color: {TEXT};
    border: 1px solid {BORDER_LIGHT};
    border-radius: 7px;
    padding: 6px 12px;
}}
QPushButton:hover {{
    background-color: {CARD_HOVER};
    border-color: {ACCENT};
}}
QPushButton:pressed {{
    background-color: #202534;
}}
QPushButton:disabled {{
    color: #626a7d;
    border-color: {BORDER};
    background-color: {PANEL};
}}
QPushButton#GhostButton {{
    background: transparent;
    border: 1px solid transparent;
    color: {MUTED};
    padding: 4px 8px;
}}
QPushButton#GhostButton:hover {{
    color: {TEXT};
    background-color: {CARD_HOVER};
}}
QPushButton#DangerButton {{
    background: transparent;
    border: 1px solid {BORDER_LIGHT};
    color: {DANGER};
}}
QPushButton#DangerButton:hover {{
    border-color: {DANGER};
    background-color: rgba(255, 107, 122, 0.08);
}}
QToolButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 5px 9px;
    color: {MUTED};
}}
QToolButton:hover {{
    background-color: {CARD_HOVER};
    color: {TEXT};
}}
QToolButton:checked {{
    background-color: rgba(109, 140, 255, 0.16);
    border-color: rgba(109, 140, 255, 0.45);
    color: {ACCENT};
}}
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background-color: {CARD};
    border: 1px solid {BORDER_LIGHT};
    border-radius: 7px;
    padding: 5px 8px;
    selection-background-color: {ACCENT_DARK};
    selection-color: {TEXT};
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus,
QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
    border-color: {ACCENT};
}}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {{
    color: #626a7d;
    background-color: {PANEL};
}}
QComboBox::drop-down {{
    border: none;
    width: 22px;
}}
QComboBox QAbstractItemView {{
    background-color: {CARD};
    border: 1px solid {BORDER_LIGHT};
    border-radius: 7px;
    selection-background-color: {ACCENT_DARK};
    padding: 3px;
}}
QSpinBox::up-button, QDoubleSpinBox::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button {{
    background: transparent;
    border: none;
    width: 15px;
}}
QCheckBox {{
    spacing: 8px;
    background: transparent;
}}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid {BORDER_LIGHT};
    background-color: {CARD};
}}
QCheckBox::indicator:checked {{
    background-color: {ACCENT};
    border-color: {ACCENT};
}}
QSlider::groove:horizontal {{
    height: 4px;
    background: {BORDER};
    border-radius: 2px;
}}
QSlider::sub-page:horizontal {{
    background: {ACCENT};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    width: 13px;
    margin: -5px 0;
    border-radius: 6px;
    background: #f2f4fb;
    border: 2px solid {ACCENT};
}}
QSlider::handle:horizontal:hover {{
    background: #ffffff;
}}
QTabWidget::pane {{
    border: none;
    background: {PANEL};
}}
QTabBar {{
    background: {PANEL};
}}
QTabBar::tab {{
    background: transparent;
    color: {MUTED};
    padding: 8px 14px;
    margin-right: 4px;
    border-radius: 7px;
    font-weight: 600;
}}
QTabBar::tab:selected {{
    color: {TEXT};
    background: {CARD};
}}
QTabBar::tab:hover:!selected {{
    color: {TEXT};
    background: {CARD_HOVER};
}}
QListWidget {{
    background-color: transparent;
    border: none;
    padding: 2px;
}}
QListWidget::item {{
    background-color: transparent;
    border-radius: 7px;
    padding: 7px 9px;
    margin: 1px 0;
}}
QListWidget::item:hover {{
    background-color: {CARD_HOVER};
}}
QListWidget::item:selected {{
    background-color: rgba(109, 140, 255, 0.18);
    color: {TEXT};
}}
QScrollArea {{
    border: none;
    background: transparent;
}}
QScrollArea > QWidget > QWidget {{
    background: transparent;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {BORDER_LIGHT};
    border-radius: 4px;
    min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{
    background: #4b5469;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 10px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: {BORDER_LIGHT};
    border-radius: 4px;
    min-width: 30px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0;
}}
QGroupBox {{
    background-color: transparent;
    border: none;
    margin-top: 20px;
    padding-top: 4px;
    font-weight: 700;
    color: {TEXT};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 2px;
    top: 2px;
    color: {MUTED};
    font-size: 7.8pt;
    letter-spacing: 1.2px;
}}
QToolTip {{
    background-color: #0b0d12;
    color: {TEXT};
    border: 1px solid {BORDER_LIGHT};
    border-radius: 5px;
    padding: 4px 7px;
}}
QProgressDialog {{
    background-color: {PANEL};
}}
QProgressBar {{
    background-color: {CARD};
    border: 1px solid {BORDER_LIGHT};
    border-radius: 6px;
    text-align: center;
    padding: 2px;
    color: {TEXT};
}}
QProgressBar::chunk {{
    background-color: {ACCENT};
    border-radius: 5px;
}}
QSplitter::handle {{
    background: {BORDER};
    width: 1px;
}}
#PreviewBackdrop {{
    background-color: #0b0d12;
}}
#Toolbar {{
    background-color: {PANEL};
    border-bottom: 1px solid {BORDER};
}}
#PageBadge {{
    background-color: rgba(109, 140, 255, 0.14);
    border: 1px solid rgba(109, 140, 255, 0.35);
    color: {ACCENT};
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 8pt;
    font-weight: 700;
}}
#AnswerBadge {{
    background-color: rgba(67, 209, 158, 0.12);
    border: 1px solid rgba(67, 209, 158, 0.35);
    color: {SUCCESS};
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 8pt;
    font-weight: 700;
}}
#MutedBadge {{
    background-color: {CARD};
    border: 1px solid {BORDER};
    color: {MUTED};
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 8pt;
    font-weight: 600;
}}
#HintLabel {{
    color: {MUTED};
    font-size: 8.3pt;
}}
#ErrorLabel {{
    color: {DANGER};
    font-size: 8.6pt;
}}
#RenderStatus {{
    color: {MUTED};
    font-size: 8.3pt;
    background: transparent;
}}
#EmptyTitle {{
    font-size: 20pt;
    font-weight: 700;
    color: {TEXT};
    background: transparent;
}}
#EmptySubtitle {{
    color: {MUTED};
    font-size: 10pt;
    background: transparent;
}}
#EntryEditor {{
    background-color: {CARD};
    border: 1px solid {BORDER};
    border-radius: 9px;
}}
QFrame#Separator {{
    background-color: {BORDER};
    max-height: 1px;
    border: none;
}}
"""
