"""Dosya ve PDF önizleme bileşenleri: küçük resim, canlı önizleme paneli ve tam önizleme penceresi."""
from __future__ import annotations

import functools
import html
import math
import threading
from pathlib import Path

import pymupdf
from PySide6.QtCore import QObject, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QKeySequence, QPainter,
                           QPainterPath, QPen, QPixmap, QShortcut, QTransform)
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QScrollArea,
                               QSizePolicy, QSpinBox, QVBoxLayout, QWidget)

from ..core import convert, deps, fonts
from ..core.errors import ToolError
from ..core.i18n import t
from ..core.naming import human_size
from ..core.pdf import IMAGE_EXTS, open_pdf
from ..core.ranges import parse_ranges
from .clipboard import copy_paths_to_clipboard
from .common import open_folder, small_button

OVERLAY_TOOLS = ("crop", "watermark", "pagenum", "sign", "rotate")
TEXT_EXTS = {".txt", ".md", ".markdown", ".csv", ".tsv", ".html", ".htm", ".xml", ".tex", ".rst", ".org", ".json"}
TEXT_LIMIT = 200 * 1024
MM = 72.0 / 25.4             # 1 mm kaç punto
PX_PER_PT = 96.0 / 72.0      # %100 yakınlaştırmada 1 punto kaç piksel
MAX_RENDER_SIDE = 7000       # tek seferde üretilecek en uzun kenar (bellek sınırı)
MAX_IMAGE_PIXELS = 90_000_000  # daha büyük görseller çözülmez (sıkıştırma bombası koruması)

# MuPDF iş parçacığı güvenli değil: bu modüldeki tüm MuPDF erişimi sıraya sokulur.
_MUPDF_LOCK = threading.Lock()


# ------------------------------------------------------------------ yükleme yardımcıları

def _pixmap_to_qimage(pix: pymupdf.Pixmap) -> QImage:
    return QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()


def _render_page(page: pymupdf.Page, scale: float) -> QImage:
    longest = max(page.rect.width, page.rect.height, 1.0)
    scale = max(1.0 / longest, min(scale, MAX_RENDER_SIDE / longest))
    return _pixmap_to_qimage(page.get_pixmap(matrix=pymupdf.Matrix(scale, scale),
                                             colorspace=pymupdf.csRGB, alpha=False))


def _register_heif() -> None:
    try:
        import pillow_heif  # type: ignore
        pillow_heif.register_heif_opener()
    except Exception:
        pass


def _load_image(path: Path, max_side: int) -> tuple[QImage, tuple[int, int]]:
    """EXIF yönü uygulanmış görsel (en çok max_side) ve özgün (genişlik, yükseklik)."""
    from PIL import Image, ImageOps

    _register_heif()
    with Image.open(path) as src:
        w, h = src.size
        # getexif() bazı biçimlerde (ör. PNG) görseli çözer; sınır ondan önce denetlenmeli.
        if w * h > MAX_IMAGE_PIXELS:
            raise ValueError(f"image too large: {w}x{h}")
        if src.getexif().get(0x0112, 1) in (5, 6, 7, 8):
            w, h = h, w
        src.draft(None, (max_side * 2, max_side * 2))  # büyük JPEG'leri küçültülmüş çözerek hızlandırır
        im = ImageOps.exif_transpose(src)
        if im.mode == "I" or im.mode.startswith("I;16"):  # 16 bit gri: 8 bite ölçekle
            im = im.convert("I").point(lambda v: v * (1 / 256)).convert("L")
        if im.mode != "RGBA":
            im = im.convert("RGBA")
        im.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        data = im.tobytes("raw", "RGBA")
        img = QImage(data, im.width, im.height, im.width * 4, QImage.Format_RGBA8888).copy()
    return img, (w, h)


def make_thumbnail(path: Path, size: int = 48) -> QImage | None:
    """Küçük resim üretir. QPixmap kullanmaz; arka plan iş parçacığından çağrılabilir."""
    path = Path(path)
    ext = path.suffix.lower()
    try:
        if ext == ".pdf":
            with _MUPDF_LOCK, pymupdf.open(path) as doc:
                if doc.needs_pass or doc.page_count == 0:
                    return None
                page = doc[0]
                img = _render_page(page, min(size / page.rect.width, size / page.rect.height))
            if max(img.width(), img.height()) > size:  # MuPDF kenarı yukarı yuvarlayabilir
                img = img.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            painter = QPainter(img)
            painter.setPen(QColor("#d0d0d0"))
            painter.drawRect(0, 0, img.width() - 1, img.height() - 1)
            painter.end()
            return img.copy()
        if ext in IMAGE_EXTS:
            return _load_image(path, size)[0]
    except Exception:
        pass
    return None


