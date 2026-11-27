import json

import pytest

from audio_mix_studio.core.history import History
from audio_mix_studio.core.model import MIN_CLIP, Project, Track


def make_project(*durations):
    p = Project()
    for i, d in enumerate(durations):
        p.add_track(f"C:/music/s{i}.wav", f"s{i}.wav", d)
    p.relayout()
    return p


def test_add_track_appends_after_previous():
    p = make_project(10, 20, 5)
    assert [t.clips[0].position for t in p.tracks] == [0, 10, 30]
    assert [t.color_index for t in p.tracks] == [0, 1, 2]
    assert p.duration() == 35
    assert p.tracks[0].clips[0].cut_out == 10


def test_roundtrip_json():
    p = make_project(10, 20)
    t = p.tracks[1]
    t.clips[0].cut_in, t.clips[0].cut_out, t.clips[0].fade_in, t.volume, t.pan = 2, 12, 1.5, 0.8, -0.3
    t.effects.eq_on, t.effects.eq_low = True, 4.0
    p.relayout()
    q = Project.from_dict(json.loads(json.dumps(p.to_dict())))
    assert q.to_dict() == p.to_dict()


def test_from_dict_rejects_other_version():
    with pytest.raises(ValueError):
        Project.from_dict({"version": 99})
    with pytest.raises(ValueError):
        Project.from_dict([])


def test_from_dict_tolerates_unknown_and_missing_keys():
    d = make_project(10).to_dict()
    d["tracks"][0]["unknown"] = 1
    del d["tracks"][0]["pan"]
    q = Project.from_dict(d)
    assert q.tracks[0].pan == 0.0


def test_crossfade_places_and_sets_fades():
    p = make_project(10, 20)
    t = p.tracks[1]
    t.xfade_on, t.xfade_len, t.xfade_curve = True, 2.0, "s_curve"
    p.relayout()
    assert t.clips[0].position == pytest.approx(8.0)
    assert t.clips[0].fade_in == pytest.approx(2.0) and p.tracks[0].clips[0].fade_out == pytest.approx(2.0)
    assert p.tracks[0].clips[0].fade_out_curve == "s_curve" and t.clips[0].fade_in_curve == "s_curve"
    # 前のトラックをカットすると追従する
    p.tracks[0].clips[0].cut_out = 6
    p.relayout()
    assert t.clips[0].position == pytest.approx(4.0)


def test_crossfade_longer_than_previous_is_limited():
    p = make_project(1.0, 20)
    t = p.tracks[1]
    t.xfade_on, t.xfade_len = True, 5.0
    p.relayout()
    assert t.clips[0].position == pytest.approx(0.0)
    assert t.clips[0].fade_in == pytest.approx(1.0)


def test_first_track_cannot_crossfade():
    p = make_project(10)
    p.tracks[0].xfade_on = True
    p.relayout()
    assert p.tracks[0].xfade_on is False


def test_clamp_invalid_values():
    p = make_project(10)
    t = p.tracks[0]
    t.clips[0].cut_in, t.clips[0].cut_out = 9.99, 3  # 開始 >= 終了
    t.clips[0].fade_in, t.clips[0].fade_out = 50, 50
    t.volume, t.pan, t.clips[0].position = 9, -5, -3
    p.relayout()
    assert t.clips[0].cut_in <= 10 - MIN_CLIP and t.clips[0].cut_out - t.clips[0].cut_in >= MIN_CLIP - 1e-9
    assert t.clips[0].cut_out <= 10
    assert t.clips[0].fade_in + t.clips[0].fade_out <= t.length() + 1e-9
    assert (t.volume, t.pan, t.clips[0].position) == (1.5, -1.0, 0.0)


def test_speed_changes_length():
    p = make_project(10)
    t = p.tracks[0]
    t.effects.speed_on, t.effects.speed = True, 2.0
    assert t.length() == pytest.approx(5.0)
    t.clips[0].cut_in = 4
    assert t.clips[0].source_origin(t.speed_factor) == pytest.approx(-2.0)


def test_track_defaults_cut_out_to_duration():
    assert Track("a", "a", 7.5).clips[0].cut_out == 7.5


def test_history_undo_redo():
    h = History(limit=3)
    h.reset({"v": 0})
    assert not h.can_undo()
    assert h.push({"v": 1})
    assert not h.push({"v": 1})  # 同じ状態は記録しない
    h.push({"v": 2})
    assert h.undo() == {"v": 1}
    assert h.undo() == {"v": 0}
    assert h.undo() is None
    assert h.redo() == {"v": 1}
    h.push({"v": 9})  # やり直しの枝を捨てる
    assert not h.can_redo()
    h.push({"v": 10})
    h.push({"v": 11})
    # limit=3 なので古いものから消える
    assert h.undo() == {"v": 10} and h.undo() == {"v": 9} and h.undo() is None


def test_history_returns_copies():
    h = History()
    s = {"a": [1]}
    h.reset(s)
    s["a"].append(2)
    assert h.current() == {"a": [1]}
