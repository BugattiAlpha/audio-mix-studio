"""出力設定と「書き出し開始」。"""

from __future__ import annotations

from PySide6.QtCore import QSize, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QWidget,
)

from ..core.audio_io import EXPORT_FORMATS, EXPORT_RATES
from . import icons
from .controller import Controller
from .widgets import NeonPanel


class OutputPanel(NeonPanel):
    exportRequested = Signal()

    def __init__(self, ctrl: Controller, parent: QWidget | None = None) -> None:
        super().__init__("出力設定", "output", parent)
        self.ctrl = ctrl
        g = QGridLayout()
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(8)
        g.addWidget(QLabel("出力形式："), 0, 0)
        self.fmt = QComboBox()
        for label in EXPORT_FORMATS:
            self.fmt.addItem(label)
        g.addWidget(self.fmt, 0, 1)
        g.addWidget(QLabel("サンプリングレート："), 1, 0)
        self.rate = QComboBox()
        for r in EXPORT_RATES:
            self.rate.addItem(f"{r / 1000:g} kHz", r)
        g.addWidget(self.rate, 1, 1)
        g.addWidget(QLabel("出力フォルダ："), 2, 0)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.folder = QLineEdit()
        self.folder.setToolTip("書き出したファイルの保存先（無ければ作ります）")
        self.pick = QPushButton()
        self.pick.setProperty("kind", "ghost")
        self.pick.setIcon(icons.icon("folder", "#ffc23d", 20))
        self.pick.setIconSize(QSize(20, 20))
        self.pick.setToolTip("フォルダを選ぶ")
        row.addWidget(self.folder, 1)
        row.addWidget(self.pick)
        g.addLayout(row, 2, 1)
        g.setColumnStretch(1, 1)
        self.body.addLayout(g)
        self.body.addStretch(1)
        self.start = QPushButton("  書き出し開始")
        self.start.setProperty("kind", "hero")
        self.start.setIcon(icons.icon("music", "#ffffff", 30))
        self.start.setIconSize(QSize(30, 30))
        self.start.setMinimumHeight(68)
        self.start.setToolTip("出力フォルダにミックスを書き出します（Ctrl+E）")
        self.body.addWidget(self.start)

        self.fmt.currentTextChanged.connect(
            lambda s: ctrl.edit(lambda p: setattr(p.output, "format_label", s)))
        self.rate.currentIndexChanged.connect(
            lambda _i: ctrl.edit(lambda p: setattr(p.output, "samplerate", int(self.rate.currentData()))))
        self.folder.editingFinished.connect(
            lambda: ctrl.edit(lambda p: setattr(p.output, "folder", self.folder.text().strip())))
        self.pick.clicked.connect(self._pick)
        self.start.clicked.connect(self.exportRequested.emit)
        ctrl.projectChanged.connect(self.sync)
        self.sync()

    def _pick(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "出力フォルダを選ぶ", self.folder.text())
        if d:
            self.ctrl.edit(lambda p: setattr(p.output, "folder", d))

    def sync(self) -> None:
        o = self.ctrl.project.output
        for w in (self.fmt, self.rate):
            w.blockSignals(True)
        self.fmt.setCurrentText(o.format_label)
        self.rate.setCurrentIndex(max(0, self.rate.findData(o.samplerate)))
        for w in (self.fmt, self.rate):
            w.blockSignals(False)
        if not self.folder.hasFocus():
            self.folder.setText(o.folder)
            self.folder.setCursorPosition(0)
        self.start.setEnabled(bool(self.ctrl.project.tracks))
