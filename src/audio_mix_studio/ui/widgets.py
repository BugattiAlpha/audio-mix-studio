"""共通の部品：発光パネル、トグル、つまみ、スライダーと数値の連動、時間入力、メーター、通知。"""

from __future__ import annotations

import math

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
    QValidator,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ..core.timefmt import format_time, parse_time
from . import icons, theme


# --------------------------------------------------------------------------- パネル
class NeonPanel(QFrame):
    """角丸で、青く発光した枠を持つパネル。title を渡すと見出し行を付ける。"""

    def __init__(self, title: str = "", icon_name: str = "", parent: QWidget | None = None,
                 radius: int = 10, glow: bool = True) -> None:
        super().__init__(parent)
        self.radius = radius
        self.glow = glow
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(12, 10, 12, 12)
        self.body.setSpacing(8)
        self.header: QHBoxLayout | None = None
        if title:
            hdr = QHBoxLayout()
            hdr.setSpacing(8)
            if icon_name:
                ic = QLabel()
                ic.setPixmap(icons.pixmap(icon_name, "#4aa3ff", 20))
                hdr.addWidget(ic)
            lab = QLabel(title)
            lab.setProperty("role", "title")
            hdr.addWidget(lab)
            hdr.addStretch(1)
            self.body.addLayout(hdr)
            self.header = hdr

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        g = QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0, QColor(12, 24, 58, 235))
        g.setColorAt(1, QColor(7, 15, 38, 235))
        path = QPainterPath()
        path.addRoundedRect(r, self.radius, self.radius)
        p.fillPath(path, g)
        if self.glow:  # 外側に向けて薄くなる線を重ねて発光を表す
            for i, a in enumerate((26, 14, 7)):
                pen = QPen(QColor(50, 130, 255, a), 2 + i * 2)
                p.setPen(pen)
                p.drawRoundedRect(r, self.radius, self.radius)
        p.setPen(QPen(QColor(45, 110, 230, 210), 1.2))
        p.drawRoundedRect(r, self.radius, self.radius)
        # 上辺のハイライト
        p.setPen(QPen(QColor(120, 180, 255, 70), 1))
        p.drawLine(QPointF(r.left() + self.radius, r.top() + 1), QPointF(r.right() - self.radius, r.top() + 1))


def section_label(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setProperty("role", "section")
    return lab


class ElidedLabel(QLabel):
    """幅に収まらない文字を「…」で省略して描くラベル。全文はツールチップで読める。

    普通の QLabel は文字の長さぶんの最小幅を持つので、長い曲名を入れるとパネルを押し広げてしまう。
    """

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full = ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setText(text)

    def setText(self, text: str) -> None:  # noqa: N802
        self._full = text
        super().setText(text)
        self._update_tip()
        self.update()

    def full_text(self) -> str:
        return self._full

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(20, super().minimumSizeHint().height())

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setFont(self.font())
        p.setPen(self.palette().color(self.foregroundRole()))
        r = self.contentsRect()
        text = self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, r.width())
        p.drawText(r, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), text)

    def _update_tip(self) -> None:
        """省略したときだけ全文をツールチップに出す（省略していなければ画面と同じ文なので出さない）。"""
        w = self.contentsRect().width()
        shortened = self.fontMetrics().horizontalAdvance(self._full) > w
        self.setToolTip(self._full if shortened else "")

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._update_tip()


def hline() -> QFrame:
    f = QFrame()
    f.setFixedHeight(1)
    f.setStyleSheet("background: #1a3672;")
    return f


# --------------------------------------------------------------------------- トグル
class ToggleSwitch(QAbstractButton):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pos = 0.0
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._start)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(34, 18)

    def _start(self, on: bool) -> None:
        self._anim.stop()
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def setChecked(self, on: bool) -> None:  # noqa: N802
        super().setChecked(on)
        self._anim.stop()
        self._pos = 1.0 if on else 0.0
        self.update()

    def _get(self) -> float:
        return self._pos

    def _set(self, v: float) -> None:
        self._pos = v
        self.update()

    knob = Property(float, _get, _set)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(1, 1, self.width() - 2, self.height() - 2)
        off, on = QColor("#1a2647"), QColor("#2f8bff")
        c = QColor(
            int(off.red() + (on.red() - off.red()) * self._pos),
            int(off.green() + (on.green() - off.green()) * self._pos),
            int(off.blue() + (on.blue() - off.blue()) * self._pos),
        )
        if not self.isEnabled():
            c = QColor("#141d38")
        p.setPen(QPen(QColor("#2a4a8f"), 1))
        p.setBrush(c)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        d = r.height() - 4
        x = r.left() + 2 + (r.width() - d - 4) * self._pos
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#ffffff") if self.isEnabled() else QColor("#5a6789"))
        p.drawEllipse(QRectF(x, r.top() + 2, d, d))


