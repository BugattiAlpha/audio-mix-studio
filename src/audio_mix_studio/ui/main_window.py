"""メイン画面（参考画像の配置）と、ファイル操作・書き出し・ショートカット。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QRunnable, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..core.audio_io import SUPPORTED_EXTS
from ..core.exporter import ExportCancelled, NothingToExport, export_project, extension_for, unique_path
from ..core.model import Track
from . import icons, theme
from .analysis_panel import AnalysisPanel
from .controller import PROJECT_EXT, Controller
from .detail_panel import DetailPanel
from .effects_panel import EffectsPanel
from .library_panel import LibraryPanel
from .mixer_panel import MixerPanel
from .output_panel import OutputPanel
from .timeline import TimelinePanel
from .title_bar import TitleBar
from .transport import TransportBar
from .widgets import NeonPanel, Toast

AUDIO_FILTER = "音源ファイル (*.mp3 *.wav *.flac)"
OPEN_FILTER = f"音源・プロジェクト (*.mp3 *.wav *.flac *{PROJECT_EXT});;{AUDIO_FILTER};;プロジェクト (*{PROJECT_EXT})"
EDGE = 6


class _ExportSignals(QObject):
    progress = Signal(int)
    done = Signal(str)
    failed = Signal(str)
    cancelled = Signal()


class _ExportJob(QRunnable):
    def __init__(self, ctrl: Controller, path: Path) -> None:
        super().__init__()
        self.ctrl = ctrl
        self.path = path
        self.cancel = False
        self.failed_names: list[str] = []  # エフェクトを計算できず、代わりの音で書き出したトラック
        self.signals = _ExportSignals()

    def run(self) -> None:
        eng = self.ctrl.engine
        try:
            # エフェクトの計算が終わっていないトラックと、前に失敗したトラックは、ここで計算してから書き出す
            proj = self.ctrl.project
            # 画面側が持つトラックを直接使わず、写しで計算する（計算中に値が変わっても混ざらないように）
            # 写しはトラックの id を保つので、計算結果は画面側のトラックのキャッシュに入る
            for t in [Track.from_dict(x.to_dict()) for x in eng.pending(proj) + eng.failed(proj)]:
                if self.cancel:
                    raise ExportCancelled
                if not eng.compute(t):
                    self.failed_names.append(t.name)
            eng.set_project(self.ctrl.project)
            out = export_project(eng, self.ctrl.project.output, self.path,
                                 progress=lambda v: self.signals.progress.emit(int(v * 100)),
                                 cancel=lambda: self.cancel)
            self.signals.done.emit(str(out))
        except ExportCancelled:
            self.signals.cancelled.emit()
        except NothingToExport as e:
            self.signals.failed.emit(str(e))
        except Exception as e:  # noqa: BLE001
            self.signals.failed.emit(f"書き出しに失敗しました: {e}")


class ProjectTabs(QWidget):
    """「プロジェクト：名前 *」のタブと、閉じる・新規・保存のボタン。"""

    def __init__(self, win: MainWindow) -> None:
        super().__init__()
        self.win = win
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 0, 0, 0)
        lay.setSpacing(6)
        self.tab = QWidget()
        self.tab.setObjectName("ptab")
        self.tab.setStyleSheet("QWidget#ptab{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #13265a,"
                               "stop:1 #0b1838);border:1px solid #2b5fd0;border-bottom:none;"
                               "border-top-left-radius:8px;border-top-right-radius:8px;}")
        tl = QHBoxLayout(self.tab)
        tl.setContentsMargins(14, 6, 6, 6)
        tl.setSpacing(6)
        self.label = QLabel()
        self.label.setFont(theme.font(11.5, bold=True))
        self.label.setToolTip("ダブルクリックで名前を変更")
        self.label.mouseDoubleClickEvent = lambda _e: win.rename_project()  # type: ignore[method-assign]
        self.close_btn = self._btn("x", "プロジェクトを閉じる（新しい空のプロジェクトにする）", 16)
        tl.addWidget(self.label)
        tl.addWidget(self.close_btn)
        lay.addWidget(self.tab)
        self.new_btn = self._btn("plus", "新しいプロジェクト（Ctrl+N）", 18)
        self.new_btn.setFixedSize(36, 32)
        self.new_btn.setStyleSheet("QPushButton{background:#0b1636;border:1px solid #1d4fb3;border-radius:7px;}"
                                   "QPushButton:hover{border-color:#3d8bff;}")
        self.save_btn = self._btn("save", "プロジェクトを保存（Ctrl+S）", 18)
        self.save_btn.setFixedSize(36, 32)
        self.save_btn.setStyleSheet(self.new_btn.styleSheet())
        self.open_btn = self._btn("open", "プロジェクトを開く（Ctrl+Shift+O）", 18)
        self.open_btn.setFixedSize(36, 32)
        self.open_btn.setStyleSheet(self.new_btn.styleSheet())
        lay.addWidget(self.new_btn)
        lay.addWidget(self.save_btn)
        lay.addWidget(self.open_btn)
        lay.addStretch(1)
        self.close_btn.clicked.connect(win.new_project)
        self.new_btn.clicked.connect(win.new_project)
        self.save_btn.clicked.connect(win.save_project)
        self.open_btn.clicked.connect(win.open_project_dialog)

    @staticmethod
    def _btn(name: str, tip: str, size: int) -> QPushButton:
        b = QPushButton()
        b.setProperty("kind", "icon")
        b.setIcon(icons.icon(name, "#cfe0ff", size))
        b.setIconSize(QSize(size, size))
        b.setToolTip(tip)
        return b

    def sync(self, text: str) -> None:
        self.label.setText(f"プロジェクト：{text}")


class MainWindow(QWidget):
    def __init__(self, ctrl: Controller | None = None) -> None:
        super().__init__()
        self.ctrl = ctrl or Controller(self)
        self.setWindowTitle("Audio Mix Studio Pro")
        self.setWindowIcon(icons.app_icon())
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.setObjectName("root")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setMinimumSize(1280, 820)
        self._export_job: _ExportJob | None = None
        self._pending_export: Path | None = None  # エフェクト計算の終了を待っている書き出し先
        c = self.ctrl

        root = QVBoxLayout(self)
        root.setContentsMargins(EDGE + 4, EDGE, EDGE + 4, EDGE + 4)
        root.setSpacing(6)
        self.title = TitleBar(self)
        root.addWidget(self.title)

        main = QHBoxLayout()
        main.setSpacing(8)
        left = QVBoxLayout()
        left.setSpacing(8)
        self.library = LibraryPanel(c)
        self.effects = EffectsPanel(c)
        left.addWidget(self.library, 5)
        left.addWidget(self.effects, 4)
        lw = QWidget()
        lw.setLayout(left)
        lw.setFixedWidth(290)
        left.setContentsMargins(0, 0, 0, 0)
        main.addWidget(lw)

        center = QVBoxLayout()
        center.setSpacing(0)
        self.tabs = ProjectTabs(self)
        center.addWidget(self.tabs)
        self.tl_panel = NeonPanel(radius=8)
        self.tl_panel.body.setContentsMargins(6, 6, 6, 6)
        self.timeline = TimelinePanel(c)
        self.tl_panel.body.addWidget(self.timeline)
        center.addWidget(self.tl_panel, 1)
        center.addSpacing(8)
        self.transport = TransportBar(c, self.timeline)
        center.addWidget(self.transport)
        main.addLayout(center, 1)

        self.detail = DetailPanel(c)
        self.detail.setFixedWidth(300)
        main.addWidget(self.detail)
        root.addLayout(main, 1)

        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self.mixer = MixerPanel(c)
        self.analysis = AnalysisPanel(c)
        self.output = OutputPanel(c)
        bottom.addWidget(self.mixer, 47)
        bottom.addWidget(self.analysis, 29)
        bottom.addWidget(self.output, 24)
        bw = QWidget()
        bw.setLayout(bottom)
        bottom.setContentsMargins(0, 0, 0, 0)
        bw.setFixedHeight(300)
        root.addWidget(bw)

        self.toast = Toast(self)

        # 配線
        t = self.title
        t.open.clicked.connect(self.open_files_dialog)
        t.add.clicked.connect(self.add_clicked)
        t.delete.clicked.connect(self.delete_clicked)
        t.undo.clicked.connect(c.undo)
        t.redo.clicked.connect(c.redo)
        self.output.exportRequested.connect(self.export_to_folder)
        c.historyChanged.connect(self.sync_history)
        c.projectChanged.connect(self.sync_history)
        c.message.connect(self.toast.show_message)
        c.loadFailed.connect(self.show_load_errors)

        for seq, fn in (
            ("Space", self.transport.toggle_play), ("Ctrl+Z", c.undo), ("Ctrl+Y", c.redo),
            ("Ctrl+Shift+Z", c.redo), ("Ctrl+O", self.open_files_dialog), ("Ctrl+Shift+O", self.open_project_dialog),
            ("Ctrl+S", self.save_project), ("Ctrl+Shift+S", lambda: self.save_project(as_new=True)),
            ("Ctrl+N", self.new_project), ("Delete", self.delete_clicked), ("Ctrl+E", self.export_to_folder),
            ("Home", lambda: (c.player.seek(0), self.transport.refresh())),
            ("Ctrl++", lambda: self.timeline.zoom(1.5)), ("Ctrl+=", lambda: self.timeline.zoom(1.5)),
            ("Ctrl+-", lambda: self.timeline.zoom(1 / 1.5)), ("Ctrl+0", self.timeline.fit_all),
        ):
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.ShortcutContext.WindowShortcut)
            sc.activated.connect(fn)

        self.timer = QTimer(self)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        c.engine.collect_levels = True
        self.sync_history()

    # ---- 定期更新 ----
    def tick(self) -> None:
        pl = self.ctrl.player
        if pl.take_finished():
            self.transport.refresh()
        if pl.playing and not pl.auditioning:
            self.timeline.follow_playhead()
        self.timeline.ruler.update()
        self.timeline.canvas.update()
        self.transport.refresh()
        self.mixer.tick()
        self.analysis.tick()
        self.library.tick()

    def sync_history(self) -> None:
        c = self.ctrl
        self.title.undo.setEnabled(c.history.can_undo())
        self.title.redo.setEnabled(c.history.can_redo())
        self.title.delete.setEnabled(c.selected() is not None)
        self.tabs.sync(c.display_name())
        self.setWindowTitle(f"{c.display_name()} - Audio Mix Studio Pro")

    # ---- ファイル ----
    def open_files_dialog(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "ファイルを開く", self._last_dir(), OPEN_FILTER)
        self.open_paths(files)

    def open_paths(self, files: list[str], add_tracks: bool = True) -> None:
        """開く・ドロップされたファイルを振り分ける。add_tracks=False はライブラリにだけ読み込む（ライブラリへのドロップ）。"""
        projects = [f for f in files if f.lower().endswith(PROJECT_EXT)]
        audio = [f for f in files if Path(f).suffix.lower() in SUPPORTED_EXTS]
        others = [f for f in files if f not in projects and f not in audio]
        if others:
            self.toast.show_message("対応していないファイルは読み込みませんでした: "
                                    + "、".join(Path(f).name for f in others[:3]), "error")
        if projects and not self.open_project(projects[0]):
            return  # 保存確認で取り消した・開けなかった
        if audio:
            self.ctrl.load_files(audio, add_tracks=add_tracks)

    def open_project_dialog(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, "プロジェクトを開く", self._last_dir(), f"プロジェクト (*{PROJECT_EXT})")
        if f:
            self.open_project(f)

    def open_project(self, path: str) -> bool:
        """プロジェクトを開く。保存確認で取り消したか、開けなかったら False。"""
        if not self.confirm_discard():
            return False
        try:
            self.ctrl.open_project(path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "開けませんでした", f"プロジェクトを開けませんでした。\n{e}")
            return False
        return True

    def _last_dir(self) -> str:
        if self.ctrl.project_path:
            return str(Path(self.ctrl.project_path).parent)
        return str(Path.home() / "Music")

    def add_clicked(self) -> None:
        path = self.library.selected_path()
        if path:
            self.ctrl.add_track_from_source(path)
        else:
            files, _ = QFileDialog.getOpenFileNames(self, "音源を追加", self._last_dir(), AUDIO_FILTER)
            if files:
                self.ctrl.load_files(files, add_tracks=True)

    def delete_clicked(self) -> None:
        # 選んでいるクリップを消す（トラックに 1 つしか無ければトラックごと消す）
        self.ctrl.remove_selected()

    def show_load_errors(self, errs: list) -> None:
        text = "\n".join(f"・{Path(p).name}: {msg}" for p, msg in errs[:10])
        if len(errs) > 10:
            text += f"\n…ほか {len(errs) - 10} 件"
        QMessageBox.warning(self, "読み込めなかったファイル", text)

    def rename_project(self) -> None:
        name, ok = QInputDialog.getText(self, "プロジェクト名", "名前：", text=self.ctrl.project.name)
        if ok and name.strip():
            self.ctrl.edit(lambda p: setattr(p, "name", name.strip()))

    def save_project(self, as_new: bool = False) -> bool:
        c = self.ctrl
        path = c.project_path
        if as_new or not path:
            default = str(Path(self._last_dir()) / f"{c.project.name}{PROJECT_EXT}")
            path, _ = QFileDialog.getSaveFileName(self, "プロジェクトを保存", default, f"プロジェクト (*{PROJECT_EXT})")
            if not path:
                return False
        try:
            c.save_project(path)
        except OSError as e:
            QMessageBox.warning(self, "保存できませんでした", str(e))
            return False
        return True

    def confirm_discard(self) -> bool:
        if not self.ctrl.dirty:
            return True
        r = QMessageBox.question(
            self, "未保存の変更", "プロジェクトに保存していない変更があります。保存しますか？",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel)
        if r == QMessageBox.StandardButton.Save:
            return self.save_project()
        return r == QMessageBox.StandardButton.Discard

    def new_project(self) -> None:
        if self.confirm_discard():
            self.ctrl.new_project()

    # ---- 書き出し ----
    def export_to_folder(self) -> None:
        o = self.ctrl.project.output
        if not o.folder:
            self.toast.show_message("出力フォルダを指定してください", "error")
            return
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.start_export(unique_path(o.folder, f"{self.ctrl.project.name}_{stamp}", extension_for(o)))

    def _retry_export(self) -> None:
        """エフェクト計算の終了を待って書き出しを始める。待つ間にウィンドウを閉じたら取りやめる。"""
        path = self._pending_export
        if path is None or not self.isVisible():
            self._pending_export = None
            return
        if self.ctrl.processing:
            QTimer.singleShot(300, self._retry_export)
            return
        self._pending_export = None
        self.start_export(path)

    def start_export(self, path: Path) -> None:
        c = self.ctrl
        if not c.project.tracks:
            self.toast.show_message("書き出すトラックがありません", "error")
            return
        if self._export_job is not None:
            return
        if c.processing:  # 裏のエフェクト計算と同じトラックを二重に計算しないよう、終わるのを待つ
            if self._pending_export is None:
                self.toast.show_message("エフェクトの計算が終わってから書き出します…", "info")
                QTimer.singleShot(300, self._retry_export)
            self._pending_export = path  # 待っている書き出しは 1 つだけ（あとから頼んだものを使う）
            return
        self._pending_export = None
        c.player.pause()
        dlg = QProgressDialog("書き出しています…", "中止", 0, 100, self)
        dlg.setWindowTitle("書き出し")
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.setMinimumWidth(380)
        job = _ExportJob(c, path)
        self._export_job = job
        dlg.canceled.connect(lambda: setattr(job, "cancel", True))
        job.signals.progress.connect(dlg.setValue)

        def finish() -> None:
            self._export_job = None
            dlg.reset()
            dlg.close()
            c.engine.set_project(c.project)

        def done(out: str) -> None:
            finish()
            if job.failed_names:
                QMessageBox.warning(self, "書き出し完了（一部エフェクトなし）",
                                    f"書き出しました。\n{out}\n\n次のトラックはエフェクトを計算できなかったため、"
                                    "エフェクトなしの音で書き出しました（スピード変更ありのトラックは長さだけ合わせた"
                                    "ため、音程が変わっています）：\n" + "\n".join(job.failed_names))
            else:
                QMessageBox.information(self, "書き出し完了", f"書き出しました。\n{out}")

        def failed(msg: str) -> None:
            finish()
            QMessageBox.warning(self, "書き出しできませんでした", msg)

        def cancelled() -> None:
            finish()
            self.toast.show_message("書き出しを中止しました", "info")

        job.signals.done.connect(done)
        job.signals.failed.connect(failed)
        job.signals.cancelled.connect(cancelled)
        dlg.show()
        c.pool.start(job)

    # ---- ウィンドウ ----
    def handle_drop(self, e) -> None:  # noqa: ANN001
        files = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if files:
            e.acceptProposedAction()
            self.open_paths(files)

    def dragEnterEvent(self, e) -> None:  # noqa: N802
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:  # noqa: N802
        self.handle_drop(e)

    def _edges(self, pos) -> Qt.Edge:  # noqa: ANN001
        edges = Qt.Edge(0)
        if self.isMaximized():
            return edges
        x, y, w, h = pos.x(), pos.y(), self.width(), self.height()
        if x <= EDGE:
            edges |= Qt.Edge.LeftEdge
        if x >= w - EDGE:
            edges |= Qt.Edge.RightEdge
        if y <= EDGE:
            edges |= Qt.Edge.TopEdge
        if y >= h - EDGE:
            edges |= Qt.Edge.BottomEdge
        return edges

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        ed = self._edges(e.position().toPoint())
        L, R, T, B = Qt.Edge.LeftEdge, Qt.Edge.RightEdge, Qt.Edge.TopEdge, Qt.Edge.BottomEdge  # noqa: N806
        if ed in (L | T, R | B):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif ed in (R | T, L | B):
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        elif ed & (L | R):
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        elif ed & (T | B):
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        else:
            self.unsetCursor()

    def mousePressEvent(self, e) -> None:  # noqa: N802
        ed = self._edges(e.position().toPoint())
        if ed and e.button() == Qt.MouseButton.LeftButton and self.windowHandle():
            self.windowHandle().startSystemResize(ed)

    def changeEvent(self, e) -> None:  # noqa: N802
        if e.type() == QEvent.Type.WindowStateChange:
            self.title.sync_max()
        super().changeEvent(e)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        if self.toast.isVisible():
            self.toast.move((self.width() - self.toast.width()) // 2, 118)

    def closeEvent(self, e: QCloseEvent) -> None:  # noqa: N802
        if not self.confirm_discard():
            e.ignore()
            return
        self.timer.stop()
        self.ctrl.player.close()
        self.ctrl.pool.waitForDone(3000)
        e.accept()
