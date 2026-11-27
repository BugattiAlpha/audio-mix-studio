"""クリップの分割と削除（右クリックメニュー・クリックで選んで削除 2026-11-27）。"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import json  # noqa: E402

import numpy as np  # noqa: E402
import pytest  # noqa: E402
import soundfile as sf  # noqa: E402
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from audio_mix_studio.app import build_app  # noqa: E402
from audio_mix_studio.core.engine import Engine  # noqa: E402
from audio_mix_studio.core.model import MAX_CLIPS, Project, Track  # noqa: E402
from audio_mix_studio.ui.main_window import MainWindow, _ExportJob  # noqa: E402
from audio_mix_studio.ui.timeline import LaneCanvas  # noqa: E402
from tests.conftest import sine  # noqa: E402

SR = 44100


def ramp_source(seconds):
    """値 = 経過秒 / 100 の段差信号。どの位置の音が出たかを値から逆算できる。"""
    n = int(seconds * SR)
    v = (np.arange(n) // SR / 100).astype(np.float32)
    return np.stack([v, v], axis=1)


def one_track(seconds=10.0):
    eng = Engine()
    p = Project()
    p.limiter_on = False
    eng.set_source("s.wav", ramp_source(seconds))
    p.add_track("s.wav", "s.wav", seconds)
    p.relayout()
    eng.set_project(p)
    return eng, p, p.tracks[0]


# ---------------------------------------------------------------- モデル
def test_split_divides_clip_and_keeps_outer_fades():
    _eng, p, t = one_track()
    c = t.clips[0]
    c.fade_in, c.fade_out = 1.0, 2.0
    tail = p.split_clip(t, c, 4.0)
    assert tail is not None and len(t.clips) == 2
    assert (c.cut_in, c.cut_out, c.position) == (0.0, pytest.approx(4.0), 0.0)
    assert (tail.cut_in, tail.cut_out, tail.position) == (pytest.approx(4.0), 10.0, pytest.approx(4.0))
    # 外側のフェードは引き継ぎ、分けた所にはフェードを付けない
    assert (c.fade_in, c.fade_out) == (1.0, 0.0)
    assert (tail.fade_in, tail.fade_out) == (0.0, 2.0)
    assert tail.id != c.id


def test_split_respects_speed():
    _eng, p, t = one_track()
    t.effects.speed_on, t.effects.speed = True, 2.0  # タイムライン上は 5 秒
    tail = p.split_clip(t, t.clips[0], 2.0)  # タイムラインの 2 秒 = 元音源の 4 秒
    assert tail.cut_in == pytest.approx(4.0) and tail.position == pytest.approx(2.0)
    assert t.end() == pytest.approx(5.0)


@pytest.mark.parametrize("at", [0.0, 0.05, 9.95, 10.0, -1.0, 11.0])
def test_split_refuses_near_or_outside_edges(at):
    _eng, p, t = one_track()
    assert p.split_clip(t, t.clips[0], at) is None
    assert len(t.clips) == 1 and t.clips[0].cut_out == 10.0


def test_split_refuses_beyond_max_clips():
    _eng, p, t = one_track(1000.0)
    while len(t.clips) < MAX_CLIPS:
        last = t.last_clip()
        assert p.split_clip(t, last, last.position + 1.0) is not None
    assert p.split_clip(t, t.first_clip(), 0.5) is None


def test_remove_clip_never_removes_last():
    _eng, p, t = one_track()
    tail = p.split_clip(t, t.clips[0], 5.0)
    assert p.remove_clip(t, tail.id) == [] and len(t.clips) == 1
    assert p.remove_clip(t, t.clips[0].id) is None and len(t.clips) == 1


def test_v1_project_opens_as_one_clip():
    v1 = {"version": 1, "name": "old", "tracks": [{
        "source_path": "a.wav", "name": "a", "source_duration": 8.0, "id": "trk1",
        "cut_in": 1.0, "cut_out": 6.0, "position": 3.0, "fade_in": 0.5, "fade_out": 1.0,
        "fade_in_curve": "linear", "fade_out_curve": "s_curve", "volume": 0.7,
    }]}
    p = Project.from_dict(v1)
    t = p.tracks[0]
    assert t.id == "trk1" and t.volume == 0.7 and len(t.clips) == 1
    c = t.clips[0]
    assert (c.cut_in, c.cut_out, c.position, c.fade_in, c.fade_out) == (1.0, 6.0, 3.0, 0.5, 1.0)
    assert (c.fade_in_curve, c.fade_out_curve) == ("linear", "s_curve")
    assert c.id != "trk1"


def test_v2_roundtrip_keeps_clips():
    _eng, p, t = one_track()
    tail = p.split_clip(t, t.clips[0], 4.0)
    tail.position = 7.0
    q = Project.from_dict(json.loads(json.dumps(p.to_dict())))
    qt = q.tracks[0]
    assert [(c.id, c.cut_in, c.cut_out, c.position) for c in qt.clips] == \
           [(c.id, c.cut_in, c.cut_out, c.position) for c in t.clips]


def test_crossfade_uses_last_clip_of_previous_and_moves_all_clips():
    p = Project()
    a = p.add_track("a.wav", "a", 10.0)
    b = p.add_track("b.wav", "b", 10.0)
    head_tail = p.split_clip(a, a.clips[0], 4.0)
    head_tail.position = 10.0  # A の後ろ側（6 秒ぶん）を 6 秒右へ → A は 16 秒で終わる
    b_tail = p.split_clip(b, b.clips[0], 15.0)  # B は 10..15 と 15..20
    b.xfade_on, b.xfade_len = True, 2.0
    p.relayout()
    first = b.first_clip()
    assert first.position == pytest.approx(14.0)  # A の最後のクリップ（16 秒で終わる）に 2 秒重ねる
    assert b_tail.position == pytest.approx(19.0)  # 2 つ目のクリップも同じだけずれる
    assert head_tail.fade_out == pytest.approx(2.0) and first.fade_in == pytest.approx(2.0)
    assert a.clips[0].fade_out == 0.0  # A の前側のクリップは重ならない


# ---------------------------------------------------------------- エンジン
def test_split_without_moving_sounds_the_same():
    eng, p, t = one_track()
    before = eng.render().copy()
    p.split_clip(t, t.clips[0], 3.5)
    p.relayout()
    eng.set_project(p)
    np.testing.assert_array_equal(eng.render(), before)


def test_deleting_middle_clip_leaves_silence_and_moved_clip_plays_there():
    eng, p, t = one_track()
    mid = p.split_clip(t, t.clips[0], 3.0)
    tail = p.split_clip(t, mid, 6.0)
    p.remove_clip(t, mid.id)
    tail.position = 12.0
    p.relayout()
    eng.set_project(p)
    y = eng.render()
    assert len(y) == 16 * SR
    assert y[int(2.5 * SR), 0] == pytest.approx(0.02)  # 前側はそのまま
    assert np.all(y[int(3.0 * SR):int(12.0 * SR)] == 0)  # 消した所と、動かした所の前は無音
    assert y[int(12.5 * SR), 0] == pytest.approx(0.06)  # 元の 6 秒目の音が 12 秒目から鳴る


def test_effects_computed_once_per_track_and_sliced_per_clip():
    eng, p, t = one_track()
    t.effects.eq_on = True
    eng.set_project(p)
    assert eng.pending(p) == [t]
    assert eng.compute(t) is True
    tail = p.split_clip(t, t.clips[0], 4.0)
    assert eng.pending(p) == []  # 分割しても使う範囲は同じなので計算し直さない
    assert len(eng.processed(t, t.clips[0])) == 4 * SR and len(eng.processed(t, tail)) == 6 * SR
    mid = p.split_clip(t, t.clips[0], 2.0)
    p.remove_clip(t, mid.id)  # 真ん中を消しても使う範囲（0..10 秒）は同じなので計算し直さない
    assert eng.pending(p) == []
    p.remove_clip(t, tail.id)  # 範囲が縮んだら計算し直す（切り落とした音の余韻を残さない）
    assert eng.pending(p) == [t]
    eng.compute(t)
    t.effects.eq_low = 3.0  # エフェクトを変えると計算し直す
    assert eng.pending(p) == [t]
    p.tracks.clear()
    eng.drop_unused(p)
    assert t.id not in eng._cache


# ---------------------------------------------------------------- 画面
@pytest.fixture(scope="module")
def app():
    return build_app([])


@pytest.fixture
def win(app, tmp_path):
    p = tmp_path / "song.wav"
    sf.write(str(p), sine(10.0, amp=0.4), SR)
    w = MainWindow()
    w.resize(1536, 1024)
    w.show()
    app.processEvents()
    w.ctrl.load_files([str(p)], add_tracks=True)
    w.ctrl.wait_idle()
    app.processEvents()
    yield w
    w.ctrl.dirty = False
    w.close()


def choose(monkeypatch, label_start):
    """QMenu.exec を、指定した文字で始まる項目を選んだことにする。項目の有効・無効も記録する。"""
    seen = {}

    def fake_exec(menu, *_a):
        for a in menu.actions():
            if a.text():
                seen[a.text()] = a.isEnabled()
        for a in menu.actions():
            if a.text().startswith(label_start):
                return a if a.isEnabled() else None
        raise AssertionError(f"メニューに {label_start} がありません: {list(seen)}")

    monkeypatch.setattr(LaneCanvas, "exec_menu", staticmethod(lambda m, _pos: fake_exec(m)))
    return seen


def lane_point(win, t, sec):
    cv = win.timeline.canvas
    g = cv.clip_geom(0, t, t.clips[0])
    return QPoint(int(round(win.timeline.x_of(sec))), int(g["mid"]))


def test_right_click_split_here_then_click_and_delete(win, app, monkeypatch):
    c = win.ctrl
    cv = win.timeline.canvas
    t = c.project.tracks[0]
    seen = choose(monkeypatch, "ここで分割")
    pt = lane_point(win, t, 4.0)
    QTest.mouseClick(cv, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, pt)
    app.processEvents()
    assert seen and all(v for k, v in seen.items() if not k.startswith(("再生位置で分割", "この隙間", "トラックの隙間")))
    assert len(t.clips) == 2
    head, tail = t.ordered()
    assert head.cut_out == pytest.approx(4.0, abs=2 / win.timeline.pps)
    assert c.selected_clip_id == tail.id  # 分けた後ろ側を選ぶ
    assert c.sel_range == (tail.cut_in, tail.cut_out)
    # 前側をクリックで選ぶ → Delete で前側だけ消える（後ろ側は位置そのまま）
    QTest.mouseClick(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, lane_point(win, t, 1.0))
    app.processEvents()
    assert c.selected_clip_id == head.id
    tail_pos = tail.position
    win.delete_clicked()
    app.processEvents()
    assert [x.id for x in t.clips] == [tail.id] and tail.position == pytest.approx(tail_pos)
    assert c.selected_clip_id == tail.id
    assert len(c.project.tracks) == 1
    # Undo で戻る
    c.undo()
    assert len(c.project.tracks[0].clips) == 2


def test_right_click_delete_clip_menu(win, app, monkeypatch):
    c = win.ctrl
    cv = win.timeline.canvas
    t = c.project.tracks[0]
    tail_id = c.split_clip(t.id, t.clips[0].id, 6.0)
    choose(monkeypatch, "このクリップを削除")
    QTest.mouseClick(cv, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, lane_point(win, t, 8.0))
    app.processEvents()
    t = c.project.tracks[0]
    assert [x.id for x in t.clips] != [tail_id] and len(t.clips) == 1
    assert t.clips[0].cut_out == pytest.approx(6.0)


def test_split_at_playhead_menu(win, app, monkeypatch):
    c = win.ctrl
    cv = win.timeline.canvas
    t = c.project.tracks[0]
    c.player.seek(7.0)
    choose(monkeypatch, "再生位置で分割")
    QTest.mouseClick(cv, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, lane_point(win, t, 2.0))
    app.processEvents()
    assert sorted(round(x.cut_in, 3) for x in t.clips) == [0.0, 7.0]


def test_right_click_outside_clip_disables_split_here(win, app, monkeypatch):
    c = win.ctrl
    cv = win.timeline.canvas
    t = c.project.tracks[0]
    seen = choose(monkeypatch, "トラックを削除")
    QTest.mouseClick(cv, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, lane_point(win, t, 12.0))
    app.processEvents()
    here = next(k for k in seen if k.startswith("ここで分割"))
    assert seen[here] is False and seen["このクリップを削除"] is False
    assert c.project.tracks == []  # 「トラックを削除」は効く


def test_deleting_only_clip_removes_track(win, app):
    c = win.ctrl
    win.delete_clicked()
    app.processEvents()
    assert c.project.tracks == []


def test_split_rejected_shows_message(win):
    c = win.ctrl
    t = c.project.tracks[0]
    msgs = []
    c.message.connect(lambda m, k: msgs.append(k))
    assert c.split_clip(t.id, t.clips[0].id, 0.02) is None
    assert msgs == ["error"] and len(t.clips) == 1


def test_detail_panel_edits_selected_clip(win, app):
    c = win.ctrl
    t = c.project.tracks[0]
    tail_id = c.split_clip(t.id, t.clips[0].id, 5.0)
    app.processEvents()
    d = win.detail
    assert "クリップ 2 / 2" in d.cut_len.text()
    d.fade_out.spin.setValue(1.5)
    app.processEvents()
    tail = t.clip(tail_id)
    head = next(x for x in t.clips if x.id != tail_id)
    assert tail.fade_out == pytest.approx(1.5) and head.fade_out == 0.0
    # カットの適用も選んだクリップだけに効く
    c.set_sel_range(6.0, 8.0)
    assert c.apply_cut()
    assert (tail.cut_in, tail.cut_out) == (pytest.approx(6.0), pytest.approx(8.0))
    assert tail.position == pytest.approx(6.0)  # 元の 6 秒目はタイムラインの 6 秒目のまま
    assert (head.cut_in, head.cut_out) == (0.0, pytest.approx(5.0))


def test_drag_moves_only_the_grabbed_clip(win, app):
    c = win.ctrl
    tl = win.timeline
    cv = tl.canvas
    t = c.project.tracks[0]
    tail_id = c.split_clip(t.id, t.clips[0].id, 5.0)
    app.processEvents()
    head = next(x for x in t.clips if x.id != tail_id)
    start = lane_point(win, t, 7.5)
    dx = int(2.0 * tl.pps)
    QTest.mousePress(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    QTest.mouseMove(cv, start + QPoint(dx // 2, 0))
    QTest.mouseMove(cv, start + QPoint(dx, 0))
    QTest.mouseRelease(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start + QPoint(dx, 0))
    assert t.clip(tail_id).position == pytest.approx(7.0, abs=2 / tl.pps)
    assert head.position == 0.0


def test_export_with_effects_after_split(win, tmp_path):
    c = win.ctrl
    t = c.project.tracks[0]
    c.edit_track(lambda tr: setattr(tr.effects, "eq_on", True))
    tail_id = c.split_clip(t.id, t.clips[0].id, 4.0)
    c.edit(lambda p: setattr(p.tracks[0].clip(tail_id), "position", 6.0))
    c.project.output.format_label = "WAV (16-bit)"
    out = tmp_path / "split.wav"
    job = _ExportJob(c, out)
    done = []
    job.signals.done.connect(done.append)
    job.run()
    assert done == [str(out)] and job.failed_names == []
    y, sr = sf.read(str(out))
    assert len(y) == 12 * sr
    assert np.max(np.abs(y[int(4.2 * sr):int(5.8 * sr)])) == 0  # 動かしてできた隙間は無音
    assert np.max(np.abs(y[int(7 * sr):int(8 * sr)])) > 0.1


def test_track_from_dict_copy_keeps_clip_ids():
    p = Project()
    t = p.add_track("a.wav", "a", 10.0)
    p.split_clip(t, t.clips[0], 5.0)
    u = Track.from_dict(t.to_dict())
    assert [c.id for c in u.clips] == [c.id for c in t.clips]


# ---------------------------------------------------------------- レビュー指摘（2026-11-27）
def xfade_pair():
    p = Project()
    p.limiter_on = False
    a = p.add_track("a.wav", "a", 10.0)
    b = p.add_track("b.wav", "b", 10.0)
    b.xfade_on, b.xfade_len = True, 2.0
    p.relayout()
    return p, a, b


def test_split_inside_crossfade_overlap_is_refused():
    p, a, b = xfade_pair()
    assert b.clips[0].position == pytest.approx(8.0)
    assert p.split_refusal(b, b.clips[0], 8.5) is not None
    assert p.split_clip(b, b.clips[0], 8.5) is None
    assert p.split_clip(a, a.clips[0], 9.5) is None  # 前のトラックの重なり側も同じ
    # 重なりの外なら分けられ、位置もクロスフェードも変わらない
    assert p.split_clip(b, b.clips[0], 12.0) is not None
    p.relayout()
    assert b.first_clip().position == pytest.approx(8.0) and b.first_clip().fade_in == pytest.approx(2.0)
    assert p.split_clip(a, a.clips[0], 5.0) is not None
    p.relayout()
    assert b.first_clip().position == pytest.approx(8.0) and a.last_clip().fade_out == pytest.approx(2.0)


def test_split_seam_is_frame_exact_for_arbitrary_positions():
    rng = np.random.default_rng(0)
    from audio_mix_studio.core.audio_io import frames_for
    for _ in range(500):
        p = Project()
        t = p.add_track("a.wav", "a", 30.0)
        c = t.clips[0]
        c.position = float(rng.uniform(0, 50))
        c.cut_in, c.cut_out = float(rng.uniform(0, 5)), float(rng.uniform(20, 30))
        at = c.position + float(rng.uniform(0.5, 14.0))
        tail = p.split_clip(t, c, at)
        assert tail is not None
        head_frames = frames_for(c.cut_out) - frames_for(c.cut_in)
        assert frames_for(c.position) + head_frames == frames_for(tail.position)


@pytest.mark.parametrize("fx", ["reverb_on", "comp_on"])
def test_split_with_effects_sounds_the_same(fx):
    eng, p, t = one_track()
    t.clips[0].position = 1.2345678
    setattr(t.effects, fx, True)
    p.relayout()
    eng.set_project(p)
    eng.compute(t)
    eng.set_project(p)
    before = eng.render().copy()
    p.split_clip(t, t.clips[0], 4.56789)
    p.relayout()
    assert eng.pending(p) == []
    eng.set_project(p)
    np.testing.assert_array_equal(eng.render(), before)


def test_removing_crossfade_clip_turns_crossfade_off_and_keeps_positions():
    p, a, b = xfade_pair()
    tail = p.split_clip(b, b.clips[0], 14.0)
    pos = tail.position
    off = p.remove_clip(b, b.first_clip().id)
    p.relayout()
    assert off == [b] and b.xfade_on is False
    assert tail.position == pytest.approx(pos) and tail.fade_in == 0.0
    # 前のトラックの最後のクリップを消すと、次のトラックのクロスフェードを切る
    p, a, b = xfade_pair()
    p.split_clip(a, a.clips[0], 4.0)
    off = p.remove_clip(a, a.last_clip().id)
    p.relayout()
    assert off == [b] and b.xfade_on is False and b.clips[0].position == pytest.approx(8.0)


def test_v2_clip_without_cut_out_uses_whole_source():
    d = {"version": 2, "tracks": [{"source_path": "a.wav", "name": "a", "source_duration": 8.0,
                                   "clips": [{"position": 0}]}]}
    p = Project.from_dict(d)
    assert p.tracks[0].clips[0].cut_out == 8.0  # 読み込み（relayout）で解決する
    # 画面側で作った「終わりまで」のクリップも、整合の処理で解決する
    from audio_mix_studio.core.model import Clip
    p.tracks[0].clips.append(Clip(cut_in=2.0, position=20.0))
    p.relayout()
    assert p.tracks[0].clips[1].cut_out == 8.0


def test_right_click_during_drag_is_ignored(win, app, monkeypatch):
    c = win.ctrl
    tl = win.timeline
    cv = tl.canvas
    t = c.project.tracks[0]
    tail_id = c.split_clip(t.id, t.clips[0].id, 5.0)
    app.processEvents()
    called = []
    monkeypatch.setattr(LaneCanvas, "exec_menu", staticmethod(lambda m, _pos: called.append(1)))
    start = lane_point(win, t, 7.5)
    dx = int(2.0 * tl.pps)
    n_hist = len(c.history._states)
    QTest.mousePress(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    QTest.mouseMove(cv, start + QPoint(dx // 2, 0))
    QTest.mouseMove(cv, start + QPoint(dx, 0))
    QTest.mousePress(cv, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, start + QPoint(dx, 0))
    QTest.mouseRelease(cv, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, start + QPoint(dx, 0))
    QTest.mouseRelease(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start + QPoint(dx, 0))
    assert called == []
    assert t.clip(tail_id).position == pytest.approx(7.0, abs=2 / tl.pps)
    assert len(c.history._states) == n_hist + 1 and c.dirty  # ドラッグは確定して履歴に残る


def test_dragging_later_clip_cannot_pass_crossfaded_first_clip(win, app, tmp_path):
    c = win.ctrl
    tl = win.timeline
    cv = tl.canvas
    p2 = tmp_path / "second.wav"
    sf.write(str(p2), sine(10.0, amp=0.4), SR)
    c.load_files([str(p2)], add_tracks=True)
    c.wait_idle()
    t2 = c.project.tracks[1]
    c.edit_track(lambda tr: setattr(tr, "xfade_on", True), t2.id)
    first = t2.first_clip()
    assert first.position == pytest.approx(8.0)
    tail_id = c.split_clip(t2.id, first.id, 14.0)
    tl.fit_all()
    app.processEvents()
    tail = t2.clip(tail_id)
    g = cv.clip_geom(1, t2, tail)
    start = QPoint(int((g["x0"] + g["x1"]) / 2), int(g["mid"]))
    dx = -int(12.0 * tl.pps)
    QTest.mousePress(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    QTest.mouseMove(cv, start + QPoint(dx // 2, 0))
    QTest.mouseMove(cv, start + QPoint(dx, 0))
    QTest.mouseMove(cv, start + QPoint(dx - 5, 0))
    QTest.mouseRelease(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start + QPoint(dx - 5, 0))
    assert t2.first_clip() is first and first.position == pytest.approx(8.0)
    assert t2.xfade_len == pytest.approx(2.0) and first.fade_in == pytest.approx(2.0)
    assert tail.position == pytest.approx(8.0, abs=0.01) and tail.fade_in == 0.0


def test_split_at_prefers_a_clip_that_can_be_split(win):
    c = win.ctrl
    t = c.project.tracks[0]
    tail_id = c.split_clip(t.id, t.clips[0].id, 5.0)
    # 後ろ側（5 秒）を 0.95 秒へ動かして前側に重ねる：再生位置 5.9 は後ろ側の終わり（5.95）から 0.05 秒、前側では中ほど
    c.edit(lambda p: setattr(p.tracks[0].clip(tail_id), "position", 0.95))
    head = next(x for x in t.clips if x.id != tail_id)
    c.edit(lambda p: setattr(head, "cut_out", 8.0))
    assert c.project.split_refusal(t, t.clip(tail_id), 5.9) is not None
    assert c.split_at(t.id, 5.9) is not None
    assert len(t.clips) == 3 and head.cut_out == pytest.approx(5.9, abs=1e-3)


# ---------------------------------------------------------------- 2 回目のレビュー指摘（2026-11-27）
def test_seam_stays_frame_exact_after_crossfade_moves_track():
    from audio_mix_studio.core.audio_io import frames_for
    rng = np.random.default_rng(1)
    for _ in range(200):
        p = Project()
        a = p.add_track("a.wav", "a", 10.0)
        b = p.add_track("b.wav", "b", 20.0)
        a.clips[0].cut_out = float(rng.uniform(5, 10))
        b.xfade_on, b.xfade_len = True, 2.0
        p.relayout()
        head = b.clips[0]
        tail = p.split_clip(b, head, head.position + float(rng.uniform(3, 15)))
        assert tail is not None
        b.xfade_len = float(rng.uniform(0.1, 4.0))  # 重なりを変えるとトラック全体がずれる
        a.clips[0].cut_out = float(rng.uniform(5, 10))
        p.relayout()
        head_frames = frames_for(head.cut_out) - frames_for(head.cut_in)
        assert frames_for(head.position) + head_frames == frames_for(tail.position)


def test_split_inside_fade_is_refused():
    _eng, p, t = one_track()
    c = t.clips[0]
    c.fade_in, c.fade_out = 5.0, 2.0
    assert "フェード" in p.split_refusal(t, c, 3.0)
    assert "フェード" in p.split_refusal(t, c, 9.0)
    assert p.split_clip(t, c, 3.0) is None and len(t.clips) == 1
    assert p.split_refusal(t, c, 6.0) is None


def test_split_margin_is_checked_in_source_time_too():
    _eng, p, t = one_track()
    t.effects.speed_on, t.effects.speed = True, 0.5  # タイムライン上は 2 倍の長さ
    c = t.clips[0]
    at = c.position + 0.15  # タイムラインでは 0.15 秒内側、元音源では 0.075 秒
    assert p.split_refusal(t, c, at) is not None
    assert p.split_clip(t, c, at) is None


def test_crossfade_clip_change_clears_leftover_fade():
    p = Project()
    a = p.add_track("a.wav", "a", 10.0)
    b = p.add_track("b.wav", "b", 10.0)
    b.xfade_on, b.xfade_len = True, 2.0
    p.relayout()
    old_last = a.clips[0]
    other = p.split_clip(a, old_last, 4.0)  # 後ろ側 other が最後のクリップになり、フェードアウトを受け継ぐ
    p.relayout()
    assert a.xf_out_clip == other.id and old_last.fade_out == 0.0
    # 前側を後ろ側より後ろへ動かすと、クロスフェードは前側に移り、後ろ側に残ったフェードは消える
    old_last.position = 20.0
    p.relayout()
    assert a.last_clip() is old_last and old_last.fade_out == pytest.approx(2.0)
    assert other.fade_out == 0.0
    # 自分の最初のクリップが替わったときも同じ（フェードインの残りを消す）
    first = b.clips[0]
    tail = p.split_clip(b, first, b.clips[0].position + 5.0)
    p.relayout()
    tail.position = 0.5  # 最初のクリップより前へ（カット適用などで起こりうる）
    p.relayout()
    assert b.first_clip() is tail and b.xf_in_clip == tail.id
    assert first.fade_in == 0.0 and tail.fade_in == pytest.approx(2.0)
    # クロスフェードを切っただけなら、フェードは普通のフェードとして残す
    b.xfade_on = False
    p.relayout()
    assert tail.fade_in == pytest.approx(2.0) and b.xf_in_clip == ""


def test_last_clip_of_crossfaded_into_track_cannot_be_dragged_before_others(win, app, tmp_path):
    c = win.ctrl
    tl = win.timeline
    cv = tl.canvas
    p2 = tmp_path / "second.wav"
    sf.write(str(p2), sine(10.0, amp=0.4), SR)
    c.load_files([str(p2)], add_tracks=True)
    c.wait_idle()
    t1, t2 = c.project.tracks
    c.edit_track(lambda tr: setattr(tr, "xfade_on", True), t2.id)
    tail_id = c.split_clip(t1.id, t1.clips[0].id, 5.0)
    tl.fit_all()
    app.processEvents()
    tail = t1.clip(tail_id)
    head = next(x for x in t1.clips if x.id != tail_id)
    g = cv.clip_geom(0, t1, tail)
    start = QPoint(int((g["x0"] + g["x1"]) / 2), int(g["mid"]))
    dx = -int(8.0 * tl.pps)
    QTest.mousePress(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    QTest.mouseMove(cv, start + QPoint(dx // 2, 0))
    QTest.mouseMove(cv, start + QPoint(dx, 0))
    QTest.mouseRelease(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start + QPoint(dx, 0))
    assert t1.last_clip() is tail and t1.clip_end(tail) > t1.clip_end(head)
    assert head.fade_out == 0.0


def test_pressing_without_moving_does_not_shift_clip(win, app, tmp_path):
    # 次のトラックが重なっているトラックで、最後のクリップと同時に終わるクリップを押して少しだけ動かす
    c = win.ctrl
    cv = win.timeline.canvas
    p2 = tmp_path / "second.wav"
    sf.write(str(p2), sine(10.0, amp=0.4), SR)
    c.load_files([str(p2)], add_tracks=True)
    c.wait_idle()
    t1, t2 = c.project.tracks
    c.edit_track(lambda tr: setattr(tr, "xfade_on", True), t2.id)
    tail_id = c.split_clip(t1.id, t1.clips[0].id, 5.0)
    head = next(x for x in t1.clips if x.id != tail_id)

    def arrange(_p):
        head.cut_out, head.position = 10.0, 1.0  # A: 1..11
        t1.clip(tail_id).position = 6.0  # B: 6..11（同時に終わり、後ろにあるので B が最後）
    c.edit(arrange)
    win.timeline.fit_all()
    app.processEvents()
    assert t1.last_clip().id == tail_id
    g = cv.clip_geom(0, t1, head)
    pt = QPoint(int(g["x0"] + 10), int(g["mid"]))
    QTest.mousePress(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pt)
    QTest.mouseMove(cv, pt + QPoint(4, 0))
    QTest.mouseMove(cv, pt)
    QTest.mouseRelease(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pt)
    assert head.position == pytest.approx(1.0)


# ---------------------------------------------------------------- 3 回目のレビュー指摘（2026-11-27）
@pytest.mark.parametrize("speed", [0.5, 0.73, 1.37, 2.0])
def test_speed_change_after_split_keeps_seam_and_scales_gaps(speed):
    from audio_mix_studio.core.audio_io import frames_for
    from audio_mix_studio.core.model import clip_frame_offset
    p = Project()
    t = p.add_track("a.wav", "a", 60.0)
    p.relayout()
    head = t.clips[0]
    head.position, head.cut_in = 0.3333337, 0.7777771  # 端数のある値で、伸縮の丸めでは継ぎ目が揃わないようにする
    p.relayout()
    tail = p.split_clip(t, head, 30.1234567)
    far = p.split_clip(t, tail, 45.0)
    far.position = 50.0  # 5 秒あけて置いた 3 つ目
    p.relayout()
    start_tail = tail.position
    t.effects.speed_on, t.effects.speed = True, speed
    p.relayout()
    sp = t.speed_factor

    def end_frame(c):
        return frames_for(c.position) + clip_frame_offset(c.cut_out, sp) - clip_frame_offset(c.cut_in, sp)

    assert end_frame(head) == frames_for(tail.position)  # 続いていたクリップは継ぎ目のまま
    anchor = head.position
    assert far.position == pytest.approx(anchor + (50.0 - anchor) / speed)  # 離れていたクリップは距離を伸縮
    # 戻すと元どおり（継ぎ目もフレーム単位で一致）
    t.effects.speed_on = False
    p.relayout()
    assert frames_for(tail.position) == frames_for(start_tail) and far.position == pytest.approx(50.0)


def test_loaded_project_does_not_rescale_clips():
    p = Project()
    t = p.add_track("a.wav", "a", 60.0)
    t.effects.speed_on, t.effects.speed = True, 1.5
    p.relayout()
    tail = p.split_clip(t, t.clips[0], 10.0)
    tail.position = 30.0
    p.relayout()
    d = p.to_dict()
    d["tracks"][0].pop("laid_speed")  # 記録の無い（古い）ファイルでも動かさない
    q = Project.from_dict(d)
    assert [c.position for c in q.tracks[0].ordered()] == pytest.approx([0.0, 30.0])


def test_placeholder_while_computing_keeps_split_seam():
    eng = Engine()
    p = Project()
    p.limiter_on = False
    eng.set_source("s.wav", np.full((20 * SR, 2), 0.25, dtype=np.float32))
    t = p.add_track("s.wav", "s.wav", 20.0)
    t.effects.speed_on, t.effects.speed = True, 1.37
    p.relayout()
    p.split_clip(t, t.clips[0], 6.0)
    p.relayout()
    eng.set_project(p)
    assert eng.pending(p) == [t]  # まだ計算していない
    y = eng.render()
    body = y[: int(t.end() * SR) - 2]
    assert np.max(np.abs(body)) == pytest.approx(0.25)  # 重なり（0.5）も隙間（0）もない
    assert np.min(np.abs(body)) == pytest.approx(0.25)


def test_trim_recomputes_effects_without_cut_audio_tail():
    eng = Engine()
    p = Project()
    p.limiter_on = False
    src = np.zeros((20 * SR, 2), dtype=np.float32)
    src[: 5 * SR] = sine(5.0, amp=0.8)  # 大きな前奏、あとは無音
    eng.set_source("s.wav", src)
    t = p.add_track("s.wav", "s.wav", 20.0)
    t.effects.reverb_on, t.effects.reverb_wet = True, 0.6
    p.relayout()
    eng.compute(t)
    t.clips[0].cut_in = 5.0  # 前奏を切り落とす
    p.relayout()
    assert eng.pending(p) == [t]
    eng.compute(t)
    eng.set_project(p)
    y = eng.processed(t, t.clips[0])
    assert np.max(np.abs(y[: SR // 2])) < 1e-3  # 切り落とした前奏の余韻が残らない


def test_crossfade_fades_stay_stable_over_relayouts():
    p = Project()
    a = p.add_track("a.wav", "a", 10.0)
    b = p.add_track("b.wav", "b", 10.0)
    a.clips[0].position, a.clips[0].fade_in = 0.123456789, 8.0
    b.xfade_on, b.xfade_len = True, 5.0
    p.relayout()
    first = (a.clips[0].fade_in, a.clips[0].fade_out, b.clips[0].fade_in, b.clips[0].position)
    for _ in range(5):
        p.relayout()
    assert (a.clips[0].fade_in, a.clips[0].fade_out, b.clips[0].fade_in, b.clips[0].position) == first
    assert a.clips[0].fade_in + a.clips[0].fade_out <= a.clip_length(a.clips[0]) + 1e-9
