"""左下のエフェクト一覧（選択トラックのオン・オフとプリセット）。"""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenu, QPushButton, QWidget

from ..core.model import EffectSettings
from . import icons, theme
from .controller import Controller
from .widgets import NeonPanel, ToggleSwitch

# (属性名, 表示名, アイコン)
EFFECTS = (
    ("eq_on", "イコライザー (EQ)", "eq"),
    ("comp_on", "コンプレッサー", "comp"),
    ("reverb_on", "リバーブ", "cube"),
    ("nr_on", "ノイズリダクション", "noise"),
    ("pitch_on", "ピッチ変更", "pitch"),
    ("speed_on", "スピード変更", "speed"),
)

PRESETS: dict[str, EffectSettings] = {
    "BGM 用（控えめで聞きやすく）": EffectSettings(eq_on=True, eq_low=2.0, eq_high=-1.0,
                                       comp_on=True, comp_threshold=-20.0, comp_ratio=2.5),
    "動画用（声の後ろで流す）": EffectSettings(eq_on=True, eq_low=-2.0, eq_mid=-3.0, eq_high=-1.0,
                                     comp_on=True, comp_threshold=-22.0, comp_ratio=3.0),
    "店舗 BGM 用（音量をそろえる）": EffectSettings(eq_on=True, eq_low=1.0, eq_high=1.0,
                                         comp_on=True, comp_threshold=-24.0, comp_ratio=4.0),
    "声を聞きやすく": EffectSettings(eq_on=True, eq_low=-4.0, eq_mid=3.0, eq_high=2.0,
                              comp_on=True, comp_threshold=-24.0, comp_ratio=4.0, nr_on=True, nr_strength=0.5),
    "すべて解除": EffectSettings(),
}


class EffectsPanel(NeonPanel):
    def __init__(self, ctrl: Controller, parent: QWidget | None = None) -> None:
        super().__init__("エフェクト", "sparkle", parent)
        self.ctrl = ctrl
        self.busy = QLabel("処理中…")
        self.busy.setProperty("role", "small")
        self.busy.hide()
        self.preset = QPushButton("プリセット")
        self.preset.setProperty("kind", "ghost")
        self.preset.setToolTip("選択トラックにエフェクトの組み合わせを一括で設定")
        menu = QMenu(self.preset)
        for name in PRESETS:
            menu.addAction(name, lambda n=name: self.apply_preset(n))
        self.preset.setMenu(menu)
        self.preset.setStyleSheet("QPushButton::menu-indicator{width:0px;}")
        assert self.header is not None
        self.header.addWidget(self.busy)
        self.header.addWidget(self.preset)
        self.toggles: dict[str, ToggleSwitch] = {}
        for attr, label, ic in EFFECTS:
            row = QHBoxLayout()
            row.setSpacing(10)
            i = QLabel()
            i.setPixmap(icons.pixmap(ic, "#4aa3ff", 20))
            lab = QLabel(label)
            lab.setFont(theme.font(10))
            sw = ToggleSwitch()
            sw.setToolTip(f"選択トラックの{label}をオン・オフ（値は詳細編集のエフェクトタブ）")
            sw.toggled.connect(lambda on, a=attr: self._toggle(a, on))
            row.addWidget(i)
            row.addWidget(lab, 1)
            row.addWidget(sw)
            self.body.addLayout(row)
            self.toggles[attr] = sw
        self.body.addStretch(1)
        ctrl.projectChanged.connect(self.sync)
        ctrl.selectionChanged.connect(self.sync)
        ctrl.processingChanged.connect(self.busy.setVisible)
        self.sync()

    def _toggle(self, attr: str, on: bool) -> None:
        self.ctrl.edit_track(lambda t: setattr(t.effects, attr, on))

    def apply_preset(self, name: str) -> None:
        t = self.ctrl.selected()
        if t is None:
            self.ctrl.message.emit("トラックを選んでからプリセットを適用してください", "error")
            return
        fx = PRESETS[name]
        # スピードとピッチは曲の長さや音程が変わるので、プリセットでは今の設定を残す
        self.ctrl.edit_track(lambda tr: setattr(tr, "effects", replace(
            fx, speed_on=tr.effects.speed_on, speed=tr.effects.speed,
            pitch_on=tr.effects.pitch_on, pitch_semitones=tr.effects.pitch_semitones)))
        self.ctrl.message.emit(f"プリセット「{name}」を {t.name} に適用しました", "ok")

    def sync(self) -> None:
        t = self.ctrl.selected()
        for attr, sw in self.toggles.items():
            sw.blockSignals(True)
            sw.setChecked(bool(t and getattr(t.effects, attr)))
            sw.setEnabled(t is not None)
            sw.blockSignals(False)
        self.preset.setEnabled(t is not None)