class _PdfSource:
    """Bir PDF'in sayfa sayısı, sayfa boyutları ve görüntüleri. Dosyayı açık tutmaz."""

    def __init__(self, path: Path):
        self.path = path
        self._sizes: dict[int, tuple[float, float]] = {}
        with _MUPDF_LOCK, open_pdf(path) as doc:
            self.count = doc.page_count

    def size(self, index: int) -> tuple[float, float]:
        """Sayfanın görünen boyutu (punto)."""
        if index not in self._sizes:
            with _MUPDF_LOCK, open_pdf(self.path) as doc:
                r = doc[index].rect
                self._sizes[index] = (max(r.width, 1.0), max(r.height, 1.0))
        return self._sizes[index]

    def render(self, index: int, scale: float) -> QImage:
        with _MUPDF_LOCK, open_pdf(self.path) as doc:
            return _render_page(doc[index], scale)


# ------------------------------------------------------------------ canlı katmanlar

def _num(opts: dict, key: str, default: float) -> float:
    try:
        return float(opts.get(key, default))
    except (TypeError, ValueError):
        return default


@functools.lru_cache(maxsize=2)
def _font(bold: bool) -> QFont:
    """Çıktıda kullanılan yazı tipinin aynısı (100 px, yalnızca ölçekli çizim için)."""
    font = QFont("Sans Serif")
    path = fonts.find_font(bold=bold)
    if path:
        families = QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(path))
        if families:
            font = QFont(families[0])
    font.setBold(bold)
    font.setPixelSize(100)
    font.setHintingPreference(QFont.PreferNoHinting)
    return font


def _text_width(text: str, size: float, bold: bool) -> float:
    return QFontMetricsF(_font(bold)).horizontalAdvance(text) * size / 100


def _text_path(text: str, size: float, bold: bool) -> QPainterPath:
    """Taban çizgisi başlangıcı (0, 0) olan metin yolu; birim punto."""
    path = QPainterPath()
    path.addText(QPointF(0, 0), _font(bold), text)
    return QTransform.fromScale(size / 100, size / 100).map(path)


def _pen(color: str) -> QPen:
    pen = QPen(QColor(color), 1.6, Qt.DashLine)
    pen.setCosmetic(True)
    return pen


@functools.lru_cache(maxsize=4)
def _stamp_image(path: str, _mtime: int) -> QImage | None:
    try:
        return _load_image(Path(path), 1600)[0]
    except Exception:
        return None


def _overlay_scope(tool_id: str | None, opts: dict, index: int, count: int) -> tuple[bool, str]:
    """Araç bu sayfaya uygulanır mı? (çizilsin mi, kullanıcıya not)"""
    if tool_id not in OVERLAY_TOOLS:
        return False, ""
    if tool_id == "pagenum":
        skipped = bool(opts.get("skip_first")) and index == 0
        return not skipped, t("preview.note.cover_skipped") if skipped else ""
    spec = str(opts.get("spec") or "").strip()
    if not spec:
        # Boş aralıkta imza yalnızca son sayfaya basılır; konum yine de her sayfada gösterilir.
        only_last = tool_id == "sign" and index != count - 1
        return True, t("preview.note.sign_last_only") if only_last else ""
    try:
        applies = index in parse_ranges(spec, count)
    except ToolError:
        return False, t("preview.note.invalid_range")
    return applies, "" if applies else t("preview.note.not_applied")


def _overlay_angle(tool_id: str | None, opts: dict, index: int, count: int) -> int:
    if tool_id == "rotate" and _overlay_scope(tool_id, opts, index, count)[0]:
        return int(_num(opts, "angle", 90)) % 360
    return 0


def _draw_crop(p: QPainter, opts: dict, w: float, h: float) -> str:
    left, top, right, bottom = (max(0.0, _num(opts, k, 0)) * MM for k in ("left", "top", "right", "bottom"))
    shade = QPainterPath()  # OddEven dolgu: iç dikdörtgen boş kalır
    shade.addRect(QRectF(0, 0, w, h))
    kept = QRectF(left, top, w - left - right, h - top - bottom)
    fits = kept.width() >= 10 and kept.height() >= 10
    if fits:
        shade.addRect(kept)
    p.fillPath(shade, QColor(220, 40, 40, 85))
    if not fits:
        return t("preview.note.crop_too_big")
    p.setPen(_pen("#d32f2f"))
    p.drawRect(kept)
    return ""


