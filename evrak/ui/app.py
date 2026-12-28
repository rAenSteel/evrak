"""Uygulama giriş noktası.

Kullanım:
    evrak                          # ana pencere
    evrak dosya.pdf ...            # dosyalarla ne yapılacağını sorar
    evrak --tool compress a.pdf    # doğrudan araçla açar (Dolphin sağ tık menüsü bunu kullanır)
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="evrak", description="Offline PDF, document, image, and media toolkit")
    parser.add_argument("--tool", help="Open a specific tool directly (e.g. merge, compress, pdf2word)")
    parser.add_argument("--list-tools", action="store_true", help="List available tool IDs")
    parser.add_argument("files", nargs="*")
    args = parser.parse_args(argv)

    # Kayıtlı dil, araç adları yazdırılmadan ve pencere oluşturulmadan önce etkin olmalı.
    from ..core import i18n
    i18n.load_saved_language()
    from . import specs
    specs.rebuild_specs()

    if args.list_tools:
        for spec in [specs.EDITOR] + specs.TOOLS:
            print(f"{spec.id:12} {spec.title}")
        return 0

    # Qt'nin gereksiz uyarılarını sustur
    os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.*=false;kf.*=false")
    os.umask(0o077)

    # Çevrimdışı kilit (seccomp) yalnızca harici araç süreçlerine uygulanır (core/proc.py);
    # arayüz sürecine uygulansaydı buradan açılan tarayıcı / dosya yöneticisi de ağsız kalırdı.
    from ..core.offline import strip_proxy_env
    strip_proxy_env()

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import QApplication

    from .. import APP_NAME
    from .common import app_icon
    from .main_window import MainWindow
    from .theme import apply_theme

    app = QApplication(sys.argv[:1])
    app.setLayoutDirection(Qt.RightToLeft if i18n.is_rtl() else Qt.LeftToRight)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_NAME)
    app.setDesktopFileName("evrak")
    app.setWindowIcon(app_icon())
    apply_theme(app)

    win = MainWindow()
    win.show()

    files = [Path(f).expanduser().resolve() for f in args.files]
    files = [f for f in files if f.exists()]
    if args.tool:
        QTimer.singleShot(0, lambda: win.open_tool(args.tool, files))
    elif files:
        QTimer.singleShot(150, lambda: win.home.suggest(files, win.home.rect().center()))
    return app.exec()
