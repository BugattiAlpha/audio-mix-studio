"""波形・分析情報（選択トラックの全体波形、スペクトラム、レベルメーター）。"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QLineF, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QPushButton, QStackedWidget, QWidget

from ..core.analysis import SILENCE_DB, spectrum_bands, to_db
from ..core.audio_io import ENGINE_SR
from ..core.timefmt import format_time
from . import theme
from .controller import Controller
from .widgets import NeonPanel, amp_to_frac

TAB_STYLE = (
    "QPushButton{background:#0a1430;border:1px solid #1f3f86;padding:6px 14px;"
    f"color:{theme.TEXT2};"
    "border-top-left-radius:6px;border-top-right-radius:6px;}"
    "QPushButton:checked{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #1f5fe0,stop:1 #143f9e);"
    "color:white;border-color:#4c8dff;}"
    "QPushButton:hover:!checked{border-color:#3d8bff;}"
)


def frame_bg(p: QPainter, r: QRectF) -> None:
    p.setPen(QPen(QColor(30, 64, 140), 1))
    p.setBrush(QColor(4, 10, 28))
    p.drawRect(r)


class OverviewWave(QWidget):
    """選択トラックの元音源全体の波形。カット範囲を明るく、再生位置を黄色の線で示す。"""

    def __init__(self, ctrl: Controller) -> None:
        super().__init__()
        self.ctrl = ctrl
        self.setMinimumHeight(110)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("クリックでその位置へ移動（カット範囲の中だけ）")

    def _geom(self) -> QRectF:
        return QRectF(self.rect()).adjusted(1, 1, -1, -14)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self._geom()
        frame_bg(p, r)
        t = self.ctrl.selected()
        e = self.ctrl.source(t.source_path) if t else None
        if t is None or e is None:
            p.setPen(QColor(theme.TEXT2))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, "トラックを選ぶと波形を表示します")
            return
        n = int(r.width())
        nb = len(e.peaks_max)
        edges = np.linspace(0, nb, n + 1).astype(np.int64)
        idx = np.minimum(edges, nb - 1)
        mx = np.maximum.reduceat(e.peaks_max, idx)[:-1]
        mn = np.minimum.reduceat(e.peaks_min, idx)[:-1]
        mid = r.center().y()
        half = r.height() / 2 * 0.92
        dur = t.source_duration
        # どのクリップでも使っている部分を明るく描く（分割したトラックでは複数の区間になる）
        spans = [(r.left() + c.cut_in / dur * r.width(), r.left() + c.cut_out / dur * r.width()) for c in t.clips]
        bright, dim = QColor(t.color).lighter(120), QColor(t.color)
        dim.setAlpha(70)
        lines_in, lines_out = [], []
        for k in range(n):
            x = r.left() + k + 0.5
            ln = QLineF(x, mid - min(1, mx[k] * 1.3) * half, x, mid - max(-1, mn[k] * 1.3) * half)
            (lines_in if any(xa <= x <= xb for xa, xb in spans) else lines_out).append(ln)
        p.setPen(QPen(dim, 1))
        p.drawLines(lines_out)
        g = QLinearGradient(0, r.top(), 0, r.bottom())
        g.setColorAt(0, bright.lighter(130))
        g.setColorAt(0.5, bright)
        g.setColorAt(1, bright.lighter(130))
        p.setPen(QPen(g, 1))
        p.drawLines(lines_in)
        # 目盛り
        p.setPen(QColor(theme.TEXT3))
        p.setFont(theme.font(8, family=theme.NUM_FONT))
        for k in range(0, 9):
            x = r.left() + r.width() * k / 8
            p.drawLine(QPointF(x, r.bottom()), QPointF(x, r.bottom() + 4))
        # 再生位置（このトラックが鳴っている位置）
        pos = self.ctrl.player.position()
        sel = self.ctrl.selected_clip()
        order = t.ordered() + ([sel] if sel is not None else [])  # 後ろほど上に描かれる（選択は一番上）
        playing = [c for c in order if c.position <= pos <= t.clip_end(c)]
        if playing:
            c = playing[-1]
            src = c.cut_in + (pos - c.position) * t.speed_factor
            x = r.left() + src / dur * r.width()
            p.setPen(QPen(QColor(theme.PLAYHEAD), 1.5))
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))

    def mousePressEvent(self, e) -> None:  # noqa: N802
        t = self.ctrl.selected()
        if t is None:
            return
        r = self._geom()
        src = (e.position().x() - r.left()) / r.width() * t.source_duration
        # 選んでいるクリップを優先し、無ければその位置を使っているクリップへ移動する
        sel = self.ctrl.selected_clip()
        cands = ([sel] if sel is not None else []) + t.ordered()
        c = next((c for c in cands if c.cut_in <= src <= c.cut_out), None)
        if c is not None:
            self.ctrl.player.seek(c.position + (src - c.cut_in) / t.speed_factor)


class SpectrumView(QWidget):
    N = 48

    def __init__(self, ctrl: Controller) -> None:
        super().__init__()
        self.ctrl = ctrl
        self.bands = np.full(self.N, SILENCE_DB)
        self.peaks = np.full(self.N, SILENCE_DB)

    def tick(self) -> None:
        pl = self.ctrl.player
        if pl.playing:
            b = spectrum_bands(pl.last_block()[-2048:], ENGINE_SR, self.N)
        else:
            b = np.full(self.N, SILENCE_DB)
        self.bands = np.maximum(b, self.bands - 2.5)  # 下がるときはゆっくり
        self.peaks = np.maximum(self.bands, self.peaks - 0.8)
        if self.isVisible():
            self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(28, 1, -1, -14)
        frame_bg(p, r)
        lo, hi = -80.0, 0.0
        p.setFont(theme.font(7.5, family=theme.NUM_FONT))
        for db in (-60, -40, -20, 0):
            y = r.bottom() - (db - lo) / (hi - lo) * r.height()
            p.setPen(QPen(QColor(30, 55, 110), 1, Qt.PenStyle.DotLine))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setPen(QColor(theme.TEXT3))
            p.drawText(QRectF(0, y - 7, 26, 14), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{db}")
        w = r.width() / self.N
        g = QLinearGradient(0, r.bottom(), 0, r.top())
        g.setColorAt(0, QColor("#1d6dff"))
        g.setColorAt(0.7, QColor("#3fb0ff"))
        g.setColorAt(1, QColor("#b46bff"))
        p.setPen(Qt.PenStyle.NoPen)
        for i, v in enumerate(self.bands):
            f = min(max((v - lo) / (hi - lo), 0), 1)
            h = f * r.height()
            p.setBrush(g)
            p.drawRect(QRectF(r.left() + i * w + 1, r.bottom() - h, w - 2, h))
            pf = min(max((self.peaks[i] - lo) / (hi - lo), 0), 1)
            if pf > 0.01:
                p.setBrush(QColor("#e8f0ff"))
                p.drawRect(QRectF(r.left() + i * w + 1, r.bottom() - pf * r.height() - 2, w - 2, 2))
        p.setPen(QColor(theme.TEXT3))
        for hz, label in ((100, "100"), (1000, "1k"), (10000, "10k")):
            x = r.left() + np.log(hz / 30) / np.log(18000 / 30) * r.width()
            p.drawText(QRectF(x - 20, r.bottom() + 1, 40, 12), Qt.AlignmentFlag.AlignCenter, label)


class LevelView(QWidget):
    """L/R のピークと RMS。0 dBFS に届いたら CLIP を点灯（クリックで消える）。"""

    def __init__(self, ctrl: Controller) -> None:
        super().__init__()
        self.ctrl = ctrl
        self.peak = [0.0, 0.0]
        self.rms = [0.0, 0.0]
        self.hold = [0.0, 0.0]
        self.clip = False
        self.setToolTip("クリックで CLIP 表示とピークの保持をリセット")

    def tick(self) -> None:
        m = self.ctrl.player.meter() if self.ctrl.player.playing else (0.0, 0.0, 0.0, 0.0)
        for c in range(2):
            self.peak[c] = max(m[c], self.peak[c] * 0.85)
            self.rms[c] = max(m[c + 2], self.rms[c] * 0.85)
            self.hold[c] = max(self.hold[c], m[c])
            if m[c] >= 0.999:
                self.clip = True
        if self.isVisible():
            self.update()

    def mousePressEvent(self, _e) -> None:  # noqa: N802
        self.clip = False
        self.hold = [0.0, 0.0]
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        frame_bg(p, r)
        bar_l = r.left() + 26
        text_w = 150
        bar_w = r.width() - 26 - text_w - 8
        p.setFont(theme.font(9, family=theme.NUM_FONT))
        for c, name in enumerate(("L", "R")):
            y = r.top() + 16 + c * 34
            p.setPen(QColor(theme.TEXT))
            p.drawText(QRectF(r.left() + 6, y, 16, 18), Qt.AlignmentFlag.AlignCenter, name)
            segs = 40
            for i in range(segs):
                f = (i + 0.5) / segs
                col = QColor("#22d35b") if f < 0.7 else QColor("#f5d020") if f < 0.88 else QColor("#ff4040")
                if f > amp_to_frac(self.peak[c]):
                    col.setAlpha(40)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(col)
                p.drawRect(QRectF(bar_l + i * bar_w / segs, y, bar_w / segs - 2, 12))
            rf = amp_to_frac(self.rms[c])
            p.setBrush(QColor(255, 255, 255, 170))
            p.drawRect(QRectF(bar_l, y + 14, bar_w * rf, 3))
            hf = amp_to_frac(self.hold[c])
            if hf > 0:
                p.setBrush(QColor("#ffffff"))
                p.drawRect(QRectF(bar_l + bar_w * hf - 2, y - 2, 2, 16))
            p.setPen(QColor(theme.TEXT2))
            p.setFont(theme.font(8.5, family=theme.NUM_FONT))
            p.drawText(QRectF(bar_l + bar_w + 8, y - 2, text_w, 20),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       f"Peak {self._db(self.hold[c])}  RMS {self._db(self.rms[c])}")
        # dB 目盛り
        p.setPen(QColor(theme.TEXT3))
        p.setFont(theme.font(7.5, family=theme.NUM_FONT))
        for db in (-60, -48, -36, -24, -12, -6, 0):
            x = bar_l + (db + 60) / 60 * bar_w
            p.drawText(QRectF(x - 14, r.top() + 84, 28, 12), Qt.AlignmentFlag.AlignCenter, str(db))
        # CLIP
        cr = QRectF(r.right() - 64, r.bottom() - 26, 56, 20)
        p.setPen(QPen(QColor("#ff4040") if self.clip else QColor(60, 40, 60), 1))
        p.setBrush(QColor("#c4142d") if self.clip else QColor(30, 14, 26))
        p.drawRoundedRect(cr, 4, 4)
        p.setPen(QColor("#ffffff") if self.clip else QColor(110, 80, 100))
        p.setFont(theme.font(9, bold=True, family=theme.NUM_FONT))
        p.drawText(cr, Qt.AlignmentFlag.AlignCenter, "CLIP")

    @staticmethod
    def _db(a: float) -> str:
        d = to_db(a)
        return " -∞ dB" if d <= -89 else f"{d:5.1f} dB"


class AnalysisPanel(NeonPanel):
    def __init__(self, ctrl: Controller, parent: QWidget | None = None) -> None:
        super().__init__("波形・分析情報", "wave", parent)
        self.ctrl = ctrl
        tabs = QHBoxLayout()
        tabs.setSpacing(2)
        self.group = QButtonGroup(self)
        self.stack = QStackedWidget()
        self.wave = OverviewWave(ctrl)
        self.spec = SpectrumView(ctrl)
        self.level = LevelView(ctrl)
        for i, (name, w) in enumerate((("波形", self.wave), ("スペクトラム", self.spec), ("レベルメーター", self.level))):
            b = QPushButton(name)
            b.setCheckable(True)
            b.setStyleSheet(TAB_STYLE)
            b.setMinimumWidth(78)
            self.group.addButton(b, i)
            tabs.addWidget(b)
            self.stack.addWidget(w)
        tabs.addStretch(1)
        self.group.button(0).setChecked(True)
        self.group.idClicked.connect(self.stack.setCurrentIndex)
        self.body.addLayout(tabs)
        self.body.addWidget(self.stack, 1)
        self.info = QLabel()
        self.info.setFont(theme.font(9))
        self.info.setStyleSheet(f"color:{theme.TEXT2};")
        self.body.addWidget(self.info)
        ctrl.projectChanged.connect(self.sync)
        ctrl.selectionChanged.connect(self.sync)
        ctrl.sourcesChanged.connect(self.sync)
        self.sync()

    def sync(self) -> None:
        t = self.ctrl.selected()
        e = self.ctrl.source(t.source_path) if t else None
        if t is None or e is None:
            self.info.setText("再生時間：--　|　ビットレート：--　|　サンプルレート：--")
        else:
            br = f"{e.info.bitrate_kbps} kbps" if e.info.bitrate_kbps else "--"
            self.info.setText(f"再生時間：{format_time(e.info.duration)}　|　ビットレート：{br}　|　"
                              f"サンプルレート：{e.info.samplerate / 1000:g} kHz")
        self.wave.update()

    def tick(self) -> None:
        self.spec.tick()
        self.level.tick()
        if self.stack.currentWidget() is self.wave and self.ctrl.player.playing:
            self.wave.update()
