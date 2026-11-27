"""詳細編集パネルの中身が、長いトラック名でもパネルの幅に収まること（右側の見切れ 2026-11-27）。"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QScrollArea  # noqa: E402

from audio_mix_studio.app import build_app  # noqa: E402
from audio_mix_studio.ui.main_window import MainWindow  # noqa: E402

LONG_NAME = "27 会えなくても（WISE feat.西野カナ）Remastered 2026 Extended Version.mp3"


@pytest.fixture(scope="module")
def app():
    return build_app([])


@pytest.fixture
def win(app):
    w = MainWindow()
    w.resize(1536, 1024)
    w.show()
    app.processEvents()
    yield w
    w.ctrl.dirty = False
    w.close()


def test_detail_tabs_fit_panel_width_with_long_name(win, app):
    c = win.ctrl
    # 音源を読み込まずにトラックだけ作る（2 本目を選んでクロスフェードの説明文も出す）
    c.edit(lambda p: p.add_track("C:/music/" + LONG_NAME, LONG_NAME, 300.0))
    c.edit(lambda p: p.add_track("C:/music/" + LONG_NAME, LONG_NAME, 300.0))
    c.select(c.project.tracks[1].id)
    app.processEvents()
    tabs = win.detail.tabs
    for i in range(tabs.count()):
        tabs.setCurrentIndex(i)
        app.processEvents()
        area = tabs.widget(i)
        assert isinstance(area, QScrollArea)
        page = area.widget()
        vw = area.viewport().width()
        assert page.minimumSizeHint().width() <= vw, (tabs.tabText(i), page.minimumSizeHint().width(), vw)
        assert page.width() <= vw, (tabs.tabText(i), page.width(), vw)
    # 長い名前は省略して表示し、全体はツールチップで読める
    assert LONG_NAME in win.detail.mix_title.toolTip()


def test_header_name_never_exceeds_two_lines(win):
    from PySide6.QtGui import QFontMetrics

    from audio_mix_studio.ui.timeline import HEADER_W, two_lines

    fm = QFontMetrics(win.font())
    width = HEADER_W - 24
    for name in (LONG_NAME, "a b c d e f g h i j k l m n o p q r s t u v w x y z " * 3, "短い名前.wav",
                 "Remastered 2026 Extended Version Remastered 2026 Extended Version.mp3"):
        text = two_lines(fm, name, width)
        lines = text.split("\n")
        assert len(lines) <= 2
        assert all(fm.horizontalAdvance(ln) <= width for ln in lines)


def test_elided_label_tooltip_only_when_shortened(app):
    from audio_mix_studio.ui.widgets import ElidedLabel

    lab = ElidedLabel("短い")
    lab.resize(200, 30)
    lab.repaint()
    assert lab.toolTip() == ""
    lab.setText(LONG_NAME)
    lab.repaint()
    assert lab.toolTip() == LONG_NAME


def test_no_export_button_in_title_bar(win):
    assert not hasattr(win.title, "export")
    assert win.output.start.isVisibleTo(win)
