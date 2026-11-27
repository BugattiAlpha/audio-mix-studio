"""検証用：曲を読み込んで編集した状態のメイン画面を PNG に保存する。

使い方: python scripts/screenshot.py <曲フォルダ> <出力PNG> [幅 高さ]
"""
import faulthandler
import sys
from pathlib import Path

faulthandler.dump_traceback_later(90, exit=True)  # 固まったら原因の位置を出して終わる

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtCore import QTimer  # noqa: E402

from audio_mix_studio.app import build_app  # noqa: E402
from audio_mix_studio.ui.main_window import MainWindow  # noqa: E402

folder, out = Path(sys.argv[1]), sys.argv[2]
w_, h_ = (int(sys.argv[3]), int(sys.argv[4])) if len(sys.argv) > 4 else (1536, 1024)
app = build_app([])
win = MainWindow()
win.resize(w_, h_)
win.show()
c = win.ctrl
files = [folder / n for n in ("Beautiful Day.mp3", "Dreamscape.wav", "Sky Journey.mp3", "Morning Light.wav")]
c.load_files([str(f) for f in files], add_tracks=True)
c.wait_idle()
t1, t2, t3, t4 = c.project.tracks


def setup(p):
    t2.clips[0].cut_in, t2.clips[0].cut_out, t2.clips[0].position, t2.clips[0].fade_in, t2.clips[0].fade_out = 20, 150, 15, 2, 2
    t3.clips[0].cut_in, t3.clips[0].cut_out = 0, 130
    t3.clips[0].position = 55
    t3.clips[0].fade_in = 2
    t4.clips[0].cut_in, t4.clips[0].cut_out, t4.xfade_on, t4.xfade_len = 0, 90, True, 2.0
    t1.volume = 1.0


c.edit(setup)
c.select(t1.id)
c.set_sel_range(30.0, 150.0)
c.player.seek(75.25)
c.wait_idle()
win.timeline.fit_all()


def shot():
    app.processEvents()
    win.grab().save(out)
    c.dirty = False  # 終了時の保存確認を出さない
    print("saved", out)
    app.quit()


QTimer.singleShot(600, shot)
app.exec()
