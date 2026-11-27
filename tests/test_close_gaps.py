"""クリップを消したあとの隙間を詰める（右クリックメニュー 2026-11-27）。"""

import math
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
import soundfile as sf  # noqa: E402
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from audio_mix_studio.app import build_app  # noqa: E402
from audio_mix_studio.core.model import Project  # noqa: E402
from audio_mix_studio.core.model import clip_frame_offset as cfo  # noqa: E402
from audio_mix_studio.ui.main_window import MainWindow  # noqa: E402
from audio_mix_studio.ui.timeline import LaneCanvas  # noqa: E402
from tests.conftest import sine  # noqa: E402

SR = 44100


def frame(x):
    return math.floor(x * SR + 0.5)


def end_frame(t, c):
    sp = t.speed_factor
    return frame(c.position) + cfo(c.cut_out, sp) - cfo(c.cut_in, sp)


def four_pieces(seconds=10.0, speed=1.0):
    """0〜10 秒の音を 2・4・6 秒で 4 つに分けたトラック（A B C D の順）。"""
    p = Project()
    p.add_track("s.wav", "s.wav", seconds)
    t = p.tracks[0]
    if speed != 1.0:
        t.effects.speed_on, t.effects.speed = True, speed
    p.relayout()
    for at in (2.0, 4.0, 6.0):
        c = next(k for k in t.clips if k.position < at / speed < t.clip_end(k))
        assert p.split_clip(t, c, at / speed) is not None
    p.relayout()
    return p, t, t.ordered()


def flush(t, prev, c):
    return end_frame(t, prev) == frame(c.position)


# ---------------------------------------------------------------- モデル
def test_gaps_lists_holes_between_clips_only():
    p, t, (a, b, c, d) = four_pieces()
    assert p.gaps(t) == []
    p.remove_clip(t, b.id)
    p.relayout()
    (g,) = p.gaps(t)
    assert g == (pytest.approx(2.0, abs=1 / SR), pytest.approx(4.0, abs=1 / SR))


def test_close_all_gaps_makes_clips_flush_and_keeps_first():
    p, t, (a, b, c, d) = four_pieces()
    p.remove_clip(t, b.id)
    d.position += 1.5  # C と D の間にも 1.5 秒の隙間
    p.relayout()
    assert len(p.gaps(t)) == 2
    assert p.close_gaps(t) == 2
    p.relayout()
    assert a.position == 0.0
    assert flush(t, a, c) and flush(t, c, d)
    assert p.gaps(t) == []
    assert t.end() == pytest.approx(8.0, abs=2 / SR)  # A 2 秒 + C 2 秒 + D 4 秒


def test_close_one_gap_ripples_later_clips_and_keeps_other_gaps():
    p, t, (a, b, c, d) = four_pieces()
    p.remove_clip(t, b.id)
    d.position += 1.5
    p.relayout()
    assert p.close_gaps(t, at=3.0) == 1  # 2〜4 秒の隙間だけ
    p.relayout()
    assert flush(t, a, c)
    assert c.position == pytest.approx(2.0, abs=1 / SR)
    assert d.position == pytest.approx(5.5, abs=1 / SR)  # 後ろのクリップも一緒に詰め、C と D の隙間は残す
    (g,) = p.gaps(t)
    assert g[1] - g[0] == pytest.approx(1.5, abs=1 / SR)


def test_close_gap_outside_any_gap_does_nothing():
    p, t, (a, b, c, d) = four_pieces()
    p.remove_clip(t, b.id)
    p.relayout()
    before = [x.position for x in t.ordered()]
    assert p.close_gaps(t, at=5.0) == 0  # クリップの上
    assert [x.position for x in t.ordered()] == before


def test_space_before_first_clip_is_not_a_gap():
    p, t, (a, b, c, d) = four_pieces()
    for x in t.clips:
        x.position += 3.0
    p.relayout()
    assert p.gaps(t) == []
    assert p.close_gaps(t) == 0
    assert t.start() == pytest.approx(3.0)


def test_overlapping_clips_are_not_gaps():
    p, t, (a, b, c, d) = four_pieces()
    p.remove_clip(t, b.id)
    c.position = 1.0  # A（0〜2 秒）に重ねる。D は 6 秒のまま → 3〜6 秒が隙間
    p.relayout()
    (g,) = p.gaps(t)
    assert g == (pytest.approx(3.0, abs=1 / SR), pytest.approx(6.0, abs=1 / SR))
    p.close_gaps(t)
    p.relayout()
    assert end_frame(t, c) == frame(d.position)
    assert c.position == 1.0  # 重なりはそのまま


def test_close_gaps_with_speed_is_frame_exact():
    p, t, (a, b, c, d) = four_pieces(speed=1.3)
    p.remove_clip(t, c.id)
    p.relayout()
    assert p.close_gaps(t) == 1
    p.relayout()
    assert flush(t, b, d)


def test_close_gaps_keeps_crossfade_with_next_track():
    p, t, (a, b, c, d) = four_pieces()
    p.add_track("s2.wav", "s2.wav", 5.0)
    nxt = p.tracks[1]
    nxt.xfade_on, nxt.xfade_len = True, 1.0
    p.remove_clip(t, b.id)
    p.relayout()
    assert nxt.start() == pytest.approx(9.0, abs=1 / SR)
    p.close_gaps(t)
    p.relayout()
    assert nxt.start() == pytest.approx(7.0, abs=1 / SR)  # 次のトラックは詰めた最後のクリップに重なり直す
    assert t.clip_end(d) - nxt.start() == pytest.approx(1.0, abs=1 / SR)


