"""合成エンジン。プレビュー再生と書き出しは同じ mix_block を通す。

- トラックごとに「クリップが使う範囲 → エフェクト（スピード含む）」を計算してキャッシュし、クリップはそこから切り出す
- 合成時はブロック単位で「フェード × 音量 × パン」を掛けて足し、マスター音量を掛ける
- 再生スレッドは set_project で作った不変の計画（_Plan のタプル）だけを読む。差し替えは参照の代入で行う
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from .audio_io import ENGINE_SR, frames_for
from .curves import curve_gain
from .effects import MasterLimiter, process_track_audio
from .model import Clip, Project, Track, clip_frame_offset

BLOCK = 65536


@dataclass(frozen=True)
class _Plan:
    track_id: str
    audio: np.ndarray  # (n, 2)
    start: int  # タイムライン上の開始フレーム
    n: int
    fade_in: int
    fade_out: int
    in_curve: str
    out_curve: str
    gain_l: float
    gain_r: float


class Engine:
    def __init__(self, sr: int = ENGINE_SR) -> None:
        self.sr = sr
        self._sources: dict[str, np.ndarray] = {}
        self._cache: dict[str, tuple] = {}  # トラック id → (鍵, 音, その音の速さ, 範囲の始め, 範囲の終わり)
        self._lock = threading.RLock()
        self._plans: tuple[_Plan, ...] = ()
        self._master = 1.0
        self._limiter_on = True
        self._total = 0
        self.collect_levels = False  # True なら mix_block がトラックごとのピークを levels に残す（ミキサー表示用）
        self.levels: dict[str, tuple[float, float]] = {}
        # エフェクトの計算を待つあいだの仮の音（スピード変更の長さに合わせて引き伸ばした素の音）
        self._placeholder: dict[tuple, np.ndarray] = {}

    # ---- 音源 ----
    def set_source(self, path: str, audio: np.ndarray) -> None:
        with self._lock:
            self._sources[path] = audio

    def has_source(self, path: str) -> bool:
        return path in self._sources

    def source(self, path: str) -> np.ndarray | None:
        return self._sources.get(path)

    def remove_source(self, path: str) -> None:
        with self._lock:
            self._sources.pop(path, None)

    # ---- トラックごとの処理結果（キャッシュはトラックの id ごと） ----
    # エフェクトは「トラックのクリップが使う元音源の範囲（最初の開始〜最後の終了）」をまとめて 1 回計算し、
    # 各クリップはその結果から自分の部分を切り出す。クリップごとに計算すると、分割した所でリバーブの余韻が
    # 切れたり、コンプレッサーやスピード変更の立ち上がりが入ったりして、動かしていなくても継ぎ目が鳴るため。
    @staticmethod
    def span(t: Track) -> tuple[float, float]:
        return min(c.cut_in for c in t.clips), max(c.cut_out for c in t.clips)

    @staticmethod
    def _key(t: Track) -> tuple:
        return (t.source_path, t.effects.cache_key())

    def _hit(self, t: Track) -> tuple | None:
        """使えるキャッシュ（鍵, 音, その音の速さ, 範囲の始め, 範囲の終わり）。

        使う範囲（span）が計算した範囲と一致するときだけ使う。範囲が縮んだときに使い回すと、切り落とした音の
        リバーブの余韻やコンプレッサーの効き方が残り、開き直したときと音が変わってしまうため。
        範囲を変えないクリップの削除（真ん中のクリップなど）や分割では計算し直さない。
        """
        e = self._cache.get(t.id)
        if e is None:
            return None
        key = self._key(t)
        if e[0] not in (key, ("failed", key)):
            return None
        a, b = self.span(t)
        if abs(a - e[3]) > 1e-9 or abs(b - e[4]) > 1e-9:
            return None
        return e

    def _raw_range(self, t: Track, a_sec: float, b_sec: float) -> np.ndarray | None:
        src = self._sources.get(t.source_path)
        if src is None:
            return None
        a = min(frames_for(a_sec, self.sr), len(src))
        b = min(max(frames_for(b_sec, self.sr), a), len(src))
        return src[a:b]

    def is_ready(self, t: Track) -> bool:
        if t.source_path not in self._sources:
            return True  # 音源が無いトラックは処理しようがない（無音扱い）
        if not t.effects.active():
            return True
        return self._hit(t) is not None

    def pending(self, project: Project) -> list[Track]:
        """エフェクトの計算がまだのトラック。"""
        return [t for t in project.tracks if not self.is_ready(t)]

    def failed(self, project: Project) -> list[Track]:
        """エフェクトの計算に失敗し、代わりの音で鳴っているトラック。"""
        out = []
        for t in project.tracks:
            e = self._hit(t)
            if e is not None and e[0] == ("failed", self._key(t)):
                out.append(t)
        return out

    def compute(self, t: Track) -> bool:
        """エフェクト込みの配列を計算してキャッシュする（重いので作業スレッドから呼ぶ）。

        計算に失敗したら代わりの音を「失敗」の印つきで入れて False を返す。印があるあいだは自動では
        計算し直さない（失敗が続くと計算が止まらなくなるため）。書き出しの前には failed() で拾って再試行する。
        代わりの音は、スピード変更があればその長さに合わせて引き伸ばした素の音（音程は変わる）にして、
        画面のクリップの長さ・クロスフェードの位置とずれないようにする。
        """
        key = self._key(t)
        a_sec, b_sec = self.span(t)
        raw = self._raw_range(t, a_sec, b_sec)
        if raw is None:
            return True
        sp = t.speed_factor  # 入れる音がどの速さか（切り出す位置の計算に使う）
        try:
            y = process_track_audio(raw, self.sr, t.effects)
            entry = key
        except Exception:  # noqa: BLE001  pedalboard・メモリ不足など。呼び出し側で利用者に知らせる
            entry = ("failed", key)
            try:
                y = self._fit_length(raw, t.speed_factor)
            except Exception:  # noqa: BLE001  メモリ不足で引き伸ばしもできないときは素の音のまま
                y, sp = raw, 1.0
        with self._lock:
            self._cache[t.id] = (entry, y, sp, a_sec, b_sec)
        return entry == key

    @staticmethod
    def _fit_length(x: np.ndarray, speed: float) -> np.ndarray:
        if speed == 1.0 or len(x) == 0:
            return x
        n = max(1, int(round(len(x) / speed)))
        src = np.linspace(0, len(x) - 1, n)
        idx = np.arange(len(x))
        return np.stack([np.interp(src, idx, x[:, ch]) for ch in range(x.shape[1])], axis=1).astype(np.float32)

    def processed(self, t: Track, c: Clip) -> np.ndarray | None:
        """クリップのいま使える配列。エフェクトの計算が終わっていなければ素のカット範囲を返す。

        計算結果からの切り出しは model.clip_frame_offset と同じ式で行う（分割した継ぎ目が 1 フレームもずれないように）。
        """
        if t.effects.active():
            e = self._hit(t)
            if e is not None:
                y, sp = e[1], e[2]
                a0 = clip_frame_offset(e[3], sp, self.sr)
                a = min(max(0, clip_frame_offset(c.cut_in, sp, self.sr) - a0), len(y))
                b = min(max(a, clip_frame_offset(c.cut_out, sp, self.sr) - a0), len(y))
                return y[a:b]
            if t.speed_factor != 1.0:
                return self._stretched_placeholder(t, c)
        return self._raw_range(t, c.cut_in, c.cut_out)

    def _stretched_placeholder(self, t: Track, c: Clip) -> np.ndarray | None:
        """計算を待つあいだの仮の音。素の音を、スピード変更後の長さに合わせて間引く・引き伸ばす（音程は変わる）。

        素の長さのままだと、画面のクリップの長さとずれて、分割したクリップ同士が重なったり隙間が空いたりする。
        長さは分割位置の計算（clip_frame_offset）と同じ式で決め、継ぎ目を揃える。
        """
        sp = t.speed_factor
        key = (c.id, t.source_path, round(c.cut_in, 6), round(c.cut_out, 6), sp)
        y = self._placeholder.get(key)
        if y is not None:
            return y
        raw = self._raw_range(t, c.cut_in, c.cut_out)
        if raw is None:
            return None
        n = max(0, clip_frame_offset(c.cut_out, sp, self.sr) - clip_frame_offset(c.cut_in, sp, self.sr))
        if len(raw) == 0 or n == 0:
            return raw[:0]
        idx = np.minimum((np.arange(n) * sp).astype(np.int64), len(raw) - 1)
        y = raw[idx]
        with self._lock:
            self._placeholder[key] = y
        return y

    def drop_unused(self, project: Project) -> None:
        """削除されたトラックの処理結果を捨てる。"""
        ids = {t.id for t in project.tracks}
        # 仮の音は、計算待ちのトラックのいまのクリップのぶんだけ残す
        waiting = {(c.id, t.source_path, round(c.cut_in, 6), round(c.cut_out, 6), t.speed_factor)
                   for t in project.tracks if not self.is_ready(t) for c in t.clips}
        with self._lock:
            for k in [k for k in self._cache if k not in ids]:
                del self._cache[k]
            for k in [k for k in self._placeholder if k not in waiting]:
                del self._placeholder[k]

    # ---- 計画 ----
    def set_project(self, project: Project) -> None:
        plans: list[_Plan] = []
        any_solo = any(t.solo for t in project.tracks)
        for t in project.tracks:
            if t.mute or (any_solo and not t.solo):
                continue
            gl = t.volume * min(1.0, 1.0 - t.pan)
            gr = t.volume * min(1.0, 1.0 + t.pan)
            for c in t.clips:
                audio = self.processed(t, c)
                if audio is None or len(audio) == 0:
                    continue
                n = len(audio)
                plans.append(_Plan(
                    track_id=t.id, audio=audio, start=frames_for(c.position, self.sr), n=n,
                    fade_in=min(frames_for(c.fade_in, self.sr), n), fade_out=min(frames_for(c.fade_out, self.sr), n),
                    in_curve=c.fade_in_curve, out_curve=c.fade_out_curve, gain_l=gl, gain_r=gr,
                ))
        total = max((frames_for(t.end(), self.sr) for t in project.tracks), default=0)
        total = max([total] + [p.start + p.n for p in plans])
        self._plans = tuple(plans)
        self._master = project.master_volume
        self._limiter_on = project.limiter_on
        self._total = total

    def has_audio(self) -> bool:
        """鳴るトラックが1本以上あるか（すべてミュート・音源なしなら False）。"""
        return bool(self._plans)

    def total_frames(self) -> int:
        return self._total

    def duration(self) -> float:
        return self._total / self.sr

    @property
    def limiter_on(self) -> bool:
        return self._limiter_on

    # ---- 合成 ----
    def mix_block(self, start: int, n: int) -> np.ndarray:
        """タイムライン上の [start, start+n) を合成する（リミッター前）。"""
        out = np.zeros((n, 2), dtype=np.float32)
        end = start + n
        levels: dict[str, tuple[float, float]] | None = {} if self.collect_levels else None
        for p in self._plans:
            s = max(start, p.start)
            e = min(end, p.start + p.n)
            if s >= e:
                continue
            a, b = s - p.start, e - p.start
            seg = p.audio[a:b]
            env = None
            if p.fade_in > 0 and a < p.fade_in:
                env = np.ones(b - a)
                k = min(b, p.fade_in) - a
                env[:k] = curve_gain(p.in_curve, np.arange(a, a + k) / p.fade_in)
            if p.fade_out > 0 and b > p.n - p.fade_out:
                if env is None:
                    env = np.ones(b - a)
                lo = max(a, p.n - p.fade_out)
                remaining = p.n - np.arange(lo, b)  # 終わりまでの残りフレーム
                env[lo - a:] *= curve_gain(p.out_curve, remaining / p.fade_out)
            gains = np.array([p.gain_l, p.gain_r], dtype=np.float32)
            if env is None:
                contrib = seg * gains
            else:
                contrib = seg * (env[:, None].astype(np.float32) * gains)
            out[s - start:e - start] += contrib
            if levels is not None:
                pk = np.max(np.abs(contrib), axis=0)
                prev = levels.get(p.track_id, (0.0, 0.0))  # 同じトラックのクリップが重なっていれば大きい方
                levels[p.track_id] = (max(prev[0], float(pk[0])), max(prev[1], float(pk[1])))
        if levels is not None:
            self.levels = levels
        if self._master != 1.0:
            out *= self._master
        return out

    def render(self, progress: Callable[[float], None] | None = None,
               cancel: Callable[[], bool] | None = None) -> np.ndarray:
        """全体を書き出し用に合成する（リミッター・クリップ込み）。"""
        total = self._total
        out = np.zeros((total, 2), dtype=np.float32)
        limiter = MasterLimiter(self.sr) if self._limiter_on else None
        for start in range(0, total, BLOCK):
            if cancel and cancel():
                raise InterruptedError
            n = min(BLOCK, total - start)
            blk = self.mix_block(start, n)
            if limiter is not None:
                blk = limiter.process(blk)
            out[start:start + n] = blk
            if progress:
                progress((start + n) / max(total, 1))
        np.clip(out, -1.0, 1.0, out=out)
        return out
