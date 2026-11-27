import numpy as np
import pytest

from audio_mix_studio.core.curves import CURVES, curve_gain
from audio_mix_studio.core.timefmt import format_time, parse_time


def test_format_time_minutes():
    assert format_time(90.5) == "01:30.500"
    assert format_time(0) == "00:00.000"
    assert format_time(225.7) == "03:45.700"


def test_format_time_hours():
    assert format_time(75.25, hours=True) == "00:01:15.250"
    assert format_time(3725.0, hours=True) == "01:02:05.000"


def test_format_time_negative_clamped_and_rounding():
    assert format_time(-3) == "00:00.000"
    # 59.9996 は 60.000 に繰り上がる（"00:60.000" にしない）
    assert format_time(59.9996) == "01:00.000"


@pytest.mark.parametrize(
    "text,expected",
    [("02:30.000", 150.0), ("1:15.25", 75.25), ("75.25", 75.25), ("00:01:15.250", 75.25), (" 3 ", 3.0),
     ("2,5", 2.5)],
)
def test_parse_time(text, expected):
    assert parse_time(text) == pytest.approx(expected)


@pytest.mark.parametrize("text", ["", "abc", "1:2:3:4", "-5", "1:75"])
def test_parse_time_invalid(text):
    with pytest.raises(ValueError):
        parse_time(text)


def test_roundtrip():
    for v in (0.0, 1.234, 59.999, 61.5, 600.125):
        assert parse_time(format_time(v)) == pytest.approx(v, abs=1e-3)


def test_curves_endpoints_and_monotonic():
    x = np.linspace(0, 1, 101)
    for kind in CURVES:
        g = curve_gain(kind, x)
        assert g[0] == pytest.approx(0.0, abs=1e-9)
        assert g[-1] == pytest.approx(1.0)
        assert np.all(np.diff(g) >= -1e-12)


def test_equal_power_constant_power():
    x = np.linspace(0, 1, 257)
    g_in = curve_gain("equal_power", x)
    g_out = curve_gain("equal_power", 1 - x)
    np.testing.assert_allclose(g_in**2 + g_out**2, 1.0, atol=1e-9)


def test_linear_constant_amplitude():
    x = np.linspace(0, 1, 11)
    np.testing.assert_allclose(curve_gain("linear", x) + curve_gain("linear", 1 - x), 1.0)


def test_curve_clips_input_and_unknown_kind():
    assert curve_gain("linear", np.array([-1.0, 2.0])).tolist() == [0.0, 1.0]
    with pytest.raises(ValueError):
        curve_gain("bogus", np.array([0.5]))
