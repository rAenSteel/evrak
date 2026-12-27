"""Apple esintili sade, modern, göz yormayan açık/koyu tema (Calm Frosted Minimalism)."""
from __future__ import annotations

import tempfile
from pathlib import Path
from string import Template

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPalette, QPen, QPixmap, QPolygonF

# QSS'te rgba() alfası 0-255 tamsayı yazılır (20 ≈ 0.08, 56 ≈ 0.22): her Qt 6 sürümünde aynı yorumlanır.
# "mid" ve "highlight" opaktır; bileşenlerin kendi stilleri bunları palette(...) ile kullanır.
LIGHT = {
    "canvas": "#F4F6FA", "sidebar": "#EBEEF5", "card": "#FFFFFF", "border": "rgba(15, 23, 42, 20)",
    "border_strong": "rgba(15, 23, 42, 40)", "ink": "#111827", "muted": "#64748B", "disabled": "#A3AEBD",
    "accent": "#3B82F6", "accent_hover": "#2563EB", "on_accent": "#FFFFFF", "hover": "#F1F5F9",
    "pressed": "#E2E8F0", "selection": "#DBEAFE", "tint": "#F5F9FF", "alternate": "#F8FAFC",
    "side_hover": "rgba(15, 23, 42, 12)", "banner": "rgba(255, 255, 255, 150)",
    "scroll": "rgba(100, 116, 139, 90)", "scroll_hover": "rgba(100, 116, 139, 160)",
    "mid": "#CBD3DF", "highlight": "#DBEAFE",
}
DARK = {
    "canvas": "#13161C", "sidebar": "#181C24", "card": "#1D222C", "border": "rgba(255, 255, 255, 20)",
    "border_strong": "rgba(255, 255, 255, 40)", "ink": "#F1F5F9", "muted": "#94A3B8", "disabled": "#5B6676",
    "accent": "#60A5FA", "accent_hover": "#3B82F6", "on_accent": "#0F172A", "hover": "#242A36",
    "pressed": "#2C3442", "selection": "rgba(96, 165, 250, 56)", "tint": "#212938", "alternate": "#20252F",
    "side_hover": "rgba(255, 255, 255, 14)", "banner": "rgba(255, 255, 255, 8)",
    "scroll": "rgba(148, 163, 184, 80)", "scroll_hover": "rgba(148, 163, 184, 150)",
    "mid": "#3A4250", "highlight": "#2C3F59",
}

