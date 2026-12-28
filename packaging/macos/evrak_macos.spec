# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller .app bundle spec for Evrak (macOS Apple Silicon & Intel)."""
import os
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files

ROOT = Path(SPECPATH).resolve().parents[1]
ICON_FILE = ROOT / "packaging" / "macos" / "evrak.icns"
VERSION = os.environ.get("VERSION", "1.1.0")

datas = [(str(ROOT / "resources"), "resources")]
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
    console=False,
    icon=str(ICON_FILE) if ICON_FILE.exists() else None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Evrak")
app = BUNDLE(
    coll,
    name="Evrak.app",
    icon=str(ICON_FILE) if ICON_FILE.exists() else None,
    bundle_identifier="org.evrak.Evrak",
    info_plist={
        "CFBundleShortVersionString": VERSION,
        "CFBundleVersion": VERSION,
        "NSHighResolutionCapable": True,
        "LSMinimumSystemVersion": "12.0",
    },
)
