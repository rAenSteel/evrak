"""Görsel sayfa düzenleyici: küçük resimler, sürükle-bırak sıralama, döndürme, silme, PDF ekleme."""
from __future__ import annotations

import itertools
import os
import tempfile
from pathlib import Path

import pymupdf
from PySide6.QtCore import QMimeData, QPoint, QSize, Qt, QThread, Signal
from PySide6.QtGui import QImage, QKeySequence, QPixmap, QShortcut, QTransform
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QFileDialog, QHBoxLayout, QLabel, QListView,
                               QListWidget, QListWidgetItem, QMessageBox, QProgressBar, QPushButton, QSlider,
                               QVBoxLayout, QWidget)

from ..core.errors import ToolError
from ..core.i18n import t
from ..core.naming import unique_path
from ..core.pdf import IMAGE_EXTS, images_to_pdf, open_pdf, save_pdf
from .clipboard import clipboard_paths, focus_is_text_input, is_temp_path
from .common import documents_dir, move_rows, open_folder, settings, small_button
from .preview import PreviewDialog
from .specs import EDITOR, GROUP_COLORS
from .tool_page import header, primary_button_style

ROLE_ID = Qt.UserRole
ROLE_SRC = Qt.UserRole + 1
ROLE_PAGE = Qt.UserRole + 2
ROLE_ROT = Qt.UserRole + 3
THUMB = 220  # küçük resimlerin oluşturulduğu en uzun kenar (px)
PAGES_MIME = "application/x-evrak-pages"  # panoda "kopyalanan şey düzenleyici sayfaları" işareti


def _message_box(parent: QWidget, icon: QMessageBox.Icon, title: str, text: str,
                 buttons=QMessageBox.Ok) -> QMessageBox.StandardButton:
    """Düz metin ileti kutusu: dosya adı ve hata metinlerindeki HTML yorumlanmaz."""
    box = QMessageBox(icon, title, "", buttons, parent)
    box.setTextFormat(Qt.PlainText)
    box.setText(text)
    result = QMessageBox.StandardButton(box.exec())
    box.deleteLater()
    return result


class ThumbLoader(QThread):
    ready = Signal(int, QImage)

    def __init__(self, jobs: list[tuple[int, str, int]], parent=None):
        super().__init__(parent)
        self.jobs = jobs
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        docs: dict[str, pymupdf.Document] = {}
        try:
            for item_id, path, pno in self.jobs:
                if self._stop:
                    return
                try:
                    doc = docs.get(path) or docs.setdefault(path, pymupdf.open(path))
                    page = doc[pno]
                    zoom = THUMB / max(page.rect.width, page.rect.height)
                    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
                    img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
                    self.ready.emit(item_id, img)
                except Exception:
                    continue
        finally:
            for d in docs.values():
                d.close()


class SaveWorker(QThread):
    progressed = Signal(int, int)
    done = Signal(str, str)  # output_path, error_msg

    def __init__(self, plan: list[tuple[str, int, int]], out: Path, parent=None):
        super().__init__(parent)
        self._plan = plan
        self._out = out

    def run(self):
        try:
            build_pdf(self._plan, self._out, on_progress=self.progressed.emit)
            self.done.emit(str(self._out), "")
        except Exception as e:
            self.done.emit("", str(e))


