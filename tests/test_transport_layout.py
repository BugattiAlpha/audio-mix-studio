"""再生中に時刻表示が変わっても、右隣の音量欄・ボタンが動かないこと（ちらつきの不具合 2026-11-27）。

画面を出さないテスト環境のフォントは数字の字幅がそろっていて揺れが再現しないため、
「時刻表示の幅が固定で、どの数字の並びでも収まる」ことと、「時刻を変えても右隣が動かない」ことの両方を見る。
実機の Segoe UI での揺れは scripts/measure_transport_jitter.py で測った（修正前 16 px、修正後 0 px）。
"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QPoint  # noqa: E402

from audio_mix_studio.app import build_app  # noqa: E402
from audio_mix_studio.core.timefmt import format_time  # noqa: E402
from audio_mix_studio.ui.main_window import MainWindow  # noqa: E402

SAMPLES = (0.0, 11.111, 189.5, 1111.111, 888.888, 3088.808, 2000.0)


@pytest.fixture(scope="module")
def app():
    return build_app([])


@pytest.fixture
def win(app):
    w = MainWindow()
    w.resize(1536, 1024)
    w.show()
    w.ctrl.project.add_track("a.wav", "a", 3600.0)
    w.ctrl.engine.set_project(w.ctrl.project)
    app.processEvents()
    yield w
    w.ctrl.dirty = False  # 閉じるときに保存の確認を出さない
    w.close()


def fits(label, text):
    return label.fontMetrics().horizontalAdvance(text) <= label.width()


def test_time_labels_have_fixed_width_that_fits_any_digits(win):
    tr = win.transport
    tr.refresh()
    for lab in (tr.time, tr.total):
        assert lab.minimumWidth() == lab.maximumWidth() > 0  # 幅が固定されている
    assert tr.time.width() == tr.total.width()  # 総時間は時刻の右端の下にそろう
    for d in "0123456789":
        assert fits(tr.time, f"{d}{d}:{d}{d}:{d}{d}.{d}{d}{d}")
        assert fits(tr.total, f"/ {d}{d}:{d}{d}.{d}{d}{d}")


def test_controls_do_not_move_while_time_changes(win, app):
    tr = win.transport
    positions = set()
    for sec in SAMPLES:
        win.ctrl.player.seek(sec)
        tr.refresh()
        app.processEvents()
        positions.add((tr.vol.mapTo(tr, QPoint(0, 0)).x(), tr.zoom_in.mapTo(tr, QPoint(0, 0)).x()))
    assert len(positions) == 1, positions


def test_long_total_duration_is_not_clipped(win, app):
    c = win.ctrl
    c.project.tracks[0].source_duration = 1000 * 60 + 5  # 1000 分を超える総時間
    c.project.tracks[0].clips[0].cut_out = 1000 * 60 + 5
    c.engine.set_project(c.project)
    tr = win.transport
    tr.refresh()
    app.processEvents()
    text = f"/ {format_time(c.engine.duration())}"
    assert tr.total.text() == text and text.startswith("/ 1000:")
    assert fits(tr.total, text)
