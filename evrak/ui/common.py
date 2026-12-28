"""Ortak arayüz bileşenleri: simgeler, dosya listesi, seçenek formu, çıktı seçici, arka plan işçisi."""
from __future__ import annotations

import html
import itertools
import os
import sys
import time
import traceback
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QObject, QSettings, QSize, Qt, QThread, QUrl, Signal
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QFontMetrics, QIcon, QImage, QPainter, QPainterPath,
                           QPixmap, QKeySequence, QShortcut)
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QRadioButton,
                               QSizePolicy, QSpinBox, QVBoxLayout, QWidget, QButtonGroup, QToolButton)

from ..core.context import JobContext
from ..core.errors import Cancelled, ToolError
from ..core.i18n import t
from ..core.naming import human_size
from .clipboard import is_temp_path

SETTINGS = None


def settings() -> QSettings:
    global SETTINGS
    if SETTINGS is None:
        SETTINGS = QSettings("Evrak", "Evrak")
    return SETTINGS


def documents_dir() -> Path:
    for name in ("Belgeler", "Documents"):
        d = Path.home() / name
        if d.is_dir():
            return d
    return Path.home() / "Evrak"


def move_rows(widget: QListWidget, delta: int) -> bool:
    """Seçili satırları bir adım (delta = ±1) kaydırır; sınıra dayanan grup sırasını korur."""
    step = 1 if delta > 0 else -1
    selected = widget.selectedItems()
    edge = widget.count() - 1 if step > 0 else 0
    moved = False
    for r in sorted((widget.row(i) for i in selected), reverse=step > 0):
        if r == edge:
            edge -= step  # bu satır yerinde kalıyor; sıradaki onu geçmesin
            continue
        widget.insertItem(r + step, widget.takeItem(r))
        moved = True
    widget.clearSelection()
    for item in selected:
        item.setSelected(True)
    return moved


# ------------------------------------------------------------------ simgeler

_icon_cache: dict = {}


def glyph_icon(glyph: str, color: str, size: int = 64) -> QIcon:
    key = (glyph, color, size)
    if key in _icon_cache:
        return _icon_cache[key]
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(0, 0, size, size, size * 0.24, size * 0.24)
    p.fillPath(path, QColor(color))
    f = QFont()
    f.setBold(True)
    f.setPixelSize(int(size * (0.52 if len(glyph) == 1 else 0.38)))
    fm = QFontMetrics(f)
    text = glyph
    if len(glyph) == 1 and not fm.inFontUcs4(ord(glyph)):
        text = "•"
    p.setFont(f)
    p.setPen(QColor("white"))
    p.drawText(0, 0, size, size, Qt.AlignCenter, text)
    p.end()
    icon = QIcon(pm)
    _icon_cache[key] = icon
    return icon


def app_icon() -> QIcon:
    meipass = getattr(sys, "_MEIPASS", "")
    if meipass:
        mp = Path(meipass) / "resources" / "evrak.svg"
        if mp.exists():
            return QIcon(str(mp))
    path = Path(__file__).resolve().parents[2] / "resources" / "evrak.svg"
    if path.exists():
        return QIcon(str(path))
    return glyph_icon("E", "#2f7ed8")


# ------------------------------------------------------------------ arka plan işçisi

class Worker(QThread):
    progressed = Signal(float, str)        # oran (-1 = belirsiz), mesaj
    logged = Signal(str)
    finished_job = Signal(list, list, bool)  # çıktılar, hatalar, iptal edildi mi

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self._fn = fn
        self._last = 0.0
        self._last_msg = None
        self.ctx = JobContext(on_progress=self._on_progress, on_log=self.logged.emit)

    def _on_progress(self, frac, msg):
        now = time.monotonic()
        if msg == self._last_msg and now - self._last < 0.05 and frac not in (0.0, 1.0):
            return
        self._last, self._last_msg = now, msg
        self.progressed.emit(-1.0 if frac is None else float(frac), msg or "")

    def cancel(self):
        self.ctx.cancel()

    def run(self):
        try:
            outputs, errors, cancelled = self._fn(self.ctx)
            self.finished_job.emit([str(p) for p in outputs], errors, cancelled)
        except Cancelled:
            self.finished_job.emit([], [], True)
        except ToolError as e:
            self.finished_job.emit([], [str(e)], False)
        except Exception as e:  # beklenmeyen hata: ayrıntıyı göster
            msg = t("toolpage.unexpected_error", error=e)
            self.finished_job.emit([], [f"{msg}\n\n{traceback.format_exc(limit=4)}"], False)