def _draw_watermark(p: QPainter, opts: dict, w: float, h: float) -> str:
    text = str(opts.get("text") or "")
    if not text.strip():
        return t("preview.note.watermark_empty")
    size = max(1.0, _num(opts, "size", 60))
    angle = _num(opts, "angle", 45)
    limit = (math.hypot(w, h) if angle else w) * 0.85
    while _text_width(text, size, True) > limit and size > 8:
        size -= 2
    opacity = _num(opts, "opacity", 25)
    color = QColor(str(opts.get("color") or "#808080"))
    if not color.isValid():
        color = QColor("#808080")
    color.setAlphaF(max(0.0, min(1.0, opacity / 100 if opacity > 1 else opacity)))
    p.translate(w / 2, h / 2)
    p.rotate(-angle)  # PDF açısı saat yönünün tersine artar
    p.translate(-_text_width(text, size, True) / 2, size * 0.35)
    p.fillPath(_text_path(text, size, True), color)
    return ""


def _draw_pagenum(p: QPainter, opts: dict, w: float, h: float, index: int, count: int) -> str:
    skip = 1 if opts.get("skip_first") else 0
    start = int(_num(opts, "start", 1))
    size = max(1.0, _num(opts, "size", 11))
    margin = _num(opts, "margin", 10) * MM
    total = str(count - skip + start - 1)
    label = str(opts.get("fmt") or "{n}").replace("{n}", str(start + index - skip))
    label = label.replace("{toplam}", total).replace("{total}", total)
    position = str(opts.get("position") or "bottom-center")
    text_w = _text_width(label, size, False)
    if "left" in position:
        x = margin
    elif "right" in position:
        x = w - margin - text_w
    else:
        x = (w - text_w) / 2
    p.translate(x, margin + size * 0.8 if "top" in position else h - margin)
    p.fillPath(_text_path(label, size, False), QColor("black"))
    return ""


def _draw_sign(p: QPainter, opts: dict, w: float, h: float) -> str:
    stamp = str(opts.get("stamp") or "").strip()
    img = None
    if stamp:
        try:
            img = _stamp_image(stamp, Path(stamp).stat().st_mtime_ns)
        except (OSError, ValueError):
            pass
    sw = max(5.0, _num(opts, "width", 44) * MM)
    sh = sw * (img.height() / max(img.width(), 1) if img is not None else 0.4)
    margin = max(0.0, _num(opts, "margin", 12) * MM)
    position = str(opts.get("position") or "bottom-right")
    x, y = (w - sw) / 2, (h - sh) / 2
    if "bottom" in position:
        y = h - sh - margin
    elif "top" in position:
        y = margin
    if "left" in position:
        x = margin
    elif "right" in position:
        x = w - sw - margin
    rect = QRectF(x, y, sw, sh)
    if img is not None:
        p.drawImage(rect, img)
    else:
        p.fillRect(rect, QColor(47, 126, 216, 35))
        p.setPen(_pen("#2f7ed8"))
        p.drawRect(rect)
        size = sh * 0.35
        label = t("preview.sign_placeholder")
        p.translate(rect.center().x() - _text_width(label, size, False) / 2, rect.center().y() + size * 0.35)
        p.fillPath(_text_path(label, size, False), QColor("#2f7ed8"))
    if x < 0 or y < 0 or x + sw > w or y + sh > h:
        return t("preview.note.sign_overflow")
    return t("preview.note.sign_unreadable") if stamp and img is None else ""


def _rotated(pm: QPixmap, angle: int) -> QPixmap:
    if not angle % 360:
        return pm
    out = pm.transformed(QTransform().rotate(angle), Qt.SmoothTransformation)
    out.setDevicePixelRatio(pm.devicePixelRatio())
    return out


def _apply_overlay(base: QPixmap, tool_id: str | None, opts: dict, *, index: int, count: int,
                   page_size: tuple[float, float]) -> tuple[QPixmap, str]:
    """Aracın sonucunu sayfa görüntüsünün kopyasına çizer; (görüntü, not) döndürür."""
    applies, note = _overlay_scope(tool_id, opts, index, count)
    if not applies:
        return base, note
    if tool_id == "rotate":
        return _rotated(base, _overlay_angle(tool_id, opts, index, count)), note
    w, h = page_size
    pm = QPixmap(base)
    p = QPainter(pm)
    try:
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        logical = pm.deviceIndependentSize()
        p.scale(logical.width() / w, logical.height() / h)  # bundan sonra birim: punto
        if tool_id == "crop":
            problem = _draw_crop(p, opts, w, h)
        elif tool_id == "watermark":
            problem = _draw_watermark(p, opts, w, h)
        elif tool_id == "pagenum":
            problem = _draw_pagenum(p, opts, w, h, index, count)
        else:
            problem = _draw_sign(p, opts, w, h)
    finally:
        p.end()
    return pm, problem or note


