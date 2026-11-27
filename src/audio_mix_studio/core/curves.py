"""フェード・クロスフェードのカーブ。"""

from __future__ import annotations

import numpy as np

# 表示名（UI のコンボボックスで使う）
CURVES: dict[str, str] = {
    "equal_power": "Equal Power",
    "linear": "Linear",
    "s_curve": "S-Curve",
}


def curve_gain(kind: str, x: np.ndarray) -> np.ndarray:
    """フェードの進み具合 x (0=無音, 1=原音) をゲインに変換する。"""
    x = np.clip(np.asarray(x, dtype=np.float64), 0.0, 1.0)
    if kind == "linear":
        return x
    if kind == "equal_power":
        return np.sin(x * (np.pi / 2))
    if kind == "s_curve":
        return 0.5 - 0.5 * np.cos(np.pi * x)
    raise ValueError(f"未知のカーブ: {kind}")
