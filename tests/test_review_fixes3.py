"""3 回目のコードレビュー（2 回目の修正の確認）で見つかった不具合の再発防止テスト。"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import threading  # noqa: E402
import time  # noqa: E402

import numpy as np  # noqa: E402
import pytest  # noqa: E402
import soundfile as sf  # noqa: E402

from audio_mix_studio.app import build_app  # noqa: E402
from audio_mix_studio.core import engine as engine_mod  # noqa: E402
from audio_mix_studio.core.engine import Engine  # noqa: E402
from audio_mix_studio.core.history import History  # noqa: E402
from audio_mix_studio.core.model import Project  # noqa: E402
from audio_mix_studio.core.player import Player  # noqa: E402
from audio_mix_studio.ui.controller import _ProcessJob  # noqa: E402
from audio_mix_studio.ui.main_window import MainWindow  # noqa: E402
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


def one_track_engine(seconds=1.0):
    eng = Engine()
    p = Project()
    eng.set_source("a.wav", sine(seconds))
    t = p.add_track("a.wav", "a", seconds)
    eng.set_project(p)
    return eng, p, t


# 2. ロックを待つ間に止められたら、プロジェクトの音を 1 ブロックも鳴らさず、位置も動かさない
def test_callback_rechecks_playing_inside_lock():
    eng, _p, _t = one_track_engine()
    pl = Player(eng)
    pl.seek(0.5)
    pos = pl.position()
    pl._playing = True
    out = np.ones((1024, 2), dtype=np.float32)
    pl._lock.acquire()
    th = threading.Thread(target=pl._callback, args=(out, 1024, None, None))
    th.start()
    time.sleep(0.1)  # コールバックは最初の確認を通ってロック待ち
    pl._playing = False  # その間に止める（stop_audition と同じ状態）
    pl._lock.release()
    th.join(2)
    assert pl.position() == pos
    assert np.all(out == 0) and pl.meter() == (0.0, 0.0, 0.0, 0.0)


# 3. 代わりの音を作る処理まで失敗しても、素の音で続けて「処理中」が消える
def test_fit_length_failure_falls_back_to_raw(monkeypatch):
    eng, p, t = one_track_engine(2.0)
    t.effects.speed_on, t.effects.speed = True, 2.0
    monkeypatch.setattr(engine_mod, "process_track_audio", lambda *a, **k: (_ for _ in ()).throw(MemoryError()))
    monkeypatch.setattr(Engine, "_fit_length", staticmethod(lambda *a: (_ for _ in ()).throw(MemoryError())))
    assert eng.compute(t) is False
    assert eng.failed(p) == [t] and len(eng.processed(t, t.clips[0])) == 2 * 44100


def test_process_job_always_reports_done(monkeypatch, app):
    eng, _p, t = one_track_engine()
    t.effects.eq_on = True
    monkeypatch.setattr(Engine, "compute", lambda self, tr: (_ for _ in ()).throw(RuntimeError()))
    job = _ProcessJob(eng, [t])
    got = []
    job.signals.done.connect(got.append)
    job.run()
    assert got == [["a"]]


# 4. 保存で決まった名前は、利用者が自分で付けた名前の記録を上書きしない
def test_save_name_does_not_overwrite_user_rename():
    h = History()
    h.reset({"name": "My Mix Project"})
    h.push({"name": "Foo"})
    h.undo()
    h.replace_value("name", ("My Mix Project", ""), "Bar")
    assert h.current() == {"name": "Bar"}
    assert h.redo() == {"name": "Foo"}


# 1. 上限の通知は読み込み完了の通知と 1 つにまとめる（あとから上書きされない）
def test_skip_notice_is_last_message(win, tmp_path):
    c = win.ctrl
    paths = []
    for i in range(3):
        p = tmp_path / f"s{i}.wav"
        sf.write(str(p), sine(0.5), 44100)
        paths.append(str(p))
    msgs = []
    c.message.connect(lambda m, k: msgs.append((m, k)))
    c.load_files(paths, add_tracks=True)
    for i in range(50):
        c.project.add_track(f"z{i}.wav", f"z{i}", 1.0)
    c.wait_idle()
    last = msgs[-1]
    assert last[1] == "error" and "3 件の音源を読み込みました" in last[0] and "3 件はライブラリにだけ追加" in last[0]


# 6. 同じファイルが 2 回渡されても 1 回として扱う
def test_duplicate_paths_deduplicated(win, tmp_path):
    p = tmp_path / "a.wav"
    sf.write(str(p), sine(0.5), 44100)
    c = win.ctrl
    c.load_files([str(p), str(p)], add_tracks=True)
    c.wait_idle()
    assert len(c.project.tracks) == 1


# 7. エフェクト計算中は書き出しを始めず、終わるのを待つ
def test_export_waits_for_processing(win, tmp_path):
    c = win.ctrl
    c.project.add_track("a.wav", "a", 1.0)
    c._processing = True
    win.start_export(tmp_path / "x.wav")
    assert win._export_job is None and win._pending_export == tmp_path / "x.wav"
    # 待っている間にウィンドウを閉じたら、計算が終わっても書き出さない
    win.hide()
    c._processing = False
    win._retry_export()
    assert win._export_job is None and win._pending_export is None