class PageGrid(QListWidget):
    files_dropped = Signal(list)
    reordered = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setViewMode(QListView.IconMode)
        self.setFlow(QListView.LeftToRight)
        self.setWrapping(True)
        self.setResizeMode(QListView.Adjust)
        self.setMovement(QListView.Snap)
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setSpacing(10)
        self.setAcceptDrops(True)
        self.set_zoom(150)

    def set_zoom(self, size: int):
        self.setIconSize(QSize(size, size))
        self.setGridSize(QSize(size + 26, size + 44))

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
            if e.source() is self:
                e.accept()

    def dropEvent(self, e):
        if e.mimeData().hasUrls():
            self.files_dropped.emit([Path(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile()])
            e.acceptProposedAction()
        elif e.source() is self:
            # IconMode'un kendi bırakma işlemi yalnızca görsel konumu değiştirir; model sırasını
            # kendimiz taşırız. IgnoreAction: Qt sürükleme sonunda kaynak satırları silmesin.
            moved = self.move_selected_to(self._drop_row(e.position().toPoint()))
            e.setDropAction(Qt.IgnoreAction)
            e.accept()
            self.setState(QAbstractItemView.NoState)
            self.viewport().update()
            if moved:
                self.reordered.emit()
        else:
            e.ignore()

    def _drop_row(self, pos: QPoint) -> int:
        """Bırakma noktasının önüne ekleneceği satır (okuma sırasına göre)."""
        for i in range(self.count()):
            r = self.visualItemRect(self.item(i))
            if pos.y() < r.top() or (pos.y() <= r.bottom() and pos.x() < r.center().x()):
                return i
        return self.count()

    def move_selected_to(self, row: int) -> bool:
        selected = self.selectedItems()
        rows = sorted(self.row(it) for it in selected)
        target = row - sum(1 for r in rows if r < row)
        if not rows or rows == list(range(target, target + len(rows))):
            return False
        items = [self.takeItem(r) for r in reversed(rows)][::-1]
        for offset, it in enumerate(items):
            self.insertItem(target + offset, it)
        self.clearSelection()
        for it in items:
            it.setSelected(True)
        self.doItemsLayout()
        return True

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.count() == 0:
            from PySide6.QtGui import QPainter
            p = QPainter(self.viewport())
            p.setPen(self.palette().placeholderText().color())
            p.drawText(self.viewport().rect(), Qt.AlignCenter, t("editor.empty"))
            p.end()


class PageEditor(QWidget):
    status = Signal(str)
    produced = Signal(str, list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.sources: list[str] = []
        self.images: dict[int, QImage] = {}
        self._items_by_id: dict[int, QListWidgetItem] = {}
        self._clones_by_base: dict[int, list[QListWidgetItem]] = {}
        self._page_clip: list[tuple[int, int, int, int, str]] = []  # (src, page, rot, base_id, tooltip)
        self._clip_token = b""
        self._clip_seq = itertools.count(1)
        self._temp_dir: tempfile.TemporaryDirectory | None = None
        self._temp_seq = itertools.count(1)
        self.ids = itertools.count(1)
        self.loaders: list[ThumbLoader] = []
        self._save_worker: SaveWorker | None = None
        self.dirty = False

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.addWidget(header(EDITOR))

        bar = QHBoxLayout()
        bar.addWidget(small_button(t("editor.add"), t("editor.add_tip"), self.browse, "document-open"))
        bar.addWidget(small_button(t("editor.paste"), t("editor.paste_tip"), self.paste_pages, "edit-paste"))
        bar.addWidget(small_button(t("editor.preview"), t("editor.preview_tip"),
                                   self.preview_selected, "document-preview"))
        bar.addWidget(small_button(t("editor.rotate_left"), t("editor.rotate_left_tip"),
                                   lambda: self.rotate(-90), "object-rotate-left"))
        bar.addWidget(small_button(t("editor.rotate_right"), t("editor.rotate_right_tip"),
                                   lambda: self.rotate(90), "object-rotate-right"))
        bar.addWidget(small_button(t("editor.delete"), t("editor.delete_tip"), self.delete_selected, "edit-delete"))
        bar.addWidget(small_button(t("editor.duplicate"), t("editor.duplicate_tip"), self.duplicate, "edit-copy"))
        bar.addWidget(small_button(t("editor.reverse"), t("editor.reverse_tip"), self.reverse,
                                   "view-sort-descending"))
        bar.addWidget(small_button(t("editor.clear"), t("editor.clear_tip"), self.reset, "edit-clear-all"))
        # Kaydetme sürerken kapatılacak düğme ve kısayollar
        self._edit_controls = [bar.itemAt(i).widget() for i in range(bar.count())]
        bar.addStretch()
        bar.addWidget(QLabel(t("editor.zoom")))
        zoom = QSlider(Qt.Horizontal)
        zoom.setRange(90, THUMB)
        zoom.setValue(150)
        zoom.setFixedWidth(120)
        zoom.valueChanged.connect(lambda v: self.grid.set_zoom(v))
        bar.addWidget(zoom)
        root.addLayout(bar)

        self.grid = PageGrid()
        self.grid.files_dropped.connect(self.add_files)
        self.grid.model().rowsMoved.connect(self._renumber)
        self.grid.itemDoubleClicked.connect(self._preview_item)
        root.addWidget(self.grid, 1)

        bottom = QHBoxLayout()
        self.info = QLabel()
        self.info.setTextFormat(Qt.PlainText)
        self.save_progress = QProgressBar()
        self.save_progress.setMaximumWidth(220)
        self.save_progress.setVisible(False)
        bottom.addWidget(self.info, 1)
        bottom.addWidget(self.save_progress)
        self.save_btn = QPushButton(f"  {t('editor.save_as')}  ")
        self.save_btn.setMinimumHeight(38)
        self.save_btn.setStyleSheet(primary_button_style(GROUP_COLORS["organize"]))
        self.save_btn.clicked.connect(self.save)
        bottom.addWidget(self.save_btn)
        root.addLayout(bottom)

        QShortcut(QKeySequence.Delete, self.grid, activated=self.delete_selected)
        space = QShortcut(QKeySequence(Qt.Key_Space), self.grid)
        space.setContext(Qt.WidgetShortcut)
        space.activated.connect(self.preview_selected)
        QShortcut(QKeySequence.Save, self, activated=self.save)
        self._edit_controls += [
            QShortcut(QKeySequence("Ctrl+R"), self, activated=lambda: self.rotate(90)),
            QShortcut(QKeySequence("Ctrl+L"), self, activated=lambda: self.rotate(-90)),
            QShortcut(QKeySequence("Ctrl+O"), self, activated=self.browse),
            QShortcut(QKeySequence.Copy, self, activated=self._shortcut_copy),
            QShortcut(QKeySequence.Cut, self, activated=self._shortcut_cut),
            QShortcut(QKeySequence.Paste, self, activated=self._shortcut_paste),
        ]
        self._renumber()

    def _set_editing_enabled(self, enabled: bool):
        self.grid.setEnabled(enabled)
        for control in self._edit_controls:
            control.setEnabled(enabled)

    def busy(self) -> bool:
        return self._save_worker is not None and self._save_worker.isRunning()

    def stop_loaders(self):
        loaders = list(self.loaders)
        for l in loaders:
            l.stop()
        for l in loaders:
            l.wait()
        self.loaders.clear()
        if self.busy():
            self._save_worker.wait()
        if self._temp_dir is not None:
            try:
                self._temp_dir.cleanup()
            except Exception:
                pass
            self._temp_dir = None

    def _editor_temp_dir(self) -> Path:
        if self._temp_dir is None:
            self._temp_dir = tempfile.TemporaryDirectory(prefix="evrak-ed-")
        return Path(self._temp_dir.name)

    # ------------------------------------------------------------------ yükleme
    def browse(self):
        start = settings().value("last_dir", str(Path.home()))
        img_pats = " ".join(f"*{e}" for e in sorted(IMAGE_EXTS))
        files, _ = QFileDialog.getOpenFileNames(
            self, t("editor.add_dialog_title"), start,
            f"{t('editor.filter_supported')} (*.pdf {img_pats});;PDF (*.pdf);;{t('files.filter_all')} (*)"
        )
        if files:
            settings().setValue("last_dir", str(Path(files[0]).parent))
            self.add_files([Path(f) for f in files])

    def add_files(self, paths: list[Path]):
        jobs = []
        for p in paths:
            suf = p.suffix.lower()
            if suf in IMAGE_EXTS:
                try:
                    conv_pdf = self._editor_temp_dir() / f"img_{next(self._temp_seq)}_{p.stem}.pdf"
                    images_to_pdf([p], conv_pdf, page_size="fit")
                    p = conv_pdf
                except Exception as e:
                    _message_box(self, QMessageBox.Warning, t("editor.image_failed"), str(e))
                    continue
            elif suf != ".pdf":
                self.status.emit(t("editor.unsupported", name=p.name))
                continue
            try:
                doc = open_pdf(p)
            except ToolError as e:
                _message_box(self, QMessageBox.Warning, t("editor.open_failed"), str(e))
                continue
            src = len(self.sources)
            self.sources.append(str(p))
            for pno in range(doc.page_count):
                item_id = next(self.ids)
                item = QListWidgetItem()
                item.setData(ROLE_ID, item_id)
                item.setData(ROLE_SRC, src)
                item.setData(ROLE_PAGE, pno)
                item.setData(ROLE_ROT, 0)
                item.setToolTip(t("editor.page_tip", name=p.name, n=pno + 1))
                item.setTextAlignment(Qt.AlignHCenter)
                item.setIcon(framed(None, 0))
                self.grid.addItem(item)
                self._items_by_id[item_id] = item
                jobs.append((item_id, str(p), pno))
            doc.close()
            self.dirty = True
        if jobs:
            loader = ThumbLoader(jobs, self)
            loader.ready.connect(self._thumb_ready)
            loader.finished.connect(lambda l=loader: self.loaders.remove(l) if l in self.loaders else None)
            self.loaders.append(loader)
            loader.start()
        self._renumber()

    def _thumb_ready(self, item_id: int, img: QImage):
        self.images[item_id] = img
        it = self._items_by_id.get(item_id)
        if it is not None:
            self._apply_icon(it)
        for other in list(self._clones_by_base.get(item_id, ())):
            self._apply_icon(other)

    def _apply_icon(self, it: QListWidgetItem):
        base_id = it.data(ROLE_ID + 10) or it.data(ROLE_ID)
        img = self.images.get(base_id)
        it.setIcon(framed(img, it.data(ROLE_ROT) or 0))

    def _renumber(self, *_):
        multi = len(set(self.grid.item(i).data(ROLE_SRC) for i in range(self.grid.count()))) > 1
        for i in range(self.grid.count()):
            it = self.grid.item(i)
            label = f"{i + 1}"
            if multi:
                name = Path(self.sources[it.data(ROLE_SRC)]).stem[:12]
                label += "  ·  " + t("editor.page_source", name=name, n=it.data(ROLE_PAGE) + 1)
            it.setText(label)
        n = self.grid.count()
        self.info.setText(t("editor.info", n=n, count=len(self.sources)) if n else "")
        self.save_btn.setEnabled(n > 0)

    # ------------------------------------------------------------------ düzenleme
    def _selected(self) -> list[QListWidgetItem]:
        return self.grid.selectedItems()

    def preview_selected(self):
        item = self.grid.currentItem()
        if item is None or not item.isSelected():
            selected = sorted(self._selected(), key=self.grid.row)
            item = selected[0] if selected else None
        if item is None:
            self.status.emit(t("editor.preview_none"))
            return
        self._preview_item(item)

    def _preview_item(self, item: QListWidgetItem):
        PreviewDialog(Path(self.sources[item.data(ROLE_SRC)]), page=item.data(ROLE_PAGE),
                      rotation=item.data(ROLE_ROT) or 0, parent=self).exec()

    def rotate(self, delta: int):
        items = self._selected()
        if not items:
            self.status.emit(t("editor.select_first"))
            return
        for it in items:
            it.setData(ROLE_ROT, ((it.data(ROLE_ROT) or 0) + delta) % 360)
            self._apply_icon(it)
        self.dirty = True

    def delete_selected(self):
        items = self._selected()
        for it in items:
            iid = it.data(ROLE_ID)
            base_id = it.data(ROLE_ID + 10)
            self._items_by_id.pop(iid, None)
            if base_id and base_id in self._clones_by_base:
                try:
                    self._clones_by_base[base_id].remove(it)
                except ValueError:
                    pass
            self.grid.takeItem(self.grid.row(it))
        if items:
            self.dirty = True
        self._renumber()

    def _make_clone(self, src_idx: int, pno: int, rot: int, base_id: int, tip: str) -> QListWidgetItem:
        new = QListWidgetItem()
        new_id = next(self.ids)
        new.setData(ROLE_ID, new_id)
        new.setData(ROLE_ID + 10, base_id)
        new.setData(ROLE_SRC, src_idx)
        new.setData(ROLE_PAGE, pno)
        new.setData(ROLE_ROT, rot)
        new.setToolTip(tip)
        new.setTextAlignment(Qt.AlignHCenter)
        self._items_by_id[new_id] = new
        self._clones_by_base.setdefault(base_id, []).append(new)
        self._apply_icon(new)
        return new

    def duplicate(self):
        items = sorted(self._selected(), key=self.grid.row)
        for it in reversed(items):
            row = self.grid.row(it)
            base_id = it.data(ROLE_ID + 10) or it.data(ROLE_ID)
            new = self._make_clone(it.data(ROLE_SRC), it.data(ROLE_PAGE), it.data(ROLE_ROT) or 0, base_id, it.toolTip())
            self.grid.insertItem(row + 1, new)
        if items:
            self.dirty = True
        self._renumber()

    def _shortcut_copy(self):
        if focus_is_text_input():
            return
        self.copy_pages(cut=False)

    def _shortcut_cut(self):
        if focus_is_text_input():
            return
        self.copy_pages(cut=True)

    def _shortcut_paste(self):
        if focus_is_text_input():
            return
        self.paste_pages()

    def copy_pages(self, *, cut: bool = False):
        items = sorted(self._selected(), key=self.grid.row)
        if not items:
            self.status.emit(t("editor.copy_none"))
            return
        self._page_clip = [
            (it.data(ROLE_SRC), it.data(ROLE_PAGE), it.data(ROLE_ROT) or 0,
             it.data(ROLE_ID + 10) or it.data(ROLE_ID), it.toolTip())
            for it in items
        ]
        mime = QMimeData()
        mime.setData(PAGES_MIME, b"1")
        QApplication.clipboard().setMimeData(mime)
        if cut:
            self.delete_selected()
            self.status.emit(t("editor.cut", n=len(self._page_clip)))
        else:
            self.status.emit(t("editor.copied", n=len(self._page_clip)))

    def paste_pages(self):
        mime = QApplication.clipboard().mimeData()
        if mime is None or not mime.hasFormat(PAGES_MIME):
            # Panoda düzenleyici sayfası yok: dış dosya/görsel yapıştır, eski _page_clip'e dönme
            paths, _ = clipboard_paths({".pdf"} | IMAGE_EXTS, allow_image=True)
            if not paths:
                self.status.emit(t("editor.paste_empty"))
                return
            before = self.grid.count()
            self.add_files(paths)
            added = self.grid.count() - before
            if added:
                self.status.emit(t("editor.pasted_external", n=added))
            return
        if not self._page_clip:
            self.status.emit(t("editor.paste_empty"))
            return
        sel = sorted(self._selected(), key=self.grid.row)
        pos = (self.grid.row(sel[-1]) + 1) if sel else self.grid.count()
        for src_idx, pno, rot, base_id, tip in self._page_clip:
            if src_idx >= len(self.sources):
                continue
            new = self._make_clone(src_idx, pno, rot, base_id, tip)
            self.grid.insertItem(pos, new)
            pos += 1
        self.dirty = True
        self._renumber()
        self.status.emit(t("editor.pasted", n=len(self._page_clip)))

    def reverse(self):
        items = [self.grid.takeItem(0) for _ in range(self.grid.count())]
        for it in reversed(items):
            self.grid.addItem(it)
        self.dirty = True
        self._renumber()

    def reset(self, *, ask: bool = True):
        if ask and self.dirty and self.grid.count() and QMessageBox.question(
                self, t("editor.clear"), t("editor.clear_confirm")) != QMessageBox.Yes:
            return
        for l in list(self.loaders):
            l.stop()
            l.wait(1500)
        self.loaders.clear()
        self.grid.clear()
        self.sources.clear()
        self.images.clear()
        self._items_by_id.clear()
        self._clones_by_base.clear()
        self._page_clip.clear()
        self.dirty = False
        self._renumber()

    # ------------------------------------------------------------------ kaydet
    def plan(self) -> list[tuple[str, int, int]]:
        return [(self.sources[self.grid.item(i).data(ROLE_SRC)], self.grid.item(i).data(ROLE_PAGE),
                 self.grid.item(i).data(ROLE_ROT) or 0) for i in range(self.grid.count())]

    def save(self):
        if not self.grid.count() or self.busy():
            return
        first = Path(self.sources[self.grid.item(0).data(ROLE_SRC)])
        folder = first.parent
        if is_temp_path(first):
            docs = Path.home() / "Belgeler"
            if not docs.exists():
                docs = Path.home() / "Documents"
            folder = Path(settings().value("last_dir", str(docs)))
        suggestion = unique_path(folder, f"{first.stem}_düzenlenmiş", ".pdf")
        path, _ = QFileDialog.getSaveFileName(self, t("editor.save_dialog_title"), str(suggestion), "PDF (*.pdf)")
        if not path:
            return
        out = Path(path)
        if out.suffix.lower() != ".pdf":
            out = out.with_suffix(".pdf")
            # Dosya penceresi yalnızca yazılan adı denetledi; uzantı eklenince ayrıca sor
            if out.exists() and _message_box(
                    self, QMessageBox.Question, t("editor.overwrite_title"),
                    t("editor.overwrite_confirm", name=out.name),
                    QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
                return
        self._pending_overwrite = any(Path(s).resolve() == out.resolve() for s in self.sources if Path(s).exists())
        self._pending_count = self.grid.count()
        self._set_editing_enabled(False)
        self.save_btn.setEnabled(False)
        self.save_progress.setRange(0, self._pending_count)
        self.save_progress.setValue(0)
        self.save_progress.setVisible(True)
        self.status.emit(t("editor.saving"))
        self._save_worker = SaveWorker(self.plan(), out, self)
        self._save_worker.progressed.connect(lambda a, b: self.save_progress.setValue(a))
        self._save_worker.done.connect(self._on_saved)
        self._save_worker.finished.connect(self._save_worker.deleteLater)
        self._save_worker.start()

    def _on_saved(self, out_str: str, err: str):
        self._save_worker = None
        self.save_progress.setVisible(False)
        self._set_editing_enabled(True)
        self.save_btn.setEnabled(self.grid.count() > 0)
        if err:
            _message_box(self, QMessageBox.Critical, t("editor.save_failed"), err)
            return
        out = Path(out_str)
        self.dirty = False
        if self._pending_overwrite:
            # Kaynak dosya üzerine yazıldıysa eski sayfa indekslerini temizleyip yeniden yükle
            self.reset(ask=False)
            self.add_files([out])
            self.dirty = False
        self.produced.emit(EDITOR.title, [out])
        self.status.emit(t("editor.saved_status", path=out))
        box = QMessageBox(self)
        box.setWindowTitle(t("editor.saved_title"))
        box.setTextFormat(Qt.PlainText)
        box.setText(t("editor.saved_text", n=self._pending_count, path=out))
        open_btn = box.addButton(t("editor.open_folder"), QMessageBox.ActionRole)
        box.addButton(QMessageBox.Ok)
        box.exec()
        if box.clickedButton() is open_btn:
            open_folder(out.parent)


def framed(img: QImage | None, rot: int) -> QPixmap:
    """Sayfa küçük resmini sabit kare tuvale, gölgeli çerçeveyle yerleştirir."""
    from PySide6.QtGui import QColor, QPainter
    side = THUMB + 12
    canvas = QPixmap(side, side)
    canvas.fill(Qt.transparent)
    p = QPainter(canvas)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    if img is None:
        w, h = int(THUMB * 0.77), THUMB
        x, y = (side - w) // 2, (side - h) // 2
        p.fillRect(x + 3, y + 3, w, h, QColor(0, 0, 0, 40))
        p.fillRect(x, y, w, h, QColor(245, 245, 245))
    else:
        pm = QPixmap.fromImage(img)
        if rot:
            pm = pm.transformed(QTransform().rotate(rot), Qt.SmoothTransformation)
        pm = pm.scaled(THUMB, THUMB, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        x, y = (side - pm.width()) // 2, (side - pm.height()) // 2
        p.fillRect(x + 3, y + 3, pm.width(), pm.height(), QColor(0, 0, 0, 55))
        p.drawPixmap(x, y, pm)
        p.setPen(QColor(150, 150, 150))
        p.drawRect(x, y, pm.width() - 1, pm.height() - 1)
    p.end()
    return canvas


def build_pdf(plan: list[tuple[str, int, int]], out: Path, on_progress=None) -> Path:
    """plan: (kaynak yol, sayfa no, ek döndürme) listesi."""
    docs: dict[str, pymupdf.Document] = {}
    result = pymupdf.open()
    total = len(plan)
    try:
        for idx, (path, pno, rot) in enumerate(plan, 1):
            src = docs.get(path) or docs.setdefault(path, open_pdf(path))
            result.insert_pdf(src, from_page=pno, to_page=pno)
            if rot:
                page = result[-1]
                page.set_rotation((page.rotation + rot) % 360)
            if on_progress is not None:
                on_progress(idx, total)
        save_pdf(result, out)
    finally:
        result.close()
        for d in docs.values():
            d.close()
    return out
