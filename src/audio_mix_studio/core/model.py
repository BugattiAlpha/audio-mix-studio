"""プロジェクトのデータモデル（非破壊編集。元ファイルはパスで参照するだけ）。

トラック = 1 つの音源と、音量・パン・エフェクト・クロスフェードの設定。
クリップ = トラックの中に置く「元音源のどこからどこまでを、タイムラインのどこに置くか」。
1 トラックに複数のクリップを置ける（分割したとき）。カット範囲とフェードはクリップごとに持つ。
"""

from __future__ import annotations

import math
import uuid
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

from .audio_io import ENGINE_SR

PROJECT_VERSION = 2  # 1: トラック 1 本に 1 クリップ（クリップの値をトラックに直接持つ）／2: clips を持つ
MIN_CLIP = 0.1  # クリップの最短長（秒）
MAX_FADE = 30.0
MAX_VOLUME = 1.5
MAX_TRACKS = 50  # 1 プロジェクトのトラック数の上限
MAX_CLIPS = 200  # 1 トラックのクリップ数の上限（分割のしすぎで重くならないように）
# 先頭 4 色は参考画像の 青・紫・緑・橙。5 本目以降は見分けやすい色を足し、10 色で循環する
TRACK_COLORS = ("#2f8bff", "#a259ff", "#2bd96b", "#ffa62b", "#ff4fa3",
                "#22d3ee", "#facc15", "#ff6b4a", "#84cc16", "#8b9dff")


def _pick(cls, d: dict[str, Any]) -> dict[str, Any]:
    names = {f.name for f in fields(cls)}
    return {k: v for k, v in d.items() if k in names}


def clip_frame_offset(src_sec: float, speed: float, sr: int = ENGINE_SR) -> int:
    """元音源の src_sec 秒が、スピード変更後の音の何フレーム目に来るか。

    エンジンの切り出しと、分割位置のフレーム合わせの両方がこの式を使う（継ぎ目を 1 フレームもずらさないため）。
    """
    return int(math.floor(src_sec / speed * sr + 0.5))


def _new_id() -> str:
    return uuid.uuid4().hex[:8]


@dataclass
class EffectSettings:
    eq_on: bool = False
    eq_low: float = 0.0  # dB（200 Hz 以下）
    eq_mid: float = 0.0  # dB（1 kHz 付近）
    eq_high: float = 0.0  # dB（5 kHz 以上）
    comp_on: bool = False
    comp_threshold: float = -18.0  # dBFS
    comp_ratio: float = 3.0
    reverb_on: bool = False
    reverb_room: float = 0.4  # 0..1
    reverb_wet: float = 0.25  # 0..1
    nr_on: bool = False
    nr_strength: float = 0.6  # 0..1
    pitch_on: bool = False
    pitch_semitones: float = 0.0  # -12..12
    speed_on: bool = False
    speed: float = 1.0  # 0.5..2.0

    def active(self) -> bool:
        return any((self.eq_on, self.comp_on, self.reverb_on, self.nr_on, self.pitch_on, self.speed_on))

    def cache_key(self) -> tuple:
        """音を変える設定だけを並べたキー（オフの効果の値は含めない）。"""
        key: list = []
        if self.eq_on:
            key += ["eq", self.eq_low, self.eq_mid, self.eq_high]
        if self.comp_on:
            key += ["comp", self.comp_threshold, self.comp_ratio]
        if self.reverb_on:
            key += ["rev", self.reverb_room, self.reverb_wet]
        if self.nr_on:
            key += ["nr", self.nr_strength]
        if self.pitch_on:
            key += ["pitch", self.pitch_semitones]
        if self.speed_on:
            key += ["speed", self.speed]
        return tuple(key)


@dataclass
class Clip:
    cut_in: float = 0.0  # 元音源での開始（秒）
    cut_out: float = -1.0  # 元音源での終了（秒）。負なら元音源の終わりまで（読み込み時に解決する）
    position: float = 0.0  # タイムライン上でカット後の音が始まる位置（秒）
    fade_in: float = 0.0
    fade_out: float = 0.0
    fade_in_curve: str = "equal_power"
    fade_out_curve: str = "equal_power"
    id: str = field(default_factory=_new_id)

    def length(self, speed: float = 1.0) -> float:
        """タイムライン上の長さ（秒）。speed はトラックのスピード変更の倍率。"""
        return (self.cut_out - self.cut_in) / speed

    def end(self, speed: float = 1.0) -> float:
        return self.position + self.length(speed)

    def source_origin(self, speed: float = 1.0) -> float:
        """元音源の 0 秒がタイムライン上で来る位置（切り落とした部分を薄く描くのに使う）。"""
        return self.position - self.cut_in / speed


