"""2 回目のコードレビュー（2026-11-27・50 トラック対応の差分）で見つかった不具合の再発防止テスト。"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
import soundfile as sf  # noqa: E402

from audio_mix_studio.app import build_app  # noqa: E402
from audio_mix_studio.core import engine as engine_mod  # noqa: E402
from audio_mix_studio.core.engine import Engine  # noqa: E402
from audio_mix_studio.core.model import MAX_TRACKS, Project  # noqa: E402
from audio_mix_studio.ui.controller import _LoadJob  # noqa: E402
from audio_mix_studio.ui.main_window import MainWindow, _ExportJob  # noqa: E402
from tests.conftest import sine  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return build_app([])


@pytest.fixture
def win(app):
    w = MainWindow()
    w.resize(1536, 1024)
    w.show()
    w.show_load_errors = lambda errs: None
    app.processEvents()
    yield w
    w.ctrl.dirty = False
    w.close()


@pytest.fixture
def songs(tmp_path):
    out = []
    for i in range(25):
        p = tmp_path / f"s{i:02d}.wav"
        sf.write(str(p), sine(1.0, freq=200 + 20 * i, amp=0.3), 44100)
        out.append(str(p))
    return out


# 1. 読み込み途中のジョブは「まだ終わっていない分」だけを数える
def test_limit_counts_only_unfinished_files(win, songs):
    c = win.ctrl
    for i in range(20):
        c.project.add_track(f"x{i}.wav", f"x{i}", 1.0)  # 読み込み済みの 20 本
    fake = _LoadJob([f"y{i}.wav" for i in range(30)], add_tracks=True)
    fake.finished_paths = {f"y{i}.wav" for i in range(20)}  # 30 件中 20 件は終わっている（残り 10 件）
    c._jobs.append(fake)
    msgs = []
    c.message.connect(lambda m, k: msgs.append((m, k)))
    c.load_files(songs[:20], add_tracks=True)  # 空き 50-20-10 = 20 件 → 全部読める
    c._jobs.remove(fake)
    c.wait_idle()
    assert len(c.project.tracks) == 40
    assert not any("読み込みませんでした" in m for m, _ in msgs)


# 2. 新しく足したトラックへタイムラインがスクロールする
def test_new_track_scrolled_into_view(win, songs, app):
    c = win.ctrl
    c.load_files(songs[:8], add_tracks=True)
    c.wait_idle()
    app.processEvents()
    bar = win.timeline.area.verticalScrollBar()
    bar.setValue(0)
    c.load_files(songs[8:9], add_tracks=False)
    c.wait_idle()
    c.add_track_from_source(c.project.tracks[0].source_path)  # 9 本目を足して選ぶ
    app.processEvents()
    app.processEvents()
    lh = win.timeline.lane_h
    vh = win.timeline.area.viewport().height()
    y = 8 * lh
    assert bar.value() <= y and y + lh <= bar.value() + vh + 1


# 4. 選択範囲のドラッグでは縦にスクロールしない
def test_selection_drag_does_not_scroll(win, songs, app):
    c = win.ctrl
    c.load_files(songs[:8], add_tracks=True)
    c.wait_idle()
    c.select(c.project.tracks[7].id)
    app.processEvents()
    app.processEvents()
    bar = win.timeline.area.verticalScrollBar()
    bar.setValue(0)  # 選択トラックを画面外へ
    c.set_sel_range(0.1, 0.9)
    app.processEvents()
    app.processEvents()
    assert bar.value() == 0


# 3. エフェクトの失敗：スピード変更ありでも長さはクリップと一致、書き出し前に再試行する
def test_failed_speed_effect_keeps_length_and_retries(monkeypatch, tmp_path):
    eng = Engine()
    p = Project()
    eng.set_source("a.wav", sine(2.0))
    t = p.add_track("a.wav", "a", 2.0)
    t.effects.speed_on, t.effects.speed = True, 2.0
    real = engine_mod.process_track_audio
    monkeypatch.setattr(engine_mod, "process_track_audio", lambda *a, **k: (_ for _ in ()).throw(MemoryError()))
    assert eng.compute(t) is False
    assert eng.pending(p) == [] and eng.failed(p) == [t]
    assert len(eng.processed(t, t.clips[0])) == 44100  # 2 秒を 2 倍速 → 1 秒ぶん（素の 2 秒のままにしない）
    eng.set_project(p)
    assert eng.duration() == pytest.approx(t.length())
    monkeypatch.setattr(engine_mod, "process_track_audio", real)
    assert eng.compute(t) is True
    assert eng.failed(p) == []


def test_export_retries_failed_effects(win, songs, monkeypatch, tmp_path):
    c = win.ctrl
    c.load_files(songs[:1], add_tracks=True)
    c.wait_idle()
    real = engine_mod.process_track_audio
    monkeypatch.setattr(engine_mod, "process_track_audio", lambda *a, **k: (_ for _ in ()).throw(RuntimeError()))
    c.edit_track(lambda t: setattr(t.effects, "eq_on", True))
    c.wait_idle()
    assert c.engine.failed(c.project)
    monkeypatch.setattr(engine_mod, "process_track_audio", real)  # 一時的な失敗が直った
    c.project.output.format_label = "WAV (16-bit)"
    job = _ExportJob(c, tmp_path / "o.wav")
    job.run()
    assert job.failed_names == [] and c.engine.failed(c.project) == []


# 6. 初回保存で、やり直しを消さず、元に戻しても名前が戻らない
def test_first_save_keeps_redo_and_name(win, songs, tmp_path):
    c = win.ctrl
    c.load_files(songs[:1], add_tracks=True)
    c.wait_idle()
    c.edit_track(lambda t: setattr(t.clips[0], "fade_in", 0.3))
    c.undo()
    assert c.history.can_redo()
    c.save_project(str(tmp_path / "party.amsproj"))
    assert c.history.can_redo()
    c.undo()
    assert c.project.name == "party"


def test_save_failure_does_not_rename(win, songs, tmp_path):
    c = win.ctrl
    with pytest.raises(OSError):
        c.save_project(str(tmp_path / "no_such_dir" / "a.amsproj"))
    assert c.project.name == "My Mix Project"


# 8. 読み込み途中に上限に達したら、まとめて 1 回だけ知らせる
def test_full_during_load_reports_once(win, songs):
    c = win.ctrl
    msgs = []
    c.message.connect(lambda m, k: msgs.append((m, k)))
    c.load_files(songs[:3], add_tracks=True)
    for i in range(MAX_TRACKS):  # 読み込みが終わる前に 50 本埋まった
        c.project.add_track(f"z{i}.wav", f"z{i}", 1.0)
    c.wait_idle()
    errs = [m for m, k in msgs if k == "error"]
    assert len(errs) == 1 and "3 件はライブラリにだけ追加" in errs[0]
    assert len(c.project.tracks) == MAX_TRACKS and len(c.sources) == 3


# 9. 選択が外れてから同じトラックを選び直しても、ミキサーがスクロールする
def test_mixer_reveal_resets(win, songs):
    c = win.ctrl
    c.load_files(songs[:3], add_tracks=True)
    c.wait_idle()
    tid = c.project.tracks[2].id
    c.select(tid)
    assert win.mixer._revealed == tid
    c.select(None)
    assert win.mixer._revealed is None
