# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Handwrite Studio (portable one-folder build)."""
from pathlib import Path

root = Path(SPECPATH)

datas = [
    (str(root / "ttf"), "ttf"),
    (str(root / "desktop" / "assets"), "desktop/assets"),
]

hiddenimports = [
    "pymupdf",
    "matplotlib.mathtext",
    "matplotlib.font_manager",
]

excludes = [
    "tkinter",
    "PyQt5",
    "PyQt6",
    "IPython",
    "pytest",
    "pandas",
    "scipy",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.Qt3DCore",
    "PySide6.QtCharts",
    "PySide6.QtMultimedia",
]

a = Analysis(
    [str(root / "handwrite_studio.py")],
    pathex=[str(root)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="HandwriteStudio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(root / "desktop" / "assets" / "app_icon.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="HandwriteStudio",
)
