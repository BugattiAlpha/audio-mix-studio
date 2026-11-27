import numpy as np
import pytest

from audio_mix_studio.core.curves import curve_gain
from audio_mix_studio.core.engine import Engine
from audio_mix_studio.core.model import Project

SR = 44100


def ramp_source(seconds):
    """値 = 経過秒 / 100 の段差信号。どの位置の音が出たかを値から逆算できる。"""
    n = int(seconds * SR)
    v = (np.arange(n) // SR / 100).astype(np.float32)  # 1 秒ごとに 0.01 ずつ上がる
    return np.stack([v, v], axis=1)


def const_source(seconds, value=0.5):
    return np.full((int(seconds * SR), 2), value, dtype=np.float32)


def setup(*sources):
    eng = Engine()
    p = Project()
    p.limiter_on = False
    for i, src in enumerate(sources):
        path = f"s{i}.wav"
        eng.set_source(path, src)
        p.add_track(path, path, len(src) / SR)
    p.relayout()
    eng.set_project(p)
    return eng, p


def test_empty_project_is_silent_and_zero_length():
    eng = Engine()
    eng.set_project(Project())
    assert eng.total_frames() == 0
    assert eng.render().shape == (0, 2)
    assert np.all(eng.mix_block(0, 100) == 0)


def test_cut_plays_selected_range_at_position():
    eng, p = setup(ramp_source(10))
    t = p.tracks[0]
    t.clips[0].cut_in, t.clips[0].cut_out = 3.0, 5.0
    p.relayout()
    eng.set_project(p)
    assert eng.duration() == pytest.approx(2.0)
    out = eng.render()
    assert out[100, 0] == pytest.approx(0.03)  # 元音源の 3 秒目から始まる
    assert out[-100, 0] == pytest.approx(0.04)
    # 位置をずらすと先頭は無音
    t.clips[0].position = 1.0
    eng.set_project(p)
    out = eng.render()
    assert len(out) == 3 * SR and np.all(out[: SR - 1] == 0) and out[SR + 100, 0] == pytest.approx(0.03)


@pytest.mark.parametrize("curve", ["linear", "equal_power", "s_curve"])
def test_fade_values(curve):
    eng, p = setup(const_source(4, 0.5))
    t = p.tracks[0]
    t.clips[0].fade_in, t.clips[0].fade_out, t.clips[0].fade_in_curve, t.clips[0].fade_out_curve = 1.0, 2.0, curve, curve
    eng.set_project(p)
    out = eng.render()
    assert out[0, 0] == 0
    assert out[SR // 2, 0] == pytest.approx(0.5 * curve_gain(curve, np.array([0.5]))[0], abs=1e-4)
    assert out[int(1.5 * SR), 0] == pytest.approx(0.5)
    assert out[3 * SR, 0] == pytest.approx(0.5 * curve_gain(curve, np.array([0.5]))[0], abs=1e-4)
    assert abs(out[-1, 0]) < 1e-4


def test_mute_solo_volume_pan():
    eng, p = setup(const_source(1, 0.2), const_source(1, 0.3))
    a, b = p.tracks
    b.clips[0].position = 0.0
    p.relayout()
    eng.set_project(p)
    assert eng.mix_block(0, 10)[5, 0] == pytest.approx(0.5)
    a.mute = True
    eng.set_project(p)
    assert eng.mix_block(0, 10)[5, 0] == pytest.approx(0.3)
    a.mute, a.solo = False, True
    eng.set_project(p)
    assert eng.mix_block(0, 10)[5, 0] == pytest.approx(0.2)
    a.solo, a.volume, b.volume = False, 0.5, 0.0
    eng.set_project(p)
    assert eng.mix_block(0, 10)[5, 0] == pytest.approx(0.1)
    a.pan = -1.0  # 左だけ
    eng.set_project(p)
    blk = eng.mix_block(0, 10)
    assert blk[5, 0] == pytest.approx(0.1) and blk[5, 1] == 0
    p.master_volume = 0.5
    eng.set_project(p)
    assert eng.mix_block(0, 10)[5, 0] == pytest.approx(0.05)


def test_blockwise_equals_full():
    rng = np.random.default_rng(1)
    s1 = rng.uniform(-0.3, 0.3, (3 * SR, 2)).astype(np.float32)
    s2 = rng.uniform(-0.3, 0.3, (2 * SR, 2)).astype(np.float32)
    eng, p = setup(s1, s2)
    p.tracks[1].xfade_on = True
    p.tracks[1].xfade_len = 1.0
    p.tracks[0].clips[0].fade_in = 0.7
    p.relayout()
    eng.set_project(p)
    full = eng.mix_block(0, eng.total_frames())
    parts = np.concatenate([eng.mix_block(s, 777) for s in range(0, eng.total_frames(), 777)])
    np.testing.assert_allclose(parts[: len(full)], full, atol=1e-6)


def test_equal_power_crossfade_keeps_power():
    rng = np.random.default_rng(2)
    a = rng.normal(0, 0.2, (4 * SR, 2)).astype(np.float32)
    b = rng.normal(0, 0.2, (4 * SR, 2)).astype(np.float32)
    eng, p = setup(a, b)
    p.tracks[1].xfade_on, p.tracks[1].xfade_len = True, 2.0
    p.relayout()
    eng.set_project(p)
    assert eng.duration() == pytest.approx(6.0)
    out = eng.render()
    # 無相関の2曲を Equal Power で重ねると、重なりの中でもパワーがほぼ一定
    mid = out[int(2.5 * SR):int(3.5 * SR)]
    solo = out[int(0.5 * SR):int(1.5 * SR)]
    assert np.sqrt(np.mean(mid**2)) == pytest.approx(np.sqrt(np.mean(solo**2)), rel=0.08)


def test_missing_source_is_silent():
    eng = Engine()
    p = Project()
    p.add_track("nowhere.wav", "nowhere.wav", 2.0)
    eng.set_project(p)
    assert eng.total_frames() == 2 * SR
    assert np.all(eng.render() == 0)


def test_effects_cache_and_pending():
    eng, p = setup(const_source(2, 0.1))
    t = p.tracks[0]
    t.effects.speed_on, t.effects.speed = True, 2.0
    p.relayout()
    assert eng.pending(p) == [t]
    # 計算前は素の音を、スピード変更後の長さに合わせた仮の音にして返す（クリップの長さとずらさない）
    assert len(eng.processed(t, t.clips[0])) == SR
    eng.compute(t)
    assert eng.pending(p) == []
    eng.set_project(p)
    assert eng.total_frames() == SR
    t.clips[0].cut_out = 1.5  # カットを変えると再計算が必要（縮めた場合も）
    assert eng.pending(p) == [t]
    assert len(eng.processed(t, t.clips[0])) == int(0.75 * SR)  # 待つあいだの仮の音も新しい長さ


def test_render_limiter_and_clip():
    eng, p = setup(const_source(1, 0.9), const_source(1, 0.9))
    p.tracks[1].clips[0].position = 0
    p.limiter_on = False
    eng.set_project(p)
    out = eng.render()
    assert np.max(np.abs(out)) <= 1.0  # 1.8 でもクリップされる
    p.limiter_on = True
    eng.set_project(p)
    out = eng.render()
    assert np.max(np.abs(out[SR // 2:])) < 0.95


def test_render_cancel():
    eng, _ = setup(const_source(5))
    with pytest.raises(InterruptedError):
        eng.render(cancel=lambda: True)
