"""Harici araçların ve isteğe bağlı Python modüllerinin tespiti."""
from __future__ import annotations

import functools
import importlib.util
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from . import offline

_IS_WIN = sys.platform == "win32"


@dataclass
class Dep:
    key: str
    label: str
    purpose: str
    package: str          # CachyOS/Arch paket adı (pacman) ya da pip
    available: bool
    detail: str = ""


def _version_key(p: Path) -> list[int]:
    return [int(x) for x in re.findall(r"\d+", p.parent.name)]


def _bundled_bin_dirs() -> list[Path]:
    """Uygulamayla gelen bin/ klasörleri ve platform standart kurulum konumları."""
    dirs: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", "")
    if meipass:
        mp = Path(meipass)
        dirs.append(mp / "bin")
        if _IS_WIN:
            dirs.append(mp / "bin" / "LibreOffice" / "program")
        tess = mp / "bin" / "tessdata"
        if tess.is_dir() and not os.environ.get("TESSDATA_PREFIX"):
            os.environ["TESSDATA_PREFIX"] = str(tess)
    dirs.append(Path(__file__).resolve().parents[2] / "bin")
    if _IS_WIN:
        roots = [os.environ.get(v) for v in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)")]
        for root in dict.fromkeys(r for r in roots if r):
            base = Path(root)
            dirs += [base / "LibreOffice" / "program", base / "Tesseract-OCR"]
            # Birden çok Ghostscript kuruluysa en yeni sürüm önce
            dirs += sorted(base.glob("gs/*/bin"), key=_version_key, reverse=True)
            dirs += [base / "Pandoc", base / "ffmpeg" / "bin"]
    elif sys.platform == "darwin":
        dirs += [
            Path("/opt/homebrew/bin"),
            Path("/usr/local/bin"),
            Path("/Applications/LibreOffice.app/Contents/MacOS"),
        ]
    return [d for d in dirs if d.is_dir()]


@functools.lru_cache(maxsize=None)
def which(*names: str) -> str | None:
    dirs = _bundled_bin_dirs()
    for n in names:
        fname = n + ".exe" if _IS_WIN and not n.lower().endswith(".exe") else n
        for d in dirs:
            p = d / fname
            if p.is_file() and os.access(p, os.X_OK):
                return str(p)
    for n in names:
        found = shutil.which(n)
        if found:
            return found
    return None


def _preexec_kwargs() -> dict:
    """Windows preexec_fn desteklemez; diğer sistemlerde çevrimdışı kilidi uygular."""
    return {} if _IS_WIN else {"preexec_fn": offline.child_sandbox_preexec()}


def soffice() -> str | None:
    names = ("soffice", "libreoffice", "libreoffice-fresh", "libreoffice-still")
    return which("soffice.exe", *names) if _IS_WIN else which(*names)


def ghostscript() -> str | None:
    return which("gs", "gswin64c", "gswin32c")


def ffmpeg() -> str | None:
    return which("ffmpeg")


def ffprobe() -> str | None:
    return which("ffprobe")


def tesseract() -> str | None:
    return which("tesseract")


def pandoc() -> str | None:
    return which("pandoc")


def magick() -> str | None:
    return which("magick")


def has_module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def ocrmypdf_cmd() -> list[str] | None:
    if has_module("ocrmypdf"):
        if getattr(sys, "frozen", False):
            return [sys.executable, "--internal-worker", "ocrmypdf"]
        return [sys.executable, "-P", "-m", "ocrmypdf"]
    exe = which("ocrmypdf")
    return [exe] if exe else None


@functools.lru_cache(maxsize=1)
def tesseract_langs() -> tuple[str, ...]:
    exe = tesseract()
    if not exe:
        return ()
    try:
        out = subprocess.run([exe, "--list-langs"], capture_output=True, text=True, timeout=10,
                             **_preexec_kwargs())
    except Exception:
        return ()
    lines = (out.stdout + out.stderr).splitlines()
    return tuple(l.strip() for l in lines if l.strip() and " " not in l.strip() and not l.endswith(":"))


@functools.lru_cache(maxsize=1)
def ffmpeg_encoders() -> frozenset[str]:
    exe = ffmpeg()
    if not exe:
        return frozenset()
    try:
        out = subprocess.run([exe, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=10,
                             **_preexec_kwargs())
    except Exception:
        return frozenset()
    names = set()
    for line in out.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and len(parts[0]) == 6 and parts[0][0] in "VAS":
            names.add(parts[1])
    return frozenset(names)


def status() -> list[Dep]:
    langs = tesseract_langs()
    return [
        Dep("pymupdf", "PyMuPDF", "Temel PDF işlemleri (zorunlu)", "python-pymupdf",
            has_module("pymupdf") or has_module("fitz")),
        Dep("pikepdf", "pikepdf", "Şifreleme, şifre kaldırma ve PDF onarma", "python-pikepdf", has_module("pikepdf")),
        Dep("openpyxl", "openpyxl", "PDF → Excel tablo aktarımı", "python-openpyxl", has_module("openpyxl")),
        Dep("gs", "Ghostscript", "Güçlü PDF sıkıştırma", "ghostscript", bool(ghostscript())),
        Dep("soffice", "LibreOffice", "Word/Excel/PowerPoint ↔ PDF", "libreoffice-fresh", bool(soffice())),
        Dep("pdf2docx", "pdf2docx", "PDF → Word", "pip: pdf2docx", has_module("pdf2docx")),
        Dep("ocrmypdf", "OCRmyPDF", "Taranmış PDF'e metin katmanı (OCR)", "pip: ocrmypdf",
            ocrmypdf_cmd() is not None),
        Dep("tesseract", "Tesseract", "OCR motoru", "tesseract tesseract-data-tur tesseract-data-eng",
            bool(tesseract()), "Diller: " + (", ".join(l for l in langs if l != "osd") or "yok")),
        Dep("ffmpeg", "FFmpeg", "Ses / video dönüştürme", "ffmpeg", bool(ffmpeg() and ffprobe())),
        Dep("pandoc", "Pandoc", "Markdown / EPUB dönüşümleri", "pandoc-cli", bool(pandoc())),
        Dep("heif", "pillow-heif", "HEIC/HEIF (iPhone) görselleri", "pip: pillow-heif", has_module("pillow_heif")),
        Dep("seccomp", "Çevrimdışı Kilit", "Çekirdek düzeyinde ağ engeli (libseccomp)", "libseccomp",
            offline.child_sandbox_available(), offline.child_status_detail()),
    ]
