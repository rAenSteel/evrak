"""Ana pencere: kenar çubuğu, araç kartlarıyla ana sayfa, araç sayfaları, sistem durumu."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, QSize, Qt, QThread, Signal
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox,
                               QPushButton, QScrollArea, QSplitter, QStackedWidget, QToolButton, QVBoxLayout,
                               QWidget, QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView)

from .. import APP_NAME, __version__
from ..core import convert, deps, i18n, offline
from ..core.i18n import available_locales, current_language, is_rtl, set_language, t
from . import specs
from .clipboard import cleanup_session_temp, clipboard_paths, copy_paths_to_clipboard, focus_is_text_input
from .common import app_icon, expand_paths, open_folder, settings
from .icons import tool_icon
from .page_editor import PageEditor
from .preview import PreviewDialog, PreviewPanel
from .specs import GROUP_COLORS, ToolSpec, tools_for_files
from .tool_page import ToolPage

ALL: list[ToolSpec] = []
ALL_MAP: dict[str, ToolSpec] = {}


def _sync_specs():
    """Araç listelerini specs modülünün güncel (etkin dildeki) tanımlarıyla eşitler."""
    ALL[:] = [specs.EDITOR] + specs.TOOLS
    ALL_MAP.clear()
    ALL_MAP.update((s.id, s) for s in ALL)


def _rebuild_specs():
    if hasattr(specs, "rebuild_specs"):
        specs.rebuild_specs()
    _sync_specs()


_sync_specs()


def _by_group(group: str) -> list[ToolSpec]:
    return [s for s in ALL if s.group == group]


class LanguageCombo(QComboBox):
    """Kurulu dilleri kendi adlarıyla listeler."""
    language_selected = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        for loc in available_locales():
            self.addItem(loc.name, loc.code)
        self.sync()
        self.currentIndexChanged.connect(self._emit_language)

    def sync(self):
        """Etkin dili sinyal üretmeden seçer."""
        self.blockSignals(True)
        self.setCurrentIndex(self.findData(current_language()))
        self.blockSignals(False)

    def _emit_language(self, index: int):
        code = self.itemData(index)
        if code:
            self.language_selected.emit(code)

    def wheelEvent(self, e):
        e.ignore()  # üzerinden kaydırırken dil yanlışlıkla değişmesin


class Card(QToolButton):
    def __init__(self, spec: ToolSpec, parent=None):
        super().__init__(parent)
        self.spec = spec
        self.setObjectName("toolCard")
        self.setIcon(tool_icon(spec.id, GROUP_COLORS[spec.group], 48))
        self.setIconSize(QSize(40, 40))
        self.setText(f"{spec.title}")
        self.setToolTip(spec.subtitle)
        self.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        self.setFixedSize(150, 104)
        self.setCursor(Qt.PointingHandCursor)
        # Temel görünüm theme.py'de; burada yalnızca gruba özel vurgu rengi.
        self.setStyleSheet(f"QToolButton#toolCard:hover{{border:1px solid {GROUP_COLORS[spec.group]};}}")


class HomePage(QWidget):
    def __init__(self, open_tool, toggle_favorite, favorites: set[str], parent=None):
        super().__init__(parent)
        self.open_tool = open_tool
        self.toggle_favorite = toggle_favorite
        self.setAcceptDrops(True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        outer.addWidget(scroll)
        inner = QWidget()
        scroll.setWidget(inner)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(28, 22, 28, 22)

        top = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title = QLabel(APP_NAME)
        tf = title.font()
        tf.setPointSize(22)
        tf.setBold(True)
        title.setFont(tf)
        sub = QLabel(t("home.subtitle"))
        sub.setStyleSheet("color: palette(placeholder-text);")
        title_box.addWidget(title)
        title_box.addWidget(sub)
        top.addLayout(title_box, 1)
        self.search = QLineEdit()
        self.search.setPlaceholderText(t("home.search_placeholder"))
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(260)
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self._open_first)
        top.addWidget(self.search, 0, Qt.AlignTop)
        lay.addLayout(top)

        drop = QLabel(t("home.drop_banner"))
        drop.setObjectName("dropBanner")
        drop.setAlignment(Qt.AlignCenter)
        drop.setMinimumHeight(54)
        lay.addWidget(drop)

        self.fav_header = QLabel(
            f"<span style='font-size:12pt;font-weight:700;color:#d48806'>{t('home.favorites')}</span>")
        self.fav_header.setContentsMargins(0, 14, 0, 4)
        self.fav_box = QWidget()
        self.fav_grid = FlowGrid(self.fav_box)
        self.fav_cards: list[Card] = []
        lay.addWidget(self.fav_header)
        lay.addWidget(self.fav_box)

        self.cards: list[Card] = []
        self.sections: list[tuple[QLabel, QWidget, list[Card]]] = []
        for gid, gname, color in specs.GROUPS:
            group_specs = _by_group(gid)
            if not group_specs:
                continue
            h = QLabel(f"<span style='font-size:12pt;font-weight:700;color:{color}'>{gname}</span>")
            h.setContentsMargins(0, 14, 0, 4)
            lay.addWidget(h)
            box = QWidget()
            grid = FlowGrid(box)
            cards = []
            for s in group_specs:
                c = self._make_card(s)
                grid.add(c)
                cards.append(c)
                self.cards.append(c)
            lay.addWidget(box)
            self.sections.append((h, box, cards))
        lay.addStretch()
        self.set_favorites(favorites)
        QShortcut(QKeySequence.Paste, self, activated=self._shortcut_paste)

    def _make_card(self, s: ToolSpec) -> Card:
        c = Card(s)
        c.clicked.connect(lambda _=False, sid=s.id: self.open_tool(sid, []))
        c.setContextMenuPolicy(Qt.CustomContextMenu)
        c.customContextMenuRequested.connect(lambda pos, card=c: self._card_menu(card, pos))
        return c

    def _card_menu(self, card: Card, pos):
        sid = card.spec.id
        is_fav = sid in self._favorites
        menu = QMenu(self)
        act = menu.addAction(t("home.favorite_remove" if is_fav else "home.favorite_add"))
        act.triggered.connect(lambda _=False: self.toggle_favorite(sid, not is_fav))
        menu.exec(card.mapToGlobal(pos))

    def set_favorites(self, favs: set[str]):
        self._favorites = set(favs)
        for c in self.fav_cards:
            self.fav_grid.removeWidget(c)
            c.deleteLater()
        self.fav_grid.items.clear()
        self.fav_cards.clear()
        for sid in sorted(self._favorites):
            spec = ALL_MAP.get(sid)
            if spec is None:
                continue
            c = self._make_card(spec)
            self.fav_grid.add(c)
            self.fav_cards.append(c)
        self._filter(self.search.text())

    def _filter(self, text: str):
        query = text.strip().lower()
        fav_vis = False
        for c in self.fav_cards:
            hay = f"{c.spec.title} {c.spec.subtitle} {c.spec.keywords}".lower()
            words = hay.replace("→", " ").replace("/", " ").split()
            vis = not query or all(any(h.startswith(q) for h in words) for q in query.split())
            c.filtered_out = not vis
            c.setVisible(vis)
            fav_vis |= vis
        self.fav_header.setVisible(fav_vis)
        self.fav_box.setVisible(fav_vis)
        if fav_vis:
            self.fav_grid.reflow()
        for h, box, cards in self.sections:
            any_vis = False
            for c in cards:
                hay = f"{c.spec.title} {c.spec.subtitle} {c.spec.keywords}".lower()
                words = hay.replace("→", " ").replace("/", " ").split()
                vis = not query or all(any(h.startswith(q) for h in words) for q in query.split())
                c.filtered_out = not vis
                c.setVisible(vis)
                any_vis |= vis
            h.setVisible(any_vis)
            box.setVisible(any_vis)
            box.layout().reflow()

    def _shortcut_paste(self):
        if focus_is_text_input():
            return
        paths, _ = clipboard_paths(None, allow_image=True)
        if paths:
            self.suggest(paths, self.rect().center())

    def _open_first(self):
        for c in self.cards:
            if not getattr(c, "filtered_out", False):
                self.open_tool(c.spec.id, [])
                return

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [Path(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile()]
        self.suggest(paths, e.position().toPoint())

    def suggest(self, paths: list[Path], pos=None):
        files, _ = expand_paths(paths, None)
        if not files:
            return
        tools = tools_for_files(files)
        if not tools:
            QMessageBox.information(self, APP_NAME, t("home.unsupported"))
            return
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        names = ", ".join(f.name for f in files[:2]) + ("…" if len(files) > 2 else "")
        hdr = menu.addAction(t("home.suggest_header", name=names))
        hdr.setEnabled(False)
        menu.addSeparator()
        for s in tools:
            a = menu.addAction(tool_icon(s.id, GROUP_COLORS[s.group], 32), s.title)
            a.setToolTip(s.subtitle)
            a.triggered.connect(lambda _=False, tid=s.id: self.open_tool(tid, files))
        menu.exec(self.mapToGlobal(pos) if pos is not None else self.cursor().pos())


class FlowGrid(QGridLayout):
    """Pencere genişliğine göre sütun sayısını ayarlayan basit kart ızgarası."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setContentsMargins(0, 0, 0, 0)
        self.setHorizontalSpacing(12)
        self.setVerticalSpacing(12)
        self.items: list[QWidget] = []
        self._cols = 0
        self._max_cols = 0
        self._parent = parent
        parent.installEventFilter(self)  # type: ignore[arg-type]

    def minimumSize(self) -> QSize:
        # Tek sütuna kadar daralabilmeli; yoksa kaydırma alanı mevcut sütun sayısının
        # altına inemez ve pencere küçülünce kartlar yeniden dizilmek yerine kırpılır.
        size = super().minimumSize()
        widest = max((w.minimumWidth() for w in self.items), default=0)
        return QSize(min(size.width(), widest), size.height())

    def add(self, w):
        self.items.append(w)
        self._place(self._cols or 5)

    def _place(self, cols):
        self._cols = cols
        for w in self.items:
            self.removeWidget(w)
        for c in range(max(self._max_cols, cols) + 2):
            self.setColumnStretch(c, 0)
        vis = [w for w in self.items if not getattr(w, "filtered_out", False)]
        for i, w in enumerate(vis):
            self.addWidget(w, i // cols, i % cols, Qt.AlignLeft | Qt.AlignTop)
        self.setColumnStretch(cols, 1)
        self._max_cols = max(self._max_cols, cols)

    def reflow(self):
        self._place(self._cols or 5)

    def eventFilter(self, obj, ev):
        if ev.type() in (QEvent.Resize, QEvent.Show):
            cols = max(1, (self._parent.width() + 12) // 162)
            if cols != self._cols:
                self._place(cols)
        return False


class HistoryPage(QWidget):
    status = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 18, 24, 18)
        title = QLabel()
        tf = title.font()
        tf.setPointSize(16)
        tf.setBold(True)
        title.setFont(tf)
        sub = QLabel()
        sub.setStyleSheet("color: palette(placeholder-text);")
        lay.addWidget(title)
        lay.addWidget(sub)
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.currentItemChanged.connect(self._show_item)
        self.list.itemDoubleClicked.connect(self._open_item)
        self.preview = PreviewPanel()
        self.preview.open_full.connect(self._open_preview)
        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.addWidget(self.list)
        self.splitter.addWidget(self.preview)
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 2)
        lay.addWidget(self.splitter, 1)
        row = QHBoxLayout()
        preview_btn = QPushButton()
        preview_btn.clicked.connect(self._preview_current)
        copy_btn = QPushButton()
        copy_btn.clicked.connect(self._copy_selected)
        open_btn = QPushButton()
        open_btn.clicked.connect(self._open_folder)
        clear_btn = QPushButton()
        clear_btn.clicked.connect(self._clear)
        self._texts = [(title, "history.title"), (sub, "history.subtitle"), (preview_btn, "history.preview"),
                       (copy_btn, "history.copy"), (open_btn, "history.open_folder"), (clear_btn, "history.clear")]
        self._apply_texts()
        row.addWidget(preview_btn)
        row.addWidget(copy_btn)
        row.addWidget(open_btn)
        row.addStretch()
        row.addWidget(clear_btn)
        lay.addLayout(row)
        QShortcut(QKeySequence.Copy, self, activated=self._copy_selected)
        # Yalnızca liste odaktayken: düğmelerde Boşluk tuşu normal çalışmaya devam etsin.
        space = QShortcut(QKeySequence(Qt.Key_Space), self.list)
        space.setContext(Qt.WidgetShortcut)
        space.activated.connect(self._preview_current)

    def _apply_texts(self):
        for widget, key in self._texts:
            widget.setText(t(key))

    def retranslate(self):
        """Metinleri etkin dile çevirir; çıktı listesi olduğu gibi kalır."""
        self._apply_texts()
        old, self.preview = self.preview, PreviewPanel()
        self.preview.open_full.connect(self._open_preview)
        self.splitter.replaceWidget(1, self.preview)
        self.splitter.setStretchFactor(1, 2)
        old.hide()
        old.deleteLater()
        self._show_item(self.list.currentItem())

    def add_outputs(self, tool_title: str, paths: list[Path]):
        for p in reversed(paths):
            it = QListWidgetItem(f"[{tool_title}]  {p.name}\n{p}")
            it.setData(Qt.UserRole, str(p))
            it.setToolTip(str(p))
            self.list.insertItem(0, it)

    def _selected_paths(self) -> list[Path]:
        return [Path(it.data(Qt.UserRole)) for it in self.list.selectedItems() if it.data(Qt.UserRole)]

    def _show_item(self, item, _prev=None):
        p = Path(item.data(Qt.UserRole)) if item is not None else None
        if p is not None and p.exists():
            self.preview.set_file(p)
        else:
            self.preview.clear()

    def _open_item(self, item):
        self._open_preview(Path(item.data(Qt.UserRole)))

    def _open_preview(self, p: Path, page: int = 0):
        if p.exists():
            PreviewDialog(p, page=page, parent=self).exec()
        else:
            self.status.emit(t("history.missing_file"))

    def _preview_current(self):
        item = self.list.currentItem()
        if item is not None:
            self._open_item(item)

    def _clear(self):
        self.list.clear()
        self.preview.clear()

    def _open_folder(self):
        paths = self._selected_paths()
        if paths and paths[0].parent.exists():
            open_folder(paths[0].parent)

    def _copy_selected(self):
        if focus_is_text_input():
            return
        paths = self._selected_paths()
        if paths and copy_paths_to_clipboard(paths, cut=False):
            self.status.emit(t("files.copied", n=len(paths)))


