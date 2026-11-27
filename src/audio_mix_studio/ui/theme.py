"""配色・フォント・スタイルシート（参考画像のネオン調）。"""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont

BG = "#040a18"
BG2 = "#071029"
PANEL = "#0a1430"
PANEL2 = "#0c1838"
LANE = "#060d22"
BORDER = "#1d4fb3"
BORDER_HI = "#3d8bff"
GLOW = QColor(40, 120, 255)
TEXT = "#e8f0ff"
TEXT2 = "#9fb2d8"
TEXT3 = "#62769e"
ACCENT = "#2f8bff"
ACCENT2 = "#7b3cff"
PLAYHEAD = "#ffd21f"
DANGER = "#ff4d6a"

UI_FONT = "Yu Gothic UI"
NUM_FONT = "Segoe UI"


def font(size: float = 10, bold: bool = False, family: str = UI_FONT) -> QFont:
    f = QFont(family)
    f.setPointSizeF(size)
    if bold:
        f.setWeight(QFont.Weight.DemiBold)
    return f


def qcolor(hex_: str, alpha: int = 255) -> QColor:
    c = QColor(hex_)
    c.setAlpha(alpha)
    return c


STYLE = f"""
/* フォントは QApplication.setFont で指定する（ここで指定すると各部品の setFont を上書きしてしまう） */
QWidget {{
    color: {TEXT};
}}
QWidget#root {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #050c1f, stop:0.5 {BG}, stop:1 #060a1c);
}}
QToolTip {{
    background: {PANEL2}; color: {TEXT}; border: 1px solid {BORDER_HI}; padding: 4px 6px;
}}
QLabel {{ background: transparent; }}
QLabel[role="title"] {{ font-size: 11.5pt; font-weight: 600; }}
QLabel[role="section"] {{ font-size: 11pt; font-weight: 600; }}
QLabel[role="muted"] {{ color: {TEXT2}; }}
QLabel[role="small"] {{ color: {TEXT2}; font-size: 9pt; }}

/* ツールバーのボタン */
QPushButton[kind="tool"] {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #0f1d42, stop:1 #0a1532);
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 8px 16px;
    font-size: 10.5pt;
}}
QPushButton[kind="tool"]:hover {{ border-color: {BORDER_HI}; background: #12245a; }}
QPushButton[kind="tool"]:pressed {{ background: #0a1a46; }}
QPushButton[kind="tool"]:disabled {{ color: {TEXT3}; border-color: #16305f; }}

/* グラデーションの主ボタン（書き出し） */
QPushButton[kind="primary"] {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #1d6dff, stop:0.6 #3d5cff, stop:1 #8a3dff);
    border: 1px solid #6fa5ff;
    border-radius: 10px;
    padding: 8px 22px;
    font-size: 15pt;
    font-weight: 700;
}}
QPushButton[kind="primary"]:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #3a82ff, stop:0.6 #566fff, stop:1 #9b55ff);
}}
QPushButton[kind="primary"]:pressed {{ background: #2a52d6; }}
QPushButton[kind="primary"]:disabled {{ background: #1a2550; color: {TEXT3}; border-color: #26386a; }}
QPushButton[kind="hero"] {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #1b74ff, stop:0.55 #3b5dff, stop:1 #a03cff);
    border: 1px solid #7fb0ff;
    border-radius: 34px;
    font-size: 17pt;
    font-weight: 700;
    padding: 10px 24px;
}}
QPushButton[kind="hero"]:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #3a88ff, stop:0.55 #5672ff, stop:1 #b055ff);
}}
QPushButton[kind="hero"]:disabled {{ background: #1a2550; color: {TEXT3}; border-color: #26386a; }}

/* 枠付きの普通のボタン */
QPushButton[kind="ghost"] {{
    background: #0b1636;
    border: 1px solid {BORDER};
    border-radius: 7px;
    padding: 6px 12px;
}}
QPushButton[kind="ghost"]:hover {{ border-color: {BORDER_HI}; background: #102252; }}
QPushButton[kind="ghost"]:checked {{ background: #163a86; border-color: {BORDER_HI}; }}
QPushButton[kind="ghost"]:disabled {{ color: {TEXT3}; }}
QPushButton[kind="icon"] {{
    background: transparent; border: none; border-radius: 6px; padding: 4px;
}}
QPushButton[kind="icon"]:hover {{ background: rgba(80, 140, 255, 0.18); }}
QPushButton[kind="win"] {{ background: transparent; border: none; padding: 6px; border-radius: 4px; }}
QPushButton[kind="win"]:hover {{ background: rgba(255,255,255,0.10); }}
QPushButton[kind="winclose"] {{ background: transparent; border: none; padding: 6px; border-radius: 4px; }}
QPushButton[kind="winclose"]:hover {{ background: #c42b3c; }}

/* S / M の小さなボタン */
QPushButton[kind="sm"] {{
    background: #0a1532; border: 1px solid #2b4f94; border-radius: 4px;
    min-width: 20px; max-width: 20px; min-height: 20px; max-height: 20px; padding: 0px;
    font-size: 9pt; font-weight: 600;
}}
QPushButton[kind="sm"]:hover {{ border-color: {BORDER_HI}; }}
QPushButton[kind="sm"][flag="solo"]:checked {{ background: #e0b100; color: #1a1200; border-color: #ffd84a; }}
QPushButton[kind="sm"][flag="mute"]:checked {{ background: #2f6dff; color: white; border-color: #8fb6ff; }}
QPushButton[kind="smbig"] {{
    background: #0a1532; border: 1px solid #2b4f94; border-radius: 5px;
    min-width: 30px; max-width: 30px; min-height: 26px; max-height: 26px; padding: 0px;
    font-size: 10.5pt; font-weight: 600;
}}
QPushButton[kind="smbig"]:hover {{ border-color: {BORDER_HI}; }}
QPushButton[kind="smbig"][flag="solo"]:checked {{ background: #e0b100; color: #1a1200; border-color: #ffd84a; }}
QPushButton[kind="smbig"][flag="mute"]:checked {{ background: #2f6dff; color: white; border-color: #8fb6ff; }}

/* 入力欄 */
QLineEdit, QAbstractSpinBox, QComboBox {{
    background: #060e26;
    border: 1px solid #1f3f86;
    border-radius: 6px;
    padding: 2px 8px;
    min-height: 26px;
    selection-background-color: {ACCENT};
}}
QLineEdit:focus, QAbstractSpinBox:focus, QComboBox:focus {{ border-color: {BORDER_HI}; }}
QLineEdit[role="search"] {{ padding-left: 30px; color: {TEXT}; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{
    background: transparent; border: none; width: 16px;
}}
QAbstractSpinBox::up-arrow {{ image: url(:/ams/chev-up.svg); width: 10px; height: 10px; }}
QAbstractSpinBox::down-arrow {{ image: url(:/ams/chev-down.svg); width: 10px; height: 10px; }}
QAbstractSpinBox:disabled, QLineEdit:disabled, QComboBox:disabled {{ color: {TEXT3}; border-color: #16305f; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ image: url(:/ams/chev-down.svg); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{
    background: {PANEL2}; border: 1px solid {BORDER_HI}; selection-background-color: #1d4fb3; outline: none;
}}

/* スライダー */
QSlider::groove:horizontal {{ height: 6px; background: #13234d; border-radius: 3px; }}
QSlider::sub-page:horizontal {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #1c5cff, stop:1 #39a0ff); border-radius: 3px;
}}
QSlider::handle:horizontal {{
    background: #eaf3ff; border: 3px solid #3b8cff; width: 10px; height: 10px; margin: -5px 0; border-radius: 8px;
}}
QSlider::handle:horizontal:hover {{ border-color: #79b4ff; }}
QSlider::groove:vertical {{ width: 26px; background: #0b1838; border-radius: 3px; }}
QSlider::handle:vertical {{
    background: #dfe9ff; border: 1px solid #9bbcff; height: 8px; margin: 0 -3px; border-radius: 2px;
}}

/* チェックボックス */
QCheckBox {{ spacing: 8px; background: transparent; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 4px; border: 1px solid #2c5bc0; background: #071232; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: #8fbcff; image: url(:/ams/check.svg); }}
QCheckBox:disabled {{ color: {TEXT3}; }}

/* タブ（詳細編集・分析） */
QTabBar {{ background: transparent; }}
QTabBar::tab {{
    background: #0a1430; border: 1px solid #1f3f86; padding: 7px 14px; margin-right: 2px;
    border-top-left-radius: 6px; border-top-right-radius: 6px; color: {TEXT2};
}}
QTabBar::tab:selected {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1f5fe0, stop:1 #143f9e);
    color: white; border-color: #4c8dff;
}}
QTabBar::tab:hover:!selected {{ color: {TEXT}; border-color: {BORDER_HI}; }}
QTabWidget::pane {{ border: none; background: transparent; }}

/* スクロールバー */
QScrollBar:horizontal {{ height: 10px; background: #060d22; border-radius: 5px; margin: 0; }}
QScrollBar::handle:horizontal {{ background: #2a3b66; border-radius: 5px; min-width: 40px; }}
QScrollBar::handle:horizontal:hover {{ background: #3d5a99; }}
QScrollBar:vertical {{ width: 10px; background: #060d22; border-radius: 5px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #2a3b66; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}

/* リスト（音源ライブラリ） */
QListWidget {{ background: transparent; border: none; outline: none; }}
QListWidget::item {{ border: none; padding: 0; margin: 0 0 4px 0; }}

QMenu {{ background: {PANEL2}; border: 1px solid {BORDER_HI}; padding: 4px; }}
QMenu::item {{ padding: 6px 22px 6px 14px; border-radius: 4px; }}
QMenu::item:selected {{ background: #1d4fb3; }}
QMenu::separator {{ height: 1px; background: #1f3f86; margin: 4px 6px; }}

QProgressBar {{ background: #0a1532; border: 1px solid #1f3f86; border-radius: 6px; text-align: center; height: 18px; }}
QProgressBar::chunk {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #1d6dff, stop:1 #8a3dff); border-radius: 5px;
}}
QMessageBox, QDialog, QFileDialog {{ background: {PANEL}; }}
QMessageBox QPushButton, QDialog QPushButton {{
    background: #0f1d42; border: 1px solid {BORDER}; border-radius: 6px; padding: 6px 16px; min-width: 70px;
}}
QMessageBox QPushButton:hover, QDialog QPushButton:hover {{ border-color: {BORDER_HI}; }}
"""
