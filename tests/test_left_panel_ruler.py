"""左の音源ライブラリへのドロップ・エフェクト枠の見切れ・再生位置での分割メニュー（2026-11-27）。"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
import soundfile as sf  # noqa: E402
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl  # noqa: E402
from PySide6.QtGui import QDragEnterEvent, QDropEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QLabel  # noqa: E402

from audio_mix_studio.app import build_app  # noqa: E402
from audio_mix_studio.ui.main_window import MainWindow  # noqa: E402
from audio_mix_studio.ui.timeline import LaneCanvas  # noqa: E402
from tests.conftest import sine  # noqa: E402

SR = 44100


@pytest.fixture(scope="module")
def app():
    return build_app([])


@pytest.fixture
def win(app):
    w = MainWindow()
    w.resize(1536, 1024)
    w.show()
    app.processEvents()
    yield w
    w.ctrl.dirty = False
    w.close()


def wav(tmp_path, name, sec=10.0):
    p = tmp_path / name
    sf.write(str(p), sine(sec, amp=0.4), SR)
    return str(p)


def drop_on(widget, paths, app):
    md = QMimeData()
    md.setUrls([QUrl.fromLocalFile(p) for p in paths])
    pos = QPointF(widget.width() / 2, widget.height() / 2)
    enter = QDragEnterEvent(pos.toPoint(), Qt.DropAction.CopyAction, md, Qt.MouseButton.LeftButton,
                            Qt.KeyboardModifier.NoModifier)
    app.sendEvent(widget, enter)
    accepted = enter.isAccepted()
    drop = QDropEvent(pos, Qt.DropAction.CopyAction, md, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    app.sendEvent(widget, drop)
    return accepted


# ---------------------------------------------------------------- ライブラリへのドロップ
def test_drop_on_library_adds_sources_without_tracks(win, app, tmp_path):
    c = win.ctrl
    paths = [wav(tmp_path, "a.wav"), wav(tmp_path, "b.wav", 5.0)]
    assert drop_on(win.library, paths, app)
    c.wait_idle()
    app.processEvents()
    assert set(c.sources) == {str(p) for p in map(type(tmp_path), paths)}
    assert c.project.tracks == []  # ライブラリにだけ入る
    assert win.library.list.count() == 2 and not win.library.empty.isVisible()


def test_drop_on_library_rejects_unsupported(win, app, tmp_path):
    txt = tmp_path / "memo.txt"
    txt.write_text("x", encoding="utf-8")
    drop_on(win.library, [str(txt)], app)
    win.ctrl.wait_idle()
    assert win.ctrl.sources == {}


def test_drop_highlight_shows_and_clears(win, app, tmp_path):
    lib = win.library
    md = QMimeData()
    md.setUrls([QUrl.fromLocalFile(wav(tmp_path, "c.wav"))])
    enter = QDragEnterEvent(QPoint(20, 20), Qt.DropAction.CopyAction, md, Qt.MouseButton.LeftButton,
                            Qt.KeyboardModifier.NoModifier)
    app.sendEvent(lib, enter)
    assert lib._drop_hover
    from PySide6.QtGui import QDragLeaveEvent
    app.sendEvent(lib, QDragLeaveEvent())
    assert not lib._drop_hover


# ---------------------------------------------------------------- エフェクト枠の見切れ
@pytest.mark.parametrize("size", [(1280, 720), (1366, 768), (1536, 864), (1536, 1024)])
def test_effects_rows_are_not_squeezed(app, size):
    w = MainWindow()
    w.resize(*size)
    w.show()
    app.processEvents()
    try:
        fx = w.effects
        assert fx.height() >= fx.minimumSizeHint().height()
        bottom = fx.height() - fx.body.contentsMargins().bottom()
        for lab in fx.findChildren(QLabel):
            if not lab.isVisible():
                continue
            assert lab.height() >= lab.sizeHint().height(), (lab.text(), lab.height())
            assert lab.width() >= lab.sizeHint().width(), (lab.text(), lab.width())
            assert lab.mapTo(fx, QPoint(0, 0)).y() + lab.height() <= bottom, lab.text()
    finally:
        w.ctrl.dirty = False
        w.close()


# ---------------------------------------------------------------- 再生位置での分割メニュー
def loaded(win, tmp_path, app):
    win.ctrl.load_files([wav(tmp_path, "song.wav")], add_tracks=True)
    win.ctrl.wait_idle()
    win.timeline.fit_all()
    app.processEvents()
    return win.ctrl.project.tracks[0]


def choose(monkeypatch, label_start):
    seen = {}

    def fake(m, _pos):
        for a in m.actions():
            if a.text():
                seen[a.text()] = a.isEnabled()
        for a in m.actions():
            if a.text().startswith(label_start):
                return a if a.isEnabled() else None
        raise AssertionError(list(seen))

    monkeypatch.setattr(LaneCanvas, "exec_menu", staticmethod(fake))
    return seen


def test_right_click_on_ruler_playhead_splits_at_playhead(win, app, tmp_path, monkeypatch):
    t = loaded(win, tmp_path, app)
    c = win.ctrl
    c.player.seek(4.321)
    tl = win.timeline
    seen = choose(monkeypatch, "ここで分割")
    x = int(round(tl.x_of(4.321))) + 3  # 線から少しずれていても再生位置ちょうどで分ける
    QTest.mouseClick(tl.ruler, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, QPoint(x, 20))
    app.processEvents()
    assert seen and c.player.position() == pytest.approx(4.321, abs=1e-3)  # 右クリックでは再生位置を動かさない
    assert len(t.clips) == 2
    head = t.first_clip()
    assert head.cut_out == pytest.approx(4.321, abs=1.0 / SR)


def test_right_click_on_ruler_away_from_playhead_uses_clicked_time(win, app, tmp_path, monkeypatch):
    t = loaded(win, tmp_path, app)
    tl = win.timeline
    choose(monkeypatch, "ここで分割")
    x = int(round(tl.x_of(7.0)))
    QTest.mouseClick(tl.ruler, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, QPoint(x, 20))
    app.processEvents()
    assert t.first_clip().cut_out == pytest.approx(7.0, abs=2 / tl.pps)


def test_ruler_menu_without_selection_shows_message(win, app, monkeypatch):
    msgs = []
    win.ctrl.message.connect(lambda m, k: msgs.append(k))
    called = []
    monkeypatch.setattr(LaneCanvas, "exec_menu", staticmethod(lambda m, _p: called.append(1)))
    QTest.mouseClick(win.timeline.ruler, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, QPoint(50, 20))
    assert called == [] and msgs == ["error"]


def test_right_click_on_lane_near_playhead_snaps(win, app, tmp_path, monkeypatch):
    t = loaded(win, tmp_path, app)
    c = win.ctrl
    tl = win.timeline
    c.player.seek(5.555)
    choose(monkeypatch, "ここで分割")
    g = tl.canvas.clip_geom(0, t)
    x = int(round(tl.x_of(5.555))) - 4
    QTest.mouseClick(tl.canvas, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, QPoint(x, int(g["mid"])))
    app.processEvents()
    assert t.first_clip().cut_out == pytest.approx(5.555, abs=1.0 / SR)


# ---------------------------------------------------------------- レビュー指摘（2026-11-27）
def test_drop_project_on_library_does_not_open_it(win, app, tmp_path):
    c = win.ctrl
    c.load_files([wav(tmp_path, "keep.wav")], add_tracks=True)
    c.wait_idle()
    proj = tmp_path / "other.amsproj"
    proj.write_text('{"version": 2, "name": "other", "tracks": []}', encoding="utf-8")
    msgs = []
    c.message.connect(lambda m, k: msgs.append(k))
    drop_on(win.library, [str(proj)], app)
    app.processEvents()
    assert len(c.project.tracks) == 1 and c.project.name != "other"
    assert "error" in msgs


def test_drop_already_loaded_tells_and_selects(win, app, tmp_path):
    c = win.ctrl
    a, b = wav(tmp_path, "a.wav"), wav(tmp_path, "b.wav")
    c.load_files([a, b], add_tracks=False)
    c.wait_idle()
    app.processEvents()
    win.library.list.setCurrentRow(0)
    msgs = []
    c.message.connect(lambda m, k: msgs.append(k))
    drop_on(win.library, [b], app)
    app.processEvents()
    assert msgs == ["info"]
    assert win.library.selected_path() == str(type(tmp_path)(b))


def test_search_box_does_not_take_file_drops(win):
    assert not win.library.search.acceptDrops()


def test_drop_overlay_is_drawn_above_children(win, app, tmp_path):
    lib = win.library
    md = QMimeData()
    md.setUrls([QUrl.fromLocalFile(wav(tmp_path, "c.wav"))])
    app.sendEvent(lib, QDragEnterEvent(QPoint(20, 20), Qt.DropAction.CopyAction, md, Qt.MouseButton.LeftButton,
                                       Qt.KeyboardModifier.NoModifier))
    ov = lib._overlay
    assert ov.isVisible() and ov.geometry() == lib.rect()
    assert lib.children()[-1] is ov  # 一覧や検索欄より上
    from PySide6.QtGui import QDragLeaveEvent
    app.sendEvent(lib, QDragLeaveEvent())
    assert not ov.isVisible()


def test_empty_hint_does_not_force_viewport_larger_than_list(win, app):
    lib = win.library
    lib.list.setFixedHeight(40)
    app.processEvents()
    assert lib.list.viewport().height() <= lib.list.height()


def test_ruler_menu_prefers_a_clip_that_can_be_split(win, app, tmp_path, monkeypatch):
    t = loaded(win, tmp_path, app)
    c = win.ctrl
    tail_id = c.split_clip(t.id, t.clips[0].id, 5.0)
    # 後ろ側（5 秒）を 0.95 秒へ動かして前側に重ねる。5.9 秒は後ろ側の終わり（5.95）間際、前側では中ほど
    c.edit(lambda p: setattr(p.tracks[0].clip(tail_id), "position", 0.95))
    head = next(x for x in t.clips if x.id != tail_id)
    c.edit(lambda p: setattr(head, "cut_out", 8.0))
    c.select(t.id, tail_id)
    c.player.seek(5.9)
    win.timeline.fit_all()
    app.processEvents()
    seen = choose(monkeypatch, "ここで分割")
    x = int(round(win.timeline.x_of(5.9)))
    QTest.mouseClick(win.timeline.ruler, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, QPoint(x, 20))
    app.processEvents()
    here = next(k for k in seen if k.startswith("ここで分割"))
    assert seen[here] is True and len(t.clips) == 3
    assert head.cut_out == pytest.approx(5.9, abs=1e-3)


def test_lane_snap_only_inside_clicked_clip(win, app, tmp_path, monkeypatch):
    t = loaded(win, tmp_path, app)
    c = win.ctrl
    tl = win.timeline
    tail_id = c.split_clip(t.id, t.clips[0].id, 6.0)
    c.edit(lambda p: setattr(p.tracks[0].clip(tail_id), "position", 200.0))  # 6..200 秒は隙間（縮小して 2 px > 0.1 秒にする）
    head = next(x for x in t.clips if x.id != tail_id)
    tl.fit_all()
    app.processEvents()
    end_x = tl.x_of(6.0)
    c.player.seek(tl.t_of(end_x + 3))  # 再生位置は前側の終わりの 3 px 先（隙間の中）
    choose(monkeypatch, "ここで分割")
    g = tl.canvas.clip_geom(0, t, head)
    x = int(end_x) - 2  # 前側の中、終わりの 2 px 手前（再生位置の 6 px 以内）
    assert 2 / tl.pps > 0.1
    assert abs(x - tl.x_of(c.player.position())) <= 6
    QTest.mouseClick(tl.canvas, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, QPoint(x, int(g["mid"])))
    app.processEvents()
    assert len(t.clips) == 3  # 再生位置（クリップの外）に寄せず、クリックした位置で分けた
