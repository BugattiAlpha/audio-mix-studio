"""タイムライン：ルーラー、トラックヘッダー、波形レーン（カット・フェード・移動のドラッグ操作）。"""

from __future__ import annotations

import bisect
import math

import numpy as np
from PySide6.QtCore import QLineF, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QScrollBar,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ..core.model import Clip, Track
from ..core.timefmt import format_time
from . import icons, theme
from .controller import PEAK_BIN, Controller

LANE_H = 104  # 既定値。実際の高さは TimelinePanel.lane_h（表示領域に 4 本が収まるよう調整）
HEADER_W = 156
RULER_H = 44
HPAD = 24
MIN_LANE_H, MAX_LANE_H = 84, 124
STEPS = (0.1, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600)


def ruler_label(t: float, step: float) -> str:
    m, s = divmod(t, 60)
    if step < 1:
        return f"{int(m)}:{s:04.1f}"
    return f"{int(m)}:{int(round(s)):02d}"


def tag_width(text: str) -> float:
    return QFontMetrics(theme.font(9)).horizontalAdvance(text) + 14


def two_lines(fm: QFontMetrics, text: str, width: int) -> str:
    """text を幅 width の 2 行に収める。1 行目は入るだけ詰め、残りは 2 行目で末尾を「…」に省略する。

    自動の折り返しに任せると、空白の位置で早めに改行されて 3 行になることがあるため、自分で切る。
    """
    if fm.horizontalAdvance(text) <= width:
        return text
    cut = len(text)
    while cut > 1 and fm.horizontalAdvance(text[:cut]) > width:
        cut -= 1
    return text[:cut] + "\n" + fm.elidedText(text[cut:], Qt.TextElideMode.ElideRight, width)


def draw_tag(p: QPainter, text: str, center_x: float, center_y: float, color: QColor,
             bg: QColor | None = None, clamp: tuple[float, float] | None = None,
             align: str = "center") -> QRectF:
    """角丸の小さなラベル（「開始: 0:30.000」など）を描く。align は center / left（x から右へ）/ right（x で終わる）。"""
    f = theme.font(9)
    p.setFont(f)
    fm = QFontMetrics(f)
    w = fm.horizontalAdvance(text) + 14
    h = fm.height() + 6
    x = {"left": center_x, "right": center_x - w}.get(align, center_x - w / 2)
    if clamp:
        x = min(max(x, clamp[0]), clamp[1] - w)
    r = QRectF(x, center_y - h / 2, w, h)
    p.setPen(QPen(color, 1))
    p.setBrush(bg or QColor(6, 14, 36, 235))
    p.drawRoundedRect(r, 5, 5)
    p.setPen(QColor("#ffffff"))
    p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)
    return r


# =========================================================================== ルーラー
class Ruler(QWidget):
    def __init__(self, tl: TimelinePanel) -> None:
        super().__init__(tl)
        self.tl = tl
        self.setFixedHeight(RULER_H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("クリック・ドラッグで再生位置を移動。右クリックで選択トラックの分割メニュー")

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        tl = self.tl
        w = self.width()
        step = tl.tick_step()
        t0 = math.floor(tl.scroll_sec / step) * step
        p.setFont(theme.font(10, family=theme.NUM_FONT))
        t = t0
        while True:
            x = tl.x_of(t)
            if x > w + 40:
                break
            if x >= -40:
                p.setPen(QPen(QColor(80, 110, 170, 160), 1))
                p.drawLine(QPointF(x, RULER_H - 9), QPointF(x, RULER_H))
                p.setPen(QColor(theme.TEXT))
                p.drawText(QRectF(x - 40, 2, 80, 20), Qt.AlignmentFlag.AlignCenter, ruler_label(t, step))
                # 細かい目盛り
                p.setPen(QPen(QColor(60, 85, 140, 120), 1))
                for k in range(1, 5):
                    xs = tl.x_of(t + step * k / 5)
                    p.drawLine(QPointF(xs, RULER_H - 4), QPointF(xs, RULER_H))
            t += step
        p.setPen(QPen(QColor(40, 80, 160, 200), 1))
        p.drawLine(0, RULER_H - 1, w, RULER_H - 1)
        # 再生位置
        xp = tl.x_of(tl.ctrl.player.position())
        if -10 <= xp <= w + 10:
            p.setPen(QPen(QColor(theme.PLAYHEAD), 2))
            p.drawLine(QPointF(xp, 22), QPointF(xp, RULER_H))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.PLAYHEAD))
            p.drawPolygon(QPolygonF([QPointF(xp - 8, 20), QPointF(xp + 8, 20), QPointF(xp, 33)]))

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.RightButton:
            # 再生位置（黄色い線）の上での右クリックも、波形の上と同じ分割メニューを出す（対象は選択トラック）
            self.tl.canvas.track_menu(e.globalPosition().toPoint(), e.position().x())
            return
        self.tl.seek_to_x(e.position().x())

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if e.buttons() & Qt.MouseButton.LeftButton:
            self.tl.seek_to_x(e.position().x())


