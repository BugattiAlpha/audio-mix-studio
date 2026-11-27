"""プロジェクトの書き出し。"""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from pathlib import Path

from .audio_io import EXPORT_FORMATS, resample, write_audio
from .engine import Engine
from .model import OutputSettings


class NothingToExport(Exception):
    pass


class ExportCancelled(Exception):
    pass


def safe_filename(name: str) -> str:
    name = re.sub(r'[\\/:*?"<>|]+', "_", name).strip().strip(".")
    return name or "mix"


def unique_path(folder: str | Path, stem: str, ext: str) -> Path:
    """同名のファイルがあれば " (2)" などを付けた名前にする。"""
    folder = Path(folder)
    p = folder / f"{safe_filename(stem)}.{ext}"
    i = 2
    while p.exists():
        p = folder / f"{safe_filename(stem)} ({i}).{ext}"
        i += 1
    return p


def extension_for(out: OutputSettings) -> str:
    return EXPORT_FORMATS[out.format_label][0]


def export_project(engine: Engine, out: OutputSettings, path: str | Path,
                   progress: Callable[[float], None] | None = None,
                   cancel: Callable[[], bool] | None = None) -> Path:
    """engine に設定済みのプロジェクトを path に書き出す。途中で中止したらファイルを残さない。"""
    if out.format_label not in EXPORT_FORMATS:
        raise ValueError(f"未知の出力形式: {out.format_label}")
    fmt, subtype, bitrate = EXPORT_FORMATS[out.format_label]
    if engine.total_frames() == 0 or not engine.has_audio():
        raise NothingToExport("書き出す音がありません（トラックが無いか、すべてミュートです）")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    def prog(v: float) -> None:
        if progress:
            progress(v)

    try:
        mix = engine.render(progress=lambda v: prog(0.8 * v), cancel=cancel)
    except InterruptedError as e:
        raise ExportCancelled from e
    if cancel and cancel():
        raise ExportCancelled
    mix = resample(mix, engine.sr, int(out.samplerate))
    prog(0.88)
    tmp = path.with_name(f".{path.stem}.partial.{fmt}")
    try:
        write_audio(tmp, mix, int(out.samplerate), fmt, subtype, bitrate)
        if cancel and cancel():
            raise ExportCancelled
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()
    prog(1.0)
    return path
