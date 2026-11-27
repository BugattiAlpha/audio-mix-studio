"""秒数と "mm:ss.mmm" 表記の相互変換。"""

from __future__ import annotations

import re

_NUM = re.compile(r"^\d+(?:\.\d*)?$")


def format_time(sec: float, hours: bool = False) -> str:
    """秒を "mm:ss.mmm"（hours=True なら "hh:mm:ss.mmm"）にする。負の値は 0 とみなす。"""
    ms_total = int(round(max(0.0, float(sec)) * 1000))
    ms = ms_total % 1000
    s_total = ms_total // 1000
    s = s_total % 60
    m_total = s_total // 60
    if hours:
        return f"{m_total // 60:02d}:{m_total % 60:02d}:{s:02d}.{ms:03d}"
    return f"{m_total:02d}:{s:02d}.{ms:03d}"


def parse_time(text: str) -> float:
    """"ss.sss" / "m:ss.sss" / "h:mm:ss.sss" を秒に変換する。不正な入力は ValueError。"""
    t = text.strip().replace(",", ".")
    if not t:
        raise ValueError("空の時間表記")
    parts = t.split(":")
    if len(parts) > 3 or not all(_NUM.match(p) for p in parts):
        raise ValueError(f"時間表記が不正です: {text!r}")
    values = [float(p) for p in parts]
    # 先頭以外の分・秒は 60 未満でなければならない
    if any(v >= 60 for v in values[1:]):
        raise ValueError(f"時間表記が不正です: {text!r}")
    total = 0.0
    for v in values:
        total = total * 60 + v
    return total
