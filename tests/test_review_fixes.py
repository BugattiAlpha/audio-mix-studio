"""コードレビュー（2026-11-27）で見つかった不具合の再発防止テスト。"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import json  # noqa: E402

import numpy as np  # noqa: E402
import pytest  # noqa: E402
import soundfile as sf  # noqa: E402

from audio_mix_studio.app import build_app  # noqa: E402
from audio_mix_studio.core import engine as engine_mod  # noqa: E402
from audio_mix_studio.core.engine import Engine  # noqa: E402
from audio_mix_studio.core.model import Project  # noqa: E402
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


@pytest.fixture
def songs(tmp_path):
    out = []
    for i, sec in enumerate((6.0, 3.0, 6.0)):
        p = tmp_path / f"s{i}.wav"
        sf.write(str(p), sine(sec, freq=300 + 100 * i, amp=0.4), 44100)
        out.append(str(p))
    return out


def load(win, paths):
    win.ctrl.load_files(paths, add_tracks=True)
    win.ctrl.wait_idle()


# 1. 両側がクロスフェードの短いトラックで、フェードが重なりと一致し、relayout を繰り返しても動かない
def test_double_crossfade_is_stable_and_matches_overlap():
    p = Project()
    for d in (10, 4, 10):
        p.add_track("x.wav", "x", d)
    a, b, c = p.tracks
    for t in (b, c):
        t.xfade_on, t.xfade_len = True, 3.0
    p.relayout()
    first = p.to_dict()
    for _ in range(5):
        p.relayout()
    assert p.to_dict() == first
    assert a.clips[0].fade_out == pytest.approx(a.end() - b.clips[0].position)  # A のフェードアウト＝B との重なり
    assert b.clips[0].fade_in == pytest.approx(a.clips[0].fade_out)
    assert b.clips[0].fade_out == pytest.approx(b.end() - c.clips[0].position)
    assert c.clips[0].fade_in == pytest.approx(b.clips[0].fade_out)
    assert b.clips[0].fade_in + b.clips[0].fade_out <= b.length() + 1e-9


# 2. エフェクトの計算に失敗しても、同じ設定で計算し直し続けない
def test_failed_effect_is_not_recomputed_forever(monkeypatch):
    eng = Engine()
    p = Project()
    eng.set_source("a.wav", sine(1.0))
    t = p.add_track("a.wav", "a", 1.0)
    t.effects.eq_on = True

    def boom(*_a, **_k):
        raise MemoryError("テスト")

    monkeypatch.setattr(engine_mod, "process_track_audio", boom)
    assert eng.pending(p) == [t]
    assert eng.compute(t) is False
    assert eng.pending(p) == []
    np.testing.assert_array_equal(eng.processed(t, t.clips[0]), sine(1.0))


def test_failed_effect_reports_once_in_ui(win, songs, monkeypatch):
    load(win, songs[:1])
    msgs = []
    win.ctrl.message.connect(lambda m, k: msgs.append((m, k)))
    monkeypatch.setattr(engine_mod, "process_track_audio", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    win.effects.toggles["eq_on"].setChecked(True)
    win.ctrl.wait_idle(5000)
    assert not win.ctrl.processing
    assert sum(1 for m, k in msgs if k == "error" and "計算できなかった" in m) == 1


# 3. ライブラリから外した後の Undo で、音源を読み直す
def test_undo_after_remove_source_reloads_audio(win, songs):
    load(win, songs[:1])
    c = win.ctrl
    path = c.project.tracks[0].source_path
    c.remove_source(path)
    assert not c.project.tracks and path not in c.sources
    c.undo()
    c.wait_idle()
    assert path in c.sources
    assert not c.is_missing(c.project.tracks[0])
    assert c.engine.has_audio()


# 4. 初回保存のファイルに、画面と同じ名前が入る
def test_first_save_writes_file_name_as_project_name(win, songs, tmp_path):
    load(win, songs[:1])
    path = tmp_path / "party.amsproj"
    win.ctrl.save_project(str(path))
    assert json.loads(path.read_text(encoding="utf-8"))["name"] == "party"
    assert win.ctrl.project.name == "party"
    assert "party" in win.tabs.label.text()


# 5. 短いトラックを選んだ後でも、フェードの表示が実際の値と一致する
def test_fade_spin_not_clamped_by_previous_track(win, songs):
    load(win, songs)
    c = win.ctrl
    short, long_ = c.project.tracks[1], c.project.tracks[0]
    c.edit_track(lambda t: setattr(t.clips[0], "fade_in", 5.0), long_.id)
    c.select(short.id)  # 3 秒のトラック → 最大 3.0
    c.select(long_.id)
    assert win.detail.fade_in.value() == pytest.approx(5.0)
    assert win.detail.fade_in.slider.value() == 50


# 6. ライブラリの試聴を止めても、プロジェクトの再生位置は残る
def test_audition_stop_keeps_project_position(win, songs):
    load(win, songs)
    pl = win.ctrl.player
    pl.seek(7.5)
    pl._ensure_stream = lambda: None  # 再生デバイスを開かない
    pl.audition(win.ctrl.engine.source(songs[0]))
    assert pl.auditioning
    pl.stop_audition()
    assert not pl.auditioning and pl.position() == pytest.approx(7.5)


# 7. 同じ音源を 2 つのジョブが読んでも、追加を頼んだ側のトラックができる
def test_track_added_when_same_file_loaded_by_two_jobs(win, songs):
    c = win.ctrl
    c.load_files([songs[0]], add_tracks=False)
    c.load_files([songs[0]], add_tracks=True)
    c.wait_idle()
    assert len(c.project.tracks) == 1


# 8. 保存確認で取り消したら、一緒に落とした音源も読み込まない
def test_cancel_discard_skips_audio(win, songs, tmp_path):
    load(win, songs[:1])
    c = win.ctrl
    c.dirty = True
    proj = tmp_path / "other.amsproj"
    proj.write_text(json.dumps(Project().to_dict()), encoding="utf-8")
    win.confirm_discard = lambda: False
    win.open_paths([str(proj), songs[1]])
    c.wait_idle()
    assert len(c.project.tracks) == 1


# 10. 編集のたびにライブラリの一覧を作り直さない
def test_library_not_rebuilt_on_edit(win, songs):
    load(win, songs)
    before = dict(win.library._items)
    win.ctrl.edit_track(lambda t: setattr(t, "volume", 0.5))
    assert win.library._items == before
    assert all(win.library._items[p] is before[p] for p in before)
