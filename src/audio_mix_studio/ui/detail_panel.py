"""右側の詳細編集（カット＆フェード／ミックス／エフェクト）。"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.curves import CURVES
from ..core.model import MAX_FADE, Clip, Track
from . import icons
from .controller import Controller
from .widgets import ElidedLabel, NeonPanel, SliderSpin, TimeEdit, ToggleSwitch, section_label

BOX = "QFrame#box{background:#081230;border:1px solid #173a80;border-radius:9px;}"


def box() -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setObjectName("box")
    f.setStyleSheet(BOX)
    lay = QVBoxLayout(f)
    lay.setContentsMargins(12, 10, 12, 12)
    lay.setSpacing(8)
    return f, lay


def curve_combo() -> QComboBox:
    c = QComboBox()
    for key, label in CURVES.items():
        c.addItem(label, key)
    # 中身の長さで最小幅を決めない（パネルを押し広げないように。細いときは項目名を省略）
    c.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    c.setMinimumContentsLength(6)
    return c


def labeled(text: str, w: QWidget) -> QVBoxLayout:
    """見出しを上、部品を下に並べる（横に並べるとパネルの幅を超えるもの向け）。"""
    v = QVBoxLayout()
    v.setSpacing(4)
    v.addWidget(QLabel(text))
    v.addWidget(w)
    return v


class DetailPanel(NeonPanel):
    def __init__(self, ctrl: Controller, parent: QWidget | None = None) -> None:
        super().__init__("詳細編集", "detail", parent)
        self.ctrl = ctrl
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setExpanding(True)
        self.tabs.addTab(self._cut_tab(), "カット＆フェード")
        self.tabs.addTab(self._mix_tab(), "ミックス")
        self.tabs.addTab(self._fx_tab(), "エフェクト")
        # 説明文・見出しは折り返す（1 行のまま最小幅にすると、パネルより横に広がって右側が見切れる）
        # 作った時点で短い・空のラベルも、あとから長い文が入りうるので、数値欄の単位を除いてすべて折り返す
        for lab in self.tabs.findChildren(QLabel):
            if not isinstance(lab, ElidedLabel) and not isinstance(lab.parent(), SliderSpin):
                lab.setWordWrap(True)
        self.body.addWidget(self.tabs, 1)
        ctrl.projectChanged.connect(self.sync)
        ctrl.selectionChanged.connect(self.sync)
        self.sync()

    # ---- 共通の結び付け ----
    def _bind(self, w: SliderSpin, setter: Callable[[Track, float], None], live: bool = True) -> None:
        """スライダー＋数値を選択トラックの値に結び付ける。live=False は確定時だけ反映（重い処理向け）。"""
        if live:
            w.valueChanged.connect(lambda v: self.ctrl.edit_track(lambda t: setter(t, v), commit=False))
            w.committed.connect(lambda _v: self.ctrl.commit())
        else:
            w.committed.connect(lambda v: self.ctrl.edit_track(lambda t: setter(t, v)))

    def _bind_clip(self, w: SliderSpin, setter: Callable[[Clip, float], None]) -> None:
        """スライダー＋数値を選択クリップの値に結び付ける（フェードなど、クリップごとの値）。"""
        w.valueChanged.connect(lambda v: self.ctrl.edit_clip(lambda _t, c: setter(c, v), commit=False))
        w.committed.connect(lambda _v: self.ctrl.commit())

    # ---- カット＆フェード ----
    def _cut_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 10, 0, 0)
        lay.setSpacing(10)

        f, bl = box()
        bl.addWidget(section_label("カット範囲"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        self.cut_a = TimeEdit()
        self.cut_b = TimeEdit()
        self.cut_a.setToolTip("切り出す開始位置（元の曲での秒数）。波形上の白い枠の左端をドラッグしても指定できます")
        self.cut_b.setToolTip("切り出す終了位置（元の曲での秒数）。波形上の白い枠の右端をドラッグしても指定できます")
        grid.addWidget(QLabel("開始："), 0, 0)
        grid.addWidget(self.cut_a, 0, 1)
        grid.addWidget(QLabel("終了："), 1, 0)
        grid.addWidget(self.cut_b, 1, 1)
        bl.addLayout(grid)
        self.apply = QPushButton("  選択範囲に適用")
        self.apply.setProperty("kind", "ghost")
        self.apply.setIcon(icons.icon("scissors", "#e8f0ff", 20))
        self.apply.setIconSize(QSize(20, 20))
        self.apply.setMinimumHeight(38)
        self.apply.setToolTip("開始〜終了の範囲だけを残します（元のファイルは変更しません）。波形の枠内ダブルクリックでも適用")
        bl.addWidget(self.apply)
        self.cut_len = QLabel()
        self.cut_len.setProperty("role", "small")
        bl.addWidget(self.cut_len)
        lay.addWidget(f)
        self.cut_a.valueChanged.connect(lambda v: self._set_sel(a=v))
        self.cut_b.valueChanged.connect(lambda v: self._set_sel(b=v))
        self.apply.clicked.connect(self.ctrl.apply_cut)

        f, bl = box()
        bl.addWidget(section_label("フェード設定"))
        bl.addWidget(QLabel("フェードイン："))
        self.fade_in = SliderSpin(0, MAX_FADE, 0, decimals=1, step=0.1)
        bl.addWidget(self.fade_in)
        bl.addWidget(QLabel("フェードアウト："))
        self.fade_out = SliderSpin(0, MAX_FADE, 0, decimals=1, step=0.1)
        bl.addWidget(self.fade_out)
        lay.addWidget(f)
        self._bind_clip(self.fade_in, lambda c, v: setattr(c, "fade_in", v))
        self._bind_clip(self.fade_out, lambda c, v: setattr(c, "fade_out", v))

        f, bl = box()
        hdr = QHBoxLayout()
        ic = QLabel()
        ic.setPixmap(icons.pixmap("crossfade", "#4aa3ff", 18))
        hdr.addWidget(ic)
        hdr.addWidget(section_label("クロスフェード"))
        hdr.addStretch(1)
        bl.addLayout(hdr)
        row = QHBoxLayout()
        self.xf_on = QCheckBox("有効")
        self.xf_on.setToolTip("前のトラックの終わりに重ねて、自然につなぎます")
        row.addWidget(self.xf_on)
        row.addSpacing(6)
        row.addWidget(QLabel("時間："))
        self.xf_len = SliderSpin(0.1, MAX_FADE, 2.0, decimals=1, step=0.1, spin_width=56)
        row.addWidget(self.xf_len, 1)
        bl.addLayout(row)
        row2 = QHBoxLayout()
        row2.addWidget(QLabel("カーブ："))
        self.xf_curve = curve_combo()
        self.xf_curve.setToolTip("Equal Power：音量感を保つ（おすすめ）／Linear：直線的／S-Curve：なめらか")
        row2.addWidget(self.xf_curve, 1)
        bl.addLayout(row2)
        self.xf_note = QLabel()
        self.xf_note.setProperty("role", "small")
        self.xf_note.setWordWrap(True)
        bl.addWidget(self.xf_note)
        lay.addWidget(f)
        lay.addStretch(1)
        self.xf_on.toggled.connect(lambda on: self.ctrl.edit_track(lambda t: setattr(t, "xfade_on", on)))
        self._bind(self.xf_len, lambda t, v: setattr(t, "xfade_len", v))
        self.xf_curve.currentIndexChanged.connect(
            lambda _i: self.ctrl.edit_track(lambda t: setattr(t, "xfade_curve", self.xf_curve.currentData())))
        return self._scroll(page)

    def _set_sel(self, a: float | None = None, b: float | None = None) -> None:
        cur = self.ctrl.sel_range
        if cur is None:
            return
        self.ctrl.set_sel_range(cur[0] if a is None else a, cur[1] if b is None else b)

    # ---- ミックス ----
    def _mix_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 10, 0, 0)
        lay.setSpacing(10)
        f, bl = box()
        self.mix_title = ElidedLabel("選択トラック")  # 長い曲名でもパネルを押し広げない（全文はツールチップ）
        self.mix_title.setProperty("role", "section")
        bl.addWidget(self.mix_title)
        bl.addWidget(QLabel("音量："))
        self.vol = SliderSpin(0, 150, 100, decimals=0, step=1, unit="%")
        bl.addWidget(self.vol)
        bl.addWidget(QLabel("パン（左右の位置）："))
        self.pan = SliderSpin(-100, 100, 0, decimals=0, step=1, unit="")
        self.pan.setToolTip("-100 で左、0 で中央、100 で右")
        bl.addWidget(self.pan)
        row = QHBoxLayout()
        self.mute = QCheckBox("ミュート")
        self.solo = QCheckBox("ソロ")
        row.addWidget(self.mute)
        row.addWidget(self.solo)
        row.addStretch(1)
        bl.addLayout(row)
        self.in_curve = curve_combo()
        self.out_curve = curve_combo()
        bl.addLayout(labeled("フェードインのカーブ：", self.in_curve))
        bl.addLayout(labeled("フェードアウトのカーブ：", self.out_curve))
        lay.addWidget(f)
        self._bind(self.vol, lambda t, v: setattr(t, "volume", v / 100))
        self._bind(self.pan, lambda t, v: setattr(t, "pan", v / 100))
        self.mute.toggled.connect(lambda on: self.ctrl.edit_track(lambda t: setattr(t, "mute", on)))
        self.solo.toggled.connect(lambda on: self.ctrl.edit_track(lambda t: setattr(t, "solo", on)))
        self.in_curve.currentIndexChanged.connect(
            lambda _i: self.ctrl.edit_clip(lambda _t, c: setattr(c, "fade_in_curve", self.in_curve.currentData())))
        self.out_curve.currentIndexChanged.connect(
            lambda _i: self.ctrl.edit_clip(lambda _t, c: setattr(c, "fade_out_curve", self.out_curve.currentData())))

        f, bl = box()
        bl.addWidget(section_label("マスター"))
        bl.addWidget(QLabel("マスター音量："))
        self.master = SliderSpin(0, 150, 100, decimals=0, step=1, unit="%")
        bl.addWidget(self.master)
        self.limiter = QCheckBox("リミッター（-1 dBFS）")
        self.limiter.setToolTip("音割れを防ぐ。-1 dBFS を超える部分だけを下げ、それより小さい音には手を加えません")
        bl.addWidget(self.limiter)
        lay.addWidget(f)
        lay.addStretch(1)
        self.master.valueChanged.connect(
            lambda v: self.ctrl.edit(lambda p: setattr(p, "master_volume", v / 100), commit=False))
        self.master.committed.connect(lambda _v: self.ctrl.commit())
        self.limiter.toggled.connect(lambda on: self.ctrl.edit(lambda p: setattr(p, "limiter_on", on)))
        return self._scroll(page)

    # ---- エフェクト ----
    def _fx_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 10, 4, 0)
        lay.setSpacing(10)
        self.fx_toggles: dict[str, ToggleSwitch] = {}
        self.fx_sliders: list[tuple[SliderSpin, str, float]] = []

        def group(title: str, attr: str, params: list[tuple[str, str, float, float, int, float, str, float]]) -> None:
            f, bl = box()
            hdr = QHBoxLayout()
            hdr.addWidget(section_label(title))
            hdr.addStretch(1)
            sw = ToggleSwitch()
            sw.toggled.connect(lambda on: self.ctrl.edit_track(lambda t: setattr(t.effects, attr, on)))
            hdr.addWidget(sw)
            bl.addLayout(hdr)
            self.fx_toggles[attr] = sw
            for label, pattr, lo, hi, dec, step, unit, scale in params:
                bl.addWidget(QLabel(label))
                s = SliderSpin(lo, hi, lo, decimals=dec, step=step, unit=unit)
                self._bind(s, lambda t, v, a=pattr, k=scale: setattr(t.effects, a, v / k), live=False)
                bl.addWidget(s)
                self.fx_sliders.append((s, pattr, scale))
            lay.addWidget(f)

        group("イコライザー (EQ)", "eq_on", [
            ("低音（200 Hz 以下）：", "eq_low", -12, 12, 1, 0.5, "dB", 1),
            ("中音（1 kHz 付近）：", "eq_mid", -12, 12, 1, 0.5, "dB", 1),
            ("高音（5 kHz 以上）：", "eq_high", -12, 12, 1, 0.5, "dB", 1),
        ])
        group("コンプレッサー", "comp_on", [
            ("しきい値：", "comp_threshold", -40, 0, 1, 0.5, "dB", 1),
            ("圧縮比（レシオ）：", "comp_ratio", 1, 10, 1, 0.1, ": 1", 1),
        ])
        group("リバーブ", "reverb_on", [
            ("部屋の広さ：", "reverb_room", 0, 100, 0, 1, "%", 100),
            ("残響の量：", "reverb_wet", 0, 100, 0, 1, "%", 100),
        ])
        group("ノイズリダクション", "nr_on", [("強さ：", "nr_strength", 0, 100, 0, 1, "%", 100)])
        group("ピッチ変更", "pitch_on", [("音程（半音）：", "pitch_semitones", -12, 12, 1, 0.5, "半音", 1)])
        group("スピード変更（音程はそのまま）", "speed_on", [("速さ：", "speed", 0.5, 2.0, 2, 0.05, "倍", 1)])
        lay.addStretch(1)
        return self._scroll(page)

    @staticmethod
    def _scroll(page: QWidget) -> QScrollArea:
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sa.setWidget(page)
        return sa

    # ---- 表示の同期 ----
    def sync(self) -> None:
        t = self.ctrl.selected()
        p = self.ctrl.project
        for w in self.tabs.findChildren(QWidget):
            if isinstance(w, SliderSpin | TimeEdit | QCheckBox | QComboBox | ToggleSwitch | QPushButton):
                if w not in (self.master, self.limiter) and w.parent() is not self.master:
                    w.setEnabled(t is not None)
        self.master.set_value(round(p.master_volume * 100))
        self._silent(self.limiter, lambda: self.limiter.setChecked(p.limiter_on))
        if t is None:
            self.mix_title.setText("選択トラック（なし）")
            self.cut_len.setText("トラックを選ぶと編集できます")
            return
        idx = p.index_of(t.id)
        c = self.ctrl.selected_clip() or t.first_clip()
        sel = self.ctrl.sel_range or (c.cut_in, c.cut_out)
        for w in (self.cut_a, self.cut_b):
            w.setMaximum(t.source_duration)
        if not self.cut_a.hasFocus():
            self.cut_a.set_value_silent(sel[0])
        if not self.cut_b.hasFocus():
            self.cut_b.set_value_silent(sel[1])
        pending = abs(sel[0] - c.cut_in) > 1e-6 or abs(sel[1] - c.cut_out) > 1e-6
        head = ""
        if len(t.clips) > 1:  # 分割したトラックでは、どのクリップを編集しているかを示す
            head = f"クリップ {t.ordered().index(c) + 1} / {len(t.clips)} を編集中\n"
        self.cut_len.setText(
            head + f"選択 {sel[1] - sel[0]:.3f} 秒" + ("（未適用）" if pending else "（適用済み）")
            + f"　元の長さ {t.source_duration:.1f} 秒")
        self.apply.setEnabled(pending)
        nxt = p.tracks[idx + 1] if idx + 1 < len(p.tracks) else None
        # クロスフェードで長さが決まるのは、最初のクリップのフェードインと、最後のクリップのフェードアウト
        self.fade_in.setEnabled(not (t.xfade_on and c is t.first_clip()))
        self.fade_out.setEnabled(not (nxt and nxt.xfade_on and c is t.last_clip()))
        # 最大値を先に合わせる（前のクリップの最大値で値が切り詰められないように）
        clip_len = t.clip_length(c)
        self.fade_in.set_maximum(min(MAX_FADE, max(0.1, clip_len)))
        self.fade_out.set_maximum(min(MAX_FADE, max(0.1, clip_len)))
        self.fade_in.set_value(c.fade_in)
        self.fade_out.set_value(c.fade_out)
        self._silent(self.xf_on, lambda: self.xf_on.setChecked(t.xfade_on))
        self.xf_on.setEnabled(idx > 0)
        self.xf_len.set_value(t.xfade_len)
        self.xf_len.setEnabled(t.xfade_on)
        self._silent(self.xf_curve, lambda: self.xf_curve.setCurrentIndex(self.xf_curve.findData(t.xfade_curve)))
        self.xf_curve.setEnabled(t.xfade_on)
        if idx == 0:
            self.xf_note.setText("先頭のトラックは前のトラックが無いため、クロスフェードできません")
        elif t.xfade_on:
            self.xf_note.setText(f"Track {idx} の終わりに {t.first_clip().fade_in:.1f} 秒重ねています")
        else:
            self.xf_note.setText(f"有効にすると Track {idx} の終わりに重ねて配置します")

        self.mix_title.setText(f"Track {idx + 1}：{t.name}")
        self.vol.set_value(round(t.volume * 100))
        self.pan.set_value(round(t.pan * 100))
        self._silent(self.mute, lambda: self.mute.setChecked(t.mute))
        self._silent(self.solo, lambda: self.solo.setChecked(t.solo))
        self._silent(self.in_curve, lambda: self.in_curve.setCurrentIndex(self.in_curve.findData(c.fade_in_curve)))
        self._silent(self.out_curve,
                     lambda: self.out_curve.setCurrentIndex(self.out_curve.findData(c.fade_out_curve)))
        for attr, sw in self.fx_toggles.items():
            self._silent(sw, lambda s=sw, a=attr: s.setChecked(getattr(t.effects, a)))
        for s, pattr, scale in self.fx_sliders:
            s.set_value(getattr(t.effects, pattr) * scale)

    @staticmethod
    def _silent(w: QWidget, fn: Callable[[], None]) -> None:
        w.blockSignals(True)
        fn()
        w.blockSignals(False)
