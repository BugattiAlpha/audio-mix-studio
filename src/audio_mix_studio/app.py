"""アプリの起動。"""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from .ui import icons, theme
from .ui.main_window import MainWindow


def build_app(argv: list[str] | None = None) -> QApplication:
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication.instance() or QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("Audio Mix Studio Pro")
    app.setStyle("Fusion")
    app.setFont(theme.font(10))
    app.setStyleSheet(theme.STYLE.replace(":/ams", icons.stylesheet_icon_dir()))
    app.setWindowIcon(icons.app_icon())
    return app


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv if argv is None else argv
    app = build_app(argv)
    win = MainWindow()
    screen = app.primaryScreen().availableGeometry()
    w, h = min(1600, screen.width() - 40), min(1040, screen.height() - 40)
    win.resize(w, h)
    win.move(screen.x() + (screen.width() - w) // 2, screen.y() + (screen.height() - h) // 2)
    win.show()
    files = [a for a in argv[1:] if not a.startswith("-")]
    if files:
        win.open_paths(files)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