# --------------------------------------------------------------------------- つまみ
class Knob(QWidget):
    valueChanged = Signal(float)
    committed = Signal()

    def __init__(self, minimum: float = 0.0, maximum: float = 1.0, value: float = 0.5,
                 default: float | None = None, bipolar: bool = False, color: str = "#2f8bff",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.minimum, self.maximum = minimum, maximum
        self._value = value
        self.default = value if default is None else default
        self.bipolar = bipolar
        self.color = QColor(color)
        self._drag_y: float | None = None
        self._drag_v = 0.0
        self.setCursor(Qt.CursorShape.SizeVerCursor)
        self.setFixedSize(40, 40)
        self.setToolTip("上下にドラッグで調整・ダブルクリックで初期値")

    def value(self) -> float:
        return self._value

    def setValue(self, v: float, emit: bool = False) -> None:  # noqa: N802
        v = min(max(v, self.minimum), self.maximum)
        if abs(v - self._value) < 1e-9:
            return
        self._value = v
        self.update()
        if emit:
            self.valueChanged.emit(v)

    def _frac(self) -> float:
        return (self._value - self.minimum) / (self.maximum - self.minimum)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag_y = e.position().y()
            self._drag_v = self._value

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if self._drag_y is None:
            return
        dy = self._drag_y - e.position().y()
        fine = 0.25 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1.0
        self.setValue(self._drag_v + dy / 150 * (self.maximum - self.minimum) * fine, emit=True)

    def mouseReleaseEvent(self, _e) -> None:  # noqa: N802
        if self._drag_y is not None:
            self._drag_y = None
            self.committed.emit()

    def mouseDoubleClickEvent(self, _e) -> None:  # noqa: N802
        self.setValue(self.default, emit=True)
        self.committed.emit()

    def wheelEvent(self, e) -> None:  # noqa: N802
        step = (self.maximum - self.minimum) / 50 * (1 if e.angleDelta().y() > 0 else -1)
        self.setValue(self._value + step, emit=True)
        self.committed.emit()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = min(self.width(), self.height())
        r = QRectF((self.width() - s) / 2 + 4, (self.height() - s) / 2 + 4, s - 8, s - 8)
        # 外周の目盛りリング
        p.setPen(QPen(QColor("#1b2c58"), 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(r, -45 * 16, 270 * 16)
        f = self._frac()
        if self.bipolar:
            start, span = 90.0, -(f - 0.5) * 270
        else:
            start, span = 225.0, -f * 270
        p.setPen(QPen(self.color, 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(r, int(start * 16), int(span * 16))
        inner = r.adjusted(5, 5, -5, -5)
        g = QRadialGradient(inner.center() + QPointF(-3, -4), inner.width())
        g.setColorAt(0, QColor("#2b3c66"))
        g.setColorAt(1, QColor("#0b1430"))
        p.setPen(QPen(QColor("#3a5ea8"), 1))
        p.setBrush(QBrush(g))
        p.drawEllipse(inner)
        ang = math.radians(225 - f * 270)
        c = inner.center()
        rad = inner.width() / 2 - 3
        p.setPen(QPen(QColor("#ffffff"), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(c + QPointF(math.cos(ang) * rad * 0.25, -math.sin(ang) * rad * 0.25),
                   c + QPointF(math.cos(ang) * rad, -math.sin(ang) * rad))


# --------------------------------------------------------------------------- スライダー＋数値
class SliderSpin(QWidget):
    """スライダーと数値入力を常に連動させる部品。

    valueChanged: 操作中も含めて値が変わるたびに出る（画面と音の即時反映用）
    committed: 1回の操作が終わったとき（ドラッグを離した・数値を確定した）に出る（元に戻すの記録用）
    """

    valueChanged = Signal(float)
    committed = Signal(float)

    def __init__(self, minimum: float, maximum: float, value: float = 0.0, decimals: int = 1,
                 step: float = 0.1, unit: str = "秒", label: str = "", parent: QWidget | None = None,
                 spin_width: int = 64) -> None:
        super().__init__(parent)
        self.scale = 10**decimals
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        if label:
            self.label = QLabel(label)
            lay.addWidget(self.label)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(int(round(minimum * self.scale)), int(round(maximum * self.scale)))
        self.slider.setSingleStep(max(1, int(round(step * self.scale))))
        self.slider.setPageStep(max(1, int(round(step * 10 * self.scale))))
        self.spin = QDoubleSpinBox()
        self.spin.setRange(minimum, maximum)
        self.spin.setDecimals(decimals)
        self.spin.setSingleStep(step)
        self.spin.setKeyboardTracking(False)
        self.spin.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.spin.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.spin.setFixedWidth(spin_width)
        lay.addWidget(self.slider, 1)
        lay.addWidget(self.spin)
        if unit:
            u = QLabel(unit)
            u.setProperty("role", "muted")
            lay.addWidget(u)
        self.set_value(value)
        self.slider.valueChanged.connect(self._from_slider)
        self.slider.sliderReleased.connect(lambda: self.committed.emit(self.value()))
        self.spin.valueChanged.connect(self._from_spin)

    def value(self) -> float:
        return float(self.spin.value())

    def set_value(self, v: float) -> None:
        """外からの値の反映（シグナルは出さない）。"""
        for w in (self.slider, self.spin):
            w.blockSignals(True)
        self.spin.setValue(v)
        self.slider.setValue(int(round(v * self.scale)))
        for w in (self.slider, self.spin):
            w.blockSignals(False)

    def set_maximum(self, m: float) -> None:
        for w in (self.slider, self.spin):
            w.blockSignals(True)
        self.spin.setMaximum(m)
        self.slider.setMaximum(int(round(m * self.scale)))
        for w in (self.slider, self.spin):
            w.blockSignals(False)

    def _from_slider(self, iv: int) -> None:
        v = iv / self.scale
        self.spin.blockSignals(True)
        self.spin.setValue(v)
        self.spin.blockSignals(False)
        self.valueChanged.emit(v)
        if not self.slider.isSliderDown():  # 溝のクリックやキー操作は、その場で1回の操作として確定
            self.committed.emit(v)

    def _from_spin(self, v: float) -> None:
        self.slider.blockSignals(True)
        self.slider.setValue(int(round(v * self.scale)))
        self.slider.blockSignals(False)
        self.valueChanged.emit(v)
        self.committed.emit(v)


# --------------------------------------------------------------------------- 時間入力
class TimeEdit(QDoubleSpinBox):
    """"mm:ss.mmm" で表示・入力する秒数欄。上下ボタンとホイールで 0.1 秒ずつ動く。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setDecimals(3)
        self.setSingleStep(0.1)
        self.setRange(0, 24 * 3600)
        self.setKeyboardTracking(False)
        self.setAccelerated(True)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.setMinimumWidth(130)

    def textFromValue(self, v: float) -> str:  # noqa: N802
        return format_time(v)

    def valueFromText(self, text: str) -> float:  # noqa: N802
        try:
            return parse_time(text)
        except ValueError:
            return self.value()

    def validate(self, text: str, pos: int):  # noqa: ANN201
        t = text.strip()
        if not t:
            return QValidator.State.Intermediate, text, pos
        try:
            v = parse_time(t)
        except ValueError:
            ok = all(c.isdigit() or c in ":., " for c in t)
            return (QValidator.State.Intermediate if ok else QValidator.State.Invalid), text, pos
        if self.minimum() <= v <= self.maximum():
            return QValidator.State.Acceptable, text, pos
        return QValidator.State.Intermediate, text, pos

    def set_value_silent(self, v: float) -> None:
        self.blockSignals(True)
        self.setValue(v)
        self.blockSignals(False)


# --------------------------------------------------------------------------- メーター
def amp_to_frac(a: float, floor_db: float = -60.0) -> float:
    if a <= 1e-6:
        return 0.0
    db = 20 * math.log10(a)
    return min(max((db - floor_db) / -floor_db, 0.0), 1.0)


class MeterBar(QWidget):
    """レベルメーター。style="bar" は色付きの棒、style="led" は緑→黄→赤の区切り表示。"""

    def __init__(self, orientation=Qt.Orientation.Horizontal, color: str = "#2f8bff", style: str = "bar",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.orientation = orientation
        self.color = QColor(color)
        self.style_ = style
        self._level = 0.0
        self._peak = 0.0
        self._peak_hold = 0
        if orientation == Qt.Orientation.Horizontal:
            self.setFixedHeight(7)
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        else:
            self.setFixedWidth(12)
            self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)

    def set_level(self, amp: float) -> None:
        f = amp_to_frac(amp)
        # 下がるときはゆっくり（見やすさのため）
        self._level = f if f > self._level else self._level * 0.82 + f * 0.18
        if f >= self._peak:
            self._peak, self._peak_hold = f, 20
        elif self._peak_hold > 0:
            self._peak_hold -= 1
        else:
            self._peak = max(0.0, self._peak - 0.02)
        self.update()

    def level(self) -> float:
        return self._level

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        horiz = self.orientation == Qt.Orientation.Horizontal
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#0d1a3d"))
        p.drawRoundedRect(r, 3, 3)
        if self.style_ == "led":
            n = max(6, int((r.height() if not horiz else r.width()) / 7))
            for i in range(n):
                f = (i + 0.5) / n
                if f < 0.7:
                    c = QColor("#22d35b")
                elif f < 0.88:
                    c = QColor("#f5d020")
                else:
                    c = QColor("#ff4040")
                if f > self._level:
                    c.setAlpha(45)
                seg = (r.height() if not horiz else r.width()) / n
                if horiz:
                    rr = QRectF(r.left() + i * seg + 0.5, r.top(), seg - 1.5, r.height())
                else:
                    rr = QRectF(r.left(), r.bottom() - (i + 1) * seg + 1, r.width(), seg - 1.6)
                p.setBrush(c)
                p.drawRect(rr)
        else:
            g = QLinearGradient(r.bottomLeft() if not horiz else r.topLeft(),
                                r.topLeft() if not horiz else r.topRight())
            base = QColor(self.color)
            g.setColorAt(0, base.darker(150))
            g.setColorAt(1, base.lighter(130))
            p.setBrush(g)
            if horiz:
                p.drawRoundedRect(QRectF(r.left(), r.top(), r.width() * self._level, r.height()), 3, 3)
            else:
                h = r.height() * self._level
                p.drawRoundedRect(QRectF(r.left(), r.bottom() - h, r.width(), h), 3, 3)
        if self._peak > 0.01:
            p.setBrush(QColor("#ffffff"))
            if horiz:
                p.drawRect(QRectF(r.left() + r.width() * self._peak - 2, r.top(), 2, r.height()))
            else:
                p.drawRect(QRectF(r.left(), r.bottom() - r.height() * self._peak, r.width(), 2))


# --------------------------------------------------------------------------- 通知
class Toast(QLabel):
    """画面上部に数秒だけ出る通知。"""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setWordWrap(True)
        self.hide()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_message(self, text: str, kind: str = "info", msec: int = 3500) -> None:
        border = {"info": theme.BORDER_HI, "error": theme.DANGER, "ok": "#2bd96b"}.get(kind, theme.BORDER_HI)
        self.setStyleSheet(
            f"background: rgba(10,22,54,0.96); border: 1px solid {border}; border-radius: 10px;"
            f"padding: 10px 18px; font-size: 10.5pt;")
        self.setText(text)
        self.setMaximumWidth(int(self.parentWidget().width() * 0.6))
        self.setMinimumWidth(min(360, self.maximumWidth()))
        self.adjustSize()
        pw = self.parentWidget().width()
        self.move((pw - self.width()) // 2, 118)
        self.raise_()
        self.show()
        self._timer.start(msec)
