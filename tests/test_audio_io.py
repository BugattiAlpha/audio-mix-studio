import numpy as np
import pytest
import soundfile as sf

from audio_mix_studio.core.audio_io import (
    ENGINE_SR,
    AudioLoadError,
    load_audio,
    resample,
    write_audio,
)
from tests.conftest import sine


def test_load_wav_stereo(make_wav):
    p = make_wav(seconds=2.0)
    x, info = load_audio(p)
    assert x.dtype == np.float32 and x.shape == (2 * ENGINE_SR, 2)
    assert info.fmt == "WAV" and info.duration == pytest.approx(2.0)
    assert info.bitrate_kbps == 1411  # 44.1k * 2ch * 16bit
    assert info.samplerate == 44100 and info.channels == 2


def test_load_mono_48k_becomes_stereo_44k(make_wav):
    p = make_wav(seconds=1.5, sr=48000, channels=1)
    x, info = load_audio(p)
    assert x.shape[1] == 2
    assert len(x) / ENGINE_SR == pytest.approx(1.5, abs=1e-3)
    np.testing.assert_array_equal(x[:, 0], x[:, 1])
    assert info.samplerate == 48000 and info.channels == 1


def test_load_8bit_wav(make_wav):
    p = make_wav(seconds=0.5, subtype="PCM_U8")
    x, _ = load_audio(p)
    assert np.abs(x).max() == pytest.approx(0.5, abs=0.02)


def test_load_unsupported_and_broken(tmp_path):
    bad = tmp_path / "x.ogg"
    bad.write_bytes(b"123")
    with pytest.raises(AudioLoadError, match="対応していない"):
        load_audio(bad)
    broken = tmp_path / "broken.mp3"
    broken.write_bytes(b"\x00" * 100)
    with pytest.raises(AudioLoadError):
        load_audio(broken)
    with pytest.raises(AudioLoadError, match="見つかりません"):
        load_audio(tmp_path / "missing.wav")


@pytest.mark.parametrize("fmt,subtype,bitrate", [("mp3", None, 320), ("mp3", None, 128), ("wav", "PCM_24", None),
                                                 ("flac", "PCM_16", None), ("wav", "FLOAT", None)])
def test_write_roundtrip(tmp_path, fmt, subtype, bitrate):
    x = sine(2.0)
    p = tmp_path / f"out.{fmt}"
    write_audio(p, x, 44100, fmt, subtype, bitrate)
    y, info = load_audio(p)
    assert info.duration == pytest.approx(2.0, abs=0.06)
    # 波形の大きさが保たれている
    assert np.sqrt(np.mean(y**2)) == pytest.approx(np.sqrt(np.mean(x**2)), rel=0.05)
    if fmt != "mp3":
        assert sf.info(str(p)).subtype == subtype


def test_mp3_bitrate_differs(tmp_path):
    x = sine(3.0, freq=1000)
    a, b = tmp_path / "a.mp3", tmp_path / "b.mp3"
    write_audio(a, x, 44100, "mp3", bitrate=128)
    write_audio(b, x, 44100, "mp3", bitrate=320)
    assert b.stat().st_size > a.stat().st_size * 2


def test_resample_length():
    x = sine(1.0)
    assert len(resample(x, 44100, 48000)) == 48000
    assert len(resample(x, 44100, 96000)) == 96000
    assert resample(x, 44100, 44100) is not None
