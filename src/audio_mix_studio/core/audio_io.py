"""音源の読み込み・書き出し・サンプルレート変換。

読み込みは libsndfile（soundfile）で行う。MP3 の書き出しはビットレートを指定できる pedalboard を使う。
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

ENGINE_SR = 44100
SUPPORTED_EXTS = (".mp3", ".wav", ".flac")


class AudioLoadError(Exception):
    """音源を読めなかったとき。メッセージは画面にそのまま出す日本語。"""


@dataclass(frozen=True)
class SourceInfo:
    path: str
    name: str
    fmt: str  # "MP3" / "WAV" / "FLAC"
    duration: float  # 秒（作業レート換算後の長さ）
    samplerate: int  # 元ファイルのサンプルレート
    channels: int  # 元ファイルのチャンネル数
    bitrate_kbps: int | None  # 元ファイルの平均ビットレート（概算）


def resample(x: np.ndarray, sr_from: int, sr_to: int) -> np.ndarray:
    """(frames, ch) の配列のサンプルレートを変換する。"""
    if sr_from == sr_to or len(x) == 0:
        return x.astype(np.float32, copy=False)
    frac = Fraction(sr_to, sr_from).limit_denominator(1000)
    y = resample_poly(x, frac.numerator, frac.denominator, axis=0)
    return y.astype(np.float32, copy=False)


def to_stereo(x: np.ndarray) -> np.ndarray:
    if x.ndim == 1:
        x = x[:, None]
    if x.shape[1] == 1:
        return np.repeat(x, 2, axis=1)
    if x.shape[1] > 2:
        return x[:, :2]
    return x


def load_audio(path: str | os.PathLike) -> tuple[np.ndarray, SourceInfo]:
    """音源を読み、作業レート (44.1 kHz)・ステレオ・float32 の (frames, 2) 配列で返す。"""
    p = Path(path)
    if p.suffix.lower() not in SUPPORTED_EXTS:
        raise AudioLoadError(f"対応していない形式です（MP3・WAV・FLAC のみ）: {p.name}")
    if not p.exists():
        raise AudioLoadError(f"ファイルが見つかりません: {p}")
    try:
        info = sf.info(str(p))
        data, sr = sf.read(str(p), dtype="float32", always_2d=True)
    except Exception as e:  # libsndfile は壊れたファイルで様々な例外を出す
        raise AudioLoadError(f"読み込めませんでした: {p.name}（{e}）") from e
    if len(data) == 0:
        raise AudioLoadError(f"音声データが空です: {p.name}")
    data = to_stereo(data)
    data = resample(data, sr, ENGINE_SR)
    data = np.ascontiguousarray(data, dtype=np.float32)
    src_dur = len(data) / ENGINE_SR
    bitrate = None
    if src_dur > 0:
        bitrate = int(round(p.stat().st_size * 8 / src_dur / 1000))
    fmt = p.suffix.lower().lstrip(".").upper()
    if fmt == "WAV" or fmt == "FLAC":
        # 非圧縮・可逆はファイルサイズからの概算より理論値のほうが分かりやすい
        bits = {"PCM_16": 16, "PCM_24": 24, "PCM_32": 32, "FLOAT": 32, "DOUBLE": 64, "PCM_U8": 8, "PCM_S8": 8}
        b = bits.get(info.subtype)
        if fmt == "WAV" and b:
            bitrate = int(round(sr * info.channels * b / 1000))
    return data, SourceInfo(
        path=str(p),
        name=p.name,
        fmt=fmt,
        duration=src_dur,
        samplerate=int(sr),
        channels=int(info.channels),
        bitrate_kbps=bitrate,
    )


# 書き出し形式: 表示名 -> (拡張子, subtype, mp3 ビットレート)
EXPORT_FORMATS: dict[str, tuple[str, str | None, int | None]] = {
    "MP3 (320kbps)": ("mp3", None, 320),
    "MP3 (256kbps)": ("mp3", None, 256),
    "MP3 (192kbps)": ("mp3", None, 192),
    "MP3 (128kbps)": ("mp3", None, 128),
    "WAV (16-bit)": ("wav", "PCM_16", None),
    "WAV (24-bit)": ("wav", "PCM_24", None),
    "WAV (32-bit float)": ("wav", "FLOAT", None),
    "FLAC (16-bit)": ("flac", "PCM_16", None),
    "FLAC (24-bit)": ("flac", "PCM_24", None),
}
EXPORT_RATES = (44100, 48000, 96000)


def write_audio(path: str | os.PathLike, x: np.ndarray, sr: int, fmt: str,
                subtype: str | None = None, bitrate: int | None = None) -> None:
    """(frames, 2) の float 配列を書き出す。"""
    x = np.ascontiguousarray(x, dtype=np.float32)
    if fmt == "mp3":
        from pedalboard.io import AudioFile

        with AudioFile(str(path), "w", sr, x.shape[1], quality=int(bitrate or 320)) as f:
            f.write(x.T)
        return
    if fmt in ("wav", "flac"):
        sf.write(str(path), x, sr, subtype=subtype or "PCM_16", format=fmt.upper())
        return
    raise ValueError(f"未知の書き出し形式: {fmt}")


def frames_for(seconds: float, sr: int = ENGINE_SR) -> int:
    return int(math.floor(seconds * sr + 0.5))
