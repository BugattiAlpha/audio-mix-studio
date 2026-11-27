"""画面全体の状態（プロジェクト・選択・履歴・音源）を持ち、編集を一か所で受け付ける。

各パネルは controller のシグナルを受けて表示を作り直し、編集は edit() を通して行う。
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from ..core.analysis import waveform_peaks
from ..core.audio_io import ENGINE_SR, SourceInfo, load_audio
from ..core.engine import Engine
from ..core.history import History
from ..core.model import MAX_TRACKS, Clip, Project, Track
from ..core.player import Player

PEAK_BIN = 256  # 波形表示用の最小単位（フレーム数）
PROJECT_EXT = ".amsproj"


@dataclass
class SourceEntry:
    info: SourceInfo
    peaks_min: np.ndarray
    peaks_max: np.ndarray


# --------------------------------------------------------------------------- 作業スレッド
class _LoadSignals(QObject):
    loaded = Signal(str, object, object, object, object)  # path, audio, info, mins, maxs
    failed = Signal(str, str)
    finished = Signal(bool)  # add_tracks


class _LoadJob(QRunnable):
    def __init__(self, paths: list[str], add_tracks: bool) -> None:
        super().__init__()
        self.paths = paths
        self.add_tracks = add_tracks
        self.new_track_ids: list[str] = []
        self.finished_paths: set[str] = set()  # 読み込み済み・失敗のどちらかで終わったもの
        self.skipped_full = 0  # 上限に達していてトラックにできなかった数
        self.signals = _LoadSignals()

    def run(self) -> None:
        for path in self.paths:
            try:
                audio, info = load_audio(path)
                bins = max(1, len(audio) // PEAK_BIN)
                mins, maxs = waveform_peaks(audio, bins)
                self.signals.loaded.emit(path, audio, info, mins, maxs)
            except Exception as e:  # noqa: BLE001  1件の失敗で他の読み込みを止めない
                self.signals.failed.emit(path, str(e))
        self.signals.finished.emit(self.add_tracks)


class _ProcSignals(QObject):
    done = Signal(list)  # 計算に失敗したトラック名


class _ProcessJob(QRunnable):
    def __init__(self, engine: Engine, tracks: list[Track]) -> None:
        super().__init__()
        self.engine = engine
        self.tracks = tracks
        self.signals = _ProcSignals()

    def run(self) -> None:
        failed: list[str] = []
        try:
            for t in self.tracks:
                try:
                    ok = self.engine.compute(t)
                except Exception:  # noqa: BLE001  ここで止まると「処理中」が消えなくなる
                    ok = False
                if not ok:
                    failed.append(t.name)
        finally:
            self.signals.done.emit(failed)


# --------------------------------------------------------------------------- 本体
class Controller(QObject):
    projectChanged = Signal()  # モデルが変わった（表示を作り直す）
    selectionChanged = Signal()  # 選択トラックか選択範囲が変わった
    sourcesChanged = Signal()  # ライブラリの中身が変わった
    historyChanged = Signal()  # 元に戻す・やり直すの可否、未保存の印が変わった
    processingChanged = Signal(bool)  # エフェクト計算中か
    message = Signal(str, str)  # 文言, 種別 (info / ok / error)
    loadFailed = Signal(list)  # [(path, 理由)]

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.project = Project()
        self.engine = Engine()
        self.player = Player(self.engine)
        self.history = History()
        self.sources: dict[str, SourceEntry] = {}
        self.selected_id: str | None = None
        self.selected_clip_id: str | None = None  # 選択トラックの中で選んでいるクリップ
        self.sel_range: tuple[float, float] | None = None  # 選択クリップの元音源上の範囲（秒）
        self.project_path: str | None = None
        self.dirty = False
        self.version = 0  # 表示のキャッシュ判定用。編集のたびに増える
        self.pool = QThreadPool.globalInstance()
        self._processing = False
        self._loading = 0
        self._load_errors: list[tuple[str, str]] = []
        self._skipped_full = 0  # 読み込み中に上限に達してトラックにできなかった数（完了時にまとめて知らせる）
        self._jobs: list[QRunnable] = []  # 実行中のジョブ（シグナルの寿命を保つため参照を持つ）
        self.history.reset(self.project.to_dict())

    # ---- 参照 ----
    def selected(self) -> Track | None:
        return self.project.track(self.selected_id) if self.selected_id else None

    def selected_clip(self) -> Clip | None:
        t = self.selected()
        if t is None:
            return None
        return t.clip(self.selected_clip_id) or t.first_clip()

    def source(self, path: str) -> SourceEntry | None:
        return self.sources.get(path)

    def is_missing(self, t: Track) -> bool:
        return t.source_path not in self.sources and self._loading == 0

    def busy_loading(self) -> bool:
        return self._loading > 0

    # ---- 編集 ----
    def edit(self, mutate: Callable[[Project], None], commit: bool = True) -> None:
        mutate(self.project)
        self._after_change()
        if commit:
            self.commit()

    def commit(self) -> None:
        """一連の操作を1件の履歴として記録する。"""
        if self.history.push(self.project.to_dict()):
            self.dirty = True
            self.historyChanged.emit()

    def edit_track(self, mutate: Callable[[Track], None], track_id: str | None = None,
                   commit: bool = True) -> None:
        tid = track_id or self.selected_id
        t = self.project.track(tid) if tid else None
        if t is None:
            return
        self.edit(lambda _p: mutate(t), commit)

    def edit_clip(self, mutate: Callable[[Track, Clip], None], commit: bool = True) -> None:
        """選択中のクリップを編集する。"""
        t, c = self.selected(), self.selected_clip()
        if t is None or c is None:
            return
        self.edit(lambda _p: mutate(t, c), commit)

    def _after_change(self) -> None:
        self.project.relayout()
        self.engine.set_project(self.project)
        self.engine.drop_unused(self.project)
        self.version += 1
        if self.selected_id and not self.project.track(self.selected_id):
            self.selected_id = None
        if self.selected_id is None and self.project.tracks:
            self.selected_id = self.project.tracks[0].id
        t = self.selected()
        if t is None:
            self.selected_clip_id = None
        elif t.clip(self.selected_clip_id) is None:
            self.selected_clip_id = t.first_clip().id
            self.sel_range = None
        self._fix_sel_range()
        self._schedule_processing()
        self.projectChanged.emit()

    def _fix_sel_range(self) -> None:
        t, c = self.selected(), self.selected_clip()
        if t is None or c is None:
            self.sel_range = None
            return
        if self.sel_range is None:
            self.sel_range = (c.cut_in, c.cut_out)
            return
        a, b = self.sel_range
        a = min(max(0.0, a), t.source_duration)
        b = min(max(a, b), t.source_duration)
        self.sel_range = (a, b)

    def select(self, track_id: str | None, clip_id: str | None = None) -> None:
        """トラック（とその中のクリップ）を選ぶ。clip_id を省くと、そのトラックの最初のクリップ。"""
        if track_id == self.selected_id and (clip_id is None or clip_id == self.selected_clip_id):
            return
        self.selected_id = track_id
        t = self.selected()
        c = (t.clip(clip_id) or t.first_clip()) if t else None
        self.selected_clip_id = c.id if c else None
        self.sel_range = (c.cut_in, c.cut_out) if c else None
        self.version += 1
        self.selectionChanged.emit()

    def set_sel_range(self, a: float, b: float) -> None:
        t = self.selected()
        if t is None:
            return
        a, b = sorted((a, b))
        a = min(max(0.0, a), t.source_duration)
        b = min(max(0.0, b), t.source_duration)
        self.sel_range = (a, b)
        self.version += 1
        self.selectionChanged.emit()

    def apply_cut(self) -> bool:
        """選択範囲を選択クリップのカット範囲にする。"""
        t, c = self.selected(), self.selected_clip()
        if t is None or c is None or self.sel_range is None:
            return False
        a, b = self.sel_range
        if b - a < 0.1:
            self.message.emit("範囲が短すぎます（0.1 秒以上を選んでください）", "error")
            return False
        old_in = c.cut_in

        def mut(_p: Project) -> None:
            # カット後も音の位置が動かないよう、開始の変化ぶんだけ配置をずらす
            c.position = c.position + (a - old_in) / t.speed_factor
            c.cut_in, c.cut_out = a, b

        self.edit(mut)
        self.sel_range = (c.cut_in, c.cut_out)
        self.selectionChanged.emit()
        return True

    def split_clip(self, track_id: str, clip_id: str, at: float) -> str | None:
        """クリップをタイムラインの at 秒で 2 つに分け、後ろ側を選ぶ。分けられなければ None。"""
        t = self.project.track(track_id)
        c = t.clip(clip_id) if t else None
        if t is None or c is None:
            return None
        why = self.project.split_refusal(t, c, at)
        if why is not None:
            self.message.emit(f"この位置では分割できません（{why}）", "error")
            return None
        holder: dict[str, str] = {}

        def mut(p: Project) -> None:
            tail = p.split_clip(t, c, at)
            if tail is not None:
                holder["id"] = tail.id

        self.edit(mut, commit=False)
        if "id" not in holder:  # フレーム境界に合わせた結果、端に寄りすぎた場合
            self.message.emit("この位置では分割できません（クリップの端から 0.1 秒以上内側で指定してください）", "error")
            return None
        self.commit()
        self.selected_id = None  # 選び直しを確実に通知する
        self.select(track_id, holder["id"])
        return holder["id"]

    def split_at(self, track_id: str, at: float) -> str | None:
        """トラックの中で at 秒にかかっているクリップを分ける（再生位置で分割）。"""
        t = self.project.track(track_id)
        if t is None:
            return None
        # 選んでいるクリップを優先し、分けられるクリップを探す（重なっているときに端のクリップを選ばない）
        sel = self.selected_clip() if self.selected_id == track_id else None
        cands = ([sel] if sel is not None else []) + list(reversed(t.ordered()))
        hit = [c for c in cands if c.position < at < t.clip_end(c)]
        if not hit:
            self.message.emit("再生位置にこのトラックのクリップがありません", "error")
            return None
        ok = next((c for c in hit if self.project.split_refusal(t, c, at) is None), hit[0])
        return self.split_clip(track_id, ok.id, at)

    def remove_clip(self, track_id: str, clip_id: str) -> None:
        """クリップを消す。トラックに 1 つしか無ければトラックごと消す。"""
        t = self.project.track(track_id)
        if t is None:
            return
        if len(t.clips) <= 1:
            self.remove_track(track_id)
            return
        off: list[Track] = []
        self.edit(lambda p: off.extend(p.remove_clip(t, clip_id) or []))
        if off:
            names = "・".join(f"Track {self.project.index_of(x.id) + 1}" for x in off)
            self.message.emit(f"クロスフェードに使っていたクリップを消したので、{names} のクロスフェードを解除しました", "ok")
        self.selected_id = None
        self.select(track_id, t.first_clip().id)

    def close_gaps(self, track_id: str, at: float | None = None) -> int:
        """隙間を詰める（at を含む隙間だけ、または省くとトラックのすべて）。1 回の操作として元に戻せる。"""
        t = self.project.track(track_id)
        if t is None or not self.project.gaps(t):
            return 0
        holder: list[int] = []
        self.edit(lambda p: holder.append(p.close_gaps(t, at)), commit=False)
        n = holder[0] if holder else 0
        if n:
            self.commit()
            self.message.emit(f"隙間を {n} か所詰めました", "ok")
        return n

    def remove_selected(self) -> None:
        """ツールバーの「削除」と Delete キー：選んだクリップ（最後の 1 つならトラック）を消す。"""
        t, c = self.selected(), self.selected_clip()
        if t is None or c is None:
            return
        self.remove_clip(t.id, c.id)

    def remove_track(self, track_id: str | None = None) -> None:
        tid = track_id or self.selected_id
        if not tid:
            return
        idx = self.project.index_of(tid)
        if idx < 0:
            return

        self.selected_id = None
        self.edit(lambda p: p.tracks.pop(idx))  # 先頭になったトラックのクロスフェードは relayout が外す
        if self.project.tracks:
            self.select(self.project.tracks[min(idx, len(self.project.tracks) - 1)].id)

    def move_track(self, track_id: str, delta: int) -> None:
        i = self.project.index_of(track_id)
        j = i + delta
        if i < 0 or not (0 <= j < len(self.project.tracks)):
            return

        def mut(p: Project) -> None:
            p.tracks[i], p.tracks[j] = p.tracks[j], p.tracks[i]

        self.edit(mut)

    def add_track_from_source(self, path: str, select: bool = True) -> str | None:
        """音源をタイムラインの末尾に足し、新しいトラックの id を返す。"""
        e = self.sources.get(path)
        if e is None:
            return None
        if not self.project.can_add():
            self.message.emit(f"トラックは {MAX_TRACKS} 本までです。これ以上は追加できません", "error")
            return None
        holder: dict[str, str] = {}

        def mut(p: Project) -> None:
            holder["id"] = p.add_track(path, Path(path).name, e.info.duration).id

        self.edit(mut)
        if select:
            self.select(holder["id"])
        return holder["id"]

    def remove_source(self, path: str) -> None:
        """ライブラリから外す（その音源を使うトラックも消す）。"""
        self.sources.pop(path, None)
        self.engine.remove_source(path)
        self.edit(lambda p: setattr(p, "tracks", [t for t in p.tracks if t.source_path != path]))
        self.sourcesChanged.emit()

    # ---- 元に戻す ----
    def undo(self) -> None:
        s = self.history.undo()
        if s is not None:
            self._restore(s)

    def redo(self) -> None:
        s = self.history.redo()
        if s is not None:
            self._restore(s)

    def _restore(self, state: dict) -> None:
        keep = self.selected_id
        self.project = Project.from_dict(state)
        self.selected_id = keep if self.project.track(keep or "") else None
        self.sel_range = None
        self.dirty = True
        self._after_change()
        self.selectionChanged.emit()
        self.historyChanged.emit()
        self._reload_missing()

    def _reload_missing(self) -> None:
        """トラックが参照しているのに読み込まれていない音源を読み直す（ライブラリから外した後の Undo など）。"""
        loading = {p for j in self._jobs if isinstance(j, _LoadJob) for p in j.paths}
        need = sorted(p for p in {t.source_path for t in self.project.tracks} - set(self.sources) - loading
                      if Path(p).exists())  # 本当に消えたファイルは「見つかりません」の表示のままにする
        if need:
            self.load_files(need, add_tracks=False)

    # ---- 音源の読み込み ----
    def load_files(self, paths: Iterable[str], add_tracks: bool = True) -> None:
        paths = list(dict.fromkeys(str(Path(p)) for p in paths))  # 重複を除く（順序は保つ）
        if add_tracks:
            # 上限（50 本）を超える分は読み込まない。読み込み中で、これからトラックになる分も数える
            coming = sum(len(j.paths) - len(j.finished_paths) for j in self._jobs
                         if isinstance(j, _LoadJob) and j.add_tracks)
            slots = max(0, MAX_TRACKS - len(self.project.tracks) - coming)
            if len(paths) > slots:
                skipped = len(paths) - slots
                paths = paths[:slots]
                self.message.emit(f"トラックは {MAX_TRACKS} 本までのため、{skipped} 件は読み込みませんでした", "error")
        new = [p for p in paths if p not in self.sources]
        if add_tracks:
            for p in paths:  # 既に読み込み済みの音源はトラックだけ足す
                if p in self.sources:
                    self.add_track_from_source(p)
        if not new:
            return
        self._loading += 1
        job = _LoadJob(new, add_tracks)
        job.signals.loaded.connect(lambda *a, j=job: self._on_loaded(j, *a))
        job.signals.failed.connect(lambda p, err, j=job: self._on_load_failed(j, p, err))
        job.signals.finished.connect(lambda add, j=job: self._on_load_finished(j))
        self._jobs.append(job)
        self.message.emit(f"{len(new)} 件の音源を読み込んでいます…", "info")
        self.pool.start(job)

    def _on_load_failed(self, job: _LoadJob, path: str, err: str) -> None:
        job.finished_paths.add(path)
        self._load_errors.append((path, err))

    def _on_loaded(self, job: _LoadJob, path: str, audio, info, mins, maxs) -> None:  # noqa: ANN001
        job.finished_paths.add(path)
        self.sources[path] = SourceEntry(info, mins, maxs)
        self.engine.set_source(path, audio)
        self.sourcesChanged.emit()
        n = len(job.paths)
        if n > 3:  # 何十曲もまとめて読むときは進み具合を出す
            done = job.paths.index(path) + 1 if path in job.paths else 0
            self.message.emit(f"音源を読み込んでいます… {done} / {n}", "info")
        if job.add_tracks:
            if not self.project.can_add():
                job.skipped_full += 1
                self._after_change()
                return
            tid = self.add_track_from_source(path, select=False)
            if tid:
                job.new_track_ids.append(tid)
        else:
            self._after_change()

    def _on_load_finished(self, job: _LoadJob) -> None:
        self._loading -= 1
        if job in self._jobs:
            self._jobs.remove(job)
        self._skipped_full += job.skipped_full
        if self._loading == 0:
            if self._load_errors:
                errs, self._load_errors = self._load_errors, []
                self.loadFailed.emit(errs)
            if job.new_track_ids:  # まとめて読み込んだら、最初に足したトラックを選ぶ
                self.select(job.new_track_ids[0])
            ok = sum(1 for p in job.paths if p in self.sources)
            skipped, self._skipped_full = self._skipped_full, 0
            if skipped:
                self.message.emit(f"{ok} 件の音源を読み込みました。トラックは {MAX_TRACKS} 本までのため、"
                                  f"{skipped} 件はライブラリにだけ追加しました", "error")
            elif ok:
                self.message.emit(f"{ok} 件の音源を読み込みました", "ok")
            self._after_change()

    def wait_idle(self, msec: int = 30000) -> None:
        """テスト用：作業スレッドの完了を待ち、溜まったシグナルを処理する。"""
        from PySide6.QtCore import QCoreApplication, QElapsedTimer

        t = QElapsedTimer()
        t.start()
        while (self._loading or self._processing or self._jobs) and t.elapsed() < msec:
            self.pool.waitForDone(50)
            QCoreApplication.processEvents()
        QCoreApplication.processEvents()

    # ---- エフェクト計算 ----
    def _schedule_processing(self) -> None:
        if self._processing:
            return
        pending = self.engine.pending(self.project)
        if not pending:
            return
        self._processing = True
        self.processingChanged.emit(True)
        if any(t.effects.speed_on or t.effects.pitch_on for t in pending):
            self.message.emit("エフェクトを計算しています。スピード・ピッチ変更は長い曲で十数秒かかります"
                              "（終わるまでは変更前の音で再生します）", "info")
        copies = [Track.from_dict(t.to_dict()) for t in pending]  # 計算中に画面側で値が変わっても混ざらないよう写しで渡す
        job = _ProcessJob(self.engine, copies)
        job.signals.done.connect(lambda failed, j=job: self._on_processed(j, failed))
        self._jobs.append(job)
        self.pool.start(job)

    def _on_processed(self, job: _ProcessJob, failed: list | None = None) -> None:
        if job in self._jobs:
            self._jobs.remove(job)
        if failed:
            self.message.emit("エフェクトを計算できなかったため、エフェクトなしの音で再生します"
                              "（スピード変更ありは長さだけ合わせるため音程が変わります）: " + "、".join(failed), "error")
        self._processing = False
        self.engine.set_project(self.project)
        self.version += 1
        if self.engine.pending(self.project):
            self._schedule_processing()  # 計算中に設定が変わった
        else:
            self.processingChanged.emit(False)
        self.projectChanged.emit()

    @property
    def processing(self) -> bool:
        return self._processing

    # ---- プロジェクト ----
    def new_project(self) -> None:
        self.player.stop()
        self.project = Project()
        self.project_path = None
        self.selected_id = None
        self.sel_range = None
        self.history.reset(self.project.to_dict())
        self.dirty = False
        self._after_change()
        self.selectionChanged.emit()
        self.historyChanged.emit()

    def save_project(self, path: str) -> None:
        p = Path(path)
        if p.suffix.lower() != PROJECT_EXT:
            p = p.with_suffix(PROJECT_EXT)
        data = self.project.to_dict()
        rename = self.project.name == "My Mix Project" or not self.project.name
        if rename:
            data["name"] = p.stem  # ファイルと画面の名前を一致させる
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(p)
        if rename:  # 書けてから名前を変える。名前は編集ではないので、履歴の全記録に反映して巻き戻らないようにする
            self.project.name = p.stem
            self.history.replace_value("name", ("My Mix Project", ""), p.stem)
        self.project_path = str(p)
        self.projectChanged.emit()
        self.dirty = False
        self.historyChanged.emit()
        self.message.emit(f"保存しました: {p.name}", "ok")

    def open_project(self, path: str) -> None:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        proj = Project.from_dict(data)
        self.player.stop()
        self.project = proj
        self.project_path = str(path)
        self.selected_id = None
        self.sel_range = None
        self.history.reset(self.project.to_dict())
        self.dirty = False
        self._after_change()
        self.selectionChanged.emit()
        self.historyChanged.emit()
        need = sorted({t.source_path for t in proj.tracks if t.source_path not in self.sources})
        if need:
            self.load_files(need, add_tracks=False)

    def display_name(self) -> str:
        return self.project.name + (" *" if self.dirty else "")

    def sample_rate(self) -> int:
        return ENGINE_SR
