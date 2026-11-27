"""生成したロゴ（黒背景）を切り出して、黒を透明にした PNG とアイコン (.ico) を作る。

使い方: python scripts/make_logo_assets.py <生成PNG> <出力フォルダ>
"""
import sys
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

src, out = sys.argv[1], Path(sys.argv[2])
img = QImage(src).convertToFormat(QImage.Format.Format_RGBA8888)
w, h = img.width(), img.height()
arr = np.frombuffer(img.constBits(), np.uint8).reshape(h, img.bytesPerLine() // 4, 4)[:, :w].astype(np.float32)
rgb = arr[..., :3]
alpha = rgb.max(axis=2)
# 生成画像の背景に乗っている微かなノイズを切る
alpha = np.clip((alpha - 10) / (255 - 10), 0, 1)
col = np.where(alpha[..., None] > 0, rgb / np.maximum(rgb.max(axis=2, keepdims=True), 1) * 255, 0)
rgba = np.dstack([col, alpha * 255]).astype(np.uint8)
ys, xs = np.nonzero(alpha > 0.04)
cx, cy = (xs.min() + xs.max()) // 2, (ys.min() + ys.max()) // 2
half = int(max(xs.max() - xs.min(), ys.max() - ys.min()) * 0.62)
crop = np.ascontiguousarray(rgba[max(cy - half, 0):cy + half, max(cx - half, 0):cx + half])
q = QImage(crop.data, crop.shape[1], crop.shape[0], crop.shape[1] * 4, QImage.Format.Format_RGBA8888).copy()
out.mkdir(parents=True, exist_ok=True)
q.scaled(256, 256, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation).save(str(out / "logo.png"))
q.scaled(256, 256, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation).save(str(out / "app.ico"))
print("ok", crop.shape)