_QSS = Template("""
/* ---- yüzeyler ---- */
QWidget { color: $ink; }
QWidget:disabled { color: $disabled; }
QMainWindow, QDialog { background-color: $canvas; }
QScrollArea { background-color: $canvas; border: none; }
QToolTip { background-color: $card; color: $ink; border: 1px solid $mid; padding: 5px 8px; }

/* ---- düğmeler ---- */
QPushButton {
    background-color: $card; border: 1px solid $border_strong; border-radius: 9px; padding: 7px 14px;
}
QPushButton:hover { background-color: $hover; border-color: $accent; }
QPushButton:pressed, QPushButton:checked { background-color: $pressed; }
QPushButton:focus { border-color: $accent; }
QPushButton:default { background-color: $accent; border-color: $accent; color: $on_accent; }
QPushButton:default:hover { background-color: $accent_hover; border-color: $accent_hover; }
QPushButton:disabled { background-color: $hover; border-color: $border; color: $disabled; }

QToolButton {
    background-color: transparent; border: 1px solid transparent; border-radius: 9px; padding: 5px 9px;
}
QToolButton:hover { background-color: $hover; border-color: $border; }
QToolButton:pressed, QToolButton:checked { background-color: $selection; }
QToolButton:focus { border-color: $accent; }
QToolButton:disabled { background-color: transparent; border-color: transparent; color: $disabled; }
QLineEdit QToolButton, QLineEdit QToolButton:hover {
    background-color: transparent; border: none; padding: 0;
}

/* ---- ana sayfa ---- */
QToolButton#toolCard {
    background-color: $card; border: 1px solid $border; border-radius: 14px; padding: 10px 8px; font-weight: 600;
}
QToolButton#toolCard:hover, QToolButton#toolCard:focus { background-color: $tint; border-color: $accent; }
QToolButton#toolCard:pressed { background-color: $selection; }
QLabel#dropBanner {
    background-color: $banner; border: 1px dashed $border_strong; border-radius: 14px;
    color: $muted; padding: 10px 16px;
}

/* ---- gruplar ---- */
QGroupBox {
    background-color: $card; border: 1px solid $border; border-radius: 12px;
    margin-top: 24px; padding: 10px 8px 8px 8px; font-weight: 600;
}
QGroupBox::title {
    subcontrol-origin: margin; subcontrol-position: top left; left: 4px; padding: 0 2px 6px 2px; color: $muted;
}

/* ---- girişler: odakta kenarlık 2px, dolgu 1px azalır; içerik kaymaz ---- */
QLineEdit, QComboBox, QSpinBox {
    background-color: $card; border: 1px solid $border_strong; border-radius: 9px; padding: 6px 10px;
    selection-background-color: $highlight; selection-color: $ink;
}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover { border-color: $muted; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus { border: 2px solid $accent; padding: 5px 9px; }
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {
    background-color: $hover; border-color: $border; color: $disabled;
}
QPlainTextEdit {
    background-color: $card; border: 1px solid $border_strong; border-radius: 9px; padding: 6px;
    selection-background-color: $highlight; selection-color: $ink;
}
QPlainTextEdit:focus { border: 2px solid $accent; padding: 5px; }
QSpinBox QLineEdit, QSpinBox QLineEdit:focus, QComboBox QLineEdit, QComboBox QLineEdit:focus {
    background-color: transparent; border: none; padding: 0;
}
QComboBox QAbstractItemView {
    background-color: $card; border: 1px solid $mid; padding: 4px; outline: 0;
    selection-background-color: $highlight; selection-color: $ink;
}

/* ---- listeler ve tablolar: ::item rengi verilmez, yoksa setForeground() ezilir ---- */
QListWidget, QTableWidget {
    background-color: $card; alternate-background-color: $alternate; border: 1px solid $border;
    border-radius: 12px; outline: 0; selection-background-color: $highlight; selection-color: $ink;
}
QListWidget { padding: 4px; }
QListWidget::item { border-radius: 8px; padding: 4px; }
QListWidget::item:hover { background-color: $hover; }
QListWidget::item:selected { background-color: $selection; }
QTableWidget { gridline-color: $border; }
QTableWidget::item { padding: 5px 8px; }
QTableWidget::item:selected { background-color: $selection; }
QHeaderView { background-color: transparent; border: none; }
QHeaderView::section {
    background-color: transparent; border: none; border-bottom: 1px solid $border;
    color: $muted; font-weight: 600; padding: 7px 8px;
}
QTableCornerButton::section { background-color: transparent; border: none; }

/* ---- kenar çubuğu ---- */
QWidget#evrakSidebar { background-color: $sidebar; }
QListWidget#sidebar, QWidget#evrakSidebar QListWidget {
    background-color: $sidebar; border: none; border-radius: 0; padding: 8px 0;
}
QListWidget#sidebar::item, QWidget#evrakSidebar QListWidget::item {
    border: none; border-left: 3px solid transparent; border-radius: 9px; margin: 1px 8px; padding: 7px 8px;
}
QListWidget#sidebar::item:hover, QWidget#evrakSidebar QListWidget::item:hover { background-color: $side_hover; }
QListWidget#sidebar::item:selected, QWidget#evrakSidebar QListWidget::item:selected {
    background-color: $selection; border-left-color: $accent; color: $ink;
}
QListWidget#sidebar::item:disabled, QWidget#evrakSidebar QListWidget::item:disabled {
    background-color: transparent; color: $muted;
}

/* ---- ilerleme, kaydırma, ayırıcı ---- */
QProgressBar {
    background-color: $pressed; border: none; border-radius: 4px; min-height: 8px; max-height: 8px;
    color: transparent;
}
QProgressBar::chunk { background-color: $accent; border-radius: 4px; }
QScrollBar { background-color: transparent; border: none; margin: 0; }
QScrollBar:vertical { width: 8px; }
QScrollBar:horizontal { height: 8px; }
QScrollBar::handle { background-color: $scroll; border-radius: 4px; }
QScrollBar::handle:hover, QScrollBar::handle:pressed { background-color: $scroll_hover; }
QScrollBar::handle:vertical { min-height: 32px; }
QScrollBar::handle:horizontal { min-width: 32px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; border: none; background: none; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }
QSplitter::handle { background-color: $border; }
QSplitter::handle:horizontal { width: 1px; margin: 0 5px; }
QSplitter::handle:vertical { height: 1px; margin: 5px 0; }
QSplitter::handle:hover { background-color: $accent; }

/* ---- durum çubuğu ve menüler ---- */
QStatusBar { background-color: $sidebar; border-top: 1px solid $border; color: $muted; }
QStatusBar::item { border: none; }
QMenu { background-color: $card; border: 1px solid $mid; border-radius: 10px; padding: 6px; }
QMenu::item { background-color: transparent; border-radius: 7px; padding: 7px 24px 7px 12px; }
QMenu::item:selected { background-color: $selection; }
QMenu::item:disabled { background-color: transparent; color: $muted; }
QMenu::icon { padding-left: 8px; }
QMenu::separator { height: 1px; background-color: $border; margin: 5px 8px; }
""")

