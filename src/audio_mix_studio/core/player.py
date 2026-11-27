"""プレビュー再生（sounddevice）。

音の計算は sounddevice のコールバック内で Engine.mix_block を呼んで行う。
画面側は position() / meter() / last_block() をタイマーで読むだけにする。
"""

from __future__ import annotations

import threading

import numpy as np

from .effects import MasterLimiter
from .engine import Engine

BLOCKSIZE = 1024
SCOPE = 4096  # スペクトラム用に残す直近のサンプル数


class PlayerError(Exception):
    pass


class Player:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.sr = engine.sr
        self._stream = None
        self._lock = threading.Lock()
        self._pos = 0  # 次に鳴らすフレーム
        self._playing = False
        self._finished = False
        self.monitor_volume = 0.8  # 試聴の音量（書き出しには影響しない）
        self._limiter = MasterLimiter(self.sr)
        self._audition: np.ndarray | None = None  # ライブラリの試聴用
        self._aud_pos = 0
        self._meter = (0.0, 0.0, 0.0, 0.0)
        self._scope = np.zeros((SCOPE, 2), dtype=np.float32)

    # ---- 状態 ----
    @property
    def playing(self) -> bool:
        return self._playing

    @property
    def auditioning(self) -> bool:
        return self._audition is not None and self._playing

    def position(self) -> float:
        if self._audition is not None:
            return self._aud_pos / self.sr
        return self._pos / self.sr

    def take_finished(self) -> bool:
        """最後まで再生し終えたら一度だけ True を返す。"""
        f = self._finished
        self._finished = False
        return f

    def meter(self) -> tuple[float, float, float, float]:
        """直近ブロックの (ピークL, ピークR, RMS L, RMS R)。値は 0..1+ の振幅。"""
        return self._meter

    def last_block(self) -> np.ndarray:
        return self._scope.copy()

    # ---- 操作 ----
    def _ensure_stream(self) -> None:
        if self._stream is not None:
            return
        try:
            import sounddevice as sd

            self._stream = sd.OutputStream(samplerate=self.sr, channels=2, dtype="float32",
                                           blocksize=BLOCKSIZE, callback=self._callback)
            self._stream.start()
        except Exception as e:
            self._stream = None
            raise PlayerError(f"再生デバイスを開けませんでした: {e}") from e

    def play(self) -> None:
        if self._audition is not None:
            self._audition = None
        if self._pos >= self.engine.total_frames():
            self._pos = 0
        self._limiter.reset()
        self._ensure_stream()
        self._playing = True

    def pause(self) -> None:
        self._playing = False

    def stop(self) -> None:
        self._playing = False
        self._audition = None
        self._pos = 0
        self._meter = (0.0, 0.0, 0.0, 0.0)

    def stop_audition(self) -> None:
        """ライブラリの試聴だけを止める。プロジェクトの再生位置はそのまま残す。"""
        with self._lock:
            if self._audition is not None:
                self._playing = False
                self._audition = None
                self._meter = (0.0, 0.0, 0.0, 0.0)

    def seek(self, sec: float) -> None:
        with self._lock:
            self._pos = int(min(max(0.0, sec), self.engine.duration()) * self.sr)
            self._limiter.reset()

    def audition(self, audio: np.ndarray) -> None:
        """ライブラリの曲を単体で試聴する（プロジェクトの再生は止める）。"""
        self._audition = audio
        self._aud_pos = 0
        self._ensure_stream()
        self._playing = True

    def close(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            finally:
                self._stream = None

    # ---- 音声スレッド ----
    def _callback(self, outdata, frames, _time, _status) -> None:  # noqa: ANN001
        if not self._playing:
            outdata.fill(0)
            self._meter = (0.0, 0.0, 0.0, 0.0)
            return
        with self._lock:
            if not self._playing:  # ロックを待つ間に止められた（試聴の停止など）
                outdata.fill(0)
                self._meter = (0.0, 0.0, 0.0, 0.0)
                return
            aud = self._audition
            if aud is not None:
                blk = np.zeros((frames, 2), dtype=np.float32)
                seg = aud[self._aud_pos:self._aud_pos + frames]
                blk[: len(seg)] = seg
                self._aud_pos += frames
                if self._aud_pos >= len(aud):
                    self._playing = False
                    self._audition = None
                    self._finished = True
            else:
                total = self.engine.total_frames()
                blk = self.engine.mix_block(self._pos, frames)
                if self.engine.limiter_on:
                    blk = self._limiter.process(blk)
                self._pos += frames
                if self._pos >= total:
                    self._pos = total
                    self._playing = False
                    self._finished = True
            np.clip(blk, -1.0, 1.0, out=blk)
            peak = np.max(np.abs(blk), axis=0) if len(blk) else np.zeros(2)
            rms = np.sqrt(np.mean(np.square(blk), axis=0)) if len(blk) else np.zeros(2)
            self._meter = (float(peak[0]), float(peak[1]), float(rms[0]), float(rms[1]))
        n = min(len(blk), SCOPE)
        self._scope = np.concatenate([self._scope[n:], blk[-n:]])
        outdata[:] = blk * self.monitor_volume