# ------------------------------------------------------------------ dosya listesi

_page_count_cache: dict[tuple[str, int, int], int | None] = {}


def _page_count(path: Path) -> int | None:
    if path.suffix.lower() != ".pdf":
        return None
    try:
        st = path.stat()
        key = (str(path), st.st_mtime_ns, st.st_size)
    except OSError:
        return None
    if key in _page_count_cache:
        return _page_count_cache[key]
    try:
        import pymupdf
        with pymupdf.open(path) as d:
            val = None if d.needs_pass else d.page_count
    except Exception:
        val = None
    if len(_page_count_cache) > 2000:
        _page_count_cache.clear()
    _page_count_cache[key] = val
    return val


def expand_paths(paths: list[Path], accepts: set[str] | None) -> tuple[list[Path], list[Path]]:
    """Klasörleri açar; (kabul edilen, reddedilen) döner."""
    ok, bad = [], []
    for p in paths:
        if p.is_dir():
            for sub in sorted(p.rglob("*")):
                if sub.is_file() and (accepts is None or sub.suffix.lower() in accepts):
                    ok.append(sub)
        elif p.is_file():
            (ok if accepts is None or p.suffix.lower() in accepts else bad).append(p)
    return ok, bad


THUMB_EXTS = {".pdf", ".png", ".jpg", ".jpeg", ".jpe", ".jfif", ".webp", ".bmp", ".gif", ".tif", ".tiff",
              ".heic", ".heif", ".avif", ".jp2", ".svg", ".ppm", ".pgm", ".pbm", ".pnm", ".ico"}
ITEM_ID_ROLE = Qt.UserRole + 1
THUMB_CLICK_WIDTH = 54


class FileThumbLoader(QThread):
    """Dosya listesi küçük resimlerini arka planda üretir."""
    ready = Signal(int, QImage)

    def __init__(self, jobs: list[tuple[int, str]], parent=None):
        super().__init__(parent)
        self._jobs = list(jobs)
        self._stopped = False

    def stop(self):
        self._stopped = True

    def run(self):
        try:
            from .preview import make_thumbnail
        except ImportError:
            return  # önizleme modülü yoksa yer tutucu simgeler kalır
        for item_id, path_str in self._jobs:
            if self._stopped:
                return
            try:
                img = make_thumbnail(Path(path_str))
            except Exception:  # bozuk / şifreli dosya: yer tutucu simge kalır
                continue
            if self._stopped:
                return
            if img is not None and not img.isNull():
                self.ready.emit(item_id, img)