class StatusPage(QWidget):
    language_selected = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 18, 24, 18)
        title = QLabel(t("status.title"))
        tf = title.font()
        tf.setPointSize(16)
        tf.setBold(True)
        title.setFont(tf)
        sub = QLabel(t("status.subtitle"))
        sub.setStyleSheet("color: palette(placeholder-text);")
        sub.setWordWrap(True)

        lang_box = QGroupBox(t("status.language_title"))
        lang_lay = QVBoxLayout(lang_box)
        lang_row = QHBoxLayout()
        lang_row.addWidget(QLabel(t("status.language_label")))
        self.lang_combo = LanguageCombo()
        self.lang_combo.language_selected.connect(self.language_selected)
        lang_row.addWidget(self.lang_combo)
        lang_row.addStretch()
        lang_lay.addLayout(lang_row)
        lang_hint = QLabel(t("status.language_hint"))
        lang_hint.setStyleSheet("color: palette(placeholder-text);")
        lang_hint.setWordWrap(True)
        lang_lay.addWidget(lang_hint)
        lay.addWidget(lang_box)

        lay.addWidget(title)
        lay.addWidget(sub)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(
            ["", t("status.col_component"), t("status.col_purpose"), t("status.col_package")])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        lay.addWidget(self.table, 1)
        self.cmd = QLineEdit()
        self.cmd.setReadOnly(True)
        row = QHBoxLayout()
        row.addWidget(QLabel(t("status.install_hint")))
        row.addWidget(self.cmd, 1)
        copy = QPushButton(t("status.copy"))
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.cmd.text()))
        row.addWidget(copy)
        refresh = QPushButton(t("status.refresh"))
        refresh.clicked.connect(self.refresh)
        row.addWidget(refresh)
        lay.addLayout(row)
        versions = t("status.about", name=APP_NAME, ver=__version__, py=__import__("sys").version.split()[0],
                     qt=__import__("PySide6").__version__)
        about = QLabel(f"<small>{versions}</small>")
        about.setStyleSheet("color: palette(placeholder-text);")
        lay.addWidget(about)
        self.refresh()

    def refresh(self):
        deps.which.cache_clear()
        deps.tesseract_langs.cache_clear()
        items = deps.status()
        self.table.setRowCount(len(items))
        pac, pip = [], []
        for r, d in enumerate(items):
            mark = QTableWidgetItem("✔" if d.available else "✖")
            mark.setForeground(Qt.darkGreen if d.available else Qt.red)
            self.table.setItem(r, 0, mark)
            self.table.setItem(r, 1, QTableWidgetItem(d.label))
            self.table.setItem(r, 2, QTableWidgetItem(d.purpose + (f"  ({d.detail})" if d.detail else "")))
            self.table.setItem(r, 3, QTableWidgetItem(d.package))
            if not d.available:
                (pip if d.package.startswith("pip:") else pac).append(d.package.replace("pip: ", ""))
        parts = []
        if pac:
            parts.append("sudo pacman -S --needed " + " ".join(pac))
        if pip:
            parts.append("./install.sh  (pip: " + ", ".join(pip) + ")")
        self.cmd.setText("  &&  ".join(parts) if parts else t("status.all_installed"))