# =========================================================================== トラックヘッダー
class TrackHeader(QFrame):
    def __init__(self, tl: TimelinePanel, index: int, track: Track) -> None:
        super().__init__()
        self.tl = tl
        self.track_id = track.id
        self.setFixedHeight(tl.lane_h)
        self.setFixedWidth(HEADER_W)
        self.color = QColor(track.color)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 8, 8, 6)
        lay.setSpacing(1)
        self.title = QLabel(f"Track {index + 1}")
        self.title.setFont(theme.font(11.5, bold=True))
        self.name = QLabel()
        self.name.setWordWrap(False)  # 改行は sync で自分で入れる（2 行に収めるため）
        self.name.setFont(theme.font(9.5))
        self.name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        lay.addWidget(self.title)
        lay.addWidget(self.name, 1)
        row = QHBoxLayout()
        row.setSpacing(4)
        self.solo = QPushButton("S")
        self.solo.setProperty("kind", "sm")
        self.solo.setProperty("flag", "solo")
        self.solo.setCheckable(True)
        self.solo.setToolTip("ソロ（このトラックだけを鳴らす）")
        self.mute = QPushButton("M")
        self.mute.setProperty("kind", "sm")
        self.mute.setProperty("flag", "mute")
        self.mute.setCheckable(True)
        self.mute.setToolTip("ミュート")
        self.vol = QSlider(Qt.Orientation.Horizontal)
        self.vol.setRange(0, 150)
        self.vol.setFixedHeight(16)
        self.vol.setToolTip("音量")
        c = track.color
        self.vol.setStyleSheet(
            "QSlider::groove:horizontal{height:4px;background:#16264f;border-radius:2px;}"
            f"QSlider::sub-page:horizontal{{background:{c};border-radius:2px;}}"
            f"QSlider::handle:horizontal{{background:#ffffff;border:2px solid {c};width:8px;height:8px;"
            "margin:-4px 0;border-radius:6px;}")
        self.vol_lab = QLabel("100%")
        self.vol_lab.setFont(theme.font(9))
        self.vol_lab.setFixedWidth(34)
        row.addWidget(self.solo)
        row.addWidget(self.mute)
        row.addSpacing(2)
        row.addWidget(self.vol, 1)
        row.addWidget(self.vol_lab)
        lay.addLayout(row)
        self.solo.toggled.connect(lambda on: tl.ctrl.edit_track(lambda t: setattr(t, "solo", on), self.track_id))
        self.mute.toggled.connect(lambda on: tl.ctrl.edit_track(lambda t: setattr(t, "mute", on), self.track_id))
        self.vol.valueChanged.connect(self._vol_changed)
        self.vol.sliderReleased.connect(tl.ctrl.commit)
        self.sync(index, track, False, False)

    def _vol_changed(self, v: int) -> None:
        self.vol_lab.setText(f"{v}%")
        self.tl.ctrl.edit_track(lambda t: setattr(t, "volume", v / 100), self.track_id,
                                commit=not self.vol.isSliderDown())

    def sync(self, index: int, t: Track, selected: bool, missing: bool) -> None:
        sig = (index, t.name, t.source_path, t.solo, t.mute, round(t.volume, 4), selected, missing)
        if sig == getattr(self, "_sig", None):
            return  # 変わっていなければ何もしない（50 本でも編集ごとの負荷を小さくする）
        self._sig = sig
        self.title.setText(f"Track {index + 1}")
        fm = QFontMetrics(self.name.font())
        # 見出しの名前は 2 行まで。見つからないときは「（見つかりません）」に 1 行使うので、名前は 1 行に縮める
        # （3 行になると S・M ボタンの行に重なる）
        if missing:
            name = fm.elidedText(t.name, Qt.TextElideMode.ElideMiddle, HEADER_W - 24) + "\n（見つかりません）"
        else:
            name = two_lines(fm, t.name, HEADER_W - 24)
        self.name.setText(name)
        self.name.setToolTip(t.source_path)
        self.name.setStyleSheet(f"color: {'#ff8a9b' if missing else theme.TEXT};")
        for w, v in ((self.solo, t.solo), (self.mute, t.mute)):
            w.blockSignals(True)
            w.setChecked(v)
            w.blockSignals(False)
        if not self.vol.isSliderDown():
            self.vol.blockSignals(True)
            self.vol.setValue(int(round(t.volume * 100)))
            self.vol.blockSignals(False)
        self.vol_lab.setText(f"{int(round(t.volume * 100))}%")
        self.selected = selected
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0, 1, -1, -1)
        g = QLinearGradient(r.topLeft(), r.topRight())
        base = QColor(18, 34, 78) if getattr(self, "selected", False) else QColor(11, 22, 52)
        g.setColorAt(0, base.lighter(115))
        g.setColorAt(1, base)
        p.fillRect(r, g)
        p.fillRect(QRectF(0, r.top(), 5, r.height()), self.color)
        glow = QColor(self.color)
        glow.setAlpha(60)
        p.fillRect(QRectF(5, r.top(), 6, r.height()), glow)
        p.setPen(QPen(QColor(30, 60, 130), 1))
        p.drawLine(r.bottomLeft(), r.bottomRight())
        if getattr(self, "selected", False):
            p.setPen(QPen(QColor(theme.BORDER_HI), 1))
            p.drawRect(r.adjusted(0.5, 0.5, -0.5, -0.5))

    def mousePressEvent(self, e) -> None:  # noqa: N802
        self.tl.ctrl.select(self.track_id)
        if e.button() == Qt.MouseButton.RightButton:
            self._menu(e.globalPosition().toPoint())

    def _menu(self, pos) -> None:  # noqa: ANN001
        m = QMenu(self)
        ctrl = self.tl.ctrl
        idx = ctrl.project.index_of(self.track_id)
        up = m.addAction(icons.icon("up"), "上へ移動")
        up.setEnabled(idx > 0)
        down = m.addAction(icons.icon("down"), "下へ移動")
        down.setEnabled(idx < len(ctrl.project.tracks) - 1)
        m.addSeparator()
        rm = m.addAction(icons.icon("trash"), "トラックを削除")
        a = m.exec(pos)
        if a is up:
            ctrl.move_track(self.track_id, -1)
        elif a is down:
            ctrl.move_track(self.track_id, 1)
        elif a is rm:
            ctrl.remove_track(self.track_id)


