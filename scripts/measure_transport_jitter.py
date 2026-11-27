"""実機の画面（フォント）で、時刻表示が変わったときに音量欄・拡大ボタンが左右に動くかを測る。

使い方: python scripts/measure_transport_jitter.py
出力の「動いた幅」が 0 なら揺れていない。
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtCore import QPoint  # noqa: E402

from audio_mix_studio.app import build_app  # noqa: E402
from audio_mix_studio.ui.main_window import MainWindow  # noqa: E402

app = build_app([])
w = MainWindow()
w.resize(1536, 1024)
w.show()
w.ctrl.project.add_track("a.wav", "a", 3600.0)
w.ctrl.engine.set_project(w.ctrl.project)
tr = w.transport
xs = []
for i in range(400):  # 0 秒から 1.111 秒ずつ約 443 秒まで（どの桁の数字も入れ替わるよう端数をずらす）
    w.ctrl.player.seek(i * 1.0 + i * 0.111)
    tr.refresh()
    app.processEvents()
    xs.append((tr.vol.mapTo(tr, QPoint(0, 0)).x(), tr.zoom_in.mapTo(tr, QPoint(0, 0)).x()))
vol = [a for a, _ in xs]
zoom = [b for _, b in xs]
print(f"音量欄の位置: {min(vol)}〜{max(vol)}（動いた幅 {max(vol) - min(vol)} px）")
print(f"拡大ボタンの位置: {min(zoom)}〜{max(zoom)}（動いた幅 {max(zoom) - min(zoom)} px）")
w.ctrl.dirty = False
w.close()
