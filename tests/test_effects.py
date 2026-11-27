import numpy as np
import pytest

from audio_mix_studio.core.effects import MasterLimiter, process_track_audio, reduce_noise
from audio_mix_studio.core.model import EffectSettings
from tests.conftest import sine

SR = 44100


def rms(x):
    return float(np.sqrt(np.mean(np.square(x))))


def test_off_returns_input_unchanged():
    x = sine(1.0)
    assert process_track_audio(x, SR, EffectSettings()) is x


@pytest.mark.parametrize(
    "kw",
    [
        dict(eq_on=True, eq_low=6.0),
        dict(eq_on=True, eq_high=-8.0),
        dict(comp_on=True, comp_threshold=-30, comp_ratio=6),
        dict(reverb_on=True, reverb_wet=0.5),
        dict(pitch_on=True, pitch_semitones=5),
    ],
)
def test_each_effect_changes_signal(kw):
    x = sine(1.0, freq=150) + sine(1.0, freq=6000, amp=0.2)
    y = process_track_audio(x, SR, EffectSettings(**kw))
    assert y.shape == x.shape
    assert np.max(np.abs(y - x)) > 0.01


def test_eq_low_boost_raises_low_band():
    x = sine(1.0, freq=80, amp=0.2)
    y = process_track_audio(x, SR, EffectSettings(eq_on=True, eq_low=6.0))
    assert rms(y[SR // 2:]) / rms(x[SR // 2:]) == pytest.approx(10 ** (6 / 20), rel=0.15)


def test_compressor_reduces_loud_signal():
    x = sine(1.0, amp=0.9)
    y = process_track_audio(x, SR, EffectSettings(comp_on=True, comp_threshold=-24, comp_ratio=8))
    assert rms(y[SR // 2:]) < rms(x[SR // 2:]) * 0.6


@pytest.mark.parametrize("speed", [2.0, 0.5, 1.25])
def test_speed_changes_length_keeps_pitch(speed):
    x = sine(2.0, freq=440)
    y = process_track_audio(x, SR, EffectSettings(speed_on=True, speed=speed))
    assert len(y) == int(round(len(x) / speed))
    # 音程（ゼロ交差の数から求める周波数）が保たれる
    mid = y[len(y) // 4: 3 * len(y) // 4, 0]
    crossings = np.count_nonzero(np.diff(np.signbit(mid)))
    freq = crossings / 2 / (len(mid) / SR)
    assert freq == pytest.approx(440, rel=0.03)


def test_noise_reduction_lowers_noise_floor():
    rng = np.random.default_rng(0)
    noise = (rng.normal(0, 0.02, (SR * 3, 2))).astype(np.float32)
    x = noise.copy()
    x[SR:2 * SR] += sine(1.0, freq=500, amp=0.5)
    y = reduce_noise(x, SR, 0.8)
    assert rms(y[: SR // 2]) < rms(x[: SR // 2]) * 0.5  # 静かな区間のノイズが減る
    assert rms(y[SR + 2000:2 * SR - 2000]) == pytest.approx(rms(x[SR + 2000:2 * SR - 2000]), rel=0.1)


def test_limiter_keeps_below_ceiling():
    x = sine(1.0, amp=1.8)
    lim = MasterLimiter(SR)
    y = np.concatenate([lim.process(x[i:i + 1024]) for i in range(0, len(x), 1024)])
    assert np.max(np.abs(y[SR // 4:])) < 1.0


@pytest.mark.parametrize("amp", [0.1, 0.4, 0.85])
def test_limiter_leaves_signals_below_ceiling_untouched(amp):
    x = sine(1.0, amp=amp)
    lim = MasterLimiter(SR)
    y = np.concatenate([lim.process(x[i:i + 1024]) for i in range(0, len(x), 1024)])
    np.testing.assert_array_equal(y, x)


def test_limiter_recovers_after_peak():
    loud = sine(0.5, amp=1.6)
    quiet = sine(1.5, amp=0.3)
    x = np.concatenate([loud, quiet])
    lim = MasterLimiter(SR)
    y = np.concatenate([lim.process(x[i:i + 1024]) for i in range(0, len(x), 1024)])
    assert np.max(np.abs(y)) <= 10 ** (-1 / 20) + 1e-6
    # 1 秒たてば元の大きさに戻っている
    assert np.max(np.abs(y[-SR // 2:])) == pytest.approx(0.3, rel=0.01)
