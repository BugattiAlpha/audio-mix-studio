import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from audio_mix_studio.ui.widgets import Knob, SliderSpin, TimeEdit, amp_to_frac  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_slider_spin_sync(qapp):
    w = SliderSpin(0, 30, 2.0, decimals=1)
    live, commits = [], []
    w.valueChanged.connect(live.append)
    w.committed.connect(commits.append)
    assert w.slider.value() == 20
    # スライダーのドラッグ中は live のみ、離したら確定
    w.slider.setSliderDown(True)
    w.slider.setValue(35)
    assert w.spin.value() == pytest.approx(3.5) and live == [3.5] and commits == []
    w.slider.setSliderDown(False)  # Qt が sliderReleased を出す
    assert commits == [3.5]
    # 数値入力からスライダーへ
    w.spin.setValue(7.2)
    assert w.slider.value() == 72 and live[-1] == pytest.approx(7.2) and commits[-1] == pytest.approx(7.2)
    # 外からの反映ではシグナルを出さない
    n = len(live)
    w.set_value(1.0)
    assert w.slider.value() == 10 and len(live) == n


def test_time_edit_format_and_parse(qapp):
    t = TimeEdit()
    t.setValue(150.0)
    assert t.text() == "02:30.000"
    t.lineEdit().setText("1:15.25")
    t.interpretText()
    assert t.value() == pytest.approx(75.25)
    t.setMaximum(100)
    assert t.validate("02:30.000", 0)[0].name == "Intermediate"
    assert t.validate("abc", 0)[0].name == "Invalid"


def test_knob_clamps_and_emits(qapp):
    k = Knob(-1, 1, 0, bipolar=True)
    got = []
    k.valueChanged.connect(got.append)
    k.setValue(5, emit=True)
    assert k.value() == 1 and got == [1]


def test_amp_to_frac():
    assert amp_to_frac(1.0) == 1.0 and amp_to_frac(0) == 0.0
    assert amp_to_frac(10 ** (-30 / 20)) == pytest.approx(0.5)
