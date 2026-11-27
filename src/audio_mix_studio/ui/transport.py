"""再生操作の帯（再生・前後・停止・時刻・音量・拡大縮小・全体表示）。"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QSlider, QVBoxLayout, QWidget

from ..core.timefmt import format_time
from . import icons, theme
from .controller import Controller
from .widgets import NeonPanel

ROUND_BTN = (
    "QPushButton{background:qradialgradient(cx:0.4,cy:0.35,radius:0.8,stop:0 #1c2f63,stop:1 #0a1431);"
    "border:1px solid #2c58b8;border-radius:%dpx;}"
    "QPushButton:hover{border-color:#5a9bff;}QPushButton:pressed{background:#0a1a46;}"
)
PLAY_BTN = (
    "QPushButton{background:qradialgradient(cx:0.4,cy:0.35,radius:0.9,stop:0 #1a3d8f,stop:1 #081534);"
    "border:3px solid #3a8bff;border-radius:30px;}"
    "QPushButton:hover{border-color:#7ab4ff;}QPushButton:pressed{background:#0b245e;}"
)


def widest_width(label: QLabel, template: str) -> int:
    """template の数字をどう入れ替えても収まる表示幅（余白込み）。

    同じ数字の繰り返し 10 通りに加え、隣り合う数字の組み合わせ（字詰めで幅が変わりうる）を
    すべて含む並びも測り、いちばん広いものに余白を足す。
    """
    fm = label.fontMetrics()
    n = sum(c.isdigit() for c in template)
    digits = "0123456789"
    cands = [d * n for d in digits]
    pairs = "".join(a + b for a in digits for b in digits)  # 00 01 … 99 の 100 組
    cands += [(pairs[k:] + pairs)[:n] for k in range(0, len(pairs), max(1, n))]
    best = 0
    for c in cands:
        it = iter(c)
        text = "".join(next(it) if ch.isdigit() else ch for ch in template)
        best = max(best, fm.horizontalAdvance(text))
    return best + 10


def round_button(icon_name: str, size: int, icon_size: int, tip: str) -> QPushButton:
    b = QPushButton()
    b.setFixedSize(size, size)
    b.setIcon(icons.icon(icon_name, "#e8f0ff", icon_size))
    b.setIconSize(QSize(icon_size, icon_size))
    b.setStyleSheet(ROUND_BTN % (size // 2))
    b.setToolTip(tip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


class TransportBar(NeonPanel):
    def __init__(self, ctrl: Controller, timeline, parent: QWidget | None = None) -> None:  # noqa: ANN001
        super().__init__("", "", parent)
        self.ctrl = ctrl
        self.tl = timeline
        self.body.setContentsMargins(16, 8, 16, 8)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.play = QPushButton()
        self.play.setFixedSize(60, 60)
        self.play.setIconSize(QSize(28, 28))
        self.play.setStyleSheet(PLAY_BTN)
        self.play.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play.setToolTip("再生 / 一時停止（Space）")
        self.prev = round_button("prev", 40, 16, "前の区切りへ（Home で先頭へ）")
        self.next = round_button("next", 40, 16, "次の区切りへ")
        self.stop = round_button("stop", 40, 15, "停止して先頭へ戻る")
        row.addWidget(self.play)
        row.addSpacing(6)
        row.addWidget(self.prev)
        row.addWidget(self.next)
        row.addWidget(self.stop)
        row.addSpacing(8)

        clock = QFrame()
        clock.setStyleSheet("QFrame{background:#050b1f;border:1px solid #1d3f86;border-radius:8px;}"
                            "QLabel{border:none;}")
        cl = QVBoxLayout(clock)
        cl.setContentsMargins(18, 4, 18, 4)
        cl.setSpacing(0)
        self.time = QLabel("00:00:00.000")
        self.time.setFont(theme.font(19, bold=True, family=theme.NUM_FONT))
        self.time.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.total = QLabel("/ 00:00.000")
        self.total.setFont(theme.font(10, family=theme.NUM_FONT))
        self.total.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.total.setStyleSheet(f"color:{theme.TEXT2};")
        # 数字の字幅は文字ごとに違うので、再生中に秒数が進むと表示の幅が変わり、右隣の音量欄やボタンが
        # 左右に揺れていた。いちばん幅の広い数字で作った文字列の幅に固定し、時刻は左端をそろえる
        # （中央揃えだと文字列の幅が変わるたびに書き出し位置が動く）
        # 総時間は時刻と同じ幅の箱に右寄せで入れ、時刻の右端の下にそろえる
        self._fit_labels("00:00:00.000", "/ 00:00.000")
        cl.addWidget(self.time)
        cl.addWidget(self.total)
        row.addWidget(clock)
        row.addSpacing(8)

        volbox = QFrame()
        volbox.setStyleSheet("QFrame{background:#081230;border:1px solid #1d3f86;border-radius:8px;}")
        vl = QHBoxLayout(volbox)
        vl.setContentsMargins(10, 4, 12, 4)
        self.vol_icon = QPushButton()
        self.vol_icon.setProperty("kind", "icon")
        self.vol_icon.setIcon(icons.icon("volume", "#e8f0ff", 22))
        self.vol_icon.setIconSize(QSize(22, 22))
        self.vol_icon.setToolTip("試聴の音量（書き出しには影響しません）・クリックで消音")
        self.vol = QSlider(Qt.Orientation.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.setValue(80)
        self.vol.setFixedWidth(96)
        self.vol.setToolTip("試聴の音量（書き出しには影響しません）")
        vl.addWidget(self.vol_icon)
        vl.addWidget(self.vol)
        row.addWidget(volbox)
        row.addSpacing(6)

        self.zoom_out = round_button("zoom_out", 38, 20, "縮小（Ctrl＋ホイールでも可）")
        self.zoom_in = round_button("zoom_in", 38, 20, "拡大（Ctrl＋ホイールでも可）")
        for b in (self.zoom_out, self.zoom_in):
            b.setStyleSheet("QPushButton{background:transparent;border:none;border-radius:19px;}"
                            "QPushButton:hover{background:rgba(80,140,255,0.18);}")
        row.addWidget(self.zoom_out)
        row.addWidget(self.zoom_in)
        self.fit = QPushButton("全体表示")
        self.fit.setProperty("kind", "ghost")
        self.fit.setIcon(icons.icon("chev-down", theme.TEXT2, 14))
        self.fit.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.fit.setMinimumWidth(112)
        self.fit.setToolTip("表示範囲")
        m = QMenu(self.fit)
        m.addAction("全体表示", self.tl.fit_all)
        m.addAction("選択トラックに合わせる", self.tl.fit_selected)
        self.fit.setMenu(m)
        self.fit.setStyleSheet("QPushButton::menu-indicator{width:0px;}")
        row.addWidget(self.fit)
        row.addStretch(1)
        self.body.addLayout(row)

        self._muted_vol = 80
        self.play.clicked.connect(self.toggle_play)
        self.stop.clicked.connect(self.stop_play)
        self.prev.clicked.connect(lambda: self.jump(-1))
        self.next.clicked.connect(lambda: self.jump(1))
        self.zoom_in.clicked.connect(lambda: self.tl.zoom(1.5))
        self.zoom_out.clicked.connect(lambda: self.tl.zoom(1 / 1.5))
        self.vol.valueChanged.connect(self._vol)
        self.vol_icon.clicked.connect(self._toggle_mute)
        self.refresh()

    def _vol(self, v: int) -> None:
        self.ctrl.player.monitor_volume = v / 100
        self.vol_icon.setIcon(icons.icon("volume_off" if v == 0 else "volume", "#e8f0ff", 22))

    def _toggle_mute(self) -> None:
        if self.vol.value() > 0:
            self._muted_vol = self.vol.value()
            self.vol.setValue(0)
        else:
            self.vol.setValue(self._muted_vol or 80)

    def toggle_play(self) -> None:
        pl = self.ctrl.player
        if pl.playing and not pl.auditioning:
            pl.pause()
        else:
            if pl.auditioning:
                pl.stop_audition()
            if self.ctrl.engine.total_frames() == 0:
                self.ctrl.message.emit("再生する音がありません。音源を読み込んでください", "error")
                return
            try:
                pl.play()
            except Exception as e:  # noqa: BLE001
                self.ctrl.message.emit(str(e), "error")
        self.refresh()

    def stop_play(self) -> None:
        self.ctrl.player.stop()
        self.refresh()

    def jump(self, direction: int) -> None:
        """クリップの始まり・終わりを区切りとして前後へ移動する。"""
        pos = self.ctrl.player.position()
        marks = {0.0, self.ctrl.engine.duration()}
        for t in self.ctrl.project.tracks:
            for c in t.clips:
                marks.update((c.position, t.clip_end(c)))
        marks = sorted(marks)
        if direction < 0:
            cands = [m for m in marks if m < pos - 0.25]
            target = cands[-1] if cands else 0.0
        else:
            cands = [m for m in marks if m > pos + 0.01]
            target = cands[0] if cands else marks[-1]
        self.ctrl.player.seek(target)
        self.refresh()

    def refresh(self) -> None:
        pl = self.ctrl.player
        playing = pl.playing and not pl.auditioning
        self.play.setIcon(icons.icon("pause" if playing else "play", "#ffffff", 28))
        pos = 0.0 if pl.auditioning else pl.position()
        t_text = format_time(pos, hours=True)
        d_text = f"/ {format_time(self.ctrl.engine.duration())}"
        # 幅を測り直すのは桁数が変わったとき（100 時間・1000 分を超えたときなど）だけ。
        # 再生中に秒数が進むだけなら幅は変わらず、右隣は動かない
        self._fit_labels(t_text, d_text)
        self.time.setText(t_text)
        self.total.setText(d_text)

    def _fit_labels(self, t_text: str, d_text: str) -> None:
        shape = (len(t_text), len(d_text))
        if shape == getattr(self, "_label_shape", None):
            return
        self._label_shape = shape
        w = max(widest_width(self.time, t_text), widest_width(self.total, d_text))
        self.time.setFixedWidth(w)
        self.total.setFixedWidth(w)