def _tool_state(page: ToolPage) -> dict:
    """Dil değişince yeniden kurulan araç sayfasına aktarılacak kullanıcı durumu."""
    values = page.form.values() if page.form else {}
    for opt in page.spec.options:
        # Dokunulmamış varsayılan metin (ör. filigran yazısı) yeni dildeki karşılığını alsın.
        if opt.kind == "text" and opt.default and values.get(opt.key) == opt.default:
            del values[opt.key]
    return {"files": page.files.paths(), "row": page.files.currentRow(), "values": values,
            "results": [page.results.item(i).clone() for i in range(page.results.count())],
            "outputs": list(page._last_outputs)}


def _restore_tool_state(page: ToolPage, state: dict):
    if state["files"]:
        page.add_files(state["files"])
        if 0 <= state["row"] < page.files.count():
            page.files.setCurrentRow(state["row"])
    if page.form and state["values"]:
        page.form.set_values(state["values"])
    for it in state["results"]:
        if it.data(Qt.UserRole):
            it.setToolTip(t("toolpage.result_tip"))
        page.results.addItem(it)
    page._last_outputs = state["outputs"]
    page.results.setVisible(bool(state["results"]))
    page.copy_res_btn.setVisible(bool(state["outputs"]))
    page.open_dir_btn.setVisible(bool(state["outputs"]))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        if i18n._active is None:  # giriş noktası dil seçmediyse kayıtlı tercihi uygula
            if i18n.load_saved_language() != i18n.DEFAULT_LANG:
                _rebuild_specs()
        _sync_specs()
        self._apply_direction()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.resize(1180, 780)
        self.pages: dict[str, QWidget] = {}
        self._stale_pages: set[str] = set()  # dil değişirken korunan, metinleri eski dilde kalan sayfalar

        central = QWidget()
        h = QHBoxLayout(central)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.setCentralWidget(central)

        sidebar = QWidget()
        sidebar.setObjectName("evrakSidebar")
        sidebar.setStyleSheet("#evrakSidebar{background:palette(alternate-base);}")
        sidebar.setFixedWidth(232)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(0)
        self.nav = QListWidget()
        self.nav.setObjectName("sidebar")
        self.nav.setFixedWidth(232)
        self.nav.setIconSize(QSize(20, 20))
        self.nav.setFrameShape(QFrame.NoFrame)
        side.addWidget(self.nav, 1)
        lang_row = QHBoxLayout()
        lang_row.setContentsMargins(12, 6, 12, 8)
        self.lang_label = QLabel(f"🌐 {t('nav.language')}")
        self.lang_combo = LanguageCombo()
        self.lang_combo.language_selected.connect(self._change_language)
        lang_row.addWidget(self.lang_label)
        lang_row.addWidget(self.lang_combo, 1)
        side.addLayout(lang_row)
        h.addWidget(sidebar)
        line = QFrame()
        line.setFrameShape(QFrame.VLine)
        line.setFrameShadow(QFrame.Plain)
        line.setStyleSheet("color: palette(mid);")
        h.addWidget(line)
        self.stack = QStackedWidget()
        h.addWidget(self.stack, 1)

        saved_favs = settings().value("favorites", [])
        if isinstance(saved_favs, str):
            saved_favs = [saved_favs] if saved_favs else []
        self._favorites: set[str] = {str(x) for x in (saved_favs or []) if str(x) in ALL_MAP}

        self.home = HomePage(self.open_tool, self._set_favorite, self._favorites)
        self.stack.addWidget(self.home)
        self.pages["home"] = self.home
        self.history_page = HistoryPage()
        self.history_page.status.connect(lambda m: self.statusBar().showMessage(m, 8000))
        self.pages["history"] = self.history_page
        self.stack.addWidget(self.history_page)
        self._fill_nav()
        self.nav.currentItemChanged.connect(self._nav_changed)
        self.nav.setCurrentRow(0)

        if offline.is_active():
            lock_note = t("status.seccomp_active")
        elif offline.child_sandbox_available():
            lock_note = t("status.seccomp_children")
        else:
            lock_note = t("status.seccomp_none")
        self.statusBar().showMessage(t("status.ready", note=lock_note), 8000)
        convert.warm_hw_async()
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self._focus_search)
        QShortcut(QKeySequence("Alt+Home"), self, activated=lambda: self.nav.setCurrentRow(0))
        quit_act = QAction(self)
        quit_act.setShortcut(QKeySequence.Quit)
        quit_act.triggered.connect(self.close)
        self.addAction(quit_act)

        geo = settings().value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)

    # ------------------------------------------------------------------ dil
    @staticmethod
    def _apply_direction():
        QApplication.instance().setLayoutDirection(Qt.RightToLeft if is_rtl() else Qt.LeftToRight)

    def _change_language(self, code: str):
        """Dili kaydeder ve arayüzü canlı çevirir; çalışan iş ve açık düzenleyici sayfaları korunur."""
        # Araç durumu, tanımlar yenilenmeden önce eski varsayılanlarla karşılaştırılmalı.
        states = {k: _tool_state(p) for k, p in self.pages.items()
                  if isinstance(p, ToolPage) and self._replaceable(k)}
        set_language(code, persist=True)
        _rebuild_specs()
        self._apply_direction()

        self.lang_label.setText(f"🌐 {t('nav.language')}")
        self._rebuild_nav()
        self.history_page.retranslate()
        self._stale_pages.clear()
        for key in list(self.pages):
            if key == "history":
                continue
            if self._replaceable(key):
                self._replace_page(key, states.get(key))
            else:
                self._stale_pages.add(key)

        self.lang_combo.sync()
        status_page = self.pages.get("status")
        if status_page is not None:
            status_page.lang_combo.sync()
        if self._stale_pages:
            self.statusBar().showMessage(t("status.language_hint"), 8000)
        else:
            self.statusBar().clearMessage()

    def _replaceable(self, key: str) -> bool:
        """Sayfa, çalışan iş ya da düzenleyicide açık sayfalar kaybolmadan yeniden kurulabilir mi?"""
        page = self.pages[key]
        if getattr(page, "busy", lambda: False)():
            return False
        return not (isinstance(page, PageEditor) and page.grid.count())

    def _replace_page(self, key: str, state: dict | None = None):
        old = self.pages[key]
        was_current = self.stack.currentWidget() is old
        new = self._create_page(key)
        if key == "home":
            new.search.setText(old.search.text())
            self.home = new
        if state is not None:
            _restore_tool_state(new, state)
        self.pages[key] = new
        self._stale_pages.discard(key)
        self.stack.addWidget(new)
        if was_current:
            self.stack.setCurrentWidget(new)
        self.stack.removeWidget(old)
        # Çalışan QThread, sahibi olan sayfayla birlikte yok edilmemeli.
        for owner in (old, getattr(old, "files", None)):
            if hasattr(owner, "stop_loaders"):
                owner.stop_loaders()
        for thread in old.findChildren(QThread):
            thread.wait()
        old.deleteLater()

    def _rebuild_nav(self):
        current = self.nav.currentItem()
        key = current.data(Qt.UserRole) if current is not None else "home"
        self.nav.blockSignals(True)
        self.nav.clear()
        self._fill_nav()
        for i in range(self.nav.count()):
            if self.nav.item(i).data(Qt.UserRole) == key:
                self.nav.setCurrentRow(i)
                break
        self.nav.blockSignals(False)

    # ------------------------------------------------------------------ gezinme
    def _fill_nav(self):
        self._add_nav("home", t("nav.home"), tool_icon("home", "#5c6370", 28))
        for gid, gname, color in specs.GROUPS:
            group_specs = _by_group(gid)
            if not group_specs:
                continue
            hdr = QListWidgetItem(gname.upper())
            hdr.setFlags(Qt.NoItemFlags)
            f = hdr.font()
            f.setPointSizeF(f.pointSizeF() * 0.8)
            f.setBold(True)
            hdr.setFont(f)
            self.nav.addItem(hdr)
            for s in group_specs:
                self._add_nav(s.id, s.title, tool_icon(s.id, color, 28))
        spacer = QListWidgetItem("")
        spacer.setFlags(Qt.NoItemFlags)
        self.nav.addItem(spacer)
        self._add_nav("history", t("nav.history"), tool_icon("history", "#5c6370", 28))
        self._add_nav("status", t("nav.status"), tool_icon("status", "#5c6370", 28))

    def _add_nav(self, key: str, label: str, icon):
        it = QListWidgetItem(icon, label)
        it.setData(Qt.UserRole, key)
        self.nav.addItem(it)

    def _nav_changed(self, cur, _prev):
        if cur is None:
            return
        key = cur.data(Qt.UserRole)
        if key:
            self._show(key)

    def _set_favorite(self, tool_id: str, is_fav: bool):
        if is_fav:
            self._favorites.add(tool_id)
        else:
            self._favorites.discard(tool_id)
        settings().setValue("favorites", sorted(self._favorites))
        self.home.set_favorites(self._favorites)
        page = self.pages.get(tool_id)
        if isinstance(page, ToolPage):
            page.set_favorite(is_fav)

    def _create_page(self, key: str) -> QWidget:
        if key == "home":
            return HomePage(self.open_tool, self._set_favorite, self._favorites)
        if key == "editor":
            w = PageEditor()
            w.produced.connect(self.history_page.add_outputs)
        elif key == "status":
            w = StatusPage()
            w.language_selected.connect(self._change_language)
        else:
            w = ToolPage(specs.TOOL_MAP[key], is_favorite=key in self._favorites)
            w.produced.connect(self.history_page.add_outputs)
            w.favorite_toggled.connect(self._set_favorite)
        if hasattr(w, "status"):
            w.status.connect(lambda m: self.statusBar().showMessage(m, 8000))
        return w

    def _page(self, key: str) -> QWidget:
        if key not in self.pages:
            w = self._create_page(key)
            self.pages[key] = w
            self.stack.addWidget(w)
        return self.pages[key]

    def _show(self, key: str):
        if key in self._stale_pages and self._replaceable(key):
            page = self.pages[key]
            self._replace_page(key, _tool_state(page) if isinstance(page, ToolPage) else None)
        self.stack.setCurrentWidget(self._page(key))

    def open_tool(self, key: str, files: list[Path]):
        if key not in specs.TOOL_MAP and key not in ("editor", "status", "home", "history"):
            self.statusBar().showMessage(t("status.unknown_tool", name=key), 8000)
            return
        for i in range(self.nav.count()):
            if self.nav.item(i).data(Qt.UserRole) == key:
                self.nav.setCurrentRow(i)
                break
        page = self._page(key)
        if files:
            page.add_files(files)

    def _focus_search(self):
        self.nav.setCurrentRow(0)
        self.home.search.setFocus()
        self.home.search.selectAll()

    def closeEvent(self, e):
        busy = [p for p in self.pages.values() if getattr(p, "busy", lambda: False)()]
        editor = self.pages.get("editor")
        if busy and QMessageBox.question(self, APP_NAME, t("close.job_running")) \
                != QMessageBox.Yes:
            e.ignore()
            return
        if editor is not None and editor.dirty and editor.grid.count() and QMessageBox.question(
                self, APP_NAME, t("close.unsaved_editor")) != QMessageBox.Yes:
            e.ignore()
            return
        # Onay pencereleri açıkken iş bitmiş olabilir; yalnızca hâlâ sürenleri bekle.
        busy = [p for p in busy if p.busy()]
        for p in busy:
            if hasattr(p, "cancel"):
                p.cancel()
        for p in busy:
            worker = p._save_worker if p is editor else p.worker
            if worker is not None and not worker.wait(5000):
                # Çalışan QThread yok edilmemeli, geçici dosyalar yazım sürerken silinmemeli.
                self.statusBar().showMessage(t("close.waiting"), 8000)
                e.ignore()
                return
        if busy:
            # Kuyruktaki sonuçlar (ör. kaydetme hatası) temizlikten önce işlensin.
            QApplication.sendPostedEvents()
        for p in self.pages.values():
            # ToolPage'de küçük resim yükleyicileri sayfanın FileList'indedir (p.files).
            for owner in (p, getattr(p, "files", None)):
                if hasattr(owner, "stop_loaders"):
                    owner.stop_loaders()
        cleanup_session_temp()
        settings().setValue("geometry", self.saveGeometry())
        super().closeEvent(e)
