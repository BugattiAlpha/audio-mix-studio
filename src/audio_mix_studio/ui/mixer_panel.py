"""ミキサー（トラックごとのレベル・パン・音量・ミュート・ソロと、マスター）。"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ..core.model import Track
from . import theme
from .controller import Controller
from .widgets import Knob, MeterBar, NeonPanel


def fader_style(color: str) -> str:
    c = QColor(color)
    dark = c.darker(220).name()
    return (
        "QSlider::groove:vertical{width:22px;background:#0b1838;border-radius:3px;}"
        f"QSlider::add-page:vertical{{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 {color},stop:1 {dark});"
        "border-radius:3px;}"
        "QSlider::sub-page:vertical{background:#0b1838;border-radius:3px;}"
        "QSlider::handle:vertical{background:#e6efff;border:1px solid #9bbcff;height:6px;margin:0 -4px;"
        "border-radius:2px;}"
    )


class StripFrame(QFrame):
    def __init__(self, color: str = "#2f8bff") -> None:
        super().__init__()
        self.color = QColor(color)
        self.selected = False

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        g = QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0, QColor(14, 28, 64, 230))
        g.setColorAt(1, QColor(8, 17, 42, 230))
        p.setBrush(g)
        p.setPen(QPen(QColor(theme.BORDER_HI) if self.selected else QColor(28, 58, 125), 1.2))
        p.drawRoundedRect(r, 7, 7)


class TrackStrip(StripFrame):
    def __init__(self, ctrl: Controller, track: Track, index: int) -> None:
        super().__init__(track.color)
        self.ctrl = ctrl
        self.track_id = track.id
        self.setFixedWidth(132)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 8)
        lay.setSpacing(4)
        self.title = QLabel()
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title.setFont(theme.font(10.5))
        self.sub = QLabel()
        self.sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.sub.setFont(theme.font(8.5))
        self.sub.setStyleSheet(f"color:{theme.TEXT2};")
        lay.addWidget(self.title)
        lay.addWidget(self.sub)
        mid = QHBoxLayout()
        mid.setSpacing(6)
        left = QVBoxLayout()
        left.setSpacing(4)
        self.meter_l = MeterBar(color=track.color)
        self.meter_r = MeterBar(color=track.color)
        for m in (self.meter_l, self.meter_r):
            m.setFixedWidth(60)
        left.addWidget(self.meter_l)
        left.addWidget(self.meter_r)
        left.addSpacing(4)
        self.fader = QSlider(Qt.Orientation.Vertical)
        self.fader.setRange(0, 150)
        self.fader.setStyleSheet(fader_style(track.color))
        self.fader.setToolTip("音量")
        self.fader.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        frow = QHBoxLayout()
        frow.addStretch(1)
        frow.addWidget(self.fader)
        frow.addStretch(1)
        left.addLayout(frow, 1)
        mid.addLayout(left, 1)
        right = QVBoxLayout()
        right.setSpacing(2)
        self.knob = Knob(-1, 1, 0, default=0, bipolar=True, color=track.color)
        self.knob.setToolTip("パン（左右の位置）。上下にドラッグ・ダブルクリックで中央")
        right.addWidget(self.knob, 0, Qt.AlignmentFlag.AlignHCenter)
        self.pan_lab = QLabel("C")
        self.pan_lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pan_lab.setFont(theme.font(9.5, family=theme.NUM_FONT))
        self.pan_lab.setStyleSheet("background:#050b1f;border:1px solid #1d3f86;border-radius:4px;padding:1px 4px;")
        right.addWidget(self.pan_lab)
        right.addStretch(1)
        mid.addLayout(right)
        lay.addLayout(mid, 1)
        self.vol_lab = QLabel("100%")
        self.vol_lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.vol_lab.setFont(theme.font(10, family=theme.NUM_FONT))
        lay.addWidget(self.vol_lab)
        btns = QHBoxLayout()
        btns.setSpacing(8)
        self.mute = QPushButton("M")
        self.mute.setProperty("kind", "smbig")
        self.mute.setProperty("flag", "mute")
        self.mute.setCheckable(True)
        self.mute.setToolTip("ミュート")
        self.solo = QPushButton("S")
        self.solo.setProperty("kind", "smbig")
        self.solo.setProperty("flag", "solo")
        self.solo.setCheckable(True)
        self.solo.setToolTip("ソロ")
        btns.addStretch(1)
        btns.addWidget(self.mute)
        btns.addWidget(self.solo)
        btns.addStretch(1)
        lay.addLayout(btns)

        tid = track.id
        self.fader.valueChanged.connect(self._fader)
        self.fader.sliderReleased.connect(ctrl.commit)
        self.knob.valueChanged.connect(lambda v: ctrl.edit_track(lambda t: setattr(t, "pan", v), tid, commit=False))
        self.knob.committed.connect(ctrl.commit)
        self.mute.toggled.connect(lambda on: ctrl.edit_track(lambda t: setattr(t, "mute", on), tid))
        self.solo.toggled.connect(lambda on: ctrl.edit_track(lambda t: setattr(t, "solo", on), tid))
        self.sync(track, index, False)

    def _fader(self, v: int) -> None:
        self.vol_lab.setText(f"{v}%")
        self.ctrl.edit_track(lambda t: setattr(t, "volume", v / 100), self.track_id,
                             commit=not self.fader.isSliderDown())

    def mousePressEvent(self, _e) -> None:  # noqa: N802
        self.ctrl.select(self.track_id)

    def sync(self, t: Track, index: int, selected: bool) -> None:
        sig = (index, t.name, t.mute, t.solo, round(t.volume, 4), round(t.pan, 4), selected)
        if sig == getattr(self, "_sig", None):
            return
        self._sig = sig
        self.title.setText(f"Track {index + 1}")
        stem = t.name.rsplit(".", 1)[0]
        self.sub.setText(self.sub.fontMetrics().elidedText(stem, Qt.TextElideMode.ElideRight, 116))
        self.sub.setToolTip(t.name)
        if not self.fader.isSliderDown():
            self.fader.blockSignals(True)
            self.fader.setValue(int(round(t.volume * 100)))
            self.fader.blockSignals(False)
        self.vol_lab.setText(f"{int(round(t.volume * 100))}%")
        self.knob.setValue(t.pan)
        pan = int(round(t.pan * 100))
        self.pan_lab.setText("C" if pan == 0 else (f"L{-pan}" if pan < 0 else f"R{pan}"))
        for w, v in ((self.mute, t.mute), (self.solo, t.solo)):
            w.blockSignals(True)
            w.setChecked(v)
            w.blockSignals(False)
        self.selected = selected
        self.update()


class MasterStrip(StripFrame):
    def __init__(self, ctrl: Controller) -> None:
        super().__init__()
        self.ctrl = ctrl
        self.setFixedWidth(104)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 8)
        lay.setSpacing(4)
        t = QLabel("マスター")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        t.setFont(theme.font(10.5, bold=True))
        lay.addWidget(t)
        mrow = QHBoxLayout()
        mrow.setSpacing(10)
        mrow.addStretch(1)
        self.meter_l = MeterBar(Qt.Orientation.Vertical, style="led")
        self.meter_r = MeterBar(Qt.Orientation.Vertical, style="led")
        for m in (self.meter_l, self.meter_r):
            m.setFixedWidth(14)
        mrow.addWidget(self.meter_l)
        mrow.addWidget(self.meter_r)
        mrow.addStretch(1)
        lay.addLayout(mrow, 1)
        self.knob = Knob(0, 1.5, 1.0, default=1.0, color="#2f8bff")
        self.knob.setFixedSize(46, 46)
        self.knob.setToolTip("マスター音量。上下にドラッグ・ダブルクリックで 100%")
        lay.addWidget(self.knob, 0, Qt.AlignmentFlag.AlignHCenter)
        self.lab = QLabel("100%")
        self.lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lab.setFont(theme.font(12, bold=True, family=theme.NUM_FONT))
        self.lab.setStyleSheet("color:#6fb6ff;")
        lay.addWidget(self.lab)
        self.knob.valueChanged.connect(
            lambda v: ctrl.edit(lambda p: setattr(p, "master_volume", round(v, 2)), commit=False))
        self.knob.committed.connect(ctrl.commit)

    def sync(self) -> None:
        v = self.ctrl.project.master_volume
        self.knob.setValue(v)
        self.lab.setText(f"{int(round(v * 100))}%")


class MixerPanel(NeonPanel):
    def __init__(self, ctrl: Controller, parent: QWidget | None = None) -> None:
        super().__init__("ミキサー", "mixer", parent)
        self.ctrl = ctrl
        row = QHBoxLayout()
        row.setSpacing(8)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        self.strips_lay = QHBoxLayout(inner)
        self.strips_lay.setContentsMargins(0, 0, 0, 0)
        self.strips_lay.setSpacing(8)
        self.strips_lay.addStretch(1)
        self.area.setWidget(inner)
        row.addWidget(self.area, 1)
        self.master = MasterStrip(ctrl)
        row.addWidget(self.master)
        self.body.addLayout(row, 1)
        self.empty = QLabel("トラックがありません")
        self.empty.setProperty("role", "muted")
        self._strips: dict[str, TrackStrip] = {}
        self._order: list[str] = []
        self._revealed: str | None = None
        ctrl.projectChanged.connect(self.rebuild)
        ctrl.selectionChanged.connect(self.rebuild)
        self.rebuild()

    def rebuild(self) -> None:
        tracks = self.ctrl.project.tracks
        ids = {t.id for t in tracks}
        for tid in list(self._strips):
            if tid not in ids:
                s = self._strips.pop(tid)
                s.setParent(None)
                s.deleteLater()
        for i, t in enumerate(tracks):
            s = self._strips.get(t.id)
            if s is None:
                s = TrackStrip(self.ctrl, t, i)
                self._strips[t.id] = s
            s.sync(t, i, t.id == self.ctrl.selected_id)
        order = [t.id for t in tracks]
        if order != self._order:  # 並び順が変わったときだけ入れ直す
            self._order = order
            while self.strips_lay.count():
                self.strips_lay.takeAt(0)
            for tid in order:
                self.strips_lay.addWidget(self._strips[tid])
            self.strips_lay.addStretch(1)
        self.master.sync()
        sid = self.ctrl.selected_id
        if sid is None or sid not in self._strips:
            self._revealed = None  # 選択が外れたら忘れる（同じトラックを選び直したときにまたスクロールする）
        elif sid != self._revealed:
            self._revealed = sid
            # 並べ直した直後は位置がまだ決まっていないので、配置が終わってからスクロールする
            QTimer.singleShot(0, lambda tid=sid: self._reveal(tid))

    def _reveal(self, tid: str) -> None:
        s = self._strips.get(tid)  # タイマーまでの間に消えたトラックは引き直しで見つからない
        if s is not None:
            self.area.ensureWidgetVisible(s, 8, 0)

    def tick(self) -> None:
        pl = self.ctrl.player
        levels = self.ctrl.engine.levels if (pl.playing and not pl.auditioning) else {}
        for tid, s in self._strips.items():
            lv = levels.get(tid, (0.0, 0.0))
            s.meter_l.set_level(lv[0])
            s.meter_r.set_level(lv[1])
        m = pl.meter()
        self.master.meter_l.set_level(m[0])
        self.master.meter_r.set_level(m[1])
