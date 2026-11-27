import numpy as np
import pytest
import soundfile as sf


def sine(seconds: float, sr: int = 44100, freq: float = 440.0, amp: float = 0.5, channels: int = 2):
    t = np.arange(int(seconds * sr)) / sr
    x = (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)
    if channels == 1:
        return x
    return np.stack([x] * channels, axis=1)


@pytest.fixture
def make_wav(tmp_path):
    def _make(name="tone.wav", seconds=2.0, sr=44100, freq=440.0, channels=2, data=None, subtype="PCM_16"):
        p = tmp_path / name
        if data is None:
            data = sine(seconds, sr, freq, channels=channels)
        sf.write(str(p), data, sr, subtype=subtype)
        return p

    return _make