# ------------------------------------------------------------------ küçük bileşenler

class _PreviewLabel(QLabel):
    """Tıklanabilir önizleme alanı. Boyut önerisi sabittir: içerik yerleşimi genişletmez."""
    clicked = Signal()
    resized = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("evrakPreview")
        self.setTextFormat(Qt.PlainText)
        self.setAlignment(Qt.AlignCenter)
        self.setWordWrap(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(165)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setStyleSheet("#evrakPreview{border:1px solid palette(mid);border-radius:8px;"
                           "background:palette(alternate-base);color:palette(placeholder-text);}")

    def sizeHint(self) -> QSize:
        return QSize(240, 220)

    def minimumSizeHint(self) -> QSize:
        return QSize(80, 165)

    def hasHeightForWidth(self) -> bool:
        return False

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.resized.emit()

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()


class _ElidedLabel(QLabel):
    """Sığmayan metni kısaltan, yerleşimi genişletmeyen tek satırlık etiket."""

    def __init__(self, mode=Qt.ElideRight, parent=None):
        super().__init__(parent)
        self._mode = mode
        self._full = ""
        self.setTextFormat(Qt.PlainText)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)

    def set_full_text(self, text: str):
        self._full = text
        self.setToolTip(f"<span>{html.escape(text)}</span>" if text else "")
        self._elide()

    def _elide(self):
        self.setText(self.fontMetrics().elidedText(self._full, self._mode, max(0, self.width() - 2)))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._elide()


def _file_size(path: Path) -> str:
    try:
        return human_size(path.stat().st_size)
    except OSError:
        return "?"


# ------------------------------------------------------------------ gömülü panel

