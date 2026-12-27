"""Bir araç tanımından (ToolSpec) otomatik oluşturulan çalışma sayfası."""
from __future__ import annotations

import html
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QGroupBox, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QProgressBar, QPushButton, QScrollArea, QSizePolicy,
                               QSplitter, QToolButton, QVBoxLayout, QWidget)

from ..core import deps
from ..core.i18n import t
from .clipboard import copy_paths_to_clipboard, focus_is_text_input
from .common import FileList, OptionsForm, OutputSelector, Worker, open_folder, small_button
from .icons import tool_icon
from .preview import PreviewDialog, PreviewPanel
from .specs import GROUP_COLORS, ToolSpec

OVERLAY_TOOLS = ("crop", "watermark", "pagenum", "sign", "rotate")  # ayarları önizlemede canlı gösterilenler


def primary_button_style(color: str) -> str:
    """Ana eylem düğmesi (çalıştır / kaydet) stili; üzerine gelince ve basınca hafifçe koyulaşır."""
    base = QColor(color)
    return (f"QPushButton{{background:{color};color:white;font-weight:bold;"
            f"border-radius:10px;padding:8px 24px;border:none;}}"
            f"QPushButton:hover{{background:{base.darker(110).name()};}}"
            f"QPushButton:pressed{{background:{base.darker(122).name()};}}"
            f"QPushButton:disabled{{background:palette(mid);color:palette(window);}}")


def header(spec: ToolSpec,*, fav_button: QToolButton | None = None) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 8)
    icon = QLabel()
    icon.setPixmap(tool_icon(spec.id, GROUP_COLORS[spec.group], 44).pixmap(44, 44))
    lay.addWidget(icon)
    col = QVBoxLayout()
    title = QLabel(spec.title)
    f = title.font()
    f.setPointSizeF(f.pointSizeF() * 1.6)
    f.setBold(True)
    title.setFont(f)
    s = QLabel(spec.subtitle)
    s.setWordWrap(True)
    s.setStyleSheet("color: palette(placeholder-text);")
    col.addWidget(title)
    col.addWidget(s)
    lay.addLayout(col, 1)
    if fav_button is not None:
        lay.addWidget(fav_button, 0, Qt.AlignTop)
    return w


