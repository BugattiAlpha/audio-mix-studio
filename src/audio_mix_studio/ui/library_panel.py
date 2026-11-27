"""音源ライブラリ（読み込んだ音源の一覧・検索・試聴）。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..core.audio_io import SUPPORTED_EXTS
from ..core.model import TRACK_COLORS
from ..core.timefmt import format_time
from . import icons, theme
from .controller import Controller
from .widgets import NeonPanel


def short_duration(sec: float) -> str:
    m, s = divmod(sec, 60)
    return f"{int(m):02d}:{s:04.1f}"


class LibraryItem(QFrame):
    playClicked = Signal(str)

    def __init__(self, path: str, name: str, meta: str, color: str) -> None:
        super().__init__()
        self.path = path
        self.color = QColor(color)
        self.selected = False
        self.playing = False
        self.setFixedHeight(58)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 6, 10, 6)
        lay.setSpacing(10)
        self.icon = QLabel()
        self.icon.setPixmap(icons.pixmap("music", color, 30))
        self.icon.setFixedWidth(32)
        lay.addWidget(self.icon)
        col = QVBoxLayout()
        col.setSpacing(0)
        self.name = QLabel(name)
        self.name.setFont(theme.font(10.5))
        self.name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.meta = QLabel(meta)
        self.meta.setFont(theme.font(9.5, family=theme.NUM_FONT))
        self.meta.setStyleSheet(f"color: {theme.TEXT2};")
        col.addWidget(self.name)
        col.addWidget(self.meta)
        lay.addLayout(col, 1)
        self.play = QPushButton()
        self.play.setProperty("kind", "icon")
        self.play.setFixedSize(32, 32)
        self.play.setIconSize(QSize(30, 30))
        self.play.setToolTip("試聴")
        self.play.clicked.connect(lambda: self.playClicked.emit(self.path))
        lay.addWidget(self.play)
        self.setToolTip(path)
        self._refresh_play()

    def set_color(self, color: str) -> None:
        if QColor(color) == self.color:
            return
        self.color = QColor(color)
        self.icon.setPixmap(icons.pixmap("music", color, 30))
        self.update()

    def set_state(self, selected: bool, playing: bool) -> None:
        self.selected, self.playing = selected, playing
        self._refresh_play()
        self.update()

    def _refresh_play(self) -> None:
        self.play.setVisible(self.selected or self.playing)
        self.play.setIcon(icons.icon("stop" if self.playing else "play", "#1d6dff", 16))
        self.play.setStyleSheet("QPushButton{background:#ffffff;border-radius:16px;border:none;}"
                                "QPushButton:hover{background:#dce9ff;}")

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if self.selected:
            g = QLinearGradient(r.topLeft(), r.topRight())
            g.setColorAt(0, QColor(30, 110, 255, 230))
            g.setColorAt(1, QColor(20, 70, 200, 200))
            p.setBrush(g)
            p.setPen(QPen(QColor("#6fb0ff"), 1.2))
        else:
            p.setBrush(QColor(12, 24, 56, 220))
            p.setPen(QPen(QColor(28, 56, 120), 1))
        p.drawRoundedRect(r, 7, 7)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.color)
        p.drawRoundedRect(QRectF(r.left(), r.top() + 2, 4, r.height() - 4), 2, 2)


class _DropOverlay(QWidget):
    """ドロップできることを示す点線の枠。パネルの子の上に重ねて描き、マウスの操作は通す。"""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(theme.ACCENT), 2, Qt.PenStyle.DashLine))
        p.setBrush(QColor(47, 139, 255, 40))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(6, 6, -6, -6), 8, 8)


class LibraryPanel(NeonPanel):
    def __init__(self, ctrl: Controller, parent: QWidget | None = None) -> None:
        super().__init__("音源ライブラリ", "music", parent)
        self.ctrl = ctrl
        self.search = QLineEdit()
        self.search.setPlaceholderText("ファイル名で検索...")
        self.search.addAction(icons.icon("search", theme.TEXT2, 16), QLineEdit.ActionPosition.LeadingPosition)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.refresh)
        self.body.addWidget(self.search)
        self.list = QListWidget()
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.list.currentItemChanged.connect(lambda *_: self._update_states())
        self.list.itemDoubleClicked.connect(lambda it: ctrl.add_track_from_source(it.data(Qt.ItemDataRole.UserRole)))
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        self.list.setToolTip("ダブルクリックでトラックに追加")
        self.body.addWidget(self.list, 1)
        # 空のときの案内は一覧の上に重ねる（一覧の下に並べると、そのぶん下のエフェクト枠が押し縮められて見切れるため）
        self.empty = QLabel("音源がありません\nここへドラッグ＆ドロップするか\n「ファイルを開く」で読み込みます")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)
        self.empty.setProperty("role", "muted")
        self.empty.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        over = QVBoxLayout(self.list.viewport())
        over.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)  # 一覧が低くても表示領域を押し広げない
        over.setContentsMargins(8, 8, 8, 8)
        over.addWidget(self.empty, 0, Qt.AlignmentFlag.AlignCenter)
        self.list.setMinimumHeight(40)
        # ファイルをここへドロップすると、トラックには足さずライブラリにだけ読み込む
        self.setAcceptDrops(True)
        self.search.setAcceptDrops(False)  # 検索欄がファイルの道筋を文字として受け取らないように
        self._drop_hover = False
        self._overlay = _DropOverlay(self)  # 子の上に重ねて描く（一覧の下に描くと隠れて見えない）
        self._items: dict[str, LibraryItem] = {}
        self._playing_path: str | None = None
        ctrl.sourcesChanged.connect(self.refresh)
        ctrl.projectChanged.connect(self._recolor)
        self.refresh()

    # ---- ドラッグ＆ドロップ ----
    @staticmethod
    def _local_files(e) -> list[str]:  # noqa: ANN001
        md = e.mimeData()
        if not md.hasUrls():
            return []
        return [u.toLocalFile() for u in md.urls() if u.isLocalFile()]

    def dragEnterEvent(self, e) -> None:  # noqa: N802
        if self._local_files(e):
            e.acceptProposedAction()
            self._set_drop_hover(True)

    def dragMoveEvent(self, e) -> None:  # noqa: N802
        if self._local_files(e):
            e.acceptProposedAction()

    def dragLeaveEvent(self, _e) -> None:  # noqa: N802
        self._set_drop_hover(False)

    def dropEvent(self, e) -> None:  # noqa: N802
        self._set_drop_hover(False)
        files = self._local_files(e)
        if not files:
            return
        e.acceptProposedAction()
        audio = [f for f in files if Path(f).suffix.lower() in SUPPORTED_EXTS]
        others = [f for f in files if f not in audio]
        if others:  # プロジェクトを含め、音源以外はここでは開かない（今のプロジェクトを閉じてしまわないように）
            self.ctrl.message.emit("音源ライブラリには音源（MP3・WAV・FLAC）だけをドロップできます: "
                                   + "、".join(Path(f).name for f in others[:3]), "error")
        if not audio:
            return
        loaded = [f for f in audio if str(Path(f)) in self.ctrl.sources]
        if len(loaded) == len(audio):
            self.ctrl.message.emit("ドロップした音源は、すでにライブラリにあります", "info")
            self.select_path(str(Path(loaded[0])))
            return
        self.ctrl.load_files(audio, add_tracks=False)

    def select_path(self, path: str) -> None:
        for i in range(self.list.count()):
            it = self.list.item(i)
            if it.data(Qt.ItemDataRole.UserRole) == path:
                self.list.setCurrentItem(it)
                self.list.scrollToItem(it)
                return

    def _set_drop_hover(self, on: bool) -> None:
        if self._drop_hover != on:
            self._drop_hover = on
            self._overlay.setGeometry(self.rect())
            self._overlay.raise_()
            self._overlay.setVisible(on)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._overlay.setGeometry(self.rect())

    def selected_path(self) -> str | None:
        it = self.list.currentItem()
        return it.data(Qt.ItemDataRole.UserRole) if it else None

    def _color_for(self, path: str, index: int) -> str:
        for t in self.ctrl.project.tracks:
            if t.source_path == path:
                return t.color
        return TRACK_COLORS[index % len(TRACK_COLORS)]

    def refresh(self) -> None:
        keep = self.selected_path()
        q = self.search.text().strip().lower()
        self.list.blockSignals(True)
        self.list.clear()
        self._items.clear()
        for i, (path, e) in enumerate(self.ctrl.sources.items()):
            if q and q not in e.info.name.lower():
                continue
            meta = f"{short_duration(e.info.duration)}    {e.info.fmt}"
            w = LibraryItem(path, e.info.name, meta, self._color_for(path, i))
            w.setToolTip(f"{path}\n長さ {format_time(e.info.duration)}・{e.info.samplerate} Hz・{e.info.channels}ch")
            w.playClicked.connect(self._toggle_audition)
            it = QListWidgetItem()
            it.setData(Qt.ItemDataRole.UserRole, path)
            it.setSizeHint(QSize(10, 62))
            self.list.addItem(it)
            self.list.setItemWidget(it, w)
            self._items[path] = w
            if path == keep:
                self.list.setCurrentItem(it)
        if self.list.currentItem() is None and self.list.count():
            self.list.setCurrentRow(0)
        self.list.blockSignals(False)
        self.empty.setVisible(not self.ctrl.sources)
        self._update_states()

    def _recolor(self) -> None:
        """トラックの追加・削除で変わる色だけを合わせる（一覧は作り直さない）。"""
        for i, path in enumerate(self.ctrl.sources):
            w = self._items.get(path)
            if w is not None:
                w.set_color(self._color_for(path, i))

    def _update_states(self) -> None:
        cur = self.selected_path()
        playing = self._playing_path if self.ctrl.player.auditioning else None
        for path, w in self._items.items():
            w.set_state(path == cur, path == playing)

    def _toggle_audition(self, path: str) -> None:
        pl = self.ctrl.player
        if pl.auditioning and self._playing_path == path:
            pl.stop_audition()
            self._playing_path = None
        else:
            audio = self.ctrl.engine.source(path)
            if audio is None:
                return
            try:
                pl.audition(audio)
            except Exception as e:  # noqa: BLE001
                self.ctrl.message.emit(str(e), "error")
                return
            self._playing_path = path
        self._update_states()

    def tick(self) -> None:
        """再生状態の表示を合わせる（メイン画面のタイマーから呼ぶ）。"""
        if self._playing_path and not self.ctrl.player.auditioning:
            self._playing_path = None
            self._update_states()

    def _menu(self, pos) -> None:  # noqa: ANN001
        it = self.list.itemAt(pos)
        if it is None:
            return
        path = it.data(Qt.ItemDataRole.UserRole)
        m = QMenu(self)
        add = m.addAction(icons.icon("plus"), "トラックに追加")
        rm = m.addAction(icons.icon("trash"), "ライブラリから外す（使っているトラックも削除）")
        a = m.exec(self.list.viewport().mapToGlobal(pos))
        if a is add:
            self.ctrl.add_track_from_source(path)
        elif a is rm:
            if self._playing_path == path:
                self.ctrl.player.stop_audition()
            self.ctrl.remove_source(path)
