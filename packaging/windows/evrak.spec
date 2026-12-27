# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller all-in-one build spec for Evrak (Windows x64)."""
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parents[1]
BIN_DIR = ROOT / "packaging" / "windows" / "bundled_bin"

datas = [
    (str(ROOT / "resources"), "resources"),
]
if BIN_DIR.exists():
    datas.append((str(BIN_DIR), "bin"))

a = Analysis(
    [str(ROOT / "evrak" / "__main__.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=[
        "evrak.workers.pdf2docx_run",
        "pillow_heif",
        "openpyxl",
        "pikepdf",
        "ocrmypdf",
        "pdf2docx",
        "PySide6.QtSvg",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "unittest", "pytest"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Evrak",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="Evrak",
)