class ToolPage(QWidget):
    status = Signal(str)
    produced = Signal(str, list)          # tool_title, [Path, ...]
    favorite_toggled = Signal(str, bool)  # tool_id, is_favorite

    def __init__(self, spec: ToolSpec, *, is_favorite: bool = False, parent=None):
        super().__init__(parent)
        self.spec = spec
        self.worker: Worker | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        self.fav_btn = QToolButton()
        self.fav_btn.setCheckable(True)
        self.fav_btn.setAutoRaise(True)
        self.fav_btn.setCursor(Qt.PointingHandCursor)
        self.fav_btn.setChecked(is_favorite)
        self._sync_fav_icon(is_favorite)
        self.fav_btn.toggled.connect(self._on_fav_toggled)
        root.addWidget(header(spec, fav_button=self.fav_btn))

        self.missing = QLabel()
        self.missing.setWordWrap(True)
        self.missing.setTextFormat(Qt.RichText)
        self.missing.setStyleSheet("QLabel{background:#fff4e5;color:#7a4b00;border:1px solid #f0c27a;"
                                   "border-radius:6px;padding:8px;}")
        self.missing.setTextInteractionFlags(Qt.TextSelectableByMouse)
        root.addWidget(self.missing)
        self._check_deps()

        body = QHBoxLayout()
        root.addLayout(body, 1)

        # --- sol: dosyalar
        left = QVBoxLayout()
        self.files = FileList(spec.accepts, spec.reorderable)
        self.files.changed.connect(self._files_changed)
        self.files.rejected.connect(self._rejected)
        self.preview = PreviewPanel()
        self._preview_path: Path | None = None
        self._preview_is_result = False
        self._overlay_timer: QTimer | None = None
        self.files.selection_changed.connect(self._on_selection_changed)
        self.files.itemClicked.connect(lambda it: self._show_file(Path(it.data(Qt.UserRole))))
        self.files.preview_requested.connect(self._open_preview)
        self.preview.open_full.connect(self._open_full_preview)
        splitter = QSplitter(Qt.Vertical)
        splitter.addWidget(self.files)
        splitter.addWidget(self.preview)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        left.addWidget(splitter, 1)
        bar = QHBoxLayout()
        bar.addWidget(small_button(t("files.add"), t("files.add_tip"), self.files.browse, "list-add"))
        bar.addWidget(small_button(t("files.paste"), t("files.paste_tip"), self.paste_clipboard, "edit-paste"))
        bar.addWidget(small_button(t("files.preview"), t("files.preview_tip"), self._preview_selected,
                                   "view-preview"))
        bar.addWidget(small_button(t("files.remove"), t("files.remove_tip"), self.files.remove_selected,
                                   "list-remove"))
        bar.addWidget(small_button(t("files.clear"), t("files.clear_tip"), self.files.clear_all,
                                   "edit-clear-all"))
        if spec.reorderable:
            bar.addWidget(small_button("↑", t("files.move_up"), lambda: self.files.move_selected(-1)))
            bar.addWidget(small_button("↓", t("files.move_down"), lambda: self.files.move_selected(1)))
            bar.addWidget(small_button(t("files.sort"), t("files.sort_tip"), self.files.sort_by_name))
        bar.addStretch()
        self.count_label = QLabel()
        bar.addWidget(self.count_label)
        left.addLayout(bar)
        if spec.reorderable:
            hint = QLabel(f"<small>{t('files.drag_hint')}</small>")
            hint.setStyleSheet("color: palette(placeholder-text);")
            left.addWidget(hint)
        body.addLayout(left, 1)

        # --- sağ: ayarlar
        right_box = QWidget()
        right = QVBoxLayout(right_box)
        right.setContentsMargins(0, 0, 0, 0)
        self.form = None
        if spec.options:
            g = QGroupBox(t("output.settings"))
            gl = QVBoxLayout(g)
            self.form = OptionsForm(spec.options)
            gl.addWidget(self.form)
            right.addWidget(g)
        og = QGroupBox(t("output.location"))
        ol = QVBoxLayout(og)
        self.output = OutputSelector()
        ol.addWidget(self.output)
        right.addWidget(og)
        right.addStretch()
        scroll = QScrollArea()
        scroll.setWidget(right_box)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        # Sınırlı genişlik: pencere büyüyünce fazla alan dosya listesi ve önizlemeye gider
        scroll.setMinimumWidth(340)
        scroll.setMaximumWidth(440)
        scroll.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body.addWidget(scroll, 0)

        # --- alt: çalıştır / ilerleme
        run_row = QHBoxLayout()
        self.progress = QProgressBar()
        self.progress.setTextVisible(True)
        self.progress.setVisible(False)
        self.progress_msg = QLabel()
        self.progress_msg.setTextFormat(Qt.PlainText)
        self.progress_msg.setStyleSheet("color: palette(placeholder-text);")
        self.cancel_btn = QPushButton(t("toolpage.cancel"))
        self.cancel_btn.setVisible(False)
        self.cancel_btn.clicked.connect(self.cancel)
        self.run_btn = QPushButton(f"  {spec.title.split(' (')[0]}  ")
        self.run_btn.setDefault(True)
        self.run_btn.setMinimumHeight(38)
        self.run_btn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.run_btn.setStyleSheet(primary_button_style(GROUP_COLORS[spec.group]))
        self.run_btn.clicked.connect(self.start)
        pcol = QVBoxLayout()
        pcol.addWidget(self.progress)
        pcol.addWidget(self.progress_msg)
        run_row.addLayout(pcol, 1)
        run_row.addWidget(self.cancel_btn)
        run_row.addWidget(self.run_btn)
        root.addLayout(run_row)

        # --- sonuçlar
        self.results = QListWidget()
        self.results.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.results.setMaximumHeight(150)
        self.results.setVisible(False)
        self.results.itemClicked.connect(self._show_result)
        self.results.itemDoubleClicked.connect(self._open_result)
        root.addWidget(self.results)
        res_bar = QHBoxLayout()
        self.copy_res_btn = QPushButton(t("toolpage.copy"))
        self.copy_res_btn.setToolTip(t("toolpage.copy_tip"))
        self.copy_res_btn.clicked.connect(self._copy_results)
        self.copy_res_btn.setVisible(False)
        self.open_dir_btn = QPushButton(t("toolpage.open_folder"))
        self.open_dir_btn.setIcon(self.style().standardIcon(self.style().StandardPixmap.SP_DirOpenIcon))
        self.open_dir_btn.clicked.connect(self._open_dir)
        self.open_dir_btn.setVisible(False)
        res_bar.addStretch()
        res_bar.addWidget(self.copy_res_btn)
        res_bar.addWidget(self.open_dir_btn)
        root.addLayout(res_bar)
        self._last_outputs: list[Path] = []

        QShortcut(QKeySequence("Ctrl+O"), self, activated=self.files.browse)
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.start)
        QShortcut(QKeySequence("Escape"), self, activated=self.cancel)
        QShortcut(QKeySequence.Paste, self, activated=self._shortcut_paste)
        QShortcut(QKeySequence.Copy, self, activated=self._shortcut_copy)
        QShortcut(QKeySequence.Cut, self, activated=self._shortcut_cut)
        if self.form and spec.id in OVERLAY_TOOLS:
            self._overlay_timer = QTimer(self)
            self._overlay_timer.setSingleShot(True)
            self._overlay_timer.setInterval(120)
            self._overlay_timer.timeout.connect(self._update_overlay)
            self.form.changed.connect(self._overlay_timer.start)
        self._files_changed()
        self._update_overlay()

    # ------------------------------------------------------------------ önizleme
    def _opts(self) -> dict:
        return self.form.values() if self.form else {}

    def _update_overlay(self):
        if self._overlay_timer is None:
            return
        if self._preview_is_result:
            self.preview.set_overlay(None, {})  # çıktıda ayarlar zaten uygulanmış durumda
        else:
            self.preview.set_overlay(self.spec.id, self._opts())

    def _set_preview(self, path: Path, *, is_result: bool):
        self._preview_path = path
        was_result, self._preview_is_result = self._preview_is_result, is_result
        if was_result != is_result:
            self._update_overlay()
        self.preview.set_file(path)

    def _show_file(self, path: Path):
        # Aynı dosya için yinelenen sinyaller önizlemeyi ilk sayfaya döndürmesin
        if self._preview_is_result or path != self._preview_path:
            self._set_preview(path, is_result=False)

    def _on_selection_changed(self, path: Path | None):
        # None: liste boşaldıysa veya seçim yoksa ardından gelen 'changed' durumu düzeltir
        if path is not None:
            self._show_file(path)

    def _active_file(self) -> Path | None:
        """Geçerli (seçiliyse) dosya, yoksa ilk seçili, o da yoksa listedeki ilk dosya."""
        current = self.files.currentItem()
        selected = self.files.selectedItems()
        if selected and (current is None or not current.isSelected()):
            current = selected[0]
        if current is None:
            current = self.files.item(0)
        return Path(current.data(Qt.UserRole)) if current is not None else None

    def _sync_preview(self, files: list[Path]):
        if not files:
            self._preview_path = None
            self._preview_is_result = False
            self.preview.clear()
        elif self._preview_path not in files:
            self._show_file(self._active_file())
        if self._overlay_timer is not None:
            self._overlay_timer.start()

    def _preview_selected(self):
        path = self._active_file()
        if path is None:
            self.status.emit(t("toolpage.preview_none"))
            return
        self._open_preview(path)

    def _open_preview(self, path: Path):
        PreviewDialog(path, tool_id=self.spec.id, opts=self._opts(), parent=self).exec()

    def _open_full_preview(self, path: Path, page: int):
        if self._preview_is_result:
            PreviewDialog(path, page=page, parent=self).exec()
        else:
            PreviewDialog(path, page=page, tool_id=self.spec.id, opts=self._opts(), parent=self).exec()

    def stop_loaders(self):
        self.files.stop_loaders()

    def set_favorite(self, is_fav: bool):
        self.fav_btn.blockSignals(True)
        self.fav_btn.setChecked(is_fav)
        self._sync_fav_icon(is_fav)
        self.fav_btn.blockSignals(False)

    def _sync_fav_icon(self, is_fav: bool):
        self.fav_btn.setText(t("toolpage.favorite_on") if is_fav else t("toolpage.favorite_off"))
        self.fav_btn.setToolTip(t("toolpage.favorite_remove_tip") if is_fav else t("toolpage.favorite_add_tip"))

    def _on_fav_toggled(self, checked: bool):
        self._sync_fav_icon(checked)
        self.favorite_toggled.emit(self.spec.id, checked)

    def paste_clipboard(self):
        added, msg = self.files.paste_from_clipboard()
        self.status.emit(msg)

    def _shortcut_paste(self):
        if focus_is_text_input():
            return
        self.paste_clipboard()

    def _shortcut_copy(self):
        if focus_is_text_input():
            return
        if self.results.hasFocus() and self._last_outputs:
            self._copy_results(cut=False)
            return
        n = self.files.copy_selected(cut=False)
        if n:
            self.status.emit(t("files.copied", n=n))
        elif self._last_outputs:
            self._copy_results(cut=False)

    def _shortcut_cut(self):
        if focus_is_text_input():
            return
        if self.results.hasFocus() and self._last_outputs:
            self._copy_results(cut=True)
            return
        n = self.files.copy_selected(cut=True)
        if n:
            self.status.emit(t("files.cut", n=n))

    def _copy_results(self, _checked: bool = False, *, cut: bool = False):
        chosen = self.results.selectedItems()
        if chosen:
            targets = [Path(it.data(Qt.UserRole)) for it in chosen if it.data(Qt.UserRole)]
            if not targets:
                self.status.emit(t("toolpage.copy_none"))
                return
        else:
            targets = self._last_outputs
        if copy_paths_to_clipboard(targets, cut=cut):
            key = "toolpage.results_cut" if cut else "toolpage.results_copied"
            self.status.emit(t(key, n=len(targets)))

    # ------------------------------------------------------------------
    def _check_deps(self):
        missing = [d for d in deps.status() if d.key in self.spec.needs and not d.available]
        if missing:
            rows = "<br>".join("• " + t("toolpage.missing_item", name=html.escape(str(d.label)),
                                        purpose=html.escape(str(d.purpose)), package=html.escape(str(d.package)))
                               for d in missing)
            self.missing.setText(f"{t('toolpage.missing_header')}<br>{rows}"
                                 f"<br><small>{t('toolpage.missing_hint')}</small>")
            self.missing.setVisible(True)
        else:
            self.missing.setVisible(False)

    def add_files(self, paths: list[Path]):
        self.files.add_paths(paths)

    def _files_changed(self):
        files = self.files.paths()
        n = len(files)
        self.count_label.setText(t("files.count", n=n) if n else "")
        if self.form:
            self.form.refresh_choices(files)
            if self.spec.prefill:
                vals = self.spec.prefill(files)
                if vals:
                    self.form.set_values(vals)
        self._sync_preview(files)
        self.run_btn.setEnabled(n >= self.spec.min_files and self.worker is None)

    def _rejected(self, paths):
        names = ", ".join(p.name for p in paths[:3]) + ("…" if len(paths) > 3 else "")
        self.status.emit(t("files.rejected", name=names))

    # ------------------------------------------------------------------
    def start(self):
        if self.worker is not None or not self.run_btn.isEnabled():
            return
        files = self.files.paths()
        missing = [f for f in files if not f.exists()]
        if missing:
            self._show_results([], [t("toolpage.file_not_found", path=m) for m in missing], False)
            return
        opts = self.form.values() if self.form else {}
        spec = self.spec
        resolve = self.output.make_resolver()  # widget değerleri UI iş parçacığında okunur

        def job(ctx):
            from ..core.errors import Cancelled, ToolError
            outputs, errors = [], []
            if spec.mode == "all":
                try:
                    outputs = spec.run_all(files, resolve(files[0]), opts, ctx)
                except Cancelled:
                    return outputs, errors, True
                return outputs, errors, False
            n = len(files)
            for i, f in enumerate(files):
                try:
                    ctx.check()
                    sub = ctx.sub(i / n, (i + 1) / n)
                    sub.progress(0, f"{f.name}" + (f"  ({i + 1}/{n})" if n > 1 else ""))
                    outputs += spec.run_each(f, resolve(f), opts, sub)
                except Cancelled:
                    return outputs, errors, True
                except Exception as e:
                    msg = str(e) if isinstance(e, ToolError) else f"{type(e).__name__}: {e}"
                    errors.append(f"{f.name}: {msg}" if n > 1 else msg)
            return outputs, errors, False

        self.results.clear()
        self.results.setVisible(False)
        self.copy_res_btn.setVisible(False)
        self.open_dir_btn.setVisible(False)
        self.progress.setVisible(True)
        self.progress.setRange(0, 1000)
        self.progress.setValue(0)
        self._set_progress_msg(t("toolpage.starting"))
        self.cancel_btn.setVisible(True)
        self.run_btn.setEnabled(False)
        self.worker = Worker(job, self)
        self.worker.progressed.connect(self._on_progress)
        self.worker.logged.connect(self._on_log)
        self.worker.finished_job.connect(self._show_results)
        self.worker.finished.connect(self.worker.deleteLater)
        self._logs: list[str] = []
        self.worker.start()

    def cancel(self):
        if self.worker:
            self.worker.cancel()
            self._set_progress_msg(t("toolpage.cancelling"))

    def _set_progress_msg(self, text: str, color: str | None = None):
        """Düz metin gösterir. Renk verilirse metin zengin metindir (çevirilerde <b> var):
        yalnızca sabit çeviriler için; dosya adı gibi dış veriler html.escape ile kaçışlanmalı."""
        if color is None:
            self.progress_msg.setTextFormat(Qt.PlainText)
            self.progress_msg.setText(text)
        else:
            self.progress_msg.setTextFormat(Qt.RichText)
            self.progress_msg.setText(f"<span style='color:{color}'>{text}</span>")

    def _on_progress(self, frac: float, msg: str):
        if frac < 0:
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, 1000)
            self.progress.setValue(int(frac * 1000))
        if msg:
            self._set_progress_msg(msg)

    def _on_log(self, msg: str):
        self._logs.append(msg)

    def _show_results(self, outputs: list, errors: list, cancelled: bool):
        self.worker = None
        self.cancel_btn.setVisible(False)
        self.progress.setVisible(False)
        self.run_btn.setEnabled(len(self.files.paths()) >= self.spec.min_files)
        self.results.clear()
        self._last_outputs = [Path(p) for p in outputs]
        ok_color = "#2e9d5b"
        for line in getattr(self, "_logs", []):
            it = QListWidgetItem("ℹ  " + line)
            self.results.addItem(it)
        for e in errors:
            it = QListWidgetItem("✖  " + e)
            it.setForeground(Qt.red)
            self.results.addItem(it)
        shown = self._last_outputs[:200]
        for p in shown:
            it = QListWidgetItem("✔  " + str(p))
            it.setData(Qt.UserRole, str(p))
            it.setToolTip(t("toolpage.result_tip"))
            self.results.addItem(it)
        if len(self._last_outputs) > len(shown):
            self.results.addItem(t("toolpage.more_results", n=len(self._last_outputs) - len(shown)))
        self.results.setVisible(self.results.count() > 0)
        self.copy_res_btn.setVisible(bool(self._last_outputs))
        self.open_dir_btn.setVisible(bool(self._last_outputs))
        if self._last_outputs:
            self.produced.emit(self.spec.title, list(self._last_outputs))
        if cancelled:
            extra = " " + t("toolpage.cancelled_extra", n=len(outputs)) if outputs else ""
            self._set_progress_msg(t("toolpage.cancelled") + extra)
            self.status.emit(t("toolpage.cancelled_status") + extra)
            return
        if errors and not outputs:
            self._set_progress_msg(t("toolpage.failed"), "#d32f2f")
            self.status.emit(t("toolpage.failed_status"))
        elif errors:
            self._set_progress_msg(t("toolpage.partial", n=len(errors)), "#e08a1e")
        elif not outputs:
            self._set_progress_msg(t("toolpage.done_no_files"), ok_color)
            self.status.emit(t("toolpage.done"))
        else:
            self._set_progress_msg(t("toolpage.done_files", n=len(outputs)), ok_color)
            self.status.emit(t("toolpage.done"))

    def _show_result(self, item):
        p = item.data(Qt.UserRole)
        if p:
            self._set_preview(Path(p), is_result=True)

    def _open_result(self, item):
        p = item.data(Qt.UserRole)
        if p:
            PreviewDialog(Path(p), parent=self).exec()

    def _open_dir(self):
        if self._last_outputs:
            open_folder(self._last_outputs[0].parent)

    def busy(self) -> bool:
        return self.worker is not None
