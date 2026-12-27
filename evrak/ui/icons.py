"""Evrak için SF-Symbols / Lucide tarzı vektörel SVG simge kütüphanesi."""
from __future__ import annotations

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication

from .common import glyph_icon
from .theme import is_dark_mode

try:
    from PySide6.QtSvg import QSvgRenderer
except ImportError:  # QtSvg ayrı paketlenmiş olabilir; harf simgelerine dönülür
    QSvgRenderer = None

_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
        'stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round">{body}</svg>')

# Sık kullanılan gövdeler: köşesi kıvrık belge ve manzara resmi
_DOC = '<path d="M14 3 H7 A2 2 0 0 0 5 5 V19 A2 2 0 0 0 7 21 H17 A2 2 0 0 0 19 19 V8 Z"/><path d="M14 3 V8 H19"/>'

_PATHS: dict[str, str] = {
    # --- düzenle
    "editor": '<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/>'
              '<rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
    "merge": '<path d="M6 3 V7 C6 11 12 10 12 15 V21"/><path d="M18 3 V7 C18 11 12 10 12 15"/>'
             '<path d="M8.5 17.5 L12 21 L15.5 17.5"/>',
    "split": '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M20 4 L8.1 15.9"/>'
             '<path d="M14.5 14.5 L20 20"/><path d="M8.1 8.1 L12 12"/>',
    "extract": '<path d="M19 13 V19 A2 2 0 0 1 17 21 H7 A2 2 0 0 1 5 19 V5 A2 2 0 0 1 7 3 H11"/>'
               '<path d="M15 3 H21 V9"/><path d="M21 3 L12 12"/>',
    "delete": '<path d="M4 6 H20"/><path d="M9 6 V4 A1 1 0 0 1 10 3 H14 A1 1 0 0 1 15 4 V6"/>'
              '<path d="M6 6 L7 19 A2 2 0 0 0 9 21 H15 A2 2 0 0 0 17 19 L18 6"/><path d="M10 11 V16"/>'
              '<path d="M14 11 V16"/>',
    "rotate": '<path d="M20 12 A8 8 0 1 1 17.7 6.3 L21 9"/><path d="M21 4 V9 H16"/>',
    "nup": '<rect x="3" y="3" width="18" height="18" rx="2.5"/><path d="M12 3 V21"/><path d="M3 12 H21"/>',
    # --- iyileştir
    "compress": '<path d="M4 14 H10 V20"/><path d="M20 10 H14 V4"/><path d="M14 10 L21 3"/><path d="M3 21 L10 14"/>',
    "ocr": '<path d="M3 7 V5 A2 2 0 0 1 5 3 H7"/><path d="M17 3 H19 A2 2 0 0 1 21 5 V7"/>'
           '<path d="M21 17 V19 A2 2 0 0 1 19 21 H17"/><path d="M7 21 H5 A2 2 0 0 1 3 19 V17"/>'
           '<path d="M8 9.5 V8 H16 V9.5"/><path d="M12 8 V16"/><path d="M10.5 16 H13.5"/>',
    "pdfa": '<rect x="3" y="4" width="18" height="5" rx="1.5"/>'
            '<path d="M5 9 V18 A2 2 0 0 0 7 20 H17 A2 2 0 0 0 19 18 V9"/><path d="M10 13 H14"/>',
    "flatten": '<path d="M12 3 V11"/><path d="M8.5 7.5 L12 11 L15.5 7.5"/><path d="M4 16 H20"/><path d="M4 20 H20"/>',
    "repair": '<path d="M14.7 6.3 A1 1 0 0 0 14.7 7.7 L16.3 9.3 A1 1 0 0 0 17.7 9.3 L21.47 5.53 '
              'A6 6 0 0 1 13.53 13.47 L6.62 20.38 A2.12 2.12 0 0 1 3.62 17.38 L10.53 10.47 '
              'A6 6 0 0 1 18.47 2.53 Z"/>',
    # --- dönüştür
    "pdf2word": _DOC + '<path d="M8.5 12.5 L10 17.5 L12 13.5 L14 17.5 L15.5 12.5"/>',
    "pdf2xlsx": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9.5 H21"/><path d="M3 14.75 H21"/>'
                '<path d="M9 4 V20"/>',
    "pdf2pptx": '<path d="M3 4 H21"/><path d="M5 4 V14 A2 2 0 0 0 7 16 H17 A2 2 0 0 0 19 14 V4"/>'
                '<path d="M8 21 L12 16 L16 21"/><path d="M9 12 V10.5"/><path d="M12 12 V8"/><path d="M15 12 V9.5"/>',
    "office2pdf": _DOC + '<path d="M8.5 14.5 H15"/><path d="M12.5 12 L15 14.5 L12.5 17"/>',
    "pdf2img": '<rect x="3" y="3" width="18" height="18" rx="2.5"/><circle cx="8.5" cy="8.5" r="1.75"/>'
               '<path d="M21 15 L16.5 10.5 L6 21"/>',
    "img2pdf": '<rect x="7" y="3" width="14" height="14" rx="2"/>'
               '<path d="M17 21 H5 A2 2 0 0 1 3 19 V7"/><path d="M7 14 L11 10 L14 13 L16 11 L21 15"/>',
    "pdf2txt": _DOC + '<path d="M8.5 12 H15.5"/><path d="M8.5 15 H15.5"/><path d="M8.5 18 H12.5"/>',
    "extractimg": '<path d="M21 12 V19 A2 2 0 0 1 19 21 H5 A2 2 0 0 1 3 19 V5 A2 2 0 0 1 5 3 H12"/>'
                  '<path d="M3 17 L8 12 L16 21"/><path d="M18.5 2.5 V9"/><path d="M15.5 6 L18.5 9 L21.5 6"/>',
    # --- işaretle
    "watermark": '<path d="M12 3 C12 3 5.5 9.5 5.5 14.5 A6.5 6.5 0 0 0 18.5 14.5 C18.5 9.5 12 3 12 3 Z"/>'
                 '<path d="M9 14.5 A3 3 0 0 0 12 17.5"/>',
    "pagenum": '<path d="M4 9 H20"/><path d="M4 15 H20"/><path d="M10 3 L8 21"/><path d="M16 3 L14 21"/>',
    "crop": '<path d="M6 2 V16 A2 2 0 0 0 8 18 H22"/><path d="M18 22 V8 A2 2 0 0 0 16 6 H2"/>',
    "sign": '<path d="M16.5 3.5 A2.12 2.12 0 0 1 19.5 6.5 L8 18 L4 19 L5 15 Z"/><path d="M14 6 L17 9"/>'
            '<path d="M13 21 H20"/>',
    "metadata": '<circle cx="12" cy="12" r="9"/><path d="M12 11 V16.5"/><path d="M12 7.5 V7.6"/>',
    # --- güvenlik
    "redact": '<path d="M10.6 5.1 A10 10 0 0 1 21.5 12 A10.5 10.5 0 0 1 19.4 15"/>'
              '<path d="M6.6 6.6 A10.5 10.5 0 0 0 2.5 12 A10 10 0 0 0 17.4 17.4"/>'
              '<path d="M9.9 9.9 A3 3 0 0 0 14.1 14.1"/><path d="M3 3 L21 21"/>',
    "encrypt": '<rect x="4" y="11" width="16" height="10" rx="2.5"/><path d="M8 11 V7 A4 4 0 0 1 16 7 V11"/>'
               '<path d="M12 15 V17"/>',
    "decrypt": '<rect x="4" y="11" width="16" height="10" rx="2.5"/><path d="M8 11 V7 A4 4 0 0 1 15.8 5.8"/>'
               '<path d="M12 15 V17"/>',
    # --- dosyalar
    "docconv": '<path d="M4 8 H20"/><path d="M16 4 L20 8 L16 12"/><path d="M20 16 H4"/><path d="M8 12 L4 16 L8 20"/>',
    "imgconv": '<path d="M21 11 V5 A2 2 0 0 0 19 3 H5 A2 2 0 0 0 3 5 V19 A2 2 0 0 0 5 21 H11"/>'
               '<circle cx="8.5" cy="8.5" r="1.75"/><path d="M3 17 L8 13 L11 15.5"/>'
               '<path d="M14 16 H21 L19 14"/><path d="M21 19.5 H14 L16 21.5"/>',
    "media": '<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M10 8.75 L15.5 12 L10 15.25 Z"/>',
    # --- gezinme
    "home": '<path d="M3 11 L12 3.5 L21 11"/><path d="M5 9.5 V19 A2 2 0 0 0 7 21 H17 A2 2 0 0 0 19 19 V9.5"/>'
            '<path d="M9.5 21 V14 H14.5 V21"/>',
    "history": '<path d="M4 12 A8 8 0 1 0 6.3 6.3 L3 9"/><path d="M3 4 V9 H8"/><path d="M12 8 V12 L15 14"/>',
    "status": '<path d="M3 12 H7 L10 4 L14 20 L17 12 H21"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12 H21"/>'
             '<path d="M12 3 C17 8 17 16 12 21 C7 16 7 8 12 3 Z"/>',
}

