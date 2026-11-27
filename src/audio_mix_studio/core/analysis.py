"""レベル・スペクトラム・波形表示用の計算。"""

from __future__ import annotations

import numpy as np

SILENCE_DB = -90.0


def to_db(v: float) -> float:
    return float(20 * np.log10(v)) if v > 1e-9 else SILENCE_DB


def peak_db(x: np.ndarray) -> float:
    return to_db(float(np.max(np.abs(x)))) if x.size else SILENCE_DB


def rms_db(x: np.ndarray) -> float:
    return to_db(float(np.sqrt(np.mean(np.square(x, dtype=np.float64))))) if x.size else SILENCE_DB


def spectrum_bands(x: np.ndarray, sr: int, n_bands: int = 48,
                   fmin: float = 30.0, fmax: float = 18000.0) -> np.ndarray:
    """モノラルにまとめた信号を対数間隔の帯域に分け、各帯域の大きさ (dB) を返す。"""
    if x.ndim == 2:
        x = x.mean(axis=1)
    if len(x) < 256:
        return np.full(n_bands, SILENCE_DB)
    win = np.hanning(len(x))
    spec = np.abs(np.fft.rfft(x * win)) / (np.sum(win) / 2)
    freqs = np.fft.rfftfreq(len(x), 1 / sr)
    edges = np.geomspace(fmin, min(fmax, sr / 2), n_bands + 1)
    out = np.empty(n_bands)
    for i in range(n_bands):
        m = (freqs >= edges[i]) & (freqs < edges[i + 1])
        v = spec[m].max() if np.any(m) else spec[np.argmin(np.abs(freqs - edges[i]))]
        out[i] = to_db(float(v))
    return out


def waveform_peaks(x: np.ndarray, bins: int) -> tuple[np.ndarray, np.ndarray]:
    """波形を bins 個の区間に分け、各区間の最小値・最大値を返す（モノラルにまとめる）。"""
    if bins <= 0 or len(x) == 0:
        return np.zeros(max(bins, 0)), np.zeros(max(bins, 0))
    mono = x.mean(axis=1) if x.ndim == 2 else x
    edges = np.linspace(0, len(mono), bins + 1).astype(np.int64)
    idx = np.minimum(edges[:-1], len(mono) - 1)
    mins = np.minimum.reduceat(mono, idx)
    maxs = np.maximum.reduceat(mono, idx)
    # 区間が空（音源が bins より短い）ときは reduceat がその位置の値を返すので、そのままでよい
    return mins.astype(np.float32), maxs.astype(np.float32)
