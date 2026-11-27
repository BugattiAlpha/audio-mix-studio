"""線画アイコン（SVG を文字列で持ち、色を指定して描く）。"""

from __future__ import annotations

import tempfile
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

ASSETS = Path(__file__).with_name("assets")

_PATHS: dict[str, str] = {
    "open": '<path d="M3 8V5.5A1.5 1.5 0 0 1 4.5 4H9l2 2h7.5A1.5 1.5 0 0 1 20 7.5V9"/>'
            '<path d="M3 8v10.5A1.5 1.5 0 0 0 4.5 20h13.2a1.5 1.5 0 0 0 1.4-1l2.6-7.4A1 1 0 0 0 20.8 10H7.2'
            'a1.5 1.5 0 0 0-1.4 1L3.4 18"/>',
    "plus": '<path d="M12 4v16M4 12h16" stroke-width="2.6"/>',
    "trash": '<path d="M4 7h16M9 7V4.5h6V7M6 7l1 13h10l1-13M10 11v5.5M14 11v5.5"/>',
    "undo": '<path d="M9 14L4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/>',
    "redo": '<path d="M15 14l5-5-5-5"/><path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13"/>',
    "download": '<path d="M12 3v12M6.5 10l5.5 5.5 5.5-5.5M4 20.5h16" stroke-width="2.4"/>',
    "music": '<path d="M9 18V5.5l11-2.5v12.5"/><circle cx="6" cy="18" r="3" fill="currentColor"/>'
             '<circle cx="17" cy="15.5" r="3" fill="currentColor"/>',
    "note": '<path d="M10 18V4l8 3"/><circle cx="7" cy="18" r="3" fill="currentColor"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2"/>',
    "play": '<path d="M8 4.5v15l12-7.5z" fill="currentColor" stroke-linejoin="round"/>',
    "pause": '<rect x="6" y="4.5" width="4" height="15" rx="1" fill="currentColor"/>'
             '<rect x="14" y="4.5" width="4" height="15" rx="1" fill="currentColor"/>',
    "stop": '<rect x="5.5" y="5.5" width="13" height="13" rx="2" fill="currentColor"/>',
    "prev": '<path d="M6 5v14" stroke-width="2.6"/><path d="M19 5.5v13L9 12z" fill="currentColor"/>',
    "next": '<path d="M18 5v14" stroke-width="2.6"/><path d="M5 5.5v13L15 12z" fill="currentColor"/>',
    "volume": '<path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z" fill="currentColor"/>'
              '<path d="M15.5 9a4 4 0 0 1 0 6M18 6.5a7.5 7.5 0 0 1 0 11"/>',
    "volume_off": '<path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z" fill="currentColor"/><path d="M16 9.5l5 5M21 9.5l-5 5"/>',
    "zoom_in": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M20 20l-4.6-4.6M7.5 10.5h6M10.5 7.5v6"/>',
    "zoom_out": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M20 20l-4.6-4.6M7.5 10.5h6"/>',
    "chev-down": '<path d="M6 9l6 6 6-6"/>',
    "chev-up": '<path d="M6 15l6-6 6 6"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5" stroke-width="3"/>',
    "scissors": '<circle cx="6" cy="6.5" r="3"/><circle cx="6" cy="17.5" r="3"/>'
                '<path d="M8.3 8.4L20 19M8.3 15.6L20 5"/>',
    "detail": '<circle cx="12" cy="12" r="2.6" fill="currentColor"/><circle cx="12" cy="4.5" r="2"/>'
              '<circle cx="12" cy="19.5" r="2"/><circle cx="4.5" cy="8.3" r="2"/><circle cx="19.5" cy="8.3" r="2"/>'
              '<circle cx="4.5" cy="15.7" r="2"/><circle cx="19.5" cy="15.7" r="2"/>',
    "sparkle": '<path d="M10 3.5l1.8 5.2 5.2 1.8-5.2 1.8L10 17.5l-1.8-5.2L3 10.5l5.2-1.8z" fill="currentColor"/>'
               '<path d="M18 14l.9 2.1 2.1.9-2.1.9L18 20l-.9-2.1-2.1-.9 2.1-.9z" fill="currentColor"/>',
    "eq": '<path d="M4 20v-5M9 20V9M14 20v-8M19 20V4" stroke-width="2.6"/>',
    "comp": '<path d="M2 12h3l1.5-4 2.5 9 3-13 3 13 2.5-9 1.5 4h3"/>',
    "cube": '<path d="M12 2.5l8.5 4.8v9.4L12 21.5l-8.5-4.8V7.3z"/><path d="M3.5 7.3L12 12l8.5-4.7M12 12v9.5"/>',
    "noise": '<path d="M2 12h1.5M5.5 9v6M8.5 6v12M11.5 9.5v5M14.5 4v16M17.5 8v8M20.5 10.5v3"/>',
    "pitch": '<path d="M10 17V5l9-2v11"/><circle cx="7.5" cy="17" r="2.5" fill="currentColor"/>'
             '<circle cx="16.5" cy="14" r="2.5" fill="currentColor"/>',
    # 下が開いた 270° の速度計（半円だと下側が切れたように見えるため）
    "speed": '<path d="M5.64 18.36A9 9 0 1 1 18.36 18.36"/><path d="M12 12.5l4-4.5" stroke-width="2.4"/>'
             '<circle cx="12" cy="12.5" r="1.7" fill="currentColor"/>',
    "mixer": '<rect x="3" y="3" width="7.5" height="7.5" rx="1.5" fill="currentColor"/>'
             '<rect x="13.5" y="3" width="7.5" height="7.5" rx="1.5"/><rect x="3" y="13.5" width="7.5" height="7.5" rx="1.5"/>'
             '<rect x="13.5" y="13.5" width="7.5" height="7.5" rx="1.5" fill="currentColor"/>',
    "wave": '<path d="M2 12h2.5l2-5 3 11 3-15 3 17 2.5-10 1.5 2H22"/>',
    "output": '<circle cx="12" cy="7.5" r="3.5" fill="currentColor"/>'
              '<path d="M5 20.5a7 7 0 0 1 14 0z" fill="currentColor"/>',
    "folder": '<path d="M3 6.5A1.5 1.5 0 0 1 4.5 5H9l2 2h8.5A1.5 1.5 0 0 1 21 8.5v9a1.5 1.5 0 0 1-1.5 1.5h-15'
              'A1.5 1.5 0 0 1 3 17.5z" fill="currentColor"/>',
    "save": '<path d="M5 3.5h11l3 3V20.5H5z"/><path d="M8 3.5v5h7v-5M8 20.5v-6.5h8v6.5"/>',
    "minimize": '<path d="M5 12h14"/>',
    "maximize": '<rect x="5" y="5" width="14" height="14" rx="1"/>',
    "restore": '<rect x="5" y="8" width="11" height="11" rx="1"/><path d="M8 8V5h11v11h-3"/>',
    "close": '<path d="M6 6l12 12M18 6L6 18"/>',
    "x": '<path d="M7 7l10 10M17 7L7 17"/>',
    "crossfade": '<path d="M3 18L21 6M3 6l18 12"/>',
    "preset": '<path d="M12 3l2.6 5.6 6.1.7-4.5 4.2 1.2 6L12 16.6 6.6 19.5l1.2-6L3.3 9.3l6.1-.7z"/>',
    "close-gap": '<path d="M2.5 12H10M6.5 8.5L10 12l-3.5 3.5M21.5 12H14M17.5 8.5L14 12l3.5 3.5M12 5v14"/>',
    "fit": '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
    "up": '<path d="M12 19V5M6 11l6-6 6 6"/>',
    "down": '<path d="M12 5v14M6 13l6 6 6-6"/>',
}


