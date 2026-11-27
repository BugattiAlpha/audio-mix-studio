"""実機の画面（フォント）で、詳細編集の各タブの中身がパネルの幅に収まるかを測り、画像を保存する。

使い方: python scripts/check_detail_panel_fit.py <画像の保存先フォルダ>
各タブで「中身の最小幅 <= 表示幅」なら見切れない。
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from audio_mix_studio.app import build_app  # noqa: E402
from audio_mix_studio.ui.main_window import MainWindow  # noqa: E402

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
name = "27 会えなくても（WISE feat.西野カナ）Remastered 2026 Extended Version.mp3"
app = build_app([])
w = MainWindow()
w.resize(1536, 1024)
w.show()
w.ctrl.edit(lambda p: p.add_track("C:/m/" + name, name, 300.0))
w.ctrl.edit(lambda p: p.add_track("C:/m/" + name, name, 300.0))
w.ctrl.select(w.ctrl.project.tracks[1].id)
ok = True
for i in range(w.detail.tabs.count()):
    w.detail.tabs.setCurrentIndex(i)
    app.processEvents()
    area = w.detail.tabs.widget(i)
    need, vw = area.widget().minimumSizeHint().width(), area.viewport().width()
    ok &= need <= vw
    print(f"{w.detail.tabs.tabText(i)}: 中身の最小幅 {need} px / 表示幅 {vw} px -> {'OK' if need <= vw else '見切れ'}")
    w.detail.grab().save(str(out / f"detail_tab{i}.png"))
w.grab().save(str(out / "window.png"))
print("結果:", "すべて収まる" if ok else "見切れあり")
w.ctrl.dirty = False
w.close()