# ---------------------------------------------------------------- 右クリックメニュー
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


def choose(monkeypatch, label_start):
    seen = {}

    def fake(m, _pos):
        for a in m.actions():
            if a.text():
                seen[a.text()] = a.isEnabled()
        for a in m.actions():
            if a.text().startswith(label_start):
                return a if a.isEnabled() else None
        raise AssertionError(list(seen))

    monkeypatch.setattr(LaneCanvas, "exec_menu", staticmethod(fake))
    return seen


def with_gap(win, tmp_path, app):
    """3〜6 秒を切り取って消したトラック（0〜3 秒と 6〜10 秒の 2 つのクリップ）。"""
    path = tmp_path / "song.wav"
    sf.write(str(path), sine(10.0, amp=0.4), SR)
    c = win.ctrl
    c.load_files([str(path)], add_tracks=True)
    c.wait_idle()
    t = c.project.tracks[0]
    mid = c.split_clip(t.id, t.clips[0].id, 3.0)
    tail = c.split_clip(t.id, mid, 6.0)
    c.remove_clip(t.id, mid)
    win.timeline.fit_all()
    c.player.seek(0.0)
    app.processEvents()
    assert c.project.gaps(t)
    return t, t.clip(tail)


def right_click_lane(win, t, sec):
    tl = win.timeline
    g = tl.canvas.clip_geom(0, t, t.clips[0])
    QTest.mouseClick(tl.canvas, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier,
                     QPoint(int(round(tl.x_of(sec))), int(g["mid"])))


def test_right_click_in_gap_closes_it_as_one_undo_step(win, app, tmp_path, monkeypatch):
    t, tail = with_gap(win, tmp_path, app)
    seen = choose(monkeypatch, "この隙間を詰める")
    right_click_lane(win, t, 4.5)
    app.processEvents()
    assert seen[next(k for k in seen if k.startswith("この隙間を詰める"))] is True
    t = win.ctrl.project.tracks[0]
    assert win.ctrl.project.gaps(t) == []
    assert t.ordered()[1].position == pytest.approx(3.0, abs=1 / SR)
    win.ctrl.undo()
    t = win.ctrl.project.tracks[0]
    assert t.ordered()[1].position == pytest.approx(6.0, abs=1 / SR)


def test_gap_items_disabled_on_clip_and_without_gaps(win, app, tmp_path, monkeypatch):
    t, tail = with_gap(win, tmp_path, app)
    seen = choose(monkeypatch, "トラックを削除")
    monkeypatch.setattr(win.ctrl, "remove_track", lambda *_a: None)
    right_click_lane(win, t, 1.5)  # クリップの上
    assert seen[next(k for k in seen if k.startswith("この隙間を詰める"))] is False
    assert seen["トラックの隙間をすべて詰める"] is True
    win.ctrl.edit(lambda p: p.close_gaps(p.tracks[0]))
    seen.clear()
    right_click_lane(win, win.ctrl.project.tracks[0], 1.5)
    assert seen["トラックの隙間をすべて詰める"] is False


def test_ruler_right_click_in_gap_closes_it(win, app, tmp_path, monkeypatch):
    t, tail = with_gap(win, tmp_path, app)
    win.ctrl.select(t.id, tail.id)
    choose(monkeypatch, "この隙間を詰める")
    tl = win.timeline
    QTest.mouseClick(tl.ruler, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier,
                     QPoint(int(round(tl.x_of(4.5))), 20))
    app.processEvents()
    assert win.ctrl.project.gaps(win.ctrl.project.tracks[0]) == []


def test_gap_click_near_playhead_outside_gap_still_offers_gap(win, app, tmp_path, monkeypatch):
    t, tail = with_gap(win, tmp_path, app)
    win.ctrl.select(t.id, tail.id)  # 前側の選択範囲の端（つまみ）を隙間の入口に出さない
    tl = win.timeline
    x = tl.x_of(3.0) + 3  # 隙間の始まりの少し後ろ
    win.ctrl.player.seek(tl.t_of(x - 5))  # 再生位置は 5 px 手前（前側のクリップの中）
    app.processEvents()
    choose(monkeypatch, "この隙間を詰める")
    g = tl.canvas.clip_geom(0, t, t.clips[0])
    QTest.mouseClick(tl.canvas, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, QPoint(int(x), int(g["mid"])))
    app.processEvents()
    assert win.ctrl.project.gaps(win.ctrl.project.tracks[0]) == []


def test_clip_inside_a_longer_clip_does_not_open_a_gap():
    p, t, (a, b, c, d) = four_pieces()
    d.position = 0.0  # D（4 秒）を 0〜4 秒へ。B（2 秒）を 1〜3 秒へ置き、D の中に収める
    b.position = 1.0
    p.relayout()
    assert p.gaps(t) == []  # C（4〜6 秒）は D の終わりに続いている
    before = [x.position for x in t.clips]
    assert p.close_gaps(t) == 0
    assert [x.position for x in t.clips] == before


def test_ruler_click_in_gap_near_playhead_outside_gap_still_closes_it(win, app, tmp_path, monkeypatch):
    t, tail = with_gap(win, tmp_path, app)
    win.ctrl.select(t.id, tail.id)
    tl = win.timeline
    x = tl.x_of(3.0) + 3
    win.ctrl.player.seek(tl.t_of(x - 5))  # 再生位置は前側のクリップの中
    app.processEvents()
    choose(monkeypatch, "この隙間を詰める")
    QTest.mouseClick(tl.ruler, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, QPoint(int(x), 20))
    app.processEvents()
    assert win.ctrl.project.gaps(win.ctrl.project.tracks[0]) == []