def svg(name: str, color: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
            f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" color="{color}">'
            f'{_PATHS[name].replace("currentColor", color)}</svg>')


@lru_cache(maxsize=512)
def pixmap(name: str, color: str = "#e8f0ff", size: int = 20, dpr: float = 2.0) -> QPixmap:
    r = QSvgRenderer(QByteArray(svg(name, color).encode()))
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    r.render(p, QRectF(0, 0, size * dpr, size * dpr))
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def icon(name: str, color: str = "#e8f0ff", size: int = 20) -> QIcon:
    return QIcon(pixmap(name, color, size))


@lru_cache(maxsize=1)
def stylesheet_icon_dir() -> str:
    """スタイルシートから参照する SVG（矢印・チェック）を一時フォルダに書き出し、そのパスを返す。"""
    d = Path(tempfile.gettempdir()) / "audio_mix_studio_icons"
    d.mkdir(exist_ok=True)
    for name, color in (("chev-down", "#9fb2d8"), ("chev-up", "#9fb2d8"), ("check", "#ffffff")):
        (d / f"{name}.svg").write_text(svg(name, color), encoding="utf-8")
    return d.as_posix()


def logo_pixmap() -> QPixmap:
    return QPixmap(str(ASSETS / "logo.png"))


def app_icon() -> QIcon:
    return QIcon(str(ASSETS / "app.ico"))
