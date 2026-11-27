"""トラック 50 本（上限）での動作と、上限を超えたときの扱い。"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import time  # noqa: E402

import pytest  # noqa: E402
import soundfile as sf  # noqa: E402

from audio_mix_studio.app import build_app  # noqa: E402
from audio_mix_studio.core.model import MAX_TRACKS, TRACK_COLORS, Project  # noqa: E402
from audio_mix_studio.ui.main_window import MainWindow  # noqa: E402
from tests.conftest import sine  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return build_app([])


@pytest.fixture(scope="module")
def many_songs(tmp_path_factory):
    d = tmp_path_factory.mktemp("many")
    out = []
    for i in range(MAX_TRACKS + 3):
        p = d / f"song{i:02d}.wav"
        sf.write(str(p), sine(2.0, freq=200 + 10 * i, amp=0.3), 44100)
        out.append(str(p))
    return out


@pytest.fixture
def win(app):
    w = MainWindow()
    w.resize(1536, 1024)
    w.show()
    app.processEvents()
    yield w
    w.ctrl.dirty = False
    w.close()


def test_model_limit_and_colors():
    p = Project()
    for i in range(MAX_TRACKS):
        p.add_track(f"{i}.wav", f"{i}", 1.0)
    assert MAX_TRACKS == 50 and not p.can_add()
    with pytest.raises(ValueError):
        p.add_track("x.wav", "x", 1.0)
    # 最初の 10 本はすべて別の色、先頭 4 色は参考画像の 青・紫・緑・橙
    assert [t.color_index for t in p.tracks[:10]] == list(range(10))
    assert [t.color for t in p.tracks[:4]] == ["#2f8bff", "#a259ff", "#2bd96b", "#ffa62b"]
    assert len(set(TRACK_COLORS)) == 10


def test_fifty_tracks_load_edit_and_paint(win, many_songs, app):
    c = win.ctrl
    msgs = []
    c.message.connect(lambda m, k: msgs.append((m, k)))
    c.load_files(many_songs, add_tracks=True)  # 53 件渡す → 50 件だけ
    c.wait_idle(60000)
    assert len(c.project.tracks) == MAX_TRACKS
    assert any("3 件は読み込みませんでした" in m for m, _ in msgs)
    assert len(win.timeline._headers) == MAX_TRACKS and len(win.mixer._strips) == MAX_TRACKS
    assert c.engine.duration() == pytest.approx(100.0)
    # これ以上は追加できない（ライブラリからの追加も止まる）
    assert c.add_track_from_source(many_songs[0]) is None
    assert len(c.project.tracks) == MAX_TRACKS

    # 50 本あっても、1 回の編集（音量のドラッグ 1 刻み）が十分速い
    t_last = c.project.tracks[-1]
    times = []
    for k in range(20):
        t0 = time.perf_counter()
        c.edit_track(lambda t, v=k: setattr(t, "volume", 0.5 + v / 100), t_last.id, commit=False)
        app.processEvents()
        times.append(time.perf_counter() - t0)
    c.commit()
    times.sort()
    assert times[len(times) // 2] < 0.05, f"編集 1 回の中央値 {times[len(times) // 2] * 1000:.1f} ms"

    # 最後のトラックを選ぶと、タイムラインがそこまでスクロールする
    c.select(t_last.id)
    app.processEvents()
    bar = win.timeline.area.verticalScrollBar()
    assert bar.maximum() > 0 and bar.value() > bar.maximum() * 0.8
    # 描画は見えている範囲だけ（キャッシュの高さが表示領域と同じ）
    win.timeline.canvas.repaint()
    vis_h = win.timeline.area.viewport().height()
    assert win.timeline.canvas._cache is not None
    dpr = win.timeline.canvas._cache.devicePixelRatio()
    assert win.timeline.canvas._cache.height() / dpr <= vis_h + 2
    # 全体の書き出し用合成も 50 本で正しい長さ
    assert len(c.engine.render()) == 100 * 44100


def test_limit_counts_files_still_loading(win, many_songs):
    c = win.ctrl
    c.load_files(many_songs[:30], add_tracks=True)
    c.load_files(many_songs[30:], add_tracks=True)  # 読み込み中の 30 件も数えて、残り 20 件だけ
    c.wait_idle(60000)
    assert len(c.project.tracks) == MAX_TRACKS