@dataclass
class Track:
    source_path: str
    name: str
    source_duration: float
    color_index: int = 0
    id: str = field(default_factory=_new_id)
    clips: list[Clip] = field(default_factory=list)
    xfade_on: bool = False  # 前のトラックとクロスフェードする（自分の最初のクリップと、前のトラックの最後のクリップ）
    xfade_len: float = 2.0
    xfade_curve: str = "equal_power"
    xf_in_clip: str = ""  # 自分のクロスフェードでフェードインを決めているクリップの id
    xf_out_clip: str = ""  # 次のトラックのクロスフェードでフェードアウトを決められているクリップの id
    laid_speed: float = 0.0  # クリップを並べたときのスピードの倍率（0 は未設定）。変わったら並びを伸縮する
    volume: float = 1.0
    pan: float = 0.0  # -1(左)..1(右)
    mute: bool = False
    solo: bool = False
    effects: EffectSettings = field(default_factory=EffectSettings)

    def __post_init__(self) -> None:
        if not self.clips:  # 新しいトラックは元音源全体を 1 つのクリップにする
            self.clips = [Clip(cut_in=0.0, cut_out=self.source_duration)]

    @property
    def color(self) -> str:
        return TRACK_COLORS[self.color_index % len(TRACK_COLORS)]

    @property
    def speed_factor(self) -> float:
        return self.effects.speed if self.effects.speed_on else 1.0

    # ---- クリップ ----
    def clip(self, clip_id: str | None) -> Clip | None:
        return next((c for c in self.clips if c.id == clip_id), None)

    def ordered(self) -> list[Clip]:
        """タイムライン上の並び順（始まりの早い順）。"""
        return sorted(self.clips, key=lambda c: (c.position, c.cut_in))

    def first_clip(self) -> Clip:
        return self.ordered()[0]

    def last_clip(self) -> Clip:
        return max(self.clips, key=lambda c: (c.end(self.speed_factor), c.position))

    def clip_length(self, c: Clip) -> float:
        return c.length(self.speed_factor)

    def clip_end(self, c: Clip) -> float:
        return c.end(self.speed_factor)

    # ---- トラック全体 ----
    def start(self) -> float:
        return min(c.position for c in self.clips)

    def end(self) -> float:
        return max(c.end(self.speed_factor) for c in self.clips)

    def length(self) -> float:
        """最初のクリップの始まりから最後のクリップの終わりまで（秒）。"""
        return self.end() - self.start()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Track:
        d = dict(d)
        fx = EffectSettings(**_pick(EffectSettings, d.pop("effects", {}) or {}))
        raw_clips = d.pop("clips", None)
        dur = float(d.get("source_duration", 0.0))
        if raw_clips:
            clips = [Clip(**_pick(Clip, c)) for c in raw_clips]  # cut_out が負（終わりまで）は clamp_clip で解決する
        else:  # 版 1 の形式：クリップの値がトラックに直接入っている
            cut_out = float(d.get("cut_out", -1.0))
            clips = [Clip(**{**_pick(Clip, {k: v for k, v in d.items() if k != "id"}),
                             "cut_out": dur if cut_out < 0 else cut_out})]
        return cls(**_pick(cls, d), clips=clips, effects=fx)


def default_output_folder() -> str:
    return str(Path.home() / "Music" / "Mix_Track")


@dataclass
class OutputSettings:
    format_label: str = "MP3 (320kbps)"
    samplerate: int = 44100
    folder: str = field(default_factory=default_output_folder)