_NAV_GLYPHS = {"home": "⌂", "history": "↺", "status": "✓", "globe": "◍"}

_cache: dict[tuple[str, str, int, bool], QIcon] = {}


def _fallback_icon(key: str, color: str, size: int) -> QIcon:
    from .specs import EDITOR, TOOL_MAP
    spec = EDITOR if key == EDITOR.id else TOOL_MAP.get(key)
    return glyph_icon(spec.glyph if spec is not None else _NAV_GLYPHS.get(key, "•"), color, size)


def _lighten(color: QColor, amount: float) -> QColor:
    """Rengi beyaza doğru karıştırır; koyu zeminde çizgiler okunaklı kalır."""
    return QColor(*(round(c + (255 - c) * amount) for c in (color.red(), color.green(), color.blue())))


def _with_alpha(color: QColor, alpha: int) -> QColor:
    out = QColor(color)
    out.setAlpha(alpha)
    return out


def tool_icon(key: str, color: str, size: int = 48) -> QIcon:
    """Yumuşak renkli yuvarlak kare üzerinde araç simgesi (2x HiDPI)."""
    dark = is_dark_mode(QApplication.instance())
    cache_key = (key, color, size, dark)
    if cache_key in _cache:
        return _cache[cache_key]

    body = _PATHS.get(key)
    if QSvgRenderer is None or body is None:
        return _fallback_icon(key, color, size)
    tint = QColor(color)
    stroke = _lighten(tint, 0.25) if dark else tint
    renderer = QSvgRenderer(QByteArray(_SVG.format(color=stroke.name(), body=body).encode("utf-8")))
    if not renderer.isValid():
        return _fallback_icon(key, color, size)

    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(_with_alpha(tint, 65), 1))
    p.setBrush(_with_alpha(tint, 48 if dark else 30))
    radius = size * 0.26
    p.drawRoundedRect(QRectF(0.5, 0.5, size - 1, size - 1), radius, radius)
    side = size * 0.58
    offset = (size - side) / 2
    renderer.render(p, QRectF(offset, offset, side, side))
    p.end()

    icon = QIcon(pm)
    icon.addPixmap(pm, QIcon.Selected)  # seçili satırda Qt simgeyi vurgu rengine boyamasın
    _cache[cache_key] = icon
    return icon


def clear_icon_cache() -> None:
    _cache.clear()
