"""自前のタイトルバー（ロゴ・題名・ツールバー・書き出し・ウィンドウ操作）。"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, QSize, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import icons, theme


class Logo(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.pm = icons.logo_pixmap()
        self.setFixedSize(84, 84)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawPixmap(QRectF(self.rect()).toRect(), self.pm)


def tool_button(text: str, icon_name: str, tip: str) -> QPushButton:
    b = QPushButton(f" {text}")
    b.setProperty("kind", "tool")
    b.setIcon(icons.icon(icon_name, "#5fb0ff", 24))
    b.setIconSize(QSize(24, 24))
    b.setMinimumHeight(48)
    b.setToolTip(tip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


class TitleBar(QWidget):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setFixedHeight(100)
        self._press: QPoint | None = None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 4, 4, 0)
        lay.setSpacing(12)
        lay.addWidget(Logo())
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addStretch(1)
        t = QLabel("Audio Mix Studio Pro")
        t.setFont(theme.font(23, bold=True, family=theme.NUM_FONT))
        t.setStyleSheet("color:#ffffff;")
        s = QLabel("カット・フェード・ミックスで、理想の音を作る")
        s.setFont(theme.font(11))
        s.setStyleSheet(f"color:{theme.TEXT};")
        col.addWidget(t)
        col.addWidget(s)
        col.addStretch(1)
        lay.addLayout(col)
        lay.addSpacing(40)
        self.open = tool_button("ファイルを開く", "open", "音源（MP3・WAV・FLAC）かプロジェクト（.amsproj）を開く（Ctrl+O）")
        self.add = tool_button("追加", "plus", "ライブラリで選んだ音源をトラックに追加（未選択ならファイルを選ぶ）")
        self.delete = tool_button("削除", "trash", "選択中のクリップを削除。クリップが 1 つだけのトラックはトラックごと削除（Delete）")
        self.undo = tool_button("元に戻す", "undo", "元に戻す（Ctrl+Z）")
        self.redo = tool_button("やり直す", "redo", "やり直す（Ctrl+Y）")
        for b in (self.open, self.add, self.delete, self.undo, self.redo):
            lay.addWidget(b)
        lay.addStretch(1)
        right = QVBoxLayout()
        right.setSpacing(2)
        win = QHBoxLayout()
        win.setSpacing(2)
        win.addStretch(1)
        self.min_btn = self._win_button("minimize", "最小化", "win")
        self.max_btn = self._win_button("maximize", "最大化", "win")
        self.close_btn = self._win_button("close", "閉じる", "winclose")
        for b in (self.min_btn, self.max_btn, self.close_btn):
            win.addWidget(b)
        right.addLayout(win)
        # 書き出しは右下の「書き出し開始」だけにする（ユーザー指示 2026-11-27）
        right.addStretch(1)
        lay.addLayout(right)
        w = parent
        self.min_btn.clicked.connect(w.showMinimized)
        self.max_btn.clicked.connect(self.toggle_max)
        self.close_btn.clicked.connect(w.close)

    @staticmethod
    def _win_button(name: str, tip: str, kind: str) -> QPushButton:
        b = QPushButton()
        b.setProperty("kind", kind)
        b.setIcon(icons.icon(name, "#dfe8ff", 20))
        b.setIconSize(QSize(20, 20))
        b.setFixedSize(40, 30)
        b.setToolTip(tip)
        return b

    def toggle_max(self) -> None:
        w = self.window()
        if w.isMaximized():
            w.showNormal()
        else:
            w.showMaximized()
        self.sync_max()

    def sync_max(self) -> None:
        maxed = self.window().isMaximized()
        self.max_btn.setIcon(icons.icon("restore" if maxed else "maximize", "#dfe8ff", 20))
        self.max_btn.setToolTip("元のサイズに戻す" if maxed else "最大化")

    # タイトルバーのドラッグでウィンドウを動かす
    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            h = self.window().windowHandle()
            if h is not None:
                h.startSystemMove()

    def mouseDoubleClickEvent(self, _e) -> None:  # noqa: N802
        self.toggle_max()