class FileList(QListWidget):
    changed = Signal()
    rejected = Signal(list)
    preview_requested = Signal(Path)
    selection_changed = Signal(object)  # Path | None

    def __init__(self, accepts: set[str], reorderable: bool, parent=None):
        super().__init__(parent)
        self.accepts = accepts
        self.setAcceptDrops(True)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.InternalMove if reorderable else QAbstractItemView.DropOnly)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setIconSize(QSize(44, 44))
        self.setAlternatingRowColors(True)
        self.setMinimumHeight(180)
        self._loaders: list[FileThumbLoader] = []
        self._items_by_id: dict[int, QListWidgetItem] = {}
        self._ids = itertools.count(1)
        self._thumb_pressed = False   # son basış küçük resmin üstünde miydi
        self._thumb_previewed = False  # bu tıklama önizlemeyi zaten açtı mı
        self.model().rowsMoved.connect(lambda *a: self.changed.emit())
        self.currentItemChanged.connect(self._emit_selection)
        self.itemSelectionChanged.connect(self._emit_selection)
        self.itemClicked.connect(self._on_item_clicked)
        QShortcut(QKeySequence.Delete, self, activated=self.remove_selected)
        space = QShortcut(QKeySequence(Qt.Key_Space), self)
        space.setContext(Qt.WidgetShortcut)
        space.activated.connect(self._preview_current)
        QCoreApplication.instance().aboutToQuit.connect(self.stop_loaders)

    # seçim ve önizleme
    def _active_item(self) -> QListWidgetItem | None:
        current = self.currentItem()
        selected = self.selectedItems()
        if selected and (current is None or not current.isSelected()):
            return selected[0]
        return current

    def _emit_selection(self, *_):
        item = self._active_item()
        self.selection_changed.emit(Path(item.data(Qt.UserRole)) if item is not None else None)

    def _preview_current(self):
        item = self._active_item()
        if item is not None:
            self.preview_requested.emit(Path(item.data(Qt.UserRole)))

    def mousePressEvent(self, e):
        self._thumb_previewed = False
        self._thumb_pressed = (e.button() == Qt.LeftButton
                               and not e.modifiers() & (Qt.ShiftModifier | Qt.ControlModifier)
                               and e.position().x() <= THUMB_CLICK_WIDTH
                               and self.itemAt(e.position().toPoint()) is not None)
        super().mousePressEvent(e)

    def _on_item_clicked(self, item: QListWidgetItem):
        # Basışta değil bırakışta açılır; böylece simgeden tutup sürükleyerek sıralama bozulmaz.
        if self._thumb_pressed:
            self._thumb_pressed = False
            self._thumb_previewed = True
            self.preview_requested.emit(Path(item.data(Qt.UserRole)))

    # küçük resimler
    def _start_loader(self, jobs: list[tuple[int, str]]):
        loader = FileThumbLoader(jobs, self)
        loader.ready.connect(self._on_thumb_ready)
        loader.finished.connect(self._reap_loaders)
        self._loaders.append(loader)
        loader.start(QThread.LowPriority)

    def _on_thumb_ready(self, item_id: int, img: QImage):
        item = self._items_by_id.get(item_id)
        if item is not None:
            item.setIcon(QIcon(QPixmap.fromImage(img)))

    def _reap_loaders(self):
        for loader in [t for t in self._loaders if t.isFinished()]:
            self._loaders.remove(loader)
            loader.wait()
            loader.deleteLater()

    def stop_loaders(self):
        """Tüm küçük resim iş parçacıklarını durdurur ve bitmelerini bekler."""
        loaders, self._loaders = self._loaders, []
        for loader in loaders:
            loader.stop()
        for loader in loaders:
            loader.wait()
            loader.deleteLater()

    def _reset_items(self):
        for loader in self._loaders:
            loader.stop()  # sonuçları artık gereksiz; bitince _reap_loaders temizler
        self._items_by_id.clear()
        self.clear()

    # sürükle-bırak: dışarıdan dosya, içeride sıralama
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragEnterEvent(e)

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragMoveEvent(e)

    def dropEvent(self, e):
        if e.mimeData().hasUrls():
            paths = [Path(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile()]
            self.add_paths(paths)
            e.acceptProposedAction()
        else:
            super().dropEvent(e)

    def mouseDoubleClickEvent(self, e):
        item = self.itemAt(e.position().toPoint())
        if item is None:
            self.browse()
        elif self._thumb_previewed:
            self._thumb_previewed = False  # ilk tıklama önizlemeyi açtı; ikinci kez açma
        else:
            self.preview_requested.emit(Path(item.data(Qt.UserRole)))

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.count() == 0:
            p = QPainter(self.viewport())
            p.setPen(self.palette().placeholderText().color())
            f = p.font()
            f.setPointSizeF(f.pointSizeF() * 1.15)
            p.setFont(f)
            p.drawText(self.viewport().rect(), Qt.AlignCenter, t("files.empty"))
            p.end()

    def browse(self):
        pats = " ".join(f"*{e}" for e in sorted(self.accepts))
        start = settings().value("last_dir", str(Path.home()))
        files, _ = QFileDialog.getOpenFileNames(
            self, t("files.dialog_title"), start,
            f"{t('files.filter_supported')} ({pats});;{t('files.filter_all')} (*)")
        if files:
            settings().setValue("last_dir", str(Path(files[0]).parent))
            self.add_paths([Path(f) for f in files])

    def add_paths(self, paths: list[Path]):
        ok, bad = expand_paths(paths, self.accepts)
        jobs: list[tuple[int, str]] = []
        for p in ok:
            n = _page_count(p)
            extra = f" · {t('files.pages', n=n)}" if n else ""
            try:
                size = human_size(p.stat().st_size)
            except OSError:
                size = "?"
            item = QListWidgetItem(f"{p.name}\n{size}{extra} · {p.parent}")
            item_id = next(self._ids)
            item.setData(Qt.UserRole, str(p))
            item.setData(ITEM_ID_ROLE, item_id)
            item.setToolTip(str(p))
            ext = p.suffix.lower().lstrip(".")[:4].upper()
            item.setIcon(glyph_icon(ext or "?", "#8a8f98", 44))
            self.addItem(item)
            self._items_by_id[item_id] = item
            if p.suffix.lower() in THUMB_EXTS:
                jobs.append((item_id, str(p)))
        if jobs:
            self._start_loader(jobs)
        if bad:
            self.rejected.emit(bad)
        if ok:
            self.changed.emit()

    def paths(self) -> list[Path]:
        return [Path(self.item(i).data(Qt.UserRole)) for i in range(self.count())]

    def remove_selected(self):
        for item in self.selectedItems():
            self._items_by_id.pop(item.data(ITEM_ID_ROLE), None)
            self.takeItem(self.row(item))
        self._emit_selection()
        self.changed.emit()

    def clear_all(self):
        self._reset_items()
        self._emit_selection()
        self.changed.emit()

    def sort_by_name(self):
        paths = sorted(self.paths(), key=lambda p: _natural_key(p.name))
        self._reset_items()
        self.add_paths(paths)
        self._emit_selection()

    def move_selected(self, delta: int):
        if move_rows(self, delta):
            self.changed.emit()

    def selected_paths(self) -> list[Path]:
        return [Path(i.data(Qt.UserRole)) for i in self.selectedItems()]

    def copy_selected(self, *, cut: bool = False) -> int:
        from .clipboard import copy_paths_to_clipboard
        items = self.selected_paths()
        if not items:
            return 0
        if not copy_paths_to_clipboard(items, cut=cut):
            return 0
        if cut:
            self.remove_selected()
        return len(items)

    def paste_from_clipboard(self) -> tuple[int, str]:
        from .clipboard import clipboard_paths
        paths, kind = clipboard_paths(self.accepts)
        if kind == "unsupported_image":
            return 0, t("files.paste_no_image")
        if not paths:
            return 0, t("files.paste_empty")
        before = self.count()
        self.add_paths(paths)
        added = self.count() - before
        if added == 0:
            return 0, t("files.paste_incompatible")
        return added, t("files.pasted_images" if kind == "image" else "files.pasted_files", n=added)


def _natural_key(s: str):
    import re
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


# ------------------------------------------------------------------ seçenek formu

class OptionsForm(QWidget):
    changed = Signal()

    def __init__(self, options, parent=None):
        super().__init__(parent)
        self.options = options
        self.widgets: dict[str, QWidget] = {}
        self.rows: dict[str, tuple[QWidget, QWidget]] = {}
        self.form = QFormLayout(self)
        self.form.setContentsMargins(0, 0, 0, 0)
        self.form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        self.form.setRowWrapPolicy(QFormLayout.DontWrapRows)
        self.form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.form.setFormAlignment(Qt.AlignLeft | Qt.AlignTop)
        for opt in options:
            w = self._make(opt)
            self.widgets[opt.key] = w
            if opt.kind == "bool":
                label = QLabel("")
                self.form.addRow(label, w)
            else:
                label = QLabel(opt.label + ":")
                self.form.addRow(label, w)
            if opt.help:
                w.setToolTip(opt.help)
                label.setToolTip(opt.help)
            self.rows[opt.key] = (label, w)
        self.refresh_choices([])
        self._update_visibility()

    def _emit_changed(self, *_):
        self.changed.emit()

    def _make(self, opt):
        if opt.kind == "choice":
            w = QComboBox()
            w.currentIndexChanged.connect(self._update_visibility)
            w.currentIndexChanged.connect(self._emit_changed)
            w.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            w.setMinimumContentsLength(12)
            w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        elif opt.kind == "int":
            w = QSpinBox()
            w.setRange(opt.min, opt.max)
            w.setValue(int(opt.default))
            w.setSuffix(opt.suffix)
            w.valueChanged.connect(self._emit_changed)
        elif opt.kind in ("text", "password"):
            w = QLineEdit()
            w.setText(str(opt.default or ""))
            w.textChanged.connect(self._emit_changed)
            w.setPlaceholderText(opt.placeholder)
            w.setClearButtonEnabled(True)
            if opt.kind == "password":
                w.setEchoMode(QLineEdit.Password)
                act = w.addAction(QIcon.fromTheme("view-visible"), QLineEdit.TrailingPosition)
                act.setToolTip(t("opt.password_toggle"))
                act.triggered.connect(lambda _=False, ww=w: ww.setEchoMode(
                    QLineEdit.Normal if ww.echoMode() == QLineEdit.Password else QLineEdit.Password))
            if opt.help and opt.kind == "text":
                w.setToolTip(opt.help)
        elif opt.kind == "bool":
            w = QCheckBox(opt.label)
            w.setChecked(bool(opt.default))
            w.toggled.connect(self._update_visibility)
            w.toggled.connect(self._emit_changed)
        elif opt.kind == "file":
            w = QWidget()
            w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)  # ExpandingFieldsGrow ile genişlesin
            lay = QHBoxLayout(w)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(4)
            ed = QLineEdit()
            ed.setText(str(opt.default or ""))
            ed.textChanged.connect(self._emit_changed)
            ed.setPlaceholderText(opt.placeholder)
            ed.setClearButtonEnabled(True)
            pick = QPushButton(t("opt.file.pick"))
            def _pick(_=False, edit=ed, filt=opt.file_filter):
                start = settings().value("last_dir", str(Path.home()))
                f, _ = QFileDialog.getOpenFileName(w, opt.label, start, filt or f"{t('files.filter_all')} (*)")
                if f:
                    settings().setValue("last_dir", str(Path(f).parent))
                    edit.setText(f)
            pick.clicked.connect(_pick)
            paste = QPushButton(t("opt.file.paste"))
            paste.setToolTip(t("opt.file.paste_tip"))
            def _paste(_=False, edit=ed):
                from .clipboard import paste_image_to_file
                p = paste_image_to_file()
                if p:
                    edit.setText(str(p))
            paste.clicked.connect(_paste)
            lay.addWidget(ed, 1)
            lay.addWidget(pick)
            lay.addWidget(paste)
            w._line_edit = ed  # type: ignore[attr-defined]
        else:
            raise ValueError(opt.kind)
        return w

    def refresh_choices(self, files):
        for opt in self.options:
            if opt.kind != "choice":
                continue
            w: QComboBox = self.widgets[opt.key]
            choices = opt.choices_fn(files) if opt.choices_fn else (opt.choices or [])
            current = w.currentData() if w.count() else opt.default
            w.blockSignals(True)
            w.clear()
            for val, label in choices:
                w.addItem(label, val)
            idx = w.findData(current)
            if idx < 0:
                idx = w.findData(opt.default)
            w.setCurrentIndex(max(0, idx))
            w.blockSignals(False)
        self._update_visibility()

    def _update_visibility(self, *_):
        vals = self.values()
        for opt in self.options:
            if opt.visible_if:
                key, allowed = opt.visible_if
                vis = vals.get(key) in allowed
                self.form.setRowVisible(self.rows[opt.key][1], vis)

    def values(self) -> dict:
        out = {}
        for opt in self.options:
            w = self.widgets[opt.key]
            if opt.kind == "choice":
                out[opt.key] = w.currentData()
            elif opt.kind == "int":
                out[opt.key] = w.value()
            elif opt.kind in ("text", "password"):
                out[opt.key] = w.text()
            elif opt.kind == "bool":
                out[opt.key] = w.isChecked()
            elif opt.kind == "file":
                out[opt.key] = w._line_edit.text().strip()  # type: ignore[attr-defined]
        return out

    def set_values(self, values: dict):
        for k, v in values.items():
            w = self.widgets.get(k)
            if isinstance(w, QLineEdit):
                w.setText(str(v))
            elif hasattr(w, "_line_edit"):
                w._line_edit.setText(str(v))  # type: ignore[attr-defined]
            elif isinstance(w, QCheckBox):
                w.setChecked(bool(v))
            elif isinstance(w, QSpinBox):
                w.setValue(int(v))
            elif isinstance(w, QComboBox):
                i = w.findData(v)
                if i >= 0:
                    w.setCurrentIndex(i)
        self.changed.emit()