@dataclass
class Project:
    name: str = "My Mix Project"
    tracks: list[Track] = field(default_factory=list)
    master_volume: float = 1.0
    limiter_on: bool = True
    output: OutputSettings = field(default_factory=OutputSettings)

    # ---- 構造 ----
    def track(self, track_id: str) -> Track | None:
        return next((t for t in self.tracks if t.id == track_id), None)

    def index_of(self, track_id: str) -> int:
        for i, t in enumerate(self.tracks):
            if t.id == track_id:
                return i
        return -1

    def duration(self) -> float:
        return max((t.end() for t in self.tracks), default=0.0)

    def next_color_index(self) -> int:
        """まだ使っていない色を優先し、全色使っていれば直前のトラックの次の色にする。"""
        used = {t.color_index % len(TRACK_COLORS) for t in self.tracks}
        start = (self.tracks[-1].color_index + 1) if self.tracks else 0
        for k in range(len(TRACK_COLORS)):
            c = (start + k) % len(TRACK_COLORS)
            if c not in used:
                return c
        return start % len(TRACK_COLORS)

    def can_add(self) -> bool:
        return len(self.tracks) < MAX_TRACKS

    def add_track(self, source_path: str, name: str, source_duration: float) -> Track:
        """末尾のトラックの後ろに続けて置く。上限（MAX_TRACKS）を超えるときは ValueError。"""
        if not self.can_add():
            raise ValueError(f"トラックは {MAX_TRACKS} 本までです")
        t = Track(source_path=source_path, name=name, source_duration=source_duration,
                  color_index=self.next_color_index())
        t.clips[0].position = self.duration()
        self.tracks.append(t)
        return t

    # ---- 分割・削除 ----
    def next_xfades(self, t: Track) -> bool:
        i = self.index_of(t.id)
        return 0 <= i < len(self.tracks) - 1 and self.tracks[i + 1].xfade_on

    def split_refusal(self, t: Track, c: Clip, at: float) -> str | None:
        """クリップ c をタイムラインの at 秒で分けられないなら、その理由。分けられるなら None。"""
        if len(t.clips) >= MAX_CLIPS:
            return f"1 トラックのクリップは {MAX_CLIPS} 個までです"
        sp = t.speed_factor
        src = c.cut_in + (at - c.position) * sp
        if not (c.position + MIN_CLIP <= at <= c.end(sp) - MIN_CLIP
                and c.cut_in + MIN_CLIP <= src <= c.cut_out - MIN_CLIP):
            return "クリップの端から 0.1 秒以上内側で指定してください"
        # クロスフェードの重なりの中で分けると、重なりの長さが変わってトラック全体が動いてしまう
        if t.xfade_on and c is t.first_clip() and at < c.position + c.fade_in + MIN_CLIP:
            return "前のトラックとのクロスフェードの重なりの中では分割できません"
        if self.next_xfades(t) and c is t.last_clip() and at > c.end(sp) - c.fade_out - MIN_CLIP:
            return "次のトラックとのクロスフェードの重なりの中では分割できません"
        # フェードの途中で分けると、前側のフェードが短く切り詰められて音が変わる
        if at < c.position + c.fade_in or at > c.end(sp) - c.fade_out:
            return "フェードの途中では分割できません（フェードの外側で指定してください）"
        return None

    def split_clip(self, t: Track, c: Clip, at: float) -> Clip | None:
        """クリップ c をタイムラインの at 秒で 2 つに分け、後ろ側の新しいクリップを返す。

        分けられないとき（split_refusal）は何もせず None。
        前側はフェードインを、後ろ側はフェードアウトを引き継ぐ（分けた所はフェードなし）。
        分ける位置は元音源のフレーム境界に合わせ、後ろ側の置き場所は「前側の最後のフレームの直後」に
        なるようフレーム単位で決める。こうしないと、動かしていなくても継ぎ目で 1 フレーム欠けたり重なったりする。
        """
        if self.split_refusal(t, c, at) is not None:
            return None
        sp = t.speed_factor
        src = c.cut_in + (at - c.position) * sp
        src = math.floor(src * ENGINE_SR + 0.5) / ENGINE_SR  # 分ける位置は元音源のフレーム境界
        if not (c.cut_in + MIN_CLIP <= src <= c.cut_out - MIN_CLIP):
            return None
        head_frames = clip_frame_offset(src, sp) - clip_frame_offset(c.cut_in, sp)
        at_frame = math.floor(c.position * ENGINE_SR + 0.5) + head_frames
        tail = Clip(cut_in=src, cut_out=c.cut_out, position=at_frame / ENGINE_SR, fade_in=0.0,
                    fade_out=c.fade_out, fade_in_curve=c.fade_in_curve, fade_out_curve=c.fade_out_curve)
        c.cut_out = src
        c.fade_out = 0.0
        c.fade_in = min(c.fade_in, c.length(sp))
        tail.fade_out = min(tail.fade_out, tail.length(sp))
        t.clips.append(tail)
        return tail

    def remove_clip(self, t: Track, clip_id: str) -> list[Track] | None:
        """クリップを消す。トラック最後の 1 つは消さない（None）。トラックごと消すのは呼び出し側。

        クロスフェードに使っているクリップ（自分の最初・次のトラックが重ねている最後）を消すと、
        残りのクリップがクロスフェードの位置へ引き寄せられてしまうので、そのクロスフェードを切って位置を保つ。
        戻り値は、クロスフェードを切ったトラックの一覧。
        """
        c = t.clip(clip_id)
        if c is None or len(t.clips) <= 1:
            return None
        off: list[Track] = []
        if t.xfade_on and c is t.first_clip():
            t.xfade_on = False
            off.append(t)
        if self.next_xfades(t) and c is t.last_clip():
            nxt = self.tracks[self.index_of(t.id) + 1]
            nxt.xfade_on = False
            off.append(nxt)
        t.clips = [x for x in t.clips if x.id != clip_id]
        return off

    # ---- 隙間 ----
    @staticmethod
    def gaps(t: Track) -> list[tuple[float, float]]:
        """トラックの中の、クリップとクリップの間の空き（始まり秒, 終わり秒）。最初のクリップより前は含めない。"""
        out: list[tuple[float, float]] = []
        sp = t.speed_factor
        cover = None  # ここまでのクリップが鳴っている終わり（フレーム）
        for c in t.ordered():
            start = math.floor(c.position * ENGINE_SR + 0.5)
            if cover is not None and start > cover:
                out.append((cover / ENGINE_SR, start / ENGINE_SR))
            end = start + clip_frame_offset(c.cut_out, sp) - clip_frame_offset(c.cut_in, sp)
            cover = end if cover is None else max(cover, end)
        return out

    @staticmethod
    def close_gaps(t: Track, at: float | None = None) -> int:
        """隙間を詰める。at を渡すとその秒を含む隙間だけ、省くとすべて。詰めた数を返す。

        隙間より後ろのクリップはすべて同じだけ前へ寄せる（後ろの並びと、残した隙間の長さは変えない）。
        寄せる量はフレームの整数倍にし、詰めたクリップは前のクリップの最後のフレームの直後から始まる。
        """
        sp = t.speed_factor
        shift = 0  # ここまでに前へ寄せた量（フレーム）
        cover = None
        closed = 0
        for c in t.ordered():
            orig = math.floor(c.position * ENGINE_SR + 0.5)
            start = orig - shift
            if cover is not None and start > cover:
                hit = at is None or (cover + shift) / ENGINE_SR <= at <= orig / ENGINE_SR
                if hit:
                    shift += start - cover
                    start = cover
                    closed += 1
            if shift:
                c.position = start / ENGINE_SR
            end = start + clip_frame_offset(c.cut_out, sp) - clip_frame_offset(c.cut_in, sp)
            cover = end if cover is None else max(cover, end)
        return closed

    # ---- 整合 ----
    def clamp_clip(self, t: Track, c: Clip) -> None:
        dur = max(t.source_duration, MIN_CLIP)
        if c.cut_out < 0:
            c.cut_out = dur
        c.cut_in = min(max(0.0, c.cut_in), dur - MIN_CLIP)
        c.cut_out = min(max(c.cut_out, c.cut_in + MIN_CLIP), dur)
        if c.cut_out - c.cut_in < MIN_CLIP:  # 元音源が極端に短い場合
            c.cut_in, c.cut_out = 0.0, dur
        c.position = max(0.0, c.position)
        length = c.length(t.speed_factor)
        c.fade_in = min(max(0.0, c.fade_in), MAX_FADE, length)
        c.fade_out = min(max(0.0, c.fade_out), MAX_FADE, length)
        total = c.fade_in + c.fade_out
        if total > length:  # フェードの合計がクリップより長いときは比率を保って縮める
            scale = length / total
            c.fade_in *= scale
            c.fade_out *= scale

    def clamp_track(self, t: Track) -> None:
        if not t.clips:
            t.clips = [Clip(cut_in=0.0, cut_out=t.source_duration)]
        t.volume = min(max(0.0, t.volume), MAX_VOLUME)
        t.pan = min(max(-1.0, t.pan), 1.0)
        t.xfade_len = min(max(0.0, t.xfade_len), MAX_FADE)
        e = t.effects
        e.speed = min(max(0.5, e.speed), 2.0)
        e.pitch_semitones = min(max(-12.0, e.pitch_semitones), 12.0)
        self._rescale_for_speed(t)
        for c in t.clips:
            self.clamp_clip(t, c)

    @staticmethod
    def _rescale_for_speed(t: Track) -> None:
        """スピードが変わったら、最初のクリップを基準に後ろのクリップの位置を伸縮する。

        各クリップの長さはスピードで変わるので、位置をそのままにすると分割したクリップが重なったり隙間が空いたりする。
        前のクリップの直後に続いていた（継ぎ目がフレーム単位で一致していた）クリップは、新しい長さの直後へ置き直す。
        離れていたクリップは、最初のクリップからの距離を同じ比で伸縮する。
        """
        new = t.speed_factor
        old = t.laid_speed
        t.laid_speed = new
        if old <= 0 or old == new or len(t.clips) < 2:
            return
        order = t.ordered()
        anchor = order[0].position

        def end_frame(c: Clip, pos: float, sp: float) -> int:
            return (math.floor(pos * ENGINE_SR + 0.5)
                    + clip_frame_offset(c.cut_out, sp) - clip_frame_offset(c.cut_in, sp))

        old_pos = [c.position for c in order]
        for k in range(1, len(order)):
            c, prev = order[k], order[k - 1]
            flush = end_frame(prev, old_pos[k - 1], old) == math.floor(old_pos[k] * ENGINE_SR + 0.5)
            if flush:
                c.position = end_frame(prev, prev.position, new) / ENGINE_SR
            else:
                c.position = anchor + (old_pos[k] - anchor) * old / new

    def relayout(self) -> None:
        """値の丸めと、クロスフェードが有効なトラックの再配置。編集のたびに呼ぶ。

        クロスフェードは「前のトラックの最後のクリップ」と「自分の最初のクリップ」を重ねる。
        自分のクリップが複数あるときは、並びを崩さないよう全クリップを同じだけずらす。
        """
        self.master_volume = min(max(0.0, self.master_volume), MAX_VOLUME)
        for t in self.tracks:
            self.clamp_track(t)
        for i, t in enumerate(self.tracks):
            if i == 0:
                t.xfade_on = False
            nxt = self.tracks[i + 1] if i + 1 < len(self.tracks) else None
            self._retarget(t, "xf_in_clip", "fade_in", t.first_clip() if t.xfade_on else None)
            self._retarget(t, "xf_out_clip", "fade_out", t.last_clip() if nxt is not None and nxt.xfade_on else None)
        for i, t in enumerate(self.tracks):
            if i == 0 or not t.xfade_on:
                continue
            prev = self.tracks[i - 1]
            pl = prev.last_clip()
            first = t.first_clip()
            p_len = prev.clip_length(pl)
            # 重なりは「前のクリップのフェードイン後の残り」と「自分の最初のクリップの長さ」に収める。
            # 後から両方のフェードを比率で縮めると、重なりとフェードが食い違い、relayout のたびに値が動く
            room = max(0.0, p_len - pl.fade_in)
            overlap = min(t.xfade_len, room, t.clip_length(first))
            target = max(0.0, prev.clip_end(pl) - overlap)
            # ずらし量はフレームの整数倍にする（分割した継ぎ目のフレームの並びを崩さないため）
            delta = math.floor((target - first.position) * ENGINE_SR + 0.5) / ENGINE_SR
            if delta < 0:  # 左へずらすとき、0 秒より前に出るクリップが無いよう抑える
                delta = max(delta, -min(c.position for c in t.clips))
            for c in t.clips:
                c.position += delta
            # フレームに丸めたぶん実際の重なりが上限を少し超えることがあるので、フェードは上限に収める
            overlap = min(prev.clip_end(pl) - first.position, t.xfade_len, room, t.clip_length(first))
            overlap = max(0.0, overlap)
            first.fade_in = overlap
            first.fade_in_curve = t.xfade_curve
            first.fade_out = min(first.fade_out, max(0.0, t.clip_length(first) - overlap))
            pl.fade_out = overlap
            pl.fade_out_curve = t.xfade_curve

    @staticmethod
    def _retarget(t: Track, attr: str, fade: str, now: Clip | None) -> None:
        """クロスフェードのフェードを持つクリップが別のクリップに替わったら、前のクリップに残った分を消す。

        クロスフェードを切っただけ（now が None）のときは、それまでの値を普通のフェードとして残す。
        """
        old = t.clip(getattr(t, attr) or None)
        if now is not None and old is not None and old is not now:
            setattr(old, fade, 0.0)
        setattr(t, attr, now.id if now is not None else "")

    # ---- 保存 ----
    def to_dict(self) -> dict[str, Any]:
        return {
            "version": PROJECT_VERSION,
            "name": self.name,
            "master_volume": self.master_volume,
            "limiter_on": self.limiter_on,
            "output": asdict(self.output),
            "tracks": [t.to_dict() for t in self.tracks],
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Project:
        if not isinstance(d, dict) or d.get("version") not in (1, PROJECT_VERSION):
            raise ValueError("対応していないプロジェクトファイルです")
        out = OutputSettings(**_pick(OutputSettings, d.get("output") or {}))
        p = cls(
            name=str(d.get("name") or "My Mix Project"),
            tracks=[Track.from_dict(t) for t in d.get("tracks", [])],
            master_volume=float(d.get("master_volume", 1.0)),
            limiter_on=bool(d.get("limiter_on", True)),
            output=out,
        )
        p.relayout()
        return p