# =========================================================================== 波形レーン
class LaneCanvas(QWidget):
    """全トラックの波形・クリップ・ハンドルを描き、ドラッグ操作を受ける。"""

    def __init__(self, tl: TimelinePanel) -> None:
        super().__init__()
        self.tl = tl
        self.ctrl = tl.ctrl
        self.setMouseTracking(True)
        self.setMinimumHeight(LANE_H)
        self._cache: QPixmap | None = None
        self._cache_key: tuple | None = None
        self._drag: dict | None = None

    # ---- 幾何 ----
    def lane_rect(self, i: int) -> QRectF:
        h = self.tl.lane_h
        return QRectF(0, i * h, self.width(), h)

    def clip_geom(self, i: int, t: Track, c: Clip | None = None) -> dict:
        tl = self.tl
        c = c or t.first_clip()
        r = self.lane_rect(i)
        top, bottom = r.top() + 14, r.bottom() - 10
        end = t.clip_end(c)
        x0, x1 = tl.x_of(c.position), tl.x_of(end)
        return {
            "x0": x0, "x1": x1, "top": top, "bottom": bottom, "mid": (top + bottom) / 2,
            "fi": tl.x_of(c.position + c.fade_in), "fo": tl.x_of(end - c.fade_out),
        }

    @staticmethod
    def src_to_tl(t: Track, c: Clip, src_sec: float) -> float:
        return c.source_origin(t.speed_factor) + src_sec / t.speed_factor

    @staticmethod
    def tl_to_src(t: Track, c: Clip, tl_sec: float) -> float:
        return (tl_sec - c.source_origin(t.speed_factor)) * t.speed_factor

    def sel_geom(self, i: int, t: Track) -> tuple[float, float] | None:
        c = self.ctrl.selected_clip()
        if t.id != self.ctrl.selected_id or c is None or self.ctrl.sel_range is None:
            return None
        a, b = self.ctrl.sel_range
        return self.tl.x_of(self.src_to_tl(t, c, a)), self.tl.x_of(self.src_to_tl(t, c, b))

    @staticmethod
    def _fade_in_locked(t: Track, c: Clip) -> bool:
        """クロスフェードで長さが決まるフェードイン（自分で動かせない）か。

        どのクリップが該当するかは relayout が xf_in_clip / xf_out_clip に記録している（ここで並べ替えない。
        クリップが多いトラックで、描画や当たり判定のたびに並べ替えると重くなるため）。
        """
        return t.xfade_on and c.id == t.xf_in_clip

    @staticmethod
    def _fade_out_locked(_i: int, t: Track, c: Clip) -> bool:
        return bool(t.xf_out_clip) and c.id == t.xf_out_clip

    def hit(self, pos: QPointF) -> tuple[str, int, Track | None, Clip | None]:
        """マウス位置の対象を返す：(種類, レーン番号, トラック, クリップ)。

        種類は sel_a / sel_b / fade_in / fade_out / clip / lane / none。
        """
        tracks = self.ctrl.project.tracks
        i = int(pos.y() // self.tl.lane_h)
        if not (0 <= i < len(tracks)):
            return "none", -1, None, None
        t = tracks[i]
        x, y = pos.x(), pos.y()
        # 選んでいるクリップを先に調べ、あとは上に描かれている（後ろにある）クリップから
        order = list(reversed(t.ordered()))
        sel = self.ctrl.selected_clip() if t.id == self.ctrl.selected_id else None
        if sel is not None and sel in order:
            order.remove(sel)
            order.insert(0, sel)
        # 上辺の近くはフェードの頂点を優先する（フェード 0 秒のとき、頂点と選択範囲の端が重なるため）
        for c in order:
            g = self.clip_geom(i, t, c)
            if abs(y - g["top"]) <= 9:
                if abs(x - g["fi"]) <= 8 and not self._fade_in_locked(t, c):
                    return "fade_in", i, t, c
                if abs(x - g["fo"]) <= 8 and not self._fade_out_locked(i, t, c):
                    return "fade_out", i, t, c
        sg = self.sel_geom(i, t)
        if sg is not None and sel is not None:
            g = self.clip_geom(i, t, sel)
            for name, sx in (("sel_a", sg[0]), ("sel_b", sg[1])):
                if abs(x - sx) <= 6 and g["top"] - 12 <= y <= g["bottom"] + 6:
                    return name, i, t, sel
        for c in order:
            g = self.clip_geom(i, t, c)
            if g["x0"] <= x <= g["x1"] and g["top"] - 4 <= y <= g["bottom"] + 4:
                return "clip", i, t, c
        return "lane", i, t, None

    # ---- 描画 ----
    def paintEvent(self, _e) -> None:  # noqa: N802
        # 見えている範囲（縦スクロールの窓）だけを描いてキャッシュする。
        # トラックが 50 本あってもキャンバス全体（数千ピクセル）を描かずに済む
        vis = self.visibleRegion().boundingRect()
        if vis.isEmpty():
            return
        dpr = self.devicePixelRatioF()
        key = (self.ctrl.version, round(self.tl.pps, 6), round(self.tl.scroll_sec, 6), self.width(),
               vis.top(), vis.height(), dpr)
        if self._cache is None or self._cache_key != key:
            pm = QPixmap(int(self.width() * dpr), int(vis.height() * dpr))
            pm.setDevicePixelRatio(dpr)
            pm.fill(QColor(theme.LANE))
            cp = QPainter(pm)
            cp.setRenderHint(QPainter.RenderHint.Antialiasing)
            cp.translate(0, -vis.top())
            self._paint_static(cp, vis.top(), vis.bottom() + 1)
            cp.end()
            self._cache, self._cache_key = pm, key
        p = QPainter(self)
        p.drawPixmap(0, vis.top(), self._cache)
        xp = self.tl.x_of(self.ctrl.player.position())
        if -2 <= xp <= self.width() + 2:
            p.setPen(QPen(QColor(255, 210, 31, 70), 6))
            p.drawLine(QPointF(xp, vis.top()), QPointF(xp, vis.bottom() + 1))
            p.setPen(QPen(QColor(theme.PLAYHEAD), 2))
            p.drawLine(QPointF(xp, vis.top()), QPointF(xp, vis.bottom() + 1))

    def visible_track_range(self, y0: float, y1: float) -> range:
        lh = self.tl.lane_h
        n = len(self.ctrl.project.tracks)
        return range(max(0, int(y0 // lh)), min(n, int(y1 // lh) + 1))

    def _paint_static(self, p: QPainter, y0: float, y1: float) -> None:
        tl = self.tl
        w = self.width()
        # 縦のグリッド
        step = tl.tick_step()
        t = math.floor(tl.scroll_sec / step) * step
        p.setPen(QPen(QColor(25, 45, 90, 150), 1))
        while tl.x_of(t) <= w:
            x = tl.x_of(t)
            if x >= 0:
                p.drawLine(QPointF(x, y0), QPointF(x, y1))
            t += step
        tracks = self.ctrl.project.tracks
        h = self.height()
        for i in self.visible_track_range(y0, y1):
            tr = tracks[i]
            r = self.lane_rect(i)
            p.setPen(QPen(QColor(30, 60, 130, 200), 1))
            p.drawLine(QPointF(0, r.bottom()), QPointF(w, r.bottom()))
            self._paint_track(p, i, tr)
        if not tracks:
            p.setPen(QColor(theme.TEXT2))
            p.setFont(theme.font(12))
            p.drawText(QRectF(0, 0, w, max(h, self.tl.lane_h)), Qt.AlignmentFlag.AlignCenter,
                       "「ファイルを開く」か、音源ファイルをここへドラッグ＆ドロップしてください")

    def _wave_lines(self, t: Track, c: Clip, xa: float, xb: float, mid: float, half: float) -> list[QLineF]:
        e = self.ctrl.source(t.source_path)
        if e is None or xb <= xa:
            return []
        nb = len(e.peaks_max)
        px = np.arange(math.floor(xa), math.ceil(xb) + 1, dtype=np.float64)
        tl_t = self.tl.t_of_array(px)
        src = (tl_t - c.source_origin(t.speed_factor)) * t.speed_factor
        bins = src * self.ctrl.sample_rate() / PEAK_BIN
        idx = np.clip(bins.astype(np.int64), 0, nb - 1)
        valid = (bins[:-1] >= 0) & (bins[:-1] < nb)
        if not np.any(valid):
            return []
        # 列 k は idx[k]..idx[k+1] の区間。最後の結果は「末尾まで」の区間なので捨てる。
        # 区間が空（拡大して1区間が1列より細い）ときは reduceat がその位置の値を返す
        mx = np.maximum.reduceat(e.peaks_max, idx)[:-1]
        mn = np.minimum.reduceat(e.peaks_min, idx)[:-1]
        amp = half * 0.95
        out = []
        for k in np.nonzero(valid)[0]:
            x = px[k] + 0.5
            hi = mid - min(1.0, float(mx[k]) * 1.25) * amp
            lo = mid - max(-1.0, float(mn[k]) * 1.25) * amp
            if lo - hi < 1:
                hi, lo = mid - 0.5, mid + 0.5
            out.append(QLineF(x, hi, x, lo))
        return out

    def _paint_track(self, p: QPainter, i: int, t: Track) -> None:
        tl = self.tl
        w = self.width()
        color = QColor(t.color)
        edge = QColor(color).lighter(140)
        missing = self.ctrl.is_missing(t)
        clamp = (2.0, float(w - 2))
        sel_clip = self.ctrl.selected_clip() if t.id == self.ctrl.selected_id else None
        # 切り落とした部分（薄く）：クリップが 1 つのときと、選んでいるクリップだけ描く
        # （分割したクリップ同士で薄い波形が重なると読めなくなるため）
        ghost_clip = t.clips[0] if len(t.clips) == 1 else sel_clip
        if ghost_clip is not None and not missing:
            g = self.clip_geom(i, t, ghost_clip)
            origin = ghost_clip.source_origin(t.speed_factor)
            x_src0 = tl.x_of(origin)
            x_src1 = tl.x_of(origin + t.source_duration / t.speed_factor)
            ghost = QColor(color)
            ghost.setAlpha(55)
            lines = self._wave_lines(t, ghost_clip, max(0, x_src0), min(w, x_src1), g["mid"],
                                     (g["bottom"] - g["top"]) / 2)
            # クリップのある所は描かない（区間を並べて、各線の x を二分探索で調べる）
            spans = sorted((tl.x_of(c.position), tl.x_of(t.clip_end(c))) for c in t.clips)
            starts = [a for a, _b in spans]
            reach, far = [], -math.inf
            for _a, b in spans:  # その区間までの終わりの最大（重なった区間もまとめて判定できる）
                far = max(far, b)
                reach.append(far)
            p.setPen(QPen(ghost, 1))
            p.drawLines([ln for ln in lines
                         if (k := bisect.bisect_right(starts, ln.x1()) - 1) < 0 or reach[k] < ln.x1()])
        order = [c for c in t.ordered() if c is not sel_clip] + ([sel_clip] if sel_clip is not None else [])
        for c in order:  # 選んでいるクリップを最後（一番上）に描く。hit() もこの逆順で調べる
            self._paint_clip(p, i, t, c, color, edge, missing, clamp, selected=c is sel_clip)
        # 選択範囲（カットの候補）
        sg = self.sel_geom(i, t)
        if sg is not None and self.ctrl.sel_range is not None and sel_clip is not None:
            g = self.clip_geom(i, t, sel_clip)
            xa, xb = sg
            top, bottom = g["top"] - 4, g["bottom"] + 4
            box = QRectF(xa, top, xb - xa, bottom - top)
            p.setBrush(QColor(255, 255, 255, 18))
            p.setPen(QPen(QColor("#ffffff"), 2))
            p.drawRect(box)
            p.setBrush(QColor("#ffffff"))
            p.setPen(QPen(QColor(theme.ACCENT), 2))
            for pt in (box.topLeft(), box.topRight(), box.bottomLeft(), box.bottomRight()):
                p.drawEllipse(pt, 5, 5)
            a, b = self.ctrl.sel_range
            white = QColor("#c9dcff")
            ta, tb = f"開始: {format_time(a)}", f"終了: {format_time(b)}"
            # 枠が狭くて中央揃えだと重なるときは、開始を枠の左外、終了を枠の右外へ寄せる
            narrow = xb - xa < (tag_width(ta) + tag_width(tb)) / 2 + 6
            draw_tag(p, ta, xa, top - 1, white, clamp=clamp, align="right" if narrow else "center")
            draw_tag(p, tb, xb, top - 1, white, clamp=clamp, align="left" if narrow else "center")
        d = self._drag
        if d and d.get("id") == t.id and d["kind"] == "clip":
            c = t.clip(d.get("clip"))
            if c is not None:
                g = self.clip_geom(i, t, c)
                draw_tag(p, f"位置: {format_time(c.position)}", (g["x0"] + g["x1"]) / 2, g["bottom"] - 8,
                         edge, clamp=clamp)

    def _paint_clip(self, p: QPainter, i: int, t: Track, c: Clip, color: QColor, edge: QColor,
                    missing: bool, clamp: tuple[float, float], selected: bool) -> None:
        w = self.width()
        g = self.clip_geom(i, t, c)
        # クリップの形（フェードの台形）
        poly = QPolygonF([QPointF(g["x0"], g["bottom"]), QPointF(g["fi"], g["top"]),
                          QPointF(g["fo"], g["top"]), QPointF(g["x1"], g["bottom"])])
        path = QPainterPath()
        path.addPolygon(poly)
        path.closeSubpath()
        grad = QLinearGradient(0, g["top"], 0, g["bottom"])
        c1, c2 = QColor(color), QColor(color)
        c1.setAlpha(95)
        c2.setAlpha(35)
        grad.setColorAt(0, c1)
        grad.setColorAt(1, c2)
        p.fillPath(path, grad)
        if missing:
            p.setPen(QColor("#ff8a9b"))
            p.setFont(theme.font(10))
            p.drawText(QRectF(g["x0"], g["top"], max(10, g["x1"] - g["x0"]), g["bottom"] - g["top"]),
                       Qt.AlignmentFlag.AlignCenter, "音源ファイルが見つかりません")
        else:
            lines = self._wave_lines(t, c, max(0, g["x0"]), min(w, g["x1"]), g["mid"],
                                     (g["bottom"] - g["top"]) / 2)
            p.save()
            p.setClipPath(path)
            p.setPen(QPen(QColor(color).lighter(125), 1))
            p.drawLines(lines)
            p.restore()
        # 輪郭（クリップが複数あるトラックでは、選んでいるクリップを白い枠で示す）
        p.setBrush(Qt.BrushStyle.NoBrush)
        if selected and len(t.clips) > 1:
            p.setPen(QPen(QColor(255, 255, 255, 170), 1.4, Qt.PenStyle.DashLine))
            p.drawRect(QRectF(g["x0"], g["top"] - 2, g["x1"] - g["x0"], g["bottom"] - g["top"] + 4))
        p.setPen(QPen(edge, 1.6))
        p.drawPolyline(poly)
        p.setPen(QPen(QColor(color.red(), color.green(), color.blue(), 120), 1))
        p.drawLine(QPointF(g["x0"], g["bottom"]), QPointF(g["x1"], g["bottom"]))
        # 頂点のハンドル
        p.setPen(QPen(QColor("#ffffff"), 1))
        p.setBrush(QColor("#ffffff"))
        for pt in (poly[0], poly[3]):
            p.drawEllipse(pt, 3, 3)
        for pt in (poly[1], poly[2]):
            p.drawEllipse(pt, 3.5, 3.5)
        # ラベル
        if self._fade_in_locked(t, c) and c.fade_in > 0:
            draw_tag(p, f"クロスフェード ({c.fade_in:.1f}秒)", g["fi"], g["top"] - 1, edge, clamp=clamp)
        elif c.fade_in > 0:
            draw_tag(p, f"フェードイン: {c.fade_in:.1f}秒", g["fi"], g["top"] - 1, edge, clamp=clamp)
        if c.fade_out > 0 and not self._fade_out_locked(i, t, c):
            draw_tag(p, f"フェードアウト: {c.fade_out:.1f}秒", g["fo"], g["top"] - 1, edge, clamp=clamp)

    # ---- 操作 ----
    def mousePressEvent(self, e) -> None:  # noqa: N802
        pos = e.position()
        if e.button() == Qt.MouseButton.RightButton:
            if self._drag is not None:
                return
            kind, _i, t, c = self.hit(pos)
            if t is not None:
                at = self.time_at(pos.x())
                if c is not None and not (c.position < at < t.clip_end(c)):
                    at = self.tl.t_of(pos.x())  # 再生位置がクリックしたクリップの外なら、クリックした位置で分ける
                self.ctrl.select(t.id, c.id if c else None)
                self.context_menu(e.globalPosition().toPoint(), t.id, c.id if c else None, at,
                                  gap_at=self.tl.t_of(pos.x()))
            return
        if e.button() != Qt.MouseButton.LeftButton:
            return
        kind, i, t, c = self.hit(pos)
        if t is None:
            self._drag = None
            return
        if t.id != self.ctrl.selected_id or (c is not None and c.id != self.ctrl.selected_clip_id):
            self.ctrl.select(t.id, c.id if c else None)
            kind, i, t, c = self.hit(pos)  # 選択範囲のハンドルが出たので取り直す
            if t is None:
                return
        c = c or self.ctrl.selected_clip()
        if c is None:
            return
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            kind = "new_sel"
        self._drag = {
            "kind": kind, "id": t.id, "clip": c.id, "x": pos.x(), "moved": False,
            "pos": c.position, "fade_in": c.fade_in, "fade_out": c.fade_out, "xfade_len": t.xfade_len,
            "sel": self.ctrl.sel_range,
            # クロスフェード中のトラックの最初のクリップは「重なりの長さ」を変えるドラッグになる
            "xf": t.xfade_on and c is t.first_clip(),
        }
        # クロスフェードに使っているクリップの順番が入れ替わらないよう、動かせる範囲を決めておく
        others = [x for x in t.clips if x is not c]
        lo, hi = 0.0, math.inf
        if others and t.xfade_on:
            if c is t.first_clip():
                pass  # 最初のクリップのドラッグは重なりの長さを変える（"xf"）
            else:
                lo = t.first_clip().position + 1e-3  # 最初のクリップより前へは出さない
        if others and self.ctrl.project.next_xfades(t):
            if c is t.last_clip():  # 最後のままでいるよう、ほかのクリップの終わりより前で終わらせない
                lo = max(lo, max(t.clip_end(x) for x in others) - t.clip_length(c) + 1e-3)
            else:  # 最後のクリップより後ろで終わらせない
                hi = t.clip_end(t.last_clip()) - t.clip_length(c) - 1e-3
        # いまの位置が範囲の外（端がちょうど揃っているなど）でも、押しただけで動かないようにする
        self._drag["range"] = (min(lo, c.position), max(hi, c.position))

    PLAYHEAD_SNAP_PX = 6

    def time_at(self, x: float) -> float:
        """x の位置の時刻。再生位置の線から PLAYHEAD_SNAP_PX 以内なら再生位置ちょうどにする。"""
        ph = self.ctrl.player.position()
        if abs(x - self.tl.x_of(ph)) <= self.PLAYHEAD_SNAP_PX:
            return ph
        return self.tl.t_of(x)

    def track_menu(self, pos, x: float) -> None:  # noqa: ANN001
        """ルーラーでの右クリック：選択トラックについて、x の時刻（再生位置の近くなら再生位置）で分割メニューを出す。"""
        t = self.ctrl.selected()
        if t is None:
            self.ctrl.message.emit("トラックを選んでから右クリックしてください", "error")
            return
        at = self.time_at(x)
        c = self.clip_at(t, at)
        if c is not None:
            self.ctrl.select(t.id, c.id)
        self.context_menu(pos, t.id, c.id if c else None, at, gap_at=self.tl.t_of(x))

    def clip_at(self, t: Track, at: float) -> Clip | None:
        """at 秒にかかっているクリップ。選択中のクリップ、上に描かれているクリップの順で、分けられるものを優先する。"""
        sel = self.ctrl.selected_clip() if t.id == self.ctrl.selected_id else None
        cands = ([sel] if sel is not None else []) + list(reversed(t.ordered()))
        hits = [k for k in cands if k.position <= at <= t.clip_end(k)]
        ok = next((k for k in hits if self.ctrl.project.split_refusal(t, k, at) is None), None)
        return ok or (hits[0] if hits else None)

    def context_menu(self, pos, track_id: str, clip_id: str | None, at: float,  # noqa: ANN001
                     gap_at: float | None = None) -> None:
        """右クリックのメニュー：分割（クリックした位置・再生位置）、隙間を詰める、クリップ・トラックの削除。

        gap_at はクリックした位置そのものの時刻（再生位置に寄せない）。この時刻を含む隙間を「この隙間」とする。
        """
        ctrl = self.ctrl
        t = ctrl.project.track(track_id)
        if t is None:
            return
        c = t.clip(clip_id)
        m = QMenu(self)
        here = m.addAction(icons.icon("scissors"), f"ここで分割（{format_time(max(0.0, at))}）")
        here.setEnabled(c is not None and ctrl.project.split_refusal(t, c, at) is None)
        ph = ctrl.player.position()
        play = m.addAction(icons.icon("scissors"), f"再生位置で分割（{format_time(ph)}）")
        play.setEnabled(any(ctrl.project.split_refusal(t, x, ph) is None for x in t.clips))
        m.addSeparator()
        gaps = ctrl.project.gaps(t)
        ga = at if gap_at is None else gap_at
        gap = next((g for g in gaps if g[0] < ga < g[1]), None)
        one = m.addAction(icons.icon("close-gap"), "この隙間を詰める"
                          + (f"（{gap[1] - gap[0]:.2f} 秒）" if gap else ""))
        one.setEnabled(gap is not None)
        every = m.addAction(icons.icon("close-gap"), "トラックの隙間をすべて詰める")
        every.setEnabled(bool(gaps))
        m.addSeparator()
        rm_clip = m.addAction(icons.icon("trash"), "このクリップを削除")
        rm_clip.setEnabled(c is not None)
        rm_track = m.addAction(icons.icon("trash"), "トラックを削除")
        a = self.exec_menu(m, pos)
        if a is here and c is not None:
            ctrl.split_clip(track_id, c.id, at)
        elif a is play:
            ctrl.split_at(track_id, ph)
        elif a is one and gap is not None:
            ctrl.close_gaps(track_id, (gap[0] + gap[1]) / 2)
        elif a is every:
            ctrl.close_gaps(track_id)
        elif a is rm_clip and c is not None:
            ctrl.remove_clip(track_id, c.id)
        elif a is rm_track:
            ctrl.remove_track(track_id)

    @staticmethod
    def exec_menu(m: QMenu, pos):  # noqa: ANN001, ANN205  テストで差し替えるために分けている
        return m.exec(pos)

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        pos = e.position()
        d = self._drag
        if d is None:
            kind = self.hit(pos)[0]
            cur = {
                "sel_a": Qt.CursorShape.SizeHorCursor, "sel_b": Qt.CursorShape.SizeHorCursor,
                "fade_in": Qt.CursorShape.SizeHorCursor, "fade_out": Qt.CursorShape.SizeHorCursor,
                "clip": Qt.CursorShape.OpenHandCursor,
            }.get(kind, Qt.CursorShape.ArrowCursor)
            self.setCursor(cur)
            return
        if not d["moved"] and abs(pos.x() - d["x"]) < 3:
            return
        d["moved"] = True
        ctrl = self.ctrl
        t = ctrl.project.track(d["id"])
        c = t.clip(d["clip"]) if t else None
        if t is None or c is None:
            return
        dt = (pos.x() - d["x"]) / self.tl.pps
        k = d["kind"]
        cid = d["clip"]

        def on_clip(fn):  # noqa: ANN001, ANN202  ドラッグ中のクリップ（選択と同じ）を編集する
            def mut(tr: Track) -> None:
                cl = tr.clip(cid)
                if cl is not None:
                    fn(tr, cl)
            ctrl.edit_track(mut, commit=False)

        if k == "clip":
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            if d["xf"]:
                # クロスフェード中の最初のクリップを動かすと、重なりの長さが変わる（トラック全体が動く）
                ctrl.edit_track(lambda tr: setattr(tr, "xfade_len", max(0.1, d["xfade_len"] - dt)), commit=False)
            else:
                lo, hi = d["range"]
                on_clip(lambda _tr, cl: setattr(cl, "position", max(lo, min(hi, d["pos"] + dt))))
        elif k == "fade_in":
            on_clip(lambda _tr, cl: setattr(cl, "fade_in", max(0.0, d["fade_in"] + dt)))
        elif k == "fade_out":
            on_clip(lambda _tr, cl: setattr(cl, "fade_out", max(0.0, d["fade_out"] - dt)))
        elif k in ("sel_a", "sel_b") and d["sel"] is not None:
            a, b = d["sel"]
            src_dt = dt * t.speed_factor
            if k == "sel_a":
                ctrl.set_sel_range(min(a + src_dt, b - 0.1), b)
            else:
                ctrl.set_sel_range(a, max(b + src_dt, a + 0.1))
        elif k == "new_sel":
            a = self.tl_to_src(t, c, self.tl.t_of(d["x"]))
            b = self.tl_to_src(t, c, self.tl.t_of(pos.x()))
            ctrl.set_sel_range(a, b)
        self.update()

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if e.button() != Qt.MouseButton.LeftButton:
            return
        d, self._drag = self._drag, None
        if d is None:
            return
        self._cache_key = None  # ドラッグ中だけの「位置」ラベルを描いたキャッシュを捨てる
        if d["moved"]:
            if d["kind"] in ("clip", "fade_in", "fade_out"):
                self.ctrl.commit()
            self.tl.rebuild()  # ドラッグ中に止めていた全体表示の倍率合わせをやり直す
        else:
            self.tl.seek_to_x(e.position().x())
        self.update()

    def mouseDoubleClickEvent(self, e) -> None:  # noqa: N802
        if e.button() != Qt.MouseButton.LeftButton:
            return
        kind, _i, t, _c = self.hit(e.position())
        if t is not None and kind in ("clip", "sel_a", "sel_b"):
            self.ctrl.apply_cut()

    def wheelEvent(self, e) -> None:  # noqa: N802
        self.tl.handle_wheel(e)


# =========================================================================== 全体
class TimelinePanel(QWidget):
    zoomChanged = Signal()

    def __init__(self, ctrl: Controller, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctrl = ctrl
        self.pps = 6.0  # 1 秒あたりのピクセル
        self.lane_h = LANE_H
        self.scroll_sec = 0.0
        self._fit_mode = True
        self.setAcceptDrops(True)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(0)
        corner = QWidget()
        corner.setFixedSize(HEADER_W, RULER_H)
        self.ruler = Ruler(self)
        top.addWidget(corner)
        top.addWidget(self.ruler, 1)
        lay.addLayout(top)

        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.area.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        row = QHBoxLayout(inner)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.headers_box = QWidget()
        self.headers_box.setFixedWidth(HEADER_W)
        self.headers_lay = QVBoxLayout(self.headers_box)
        self.headers_lay.setContentsMargins(0, 0, 0, 0)
        self.headers_lay.setSpacing(0)
        self.headers_lay.addStretch(1)
        self.canvas = LaneCanvas(self)
        row.addWidget(self.headers_box)
        row.addWidget(self.canvas, 1)
        self.area.setWidget(inner)
        self.area.viewport().installEventFilter(self)
        lay.addWidget(self.area, 1)

        hb = QHBoxLayout()
        hb.setContentsMargins(HEADER_W, 4, 6, 2)
        self.hbar = QScrollBar(Qt.Orientation.Horizontal)
        self.hbar.valueChanged.connect(self._on_hbar)
        hb.addWidget(self.hbar)
        lay.addLayout(hb)

        self._headers: dict[str, TrackHeader] = {}
        self._order: list[str] = []
        self._revealed: str | None = None
        ctrl.projectChanged.connect(self.rebuild)
        ctrl.selectionChanged.connect(self.rebuild)
        ctrl.selectionChanged.connect(self.reveal_selected)
        ctrl.sourcesChanged.connect(self.canvas.update)
        self.rebuild()

    # ---- 座標 ----
    def view_width(self) -> float:
        return max(50.0, float(self.canvas.width() - 2 * HPAD))

    def x_of(self, t: float) -> float:
        return HPAD + (t - self.scroll_sec) * self.pps

    def t_of(self, x: float) -> float:
        return self.scroll_sec + (x - HPAD) / self.pps

    def t_of_array(self, x: np.ndarray) -> np.ndarray:
        return self.scroll_sec + (x - HPAD) / self.pps

    def tick_step(self) -> float:
        for s in STEPS:
            if s * self.pps >= 70:
                return s
        return STEPS[-1]

    def content_seconds(self) -> float:
        return max(self.ctrl.project.duration(), 10.0) * 1.05

    # ---- 表示範囲 ----
    def fit_all(self) -> None:
        self._fit_mode = True
        self.pps = self.view_width() / self.content_seconds()
        self.scroll_sec = 0.0
        self._update_scrollbar()
        self.zoomChanged.emit()

    def zoom(self, factor: float, anchor_x: float | None = None) -> None:
        self._fit_mode = False
        ax = anchor_x if anchor_x is not None else self.x_of(self.ctrl.player.position())
        if not (0 <= ax <= self.canvas.width()):
            ax = self.canvas.width() / 2
        t_anchor = self.t_of(ax)
        min_pps = self.view_width() / self.content_seconds()
        self.pps = min(max(self.pps * factor, min_pps * 0.5), 2000.0)
        self.scroll_sec = max(0.0, t_anchor - (ax - HPAD) / self.pps)
        self._update_scrollbar()
        self.zoomChanged.emit()

    def fit_selected(self) -> None:
        t = self.ctrl.selected()
        if t is None:
            self.fit_all()
            return
        self._fit_mode = False
        self.pps = self.view_width() / max(t.length() * 1.1, 1.0)
        self.scroll_sec = max(0.0, t.start() - t.length() * 0.05)
        self._update_scrollbar()
        self.zoomChanged.emit()

    def _update_scrollbar(self) -> None:
        total = max(self.content_seconds(), self.scroll_sec + self.view_width() / self.pps)
        page = self.view_width() / self.pps
        self.hbar.blockSignals(True)
        self.hbar.setRange(0, max(0, int((total - page) * 1000)))
        self.hbar.setPageStep(int(page * 1000))
        self.hbar.setSingleStep(max(1, int(page * 50)))
        self.hbar.setValue(int(self.scroll_sec * 1000))
        self.hbar.blockSignals(False)
        self.canvas.update()
        self.ruler.update()

    def _on_hbar(self, v: int) -> None:
        self._fit_mode = False
        self.scroll_sec = v / 1000
        self.canvas.update()
        self.ruler.update()

    def follow_playhead(self) -> None:
        """再生中に再生位置が画面外へ出たらページ送りする。"""
        x = self.x_of(self.ctrl.player.position())
        if x > self.canvas.width() - 20 or x < 0:
            self.scroll_sec = max(0.0, self.ctrl.player.position() - 1.0 / self.pps * 20)
            self._update_scrollbar()

    def seek_to_x(self, x: float) -> None:
        self.ctrl.player.seek(max(0.0, self.t_of(x)))
        self.canvas.update()
        self.ruler.update()

    def handle_wheel(self, e) -> None:  # noqa: ANN001
        dy = e.angleDelta().y()
        dx = e.angleDelta().x()
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier and dy:
            self.zoom(1.25 if dy > 0 else 0.8, e.position().x())
            e.accept()
        elif e.modifiers() & Qt.KeyboardModifier.ShiftModifier or dx:
            delta = dx or dy
            self.hbar.setValue(self.hbar.value() - int(delta / 120 * self.hbar.singleStep() * 3))
            e.accept()
        else:
            e.ignore()

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802, ANN001
        if obj is self.area.viewport() and ev.type() == ev.Type.Resize:
            if self._calc_lane_h() != self.lane_h:
                self.rebuild()
            elif self._fit_mode:
                self.fit_all()
            else:
                self._update_scrollbar()
        return False

    # ---- 再構築 ----
    def _calc_lane_h(self) -> int:
        vh = self.area.viewport().height()
        return int(min(MAX_LANE_H, max(MIN_LANE_H, vh // 4)))

    def rebuild(self) -> None:
        tracks = self.ctrl.project.tracks
        lh = self._calc_lane_h()
        if lh != self.lane_h:
            self.lane_h = lh
            for hdr in self._headers.values():
                hdr.setFixedHeight(lh)
        ids = [t.id for t in tracks]
        for tid in list(self._headers):
            if tid not in ids:
                h = self._headers.pop(tid)
                h.setParent(None)
                h.deleteLater()
        for i, t in enumerate(tracks):
            h = self._headers.get(t.id)
            if h is None:
                h = TrackHeader(self, i, t)
                self._headers[t.id] = h
            h.sync(i, t, t.id == self.ctrl.selected_id, self.ctrl.is_missing(t))
        # 並び順が変わったときだけ入れ直す（50 本でもドラッグ中の再配置を避ける）
        if ids != self._order:
            self._order = ids
            while self.headers_lay.count():
                self.headers_lay.takeAt(0)
            for tid in ids:
                self.headers_lay.addWidget(self._headers[tid])
            self.headers_lay.addStretch(1)
        self.canvas.setMinimumHeight(max(self.lane_h, len(tracks) * self.lane_h))
        if self._fit_mode and self.canvas._drag is None:  # ドラッグ中に倍率を変えると移動量がずれる
            self.fit_all()
        else:
            self._update_scrollbar()
        self.canvas.update()

    def reveal_selected(self) -> None:
        """選択トラックが変わったら、そのトラックが見える位置まで縦にスクロールする。

        選択範囲のドラッグでも selectionChanged が出るので、トラックが変わったときだけ動かす。
        トラックを足した直後はキャンバスの高さがまだ反映されていないため、配置が終わってから行う。
        """
        sid = self.ctrl.selected_id
        if sid == self._revealed:
            return
        self._revealed = sid
        if sid is not None:
            QTimer.singleShot(0, self._scroll_to_selected)

    def _scroll_to_selected(self) -> None:
        i = self.ctrl.project.index_of(self.ctrl.selected_id or "")
        if i < 0:
            return
        # 中身の高さの変更が、まだスクロール範囲に反映されていないことがあるので、先に確定させる
        inner = self.area.widget()
        lay = inner.layout()
        if lay is not None:
            lay.activate()
            vp = self.area.viewport()
            inner.resize(vp.width(), max(vp.height(), lay.minimumSize().height()))
        self.area.ensureVisible(0, int((i + 0.5) * self.lane_h), 0, int(self.lane_h / 2))

    # ---- ドラッグ＆ドロップ ----
    def dragEnterEvent(self, e) -> None:  # noqa: N802
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:  # noqa: N802
        self.window().handle_drop(e)  # type: ignore[attr-defined]
