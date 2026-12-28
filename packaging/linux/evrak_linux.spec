# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller portable build spec for Evrak (Linux x86_64)."""
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files

ROOT = Path(SPECPATH).resolve().parents[1]

datas = [
    (str(ROOT / "resources"), "resources"),
]
try:
    datas += collect_data_files("ocrmypdf")
except Exception:
    pass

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
        "ocrmypdf.__main__",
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
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="Evrak",
)
