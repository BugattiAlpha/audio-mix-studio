"""トラックごとのエフェクト処理とマスターリミッター。

処理順: ノイズリダクション → EQ → コンプレッサー → ピッチ／スピード → リバーブ
配列は (frames, 2) の float32。pedalboard へは (channels, frames) で渡す。
"""

from __future__ import annotations

import numpy as np
import pedalboard as pb
from scipy.ndimage import uniform_filter1d
from scipy.signal import istft, stft

from .model import EffectSettings


def _pb(board: pb.Pedalboard, x: np.ndarray, sr: int) -> np.ndarray:
    y = board(np.ascontiguousarray(x.T, dtype=np.float32), sr)
    return np.ascontiguousarray(y.T, dtype=np.float32)


def reduce_noise(x: np.ndarray, sr: int, strength: float) -> np.ndarray:
    """スペクトルゲートによるノイズ軽減。

    いちばん静かな時間帯（全フレームの下位 20%）の周波数ごとの平均の大きさをノイズの目安とし、
    それを差し引くゲイン（スペクトル減算）を掛ける。完全には消さず下限を残す（音のにごりを避ける）。
    """
    if strength <= 0 or len(x) < 4096:
        return x
    nper = 2048
    out = np.empty_like(x)
    over = 1.0 + 2.0 * strength  # ノイズの見積もりを何倍で差し引くか
    floor = 0.1 + 0.9 * (1.0 - strength)
    for ch in range(x.shape[1]):
        _, _, z = stft(x[:, ch], fs=sr, nperseg=nper, noverlap=nper * 3 // 4)
        mag = np.abs(z)
        energy = np.sum(mag**2, axis=0)
        quiet = energy <= np.percentile(energy, 20)
        noise = np.mean(mag[:, quiet], axis=1, keepdims=True)
        mask = np.clip(1.0 - over * noise / (mag + 1e-12), floor, 1.0)
        # 時間方向に軽くならしてチリチリ音（ミュージカルノイズ）を抑える
        mask = uniform_filter1d(mask, size=3, axis=1, mode="nearest")
        _, y = istft(z * mask, fs=sr, nperseg=nper, noverlap=nper * 3 // 4)
        y = y[: len(x)]
        if len(y) < len(x):
            y = np.pad(y, (0, len(x) - len(y)))
        out[:, ch] = y
    return out.astype(np.float32)


def process_track_audio(x: np.ndarray, sr: int, fx: EffectSettings) -> np.ndarray:
    """エフェクトを掛けた新しい配列を返す（オフなら入力をそのまま返す）。"""
    if not fx.active() or len(x) == 0:
        return x
    y = x
    if fx.nr_on:
        y = reduce_noise(y, sr, fx.nr_strength)
    chain: list = []
    if fx.eq_on:
        chain += [
            pb.LowShelfFilter(cutoff_frequency_hz=200, gain_db=fx.eq_low),
            pb.PeakFilter(cutoff_frequency_hz=1000, gain_db=fx.eq_mid, q=0.9),
            pb.HighShelfFilter(cutoff_frequency_hz=5000, gain_db=fx.eq_high),
        ]
    if fx.comp_on:
        chain.append(pb.Compressor(threshold_db=fx.comp_threshold, ratio=max(1.0, fx.comp_ratio),
                                   attack_ms=10, release_ms=150))
    if chain:
        y = _pb(pb.Pedalboard(chain), y, sr)
    speed = fx.speed if fx.speed_on else 1.0
    semis = fx.pitch_semitones if fx.pitch_on else 0.0
    if speed != 1.0 or semis != 0.0:
        # 音程を保ったまま速さを変える（ピッチ変更も同時に行う）
        z = pb.time_stretch(np.ascontiguousarray(y.T, dtype=np.float32), float(sr),
                            stretch_factor=float(speed), pitch_shift_in_semitones=float(semis))
        y = np.ascontiguousarray(z.T, dtype=np.float32)
        want = int(round((len(x)) / speed))
        if len(y) > want:
            y = y[:want]
        elif len(y) < want:
            y = np.pad(y, ((0, want - len(y)), (0, 0)))
    if fx.reverb_on:
        y = _pb(pb.Pedalboard([pb.Reverb(room_size=fx.reverb_room, wet_level=fx.reverb_wet,
                                         dry_level=1.0 - 0.4 * fx.reverb_wet)]), y, sr)
    return np.ascontiguousarray(y, dtype=np.float32)


class MasterLimiter:
    """マスターのピークリミッター（上限 -1 dBFS）。上限を超えない音には一切手を加えない。

    pedalboard の Limiter は小さな音まで持ち上げる（実測で 0.4 の正弦波が 0.59 になる）ため使わない。
    64 サンプルごとに「上限 ÷ ピーク」を目標ゲインとし、下げるときは即座に、戻すときは release_ms で
    なめらかに戻す。区間内はゲインを直線でつなぎ、最後に上限で頭を切って確実に超えないようにする。
    再生中はブロックごとに状態（いまのゲイン）を持ち越す。
    """

    SUB = 64

    def __init__(self, sr: int, ceiling_db: float = -1.0, release_ms: float = 150.0) -> None:
        self.sr = sr
        self.ceiling = float(10 ** (ceiling_db / 20))
        self._rel = 1.0 - float(np.exp(-self.SUB / (sr * release_ms / 1000)))
        self._g = 1.0

    def reset(self) -> None:
        self._g = 1.0

    def process(self, x: np.ndarray) -> np.ndarray:
        n = len(x)
        if n == 0:
            return x
        sub = self.SUB
        k = -(-n // sub)
        peak = np.abs(x).max(axis=1)
        peak = np.pad(peak, (0, k * sub - n)).reshape(k, sub).max(axis=1)
        if self._g >= 1.0 and peak.max() <= self.ceiling:
            return x  # 上限に届かず、ゲインも戻りきっている
        target = np.minimum(1.0, self.ceiling / np.maximum(peak, 1e-12))
        ends = np.empty(k)
        starts = np.empty(k)
        g = self._g
        for j in range(k):
            t = target[j]
            rise = g + (1.0 - g) * self._rel
            if t < g:  # 下げるときは区間の頭から目標まで下げる（行き過ぎないように）
                starts[j] = t
                g = t
            else:
                starts[j] = g
                g = min(t, rise)
            ends[j] = g
        self._g = g
        frac = (np.arange(sub) + 1) / sub
        gains = (starts[:, None] + (ends - starts)[:, None] * frac[None, :]).reshape(-1)[:n]
        y = x * gains[:, None].astype(np.float32)
        np.clip(y, -self.ceiling, self.ceiling, out=y)
        return y.astype(np.float32, copy=False)