class PreviewPanel(QWidget):
    open_full = Signal(Path, int)  # yol, 0 tabanlı sayfa

    def __init__(self, parent=None):
        super().__init__(parent)
        self._path: Path | None = None
        self._page = 0
        self._tool_id: str | None = None
        self._opts: dict = {}
        self._pdf: _PdfSource | None = None
        self._image: QPixmap | None = None
        self._meta = ""
        self._base: QPixmap | None = None  # katmansız sayfa; seçenek değişince yeniden üretilmez
        self._base_key: tuple | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.preview_label = _PreviewLabel()
        self.preview_label.clicked.connect(self._emit_open)
        lay.addWidget(self.preview_label, 1)
        self.name_label = _ElidedLabel(Qt.ElideMiddle)
        font = self.name_label.font()
        font.setBold(True)
        self.name_label.setFont(font)
        lay.addWidget(self.name_label)
        self.meta_label = _ElidedLabel()
        self.meta_label.setStyleSheet("color: palette(placeholder-text);")
        lay.addWidget(self.meta_label)

        row = QHBoxLayout()
        self.nav = QWidget()
        nav = QHBoxLayout(self.nav)
        nav.setContentsMargins(0, 0, 0, 0)
        nav.setSpacing(2)
        self.prev_btn = small_button("◀", t("preview.prev_page"), lambda: self._go(self._page - 1))
        self.page_label = QLabel()
        self.next_btn = small_button("▶", t("preview.next_page"), lambda: self._go(self._page + 1))
        for w in (self.prev_btn, self.page_label, self.next_btn):
            nav.addWidget(w)
        row.addWidget(self.nav)
        row.addStretch()
        self.full_btn = QPushButton(t("preview.full"))
        self.full_btn.clicked.connect(lambda: self._emit_open())
        row.addWidget(self.full_btn)
        lay.addLayout(row)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._render)
        self.preview_label.resized.connect(self._timer.start)
        self.clear()

    # genel arayüz
    def set_file(self, path: Path | None, page: int = 0):
        self._reset()
        if path is None:
            self._show_message(t("preview.empty"))
            return
        path = Path(path)
        self.name_label.set_full_text(path.name)
        if not path.is_file():
            self._show_message(t("preview.not_found"))
            return
        self._path = path
        self.full_btn.setEnabled(True)
        ext = path.suffix.lower()
        size = _file_size(path)
        self._meta = size
        message = f"{ext.lstrip('.').upper() or t('preview.file')}\n{t('preview.click_details')}"
        try:
            if ext == ".pdf":
                self._pdf = _PdfSource(path)
                self._page = max(0, min(int(page), self._pdf.count - 1))
                self._meta = f"{t('preview.page_count', n=self._pdf.count)} · {size}"
            elif ext in IMAGE_EXTS:
                img, (w, h) = _load_image(path, 1600)
                self._image = QPixmap.fromImage(img)
                self._meta = f"{w}×{h} · {size}"
        except ToolError as e:
            message = str(e)
        except Exception:
            message = t("preview.unsupported")
        self._sync_nav()
        if self._pdf is None and self._image is None:
            self._show_message(message)
        else:
            self._render()

    def set_overlay(self, tool_id: str | None, opts: dict):
        self._tool_id = tool_id if tool_id in OVERLAY_TOOLS else None
        self._opts = dict(opts or {})
        if self._pdf is not None:
            self._render()

    def clear(self):
        self.set_file(None)

    # iç işleyiş
    def _reset(self):
        self._timer.stop()
        self._path = self._pdf = self._image = self._base = self._base_key = None
        self._page = 0
        self._meta = ""
        self.name_label.set_full_text("")
        self.full_btn.setEnabled(False)
        self._sync_nav()

    def _show_message(self, text: str):
        self.preview_label.setText(text)  # varsa pixmap'i de kaldırır
        self.meta_label.set_full_text(self._meta)

    def _emit_open(self):
        if self._path is not None:
            self.open_full.emit(self._path, self._page)

    def _sync_nav(self):
        count = self._pdf.count if self._pdf is not None else 0
        self.nav.setVisible(count > 1)
        self.page_label.setText(t("preview.page_indicator", n=self._page + 1, total=count))
        self.prev_btn.setEnabled(self._page > 0)
        self.next_btn.setEnabled(self._page < count - 1)

    def _go(self, index: int):
        if self._pdf is not None and 0 <= index < self._pdf.count:
            self._page = index
            self._sync_nav()
            self._render()

    def _render(self):
        avail_w = max(40, self.preview_label.width() - 14)
        avail_h = max(40, self.preview_label.height() - 14)
        dpr = self.devicePixelRatioF()
        if self._image is not None:
            target = QSize(round(avail_w * dpr), round(avail_h * dpr))
            native = self._image.size()
            pm = QPixmap(self._image)
            if native.width() > target.width() or native.height() > target.height():
                pm = pm.scaled(target, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            pm.setDevicePixelRatio(dpr)
            self.preview_label.setPixmap(pm)
            self.meta_label.set_full_text(self._meta)
        elif self._pdf is not None:
            try:
                w, h = page_size = self._pdf.size(self._page)
                turned = _overlay_angle(self._tool_id, self._opts, self._page, self._pdf.count) % 180
                view_w, view_h = (h, w) if turned else (w, h)
                scale = min(avail_w / view_w, avail_h / view_h) * dpr
                key = (self._page, round(scale, 4), dpr)
                if self._base is None or key != self._base_key:
                    self._base = QPixmap.fromImage(self._pdf.render(self._page, scale))
                    self._base.setDevicePixelRatio(dpr)
                    self._base_key = key
                pm, note = _apply_overlay(self._base, self._tool_id, self._opts, index=self._page,
                                          count=self._pdf.count, page_size=page_size)
            except Exception as e:
                self._show_message(str(e) if isinstance(e, ToolError) else t("preview.page_failed"))
                return
            self.preview_label.setPixmap(pm)
            self.meta_label.set_full_text(f"{self._meta} · {note}" if note else self._meta)


# ------------------------------------------------------------------ tam önizleme penceresi

class _ZoomArea(QScrollArea):
    zoomed = Signal(int)  # +1 / -1
    resized = Signal()

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            if e.angleDelta().y():
                self.zoomed.emit(1 if e.angleDelta().y() > 0 else -1)
            e.accept()
        else:
            super().wheelEvent(e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.resized.emit()


class _ProbeResult(QObject):
    ready = Signal(str)


def _describe_media(path: Path) -> str:
    try:
        info = convert.probe(path)
        lines = []
        if info["duration"]:
            sec = int(info["duration"])
            lines.append(t("preview.probe_duration",
                           duration=f"{sec // 3600}:{sec // 60 % 60:02d}:{sec % 60:02d}"))
        for s in info["video"][:1]:
            lines.append(t("preview.probe_video", width=s.get("width", "?"), height=s.get("height", "?"),
                           codec=s.get("codec_name", "?")))
        for s in info["audio"][:1]:
            lines.append(t("preview.probe_audio", codec=s.get("codec_name", "?"), channels=s.get("channels", "?")))
        return "\n".join(lines)
    except ToolError as e:
        return str(e)
    except Exception:
        return t("preview.probe_failed")


class PreviewDialog(QDialog):
    """Uygulama içi tam önizleme: PDF, görsel, metin; diğer türlerde bilgi kartı."""

    def __init__(self, path: Path, *, page: int = 0, rotation: int = 0, tool_id: str | None = None,
                 opts: dict | None = None, parent=None):
        super().__init__(parent)
        self.path = Path(path)
        self._page = 0
        self._rotation = int(rotation) % 360
        self._tool_id = tool_id if tool_id in OVERLAY_TOOLS else None
        self._opts = dict(opts or {})
        self._pdf: _PdfSource | None = None
        self._image: QPixmap | None = None
        self._image_size = (1, 1)
        self._zoom = 1.0
        self._fit = True
        self._area: _ZoomArea | None = None
        self._text: QPlainTextEdit | None = None
        self.setWindowTitle(t("preview.window_title", name=self.path.name))
        self.resize(920, 720)

        self._root = QVBoxLayout(self)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._render)
        self._build_content(page)
        self._build_bottom_bar()
        if self._area is not None:
            self._root.activate()  # ilk "Sığdır" gerçek görünüm boyutunu kullansın
            self._render()
            self._area.setFocus()

    # kurulum
    def _build_content(self, page: int):
        ext = self.path.suffix.lower()
        if not self.path.is_file():
            self._build_card(t("preview.not_found"))
            return
        try:
            if ext == ".pdf":
                self._pdf = _PdfSource(self.path)
                self._page = max(0, min(int(page), self._pdf.count - 1))
                self._build_viewer()
            elif ext in IMAGE_EXTS:
                img, self._image_size = _load_image(self.path, MAX_RENDER_SIDE)
                self._image = _rotated(QPixmap.fromImage(img), self._rotation)
                if self._rotation % 180:
                    self._image_size = self._image_size[::-1]
                self._build_viewer()
            elif ext in TEXT_EXTS:
                self._build_text()
            else:
                self._build_card()
        except ToolError as e:
            self._build_card(str(e))
        except Exception:
            self._build_card(t("preview.unsupported"))

    def _build_viewer(self):
        bar = QHBoxLayout()
        if self._pdf is not None:
            count = self._pdf.count
            self.prev_btn = small_button("◀", f"{t('preview.prev_page')} (←)", lambda: self._go(self._page - 1))
            self.page_spin = QSpinBox()
            self.page_spin.setRange(1, count)
            self.page_spin.setValue(self._page + 1)
            self.page_spin.setKeyboardTracking(False)
            self.page_spin.valueChanged.connect(lambda v: self._go(v - 1))
            self.next_btn = small_button("▶", f"{t('preview.next_page')} (→)", lambda: self._go(self._page + 1))
            for w in (self.prev_btn, self.page_spin, QLabel(f"/ {count}"), self.next_btn):
                bar.addWidget(w)
            for key, step in ((Qt.Key_Left, -1), (Qt.Key_PageUp, -1), (Qt.Key_Right, 1), (Qt.Key_PageDown, 1)):
                shortcut = QShortcut(QKeySequence(key), self)
                shortcut.activated.connect(lambda s=step: self._go(self._page + s))
            info = _file_size(self.path)
        else:
            info = f"{self._image_size[0]}×{self._image_size[1]} · {_file_size(self.path)}"
        self.info_label = QLabel(info)
        self.info_label.setTextFormat(Qt.PlainText)
        self.info_label.setStyleSheet("color: palette(placeholder-text);")
        bar.addSpacing(8)
        bar.addWidget(self.info_label)
        self.note_label = _ElidedLabel()
        self.note_label.setStyleSheet("color: palette(placeholder-text);")
        bar.addWidget(self.note_label, 1)
        self.zoom_label = QLabel()
        bar.addWidget(self.zoom_label)
        bar.addWidget(small_button("-", t("preview.zoom_out"), lambda: self._step_zoom(-1)))
        bar.addWidget(small_button(t("preview.zoom_fit"), t("preview.zoom_fit_tip"), lambda: self._set_zoom(None)))
        bar.addWidget(small_button(t("preview.zoom_actual"), t("preview.zoom_actual_tip"),
                                   lambda: self._set_zoom(1.0)))
        bar.addWidget(small_button("+", t("preview.zoom_in"), lambda: self._step_zoom(1)))
        self._root.addLayout(bar)

        self._canvas = QLabel()
        self._canvas.setTextFormat(Qt.PlainText)  # hata metinleri dosya adı içerebilir
        self._canvas.setAlignment(Qt.AlignCenter)
        self._area = _ZoomArea()
        self._area.setAlignment(Qt.AlignCenter)
        self._area.setWidget(self._canvas)
        self._area.zoomed.connect(self._step_zoom)
        self._area.resized.connect(self._on_area_resized)
        self._root.addWidget(self._area, 1)

    def _build_text(self):
        with self.path.open("rb") as f:
            data = f.read(TEXT_LIMIT + 1)
        text = data[:TEXT_LIMIT].decode("utf-8", errors="replace").removeprefix("\ufeff")
        info = _file_size(self.path)
        if len(data) > TEXT_LIMIT:
            info += f" · {t('preview.text_truncated', n=TEXT_LIMIT // 1024)}"
        info_label = QLabel(info)
        info_label.setTextFormat(Qt.PlainText)
        self._root.addWidget(info_label)
        self._text = QPlainTextEdit()
        self._text.setReadOnly(True)
        self._text.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        self._text.setPlainText(text)
        self._root.addWidget(self._text, 1)

    def _build_card(self, message: str = ""):
        card = QFrame()
        card.setObjectName("evrakCard")
        card.setStyleSheet("#evrakCard{border:1px solid palette(mid);border-radius:10px;background:palette(base);}")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(32, 28, 32, 28)
        lay.setSpacing(12)

        def add_label(text: str) -> QLabel:
            label = QLabel(text)
            label.setTextFormat(Qt.PlainText)
            label.setAlignment(Qt.AlignCenter)
            label.setWordWrap(True)
            lay.addWidget(label)
            return label

        name = add_label(self.path.name)
        font = name.font()
        font.setPointSizeF(font.pointSizeF() * 1.3)
        font.setBold(True)
        name.setFont(font)
        exists = self.path.is_file()
        if exists:
            kind = self.path.suffix.lstrip(".").upper() or t("preview.file")
            add_label(f"{kind} · {_file_size(self.path)}")
        if message:
            add_label(message)
        if exists and self.path.suffix.lower() in convert.MEDIA_INPUTS - IMAGE_EXTS and deps.ffprobe():
            self.media_label = add_label(t("preview.probe_loading"))
            self._start_probe()
        button = QPushButton(t("preview.open_external"))
        button.setAutoDefault(False)
        button.setMinimumHeight(40)
        button.setEnabled(exists)
        button.clicked.connect(lambda: open_folder(self.path))
        lay.addWidget(button, 0, Qt.AlignCenter)
        self._root.addStretch(1)
        self._root.addWidget(card)
        self._root.addStretch(1)

    def _start_probe(self):
        # FFprobe yavaş diskte bekletebilir; arayüzü dondurmasın. Pencere kapanırsa bağlantı kendiliğinden kopar.
        result = self._probe_result = _ProbeResult()
        result.ready.connect(self._on_probe)
        path = self.path
        threading.Thread(target=lambda: result.ready.emit(_describe_media(path)),
                         daemon=True, name="evrak-probe").start()

    def _on_probe(self, text: str):
        self.media_label.setText(text)
        self.media_label.setVisible(bool(text))

    def _build_bottom_bar(self):
        row = QHBoxLayout()
        exists = self.path.is_file()

        def add_button(text: str, slot, enabled: bool = True) -> QPushButton:
            b = QPushButton(text)
            b.setAutoDefault(False)  # sayfa kutusunda Enter bir düğmeyi tetiklemesin
            b.setEnabled(enabled)
            b.clicked.connect(lambda: slot())
            row.addWidget(b)
            return b

        self.copy_btn = add_button(t("preview.copy"), self._copy_file, exists)
        add_button(t("preview.open_folder"), lambda: open_folder(self.path.parent), self.path.parent.is_dir())
        add_button(t("preview.open_external"), lambda: open_folder(self.path), exists)
        row.addStretch()
        add_button(t("preview.close"), self.close)
        self._root.addLayout(row)
        self._copied_timer = QTimer(self)
        self._copied_timer.setSingleShot(True)
        self._copied_timer.setInterval(1500)
        self._copied_timer.timeout.connect(lambda: self.copy_btn.setText(t("preview.copy")))
        QShortcut(QKeySequence.Copy, self, activated=self._shortcut_copy)

    # kopyalama
    def _copy_file(self):
        if copy_paths_to_clipboard([self.path]):
            self.copy_btn.setText(t("preview.copied"))
            self._copied_timer.start()

    def _shortcut_copy(self):
        if self._text is not None and self._text.textCursor().hasSelection():
            self._text.copy()  # seçili metin varsa dosya yerine onu kopyala
        else:
            self._copy_file()

    # gezinme ve yakınlaştırma
    def _go(self, index: int):
        if self._pdf is None or index == self._page or not 0 <= index < self._pdf.count:
            return
        self._page = index
        self.page_spin.blockSignals(True)
        self.page_spin.setValue(index + 1)
        self.page_spin.blockSignals(False)
        self._render()
        self._area.verticalScrollBar().setValue(0)

    def _on_area_resized(self):
        if self._fit:
            self._timer.start()

    def _set_zoom(self, zoom: float | None):
        """None = pencereye sığdır."""
        self._fit = zoom is None
        if zoom is not None:
            self._zoom = zoom
        self._timer.start()

    def _step_zoom(self, direction: int):
        self._set_zoom(self._clamp_zoom(self._zoom * (1.2 if direction > 0 else 1 / 1.2)))

    def _natural_size(self) -> tuple[float, float]:
        """%100 yakınlaştırmada, döndürme uygulanmış mantıksal piksel boyutu."""
        if self._pdf is None:
            return self._image_size
        w, h = self._pdf.size(self._page)
        angle = self._rotation + _overlay_angle(self._tool_id, self._opts, self._page, self._pdf.count)
        if angle % 180:
            w, h = h, w
        return w * PX_PER_PT, h * PX_PER_PT

    def _clamp_zoom(self, zoom: float) -> float:
        try:
            longest = max(self._natural_size())
        except Exception:
            return self._zoom
        upper = min(8.0, MAX_RENDER_SIDE / (longest * self.devicePixelRatioF()))
        return max(min(0.05, upper), min(zoom, upper))

    def _render(self):
        if self._area is None:
            return
        dpr = self.devicePixelRatioF()
        note = ""
        try:
            w, h = self._natural_size()
            if self._fit:
                view = self._area.maximumViewportSize()
                self._zoom = min(max(20, view.width() - 4) / w, max(20, view.height() - 4) / h)
                if self._image is not None:
                    self._zoom = min(self._zoom, 1.0)  # küçük görselleri bulanık büyütme
            self._zoom = self._clamp_zoom(self._zoom)
            if self._pdf is not None:
                pm = QPixmap.fromImage(self._pdf.render(self._page, self._zoom * PX_PER_PT * dpr))
                pm.setDevicePixelRatio(dpr)
                pm, note = _apply_overlay(pm, self._tool_id, self._opts, index=self._page,
                                          count=self._pdf.count, page_size=self._pdf.size(self._page))
                pm = _rotated(pm, self._rotation)
            else:
                pm = self._image.scaled(max(1, round(w * self._zoom * dpr)), max(1, round(h * self._zoom * dpr)),
                                        Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
                pm.setDevicePixelRatio(dpr)
        except Exception as e:
            self._canvas.setText(str(e) if isinstance(e, ToolError) else t("preview.page_failed"))
            self._canvas.adjustSize()
            self._sync_bar("")
            return

        # Yakınlaştırırken görünümün ortasındaki nokta yerinde kalsın.
        bars = (self._area.horizontalScrollBar(), self._area.verticalScrollBar())
        centers = [(b.value() + b.pageStep() / 2) / max(1, b.maximum() + b.pageStep()) for b in bars]
        self._canvas.setPixmap(pm)
        self._canvas.resize(pm.deviceIndependentSize().toSize())
        for b, center in zip(bars, centers):
            b.setValue(round(center * (b.maximum() + b.pageStep()) - b.pageStep() / 2))
        self._sync_bar(note)

    def _sync_bar(self, note: str):
        self.zoom_label.setText(t("preview.zoom_level", n=f"{self._zoom * 100:.0f}"))
        self.note_label.set_full_text(note)
        if self._pdf is not None:
            self.prev_btn.setEnabled(self._page > 0)
            self.next_btn.setEnabled(self._page < self._pdf.count - 1)
