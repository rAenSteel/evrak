"""Türkçe karakterleri (ğüşıöçİ) kapsayan bir TTF yazı tipi bulur."""
from __future__ import annotations

import functools
import subprocess

from . import deps

_CANDIDATES = [
    "/usr/share/fonts/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
    "/usr/share/fonts/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/calibri.ttf",
]
_CANDIDATES_BOLD = [
    "/usr/share/fonts/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "C:/Windows/Fonts/calibrib.ttf",
]
_TEST = "ğüşıöçĞÜŞİÖÇ"


def _covers(path: str) -> bool:
    try:
        import pymupdf
        f = pymupdf.Font(fontfile=path)
        return all(f.has_glyph(ord(c)) for c in _TEST)
    except Exception:
        return False


@functools.lru_cache(maxsize=2)
def find_font(bold: bool = False) -> str | None:
    """Uygun TTF/OTF yolu; bulunamazsa None (PDF yerleşik Helvetica kullanılır)."""
    fc = deps.which("fc-match")
    if fc:
        pattern = "sans-serif:lang=tr" + (":style=Bold" if bold else "")
        try:
            out = subprocess.run([fc, "-f", "%{file}", pattern], capture_output=True, text=True, timeout=5)
            path = out.stdout.strip()
            if path.lower().endswith((".ttf", ".otf")) and _covers(path):
                return path
        except Exception:
            pass
    for path in (_CANDIDATES_BOLD if bold else _CANDIDATES):
        if _covers(path):
            return path
    return None
