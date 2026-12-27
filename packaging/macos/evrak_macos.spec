# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller .app bundle spec for Evrak (macOS Apple Silicon & Intel)."""
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parents[1]
BIN_DIR = ROOT / "packaging" / "macos" / "bundled_bin"

datas = [(str(ROOT / "resources"), "resources")]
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
    excludes=["tkinter", "unittest", "pytest"],
    noarchive=False,
)

pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Evrak", console=False)
coll = COLLECT(exe, a.binaries, a.datas, name="Evrak")
app = BUNDLE(
    coll,
    name="Evrak.app",
    bundle_identifier="org.evrak.Evrak",
    info_plist={
        "CFBundleShortVersionString": "1.1.0",
        "NSHighResolutionCapable": True,
        "LSMinimumSystemVersion": "12.0",
    },
)