# ------------------------------------------------------------------ çıktı klasörü

class OutputSelector(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.same = QRadioButton(t("output.same_folder"))
        self.custom = QRadioButton(t("output.custom_folder"))
        grp = QButtonGroup(self)
        grp.addButton(self.same)
        grp.addButton(self.custom)
        row = QHBoxLayout()
        self.path_label = QLabel()
        self.path_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.path_label.setWordWrap(True)
        btn = QPushButton(t("output.change"))
        btn.clicked.connect(self._choose)
        row.addWidget(self.custom)
        row.addWidget(btn)
        row.addStretch()
        lay.addWidget(self.same)
        lay.addLayout(row)
        lay.addWidget(self.path_label)
        s = settings()
        self._dir = s.value("out_dir", str(Path.home() / "Belgeler" if (Path.home() / "Belgeler").exists()
                                           else Path.home() / "Documents"))
        (self.custom if s.value("out_mode", "same") == "custom" else self.same).setChecked(True)
        self.same.toggled.connect(self._save)
        self._refresh()

    def _choose(self):
        d = QFileDialog.getExistingDirectory(self, t("output.dialog_title"), self._dir)
        if d:
            self._dir = d
            self.custom.setChecked(True)
            self._save()

    def _save(self, *_):
        s = settings()
        s.setValue("out_dir", self._dir)
        s.setValue("out_mode", "custom" if self.custom.isChecked() else "same")
        self._refresh()

    def _refresh(self):
        self.path_label.setText(f"<small>{html.escape(str(self._dir))}</small>")
        self.path_label.setVisible(self.custom.isChecked())

    def make_resolver(self):
        """UI iş parçacığında çağrılır; dönen fonksiyon Qt'ye dokunmaz (işçi içinde güvenli)."""
        use_custom = self.custom.isChecked()
        custom_dir = Path(self._dir)

        def resolve(inp: Path) -> Path:
            if use_custom:
                d = custom_dir
            elif is_temp_path(inp):
                # Panodan yapıştırılan dosyanın yanına yazılırsa çıktı çıkışta silinirdi.
                usable = custom_dir.is_dir() and not is_temp_path(custom_dir)
                d = custom_dir if usable else documents_dir()
            else:
                d = inp.parent
            if d.exists() and not os.access(d, os.W_OK) or use_custom and not d.exists():
                d = Path.home() / "Evrak"
            d.mkdir(parents=True, exist_ok=True)
            return d

        return resolve


def open_folder(path: Path):
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def small_button(text: str, tip: str, slot, icon: str | None = None) -> QToolButton:
    b = QToolButton()
    b.setText(text)
    b.setToolTip(tip)
    if icon:
        b.setIcon(QIcon.fromTheme(icon))
        b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
    b.clicked.connect(slot)
    b.setAutoRaise(True)
    return b
