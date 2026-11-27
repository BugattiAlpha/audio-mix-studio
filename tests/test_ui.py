"""画面を出さないモードでメイン画面を組み立て、操作の流れを確かめる。"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import json  # noqa: E402

import numpy as np  # noqa: E402
import pytest  # noqa: E402
import soundfile as sf  # noqa: E402
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from audio_mix_studio.app import build_app  # noqa: E402
from audio_mix_studio.ui.main_window import MainWindow, _ExportJob  # noqa: E402
from tests.conftest import sine  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return build_app([])


@pytest.fixture
def songs(tmp_path):
    paths = []
    for i, (sec, f) in enumerate(((6.0, 330), (5.0, 440), (4.0, 550))):
        p = tmp_path / f"song{i}.wav"
        sf.write(str(p), sine(sec, freq=f, amp=0.4), 44100)
        paths.append(str(p))
    return paths


@pytest.fixture
def win(app):
    w = MainWindow()
    w.resize(1536, 1024)
    w.show()
    app.processEvents()
    yield w
    w.ctrl.dirty = False
    w.close()


def load(win, paths):
    win.ctrl.load_files(paths, add_tracks=True)
    win.ctrl.wait_idle()


def test_load_creates_tracks_and_library(win, songs):
    load(win, songs)
    c = win.ctrl
    assert [t.name for t in c.project.tracks] == ["song0.wav", "song1.wav", "song2.wav"]
    assert [t.clips[0].position for t in c.project.tracks] == pytest.approx([0, 6, 11])
    assert win.library.list.count() == 3
    assert c.engine.duration() == pytest.approx(15.0)
    assert c.selected_id == c.project.tracks[0].id
    assert win.transport.total.text() == "/ 00:15.000"
    assert len(win.mixer._strips) == 3 and len(win.timeline._headers) == 3


def test_bad_file_reported_others_loaded(win, songs, tmp_path):
    bad = tmp_path / "broken.mp3"
    bad.write_bytes(b"\x00" * 64)
    got = []
    win.ctrl.loadFailed.connect(got.append)
    win.show_load_errors = lambda errs: None  # ダイアログを出さない
    load(win, [str(bad), songs[0]])
    assert len(got) == 1 and got[0][0][0].endswith("broken.mp3")
    assert [t.name for t in win.ctrl.project.tracks] == ["song0.wav"]


def test_detail_fade_updates_model_and_undo(win, songs):
    load(win, songs)
    c = win.ctrl
    d = win.detail
    d.fade_in.spin.setValue(1.5)
    t = c.project.tracks[0]
    assert t.clips[0].fade_in == pytest.approx(1.5)
    assert d.fade_in.slider.value() == 15
    c.undo()
    assert c.project.tracks[0].clips[0].fade_in == 0
    assert d.fade_in.spin.value() == 0
    c.redo()
    assert c.project.tracks[0].clips[0].fade_in == pytest.approx(1.5)


def test_crossfade_checkbox(win, songs):
    load(win, songs)
    c = win.ctrl
    second = c.project.tracks[1]
    c.select(second.id)
    win.detail.xf_len.spin.setValue(1.0)
    win.detail.xf_on.setChecked(True)
    assert second.xfade_on and second.clips[0].position == pytest.approx(5.0)
    assert c.project.tracks[0].clips[0].fade_out == pytest.approx(1.0)
    assert c.project.tracks[2].clips[0].position == pytest.approx(11.0)  # 後ろのトラックは動かさない
    assert c.engine.duration() == pytest.approx(15.0)
    # 1本目は前が無いのでチェックできない
    c.select(c.project.tracks[0].id)
    assert not win.detail.xf_on.isEnabled()


def test_apply_cut_keeps_audio_in_place(win, songs):
    load(win, songs)
    c = win.ctrl
    t = c.project.tracks[1]  # 6 秒目から始まる
    c.select(t.id)
    win.detail.cut_a.setValue(1.0)
    win.detail.cut_b.setValue(3.0)
    assert c.sel_range == (1.0, 3.0)
    assert t.clips[0].cut_in == 0  # まだ適用していない
    assert win.detail.apply.isEnabled()
    win.detail.apply.click()
    assert (t.clips[0].cut_in, t.clips[0].cut_out) == (1.0, 3.0)
    assert t.clips[0].position == pytest.approx(7.0)  # 元の 1 秒目はタイムラインの 7 秒目のまま
    assert not win.detail.apply.isEnabled()


def test_mute_syncs_between_header_and_mixer(win, songs):
    load(win, songs)
    c = win.ctrl
    tid = c.project.tracks[0].id
    win.mixer._strips[tid].mute.click()
    assert c.project.tracks[0].mute
    assert win.timeline._headers[tid].mute.isChecked()
    assert win.detail.mute.isChecked()
    win.timeline._headers[tid].mute.click()
    assert not c.project.tracks[0].mute and not win.mixer._strips[tid].mute.isChecked()


def test_header_volume_and_fader_sync(win, songs):
    load(win, songs)
    c = win.ctrl
    tid = c.project.tracks[0].id
    win.mixer._strips[tid].fader.setValue(60)
    assert c.project.tracks[0].volume == pytest.approx(0.6)
    assert win.timeline._headers[tid].vol.value() == 60
    assert win.detail.vol.value() == 60


def test_effect_toggle_processes_in_background(win, songs):
    load(win, songs)
    c = win.ctrl
    win.effects.toggles["speed_on"].setChecked(True)
    win.detail.fx_sliders[-1][0].spin.setValue(2.0)  # スピード 2 倍
    c.wait_idle()
    t = c.project.tracks[0]
    assert t.effects.speed_on and t.effects.speed == 2.0
    assert t.length() == pytest.approx(3.0)
    assert c.engine.pending(c.project) == []
    assert len(c.engine.processed(t, t.clips[0])) == 3 * 44100  # 2 倍速で 6 秒 → 3 秒
    assert win.detail.fx_toggles["speed_on"].isChecked()


def test_preset_and_delete(win, songs):
    load(win, songs)
    c = win.ctrl
    win.effects.apply_preset("声を聞きやすく")
    fx = c.project.tracks[0].effects
    assert fx.eq_on and fx.comp_on and fx.nr_on and not fx.speed_on
    c.wait_idle()
    win.title.delete.click()
    assert len(c.project.tracks) == 2
    assert c.selected_id == c.project.tracks[0].id


def test_save_open_roundtrip_and_missing(win, songs, tmp_path):
    load(win, songs)
    c = win.ctrl
    c.edit_track(lambda t: setattr(t.clips[0], "fade_in", 0.5))
    path = tmp_path / "mix.amsproj"
    c.save_project(str(path))
    assert not c.dirty and path.exists()
    data = json.loads(path.read_text(encoding="utf-8"))
    data["tracks"][2]["source_path"] = str(tmp_path / "gone.wav")
    path.write_text(json.dumps(data), encoding="utf-8")
    c.sources.clear()
    win.show_load_errors = lambda errs: None
    c.open_project(str(path))
    c.wait_idle()
    assert c.project.tracks[0].clips[0].fade_in == pytest.approx(0.5)
    assert c.is_missing(c.project.tracks[2]) and not c.is_missing(c.project.tracks[0])
    assert "見つかりません" in win.timeline._headers[c.project.tracks[2].id].name.text()


def test_export_job(win, songs, tmp_path):
    load(win, songs)
    c = win.ctrl
    c.project.output.format_label = "WAV (16-bit)"
    c.project.output.samplerate = 48000
    out = tmp_path / "out.wav"
    job = _ExportJob(c, out)
    done = []
    job.signals.done.connect(done.append)
    job.run()
    assert done == [str(out)]
    info = sf.info(str(out))
    assert info.samplerate == 48000 and info.frames == 15 * 48000
    y, _ = sf.read(str(out))
    assert np.max(np.abs(y)) == pytest.approx(0.4, abs=0.02)


def test_canvas_drag_fade_and_move(win, songs, app):
    load(win, songs)
    c = win.ctrl
    tl = win.timeline
    cv = tl.canvas
    t = c.project.tracks[1]
    c.select(t.id)
    app.processEvents()
    # クリップ本体を右へドラッグ → 位置が動く（履歴は1件）
    g = cv.clip_geom(1, t)
    start = QPoint(int((g["x0"] + g["x1"]) / 2), int(g["mid"]))
    dx = int(2.0 * tl.pps)
    n_hist = len(c.history._states)
    QTest.mousePress(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    QTest.mouseMove(cv, start + QPoint(dx // 2, 0))
    QTest.mouseMove(cv, start + QPoint(dx, 0))
    QTest.mouseRelease(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start + QPoint(dx, 0))
    assert t.clips[0].position == pytest.approx(8.0, abs=2 / tl.pps)
    assert len(c.history._states) == n_hist + 1
    # フェードインの頂点を右へドラッグ
    g = cv.clip_geom(1, t)
    p0 = QPoint(int(g["fi"]), int(g["top"]))
    assert cv.hit(p0)[0] == "fade_in"
    d2 = int(1.0 * tl.pps)
    QTest.mousePress(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p0)
    QTest.mouseMove(cv, p0 + QPoint(d2 // 2, 0))
    QTest.mouseMove(cv, p0 + QPoint(d2, 0))
    QTest.mouseRelease(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p0 + QPoint(d2, 0))
    assert t.clips[0].fade_in == pytest.approx(1.0, abs=2 / tl.pps)
    assert win.detail.fade_in.value() == pytest.approx(t.clips[0].fade_in, abs=0.05)


def test_canvas_selection_handle_drag(win, songs, app):
    load(win, songs)
    c = win.ctrl
    cv = win.timeline.canvas
    t = c.project.tracks[0]
    xa, _xb = cv.sel_geom(0, t)
    g = cv.clip_geom(0, t)
    p0 = QPoint(int(xa), int(g["mid"]))
    assert cv.hit(p0)[0] == "sel_a"
    d = int(1.0 * win.timeline.pps)
    QTest.mousePress(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p0)
    QTest.mouseMove(cv, p0 + QPoint(d // 2, 0))
    QTest.mouseMove(cv, p0 + QPoint(d, 0))
    QTest.mouseRelease(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p0 + QPoint(d, 0))
    a, b = c.sel_range
    assert a == pytest.approx(1.0, abs=2 / win.timeline.pps) and b == pytest.approx(6.0)
    assert win.detail.cut_a.value() == pytest.approx(a, abs=1e-3)
    assert t.clips[0].cut_in == 0  # ハンドルは選択だけ。適用はボタンかダブルクリック
    c.apply_cut()
    assert t.clips[0].cut_in == pytest.approx(a)


def test_ruler_click_seeks(win, songs):
    load(win, songs)
    tl = win.timeline
    x = int(tl.x_of(4.0))
    QTest.mouseClick(tl.ruler, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(x, 20))
    assert win.ctrl.player.position() == pytest.approx(4.0, abs=2 / tl.pps)


def test_transport_jump(win, songs):
    load(win, songs)
    tr = win.transport
    tr.jump(1)
    assert win.ctrl.player.position() == pytest.approx(6.0)
    tr.jump(1)
    assert win.ctrl.player.position() == pytest.approx(11.0)
    tr.jump(-1)
    assert win.ctrl.player.position() == pytest.approx(6.0)
