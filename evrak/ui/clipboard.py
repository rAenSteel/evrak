"""Pano (Ctrl+C / Ctrl+X / Ctrl+V) yardımcıları: dosya ve ekran görüntüsü/fotoğraf kopyalama ve yapıştırma."""
from __future__ import annotations

import itertools
import tempfile
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

from PySide6.QtCore import QMimeData, QUrl
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QComboBox, QLineEdit,
                               QPlainTextEdit, QTextEdit)

from ..core.pdf import IMAGE_EXTS

_TEMP_DIR: tempfile.TemporaryDirectory | None = None
_IMG_SEQ = itertools.count(1)
_CLIP_TOKEN = 0


def _session_dir() -> Path:
    global _TEMP_DIR
    if _TEMP_DIR is None:
        _TEMP_DIR = tempfile.TemporaryDirectory(prefix="evrak-pano-")
    return Path(_TEMP_DIR.name)


def cleanup_session_temp() -> None:
    global _TEMP_DIR
    if _TEMP_DIR is not None:
        try:
            _TEMP_DIR.cleanup()
        except Exception:
            pass
        _TEMP_DIR = None


def is_temp_path(p: Path) -> bool:
    """Yol geçici bir klasörde mi? (Oradaki çıktılar çıkışta ya da yeniden başlatmada silinir.)"""
    p = Path(p).resolve()
    roots = [tempfile.gettempdir()]
    if _TEMP_DIR is not None:
        roots.append(_TEMP_DIR.name)
    if any(p.is_relative_to(Path(r).resolve()) for r in roots):
        return True
    return any(part.startswith(("evrak-pano-", "evrak-ed-")) for part in p.parts[:-1])


def focus_is_text_input() -> bool:
    """Metin veya sayı giriş kutusundayken Ctrl+C/X/V kısayollarını engelleme."""
    w = QApplication.focusWidget()
    if w is None:
        return False
    if isinstance(w, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox)):
        return True
    if isinstance(w, QComboBox) and w.isEditable():
        return True
    return False


def _save_clipboard_image(img: QImage) -> Path | None:
    if img.isNull():
        return None
    stamp = time.strftime("%H%M%S")
    path = _session_dir() / f"pano_{stamp}_{next(_IMG_SEQ)}.png"
    if not img.save(str(path), "PNG"):
        return None
    return path


def _paths_from_text(text: str) -> list[Path]:
    found: list[Path] = []
    for raw in text.splitlines():
        s = raw.strip().strip('"').strip("'")
        if not s:
            continue
        if s.startswith("file://"):
            s = unquote(urlparse(s).path)
        p = Path(s)
        try:
            # Düz metinden yalnızca dosya kabul edilir: "/" veya "." tüm klasörü eklemesin.
            if p.is_file():
                # Mutlak yol: "-" ile başlayan göreli adlar komut satırı seçeneği sanılmasın.
                found.append(p.resolve())
        except OSError:
            continue
    return found


def clipboard_paths(accepts: set[str] | None = None, *, allow_image: bool = True) -> tuple[list[Path], str]:
    """Panodaki dosya yollarını veya görseli döndürür: (yollar, kaynak_türü).

    kaynak_türü: 'urls' | 'image' | 'text' | 'empty'
    """
    cb = QApplication.clipboard()
    mime = cb.mimeData() if cb is not None else None
    if mime is None:
        return [], "empty"

    if mime.hasUrls():
        paths = [Path(u.toLocalFile()) for u in mime.urls() if u.isLocalFile()]
        paths = [p for p in paths if p.exists()]
        if paths:
            return paths, "urls"

    wants_image = allow_image and (accepts is None or ".png" in accepts or bool(accepts & IMAGE_EXTS))
    if mime.hasImage() and wants_image:
        img = cb.image()
        saved = _save_clipboard_image(img)
        if saved is not None:
            return [saved], "image"

    if mime.hasText():
        paths = _paths_from_text(mime.text())
        if paths:
            return paths, "text"

    if mime.hasImage() and not wants_image:
        return [], "unsupported_image"

    return [], "empty"


def paste_image_to_file() -> Path | None:
    """Panodaki görseli (veya görsel dosya yolunu) döndürür."""
    cb = QApplication.clipboard()
    mime = cb.mimeData() if cb is not None else None
    if mime is None:
        return None
    if mime.hasUrls():
        for u in mime.urls():
            if u.isLocalFile():
                p = Path(u.toLocalFile())
                if p.is_file() and p.suffix.lower() in IMAGE_EXTS:
                    return p
    if mime.hasImage():
        return _save_clipboard_image(cb.image())
    return None


def copy_paths_to_clipboard(paths: list[Path], *, cut: bool = False) -> bool:
    """Dosyaları (ve tek görselse görsel verisini de) sistem panosuna kopyalar/keser."""
    valid = [p.resolve() for p in paths if p.exists()]
    if not valid:
        return False
    cb = QApplication.clipboard()
    if cb is None:
        return False
    mime = QMimeData()
    urls = [QUrl.fromLocalFile(str(p)) for p in valid]
    mime.setUrls(urls)
    mime.setText("\n".join(str(p) for p in valid))
    # KDE Dolphin ve GNOME Files uyumlu kes/kopyala işaretleri
    mime.setData("application/x-kde-cutselection", b"1" if cut else b"0")
    gnome_action = "cut" if cut else "copy"
    gnome_payload = (gnome_action + "\n" + "\n".join(u.toString() for u in urls)).encode("utf-8")
    mime.setData("x-special/gnome-copied-files", gnome_payload)
    # Windows Gezgini: DROPEFFECT_MOVE (2) ya da COPY|LINK (5), little-endian DWORD
    mime.setData('application/x-qt-windows-mime;value="Preferred DropEffect"',
                 b"\x02\x00\x00\x00" if cut else b"\x05\x00\x00\x00")
    if not cut and len(valid) == 1 and valid[0].suffix.lower() in IMAGE_EXTS:
        img = QImage(str(valid[0]))
        if not img.isNull():
            mime.setImageData(img)
    cb.setMimeData(mime)
    return True