# Kenarlığı stillenen kutularda Qt kendi oklarını çizmez; bu bölüm yalnızca ok görselleri varsa eklenir.
_ARROW_QSS = Template("""
QComboBox::drop-down {
    subcontrol-origin: padding; subcontrol-position: center right; width: 22px; border: none;
}
QComboBox::down-arrow { image: url("$down"); width: 12px; height: 12px; }
QSpinBox { padding-right: 24px; }
QSpinBox:focus { padding-right: 23px; }
QSpinBox::up-button, QSpinBox::down-button {
    subcontrol-origin: border; width: 22px; border: none; background-color: transparent;
}
QSpinBox::up-button { subcontrol-position: top right; margin-top: 2px; }
QSpinBox::down-button { subcontrol-position: bottom right; margin-bottom: 2px; }
QSpinBox::up-arrow { image: url("$up"); width: 12px; height: 12px; }
QSpinBox::down-arrow { image: url("$down"); width: 12px; height: 12px; }
""")

_asset_dir: tempfile.TemporaryDirectory | None = None  # süreç bitince kendiliğinden silinir


def is_dark_mode(app) -> bool:
    """Sistem koyu temayı mı tercih ediyor? Bilinmiyorsa pencere renginin parlaklığına bakar."""
    if app is None:
        return False
    try:
        scheme = app.styleHints().colorScheme()
        if scheme == Qt.ColorScheme.Dark:
            return True
        if scheme == Qt.ColorScheme.Light:
            return False
    except AttributeError:  # Qt < 6.5
        pass
    return app.palette().color(QPalette.Window).lightness() < 128


def _build_palette(c: dict[str, str]) -> QPalette:
    p = QPalette()
    roles = {
        QPalette.Window: "canvas", QPalette.WindowText: "ink", QPalette.Base: "card",
        QPalette.AlternateBase: "sidebar", QPalette.Text: "ink", QPalette.Button: "card",
        QPalette.ButtonText: "ink", QPalette.ToolTipBase: "card", QPalette.ToolTipText: "ink",
        QPalette.PlaceholderText: "muted", QPalette.Highlight: "highlight", QPalette.HighlightedText: "ink",
        QPalette.Link: "accent", QPalette.LinkVisited: "accent", QPalette.Mid: "mid",
    }
    if hasattr(QPalette, "Accent"):  # Qt 6.6+
        roles[QPalette.Accent] = "accent"
    for role, name in roles.items():
        p.setColor(role, QColor(c[name]))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText, QPalette.HighlightedText):
        p.setColor(QPalette.Disabled, role, QColor(c["disabled"]))
    return p


def _arrow(folder: Path, color: str, *, up: bool) -> str:
    """12px ok görselini (ve @2x eşini) üretir; QSS url() için yolunu döndürür."""
    stem = f"{'up' if up else 'down'}-{color.lstrip('#')}"
    points = [QPointF(3, 7.5), QPointF(6, 4.5), QPointF(9, 7.5)] if up else \
        [QPointF(3, 4.5), QPointF(6, 7.5), QPointF(9, 4.5)]
    for scale, suffix in ((1, ""), (2, "@2x")):
        pm = QPixmap(12 * scale, 12 * scale)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(scale, scale)
        p.setPen(QPen(QColor(color), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline(QPolygonF(points))
        p.end()
        if not pm.save(str(folder / f"{stem}{suffix}.png"), "PNG"):
            raise OSError(stem)
    return (folder / f"{stem}.png").as_posix()


def _arrow_qss(color: str) -> str:
    global _asset_dir
    try:
        if _asset_dir is None:
            _asset_dir = tempfile.TemporaryDirectory(prefix="evrak-theme-")
        folder = Path(_asset_dir.name)
        return _ARROW_QSS.substitute(up=_arrow(folder, color, up=True), down=_arrow(folder, color, up=False))
    except OSError:  # geçici klasöre yazılamıyor: kutular oksuz da çalışır
        return ""


def apply_theme(app) -> None:
    """Fusion tabanı üzerine açık/koyu paleti ve stil sayfasını uygular."""
    colors = DARK if is_dark_mode(app) else LIGHT
    app.setStyle("Fusion")  # masaüstü stilleri (ör. Breeze) QSS ile tutarsız karışır
    app.setPalette(_build_palette(colors))
    app.setStyleSheet(_QSS.substitute(colors) + _arrow_qss(colors["muted"]))
