"""选人阶段可交互「组合推荐」浮窗（极光玻璃视觉）。

和纯穿透的 OverlayWindow 不同，这是一个独立置顶小窗：
- 只有浮窗自身矩形接收鼠标点击，窗口外仍然点得到游戏（不抢焦点：WS_EX_NOACTIVATE）
- `×` 关闭：本（轮）选人不再弹出；重新进入选人 / 新一轮自动恢复
- `–` 收起成小胶囊（显示 #1 推荐），`＋` 再展开
- 标题栏拖动移动（限制在游戏客户区内）
- 英雄标签切换预览：点别人看该英雄的三档海克斯 / 核心装 / 队友搭配；「跟随我」或点自己标签恢复
- LCU 换英雄 / 签到/长凳变化（新 payload）→ 自动回到跟随当前英雄并刷新
"""
from __future__ import annotations

import ctypes

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFontMetrics, QGuiApplication, QLinearGradient, QPainter,
                          QPainterPath, QPen, QPolygonF)
from PySide6.QtWidgets import QWidget

from . import theme as _theme
from .overlay import _ui_font
from .theme import qc as _qc

# 极光玻璃为基准色板；_qc 按当前皮肤映射，切换主题时重算
_BG_TOP = _BG_MID = _BG_BOT = _BORDER = _TEAL = _TEAL_HI = _TEXT = None
_MUTED = _DIM = _WARM = _GREEN = _RED = _INK = None
_RARITY: dict = {}


def _load_colors() -> None:
    global _BG_TOP, _BG_MID, _BG_BOT, _BORDER, _TEAL, _TEAL_HI, _TEXT, _MUTED, _DIM, _WARM, _GREEN, _RED, _INK, _RARITY
    _BG_TOP = _qc(16, 44, 58, 244)
    _BG_MID = _qc(9, 28, 40, 242)
    _BG_BOT = _qc(6, 18, 28, 240)
    _BORDER = _qc(111, 230, 214, 125)
    _TEAL = _qc(111, 230, 214)
    _TEAL_HI = _qc(195, 255, 247)
    _TEXT = _qc(232, 244, 249)
    _MUTED = _qc(142, 169, 185)
    _DIM = _qc(95, 123, 140)
    _WARM = _qc(255, 195, 122)
    _GREEN = _qc(130, 240, 214)
    _RED = _qc(255, 156, 146)
    _INK = _qc(4, 34, 43)
    _RARITY = {
        "kPrismatic": _qc(196, 165, 255),
        "kGold": _qc(242, 194, 124),
        "kSilver": _qc(195, 210, 227),
    }


_load_colors()
_theme.on_change(lambda _n: _load_colors())
_RARITY_ORDER = ("kPrismatic", "kGold", "kSilver")
_RARITY_CN = {"kPrismatic": "棱彩", "kGold": "黄金", "kSilver": "白银"}


def _rrect(x: float, y: float, w: float, h: float, r: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(QRectF(x, y, w, h), r, r)
    return path


def _diamond(cx: float, cy: float, r: float) -> QPainterPath:
    path = QPainterPath()
    path.moveTo(cx, cy - r)
    path.lineTo(cx + r, cy)
    path.lineTo(cx, cy + r)
    path.lineTo(cx - r, cy)
    path.closeSubpath()
    return path


def _elide(fm: QFontMetrics, text: str, width: float) -> str:
    if width <= 6:
        return ""
    return fm.elidedText(str(text or ""), Qt.TextElideMode.ElideRight, int(width))


class DraftWindow(QWidget):
    WIDTH = 500
    COLLAPSED_W = 292
    COLLAPSED_H = 38
    PAD = 14.0
    HEAD_H = 34.0
    TABS_H = 28.0
    ROW_H = 94.0
    GAP = 8.0
    DETAIL_H = 220.0
    _FLAGS = (Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)

    def __init__(self, cfg: dict | None = None):
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.cfg = cfg if isinstance(cfg, dict) else {}
        self._data: dict | None = None
        self._last_data: dict | None = None
        self._shown = False
        self._session = None
        self._closed_session = None
        self._preview_id: int | None = None
        self._collapsed = False
        self._offset = [0.0, 0.0]
        self._rect_logical: tuple[float, float, float, float] | None = None
        self._dpr = 1.0
        self._geom = (0, 0, 0, 0)
        self._hits: list[tuple[QRectF, str, object]] = []
        self._hover: str | None = None
        self._dragging = False
        self._drag_origin = None
        self._drag_offset0 = (0.0, 0.0)

    # ------------------------------------------------------------------ state
    @property
    def visible_now(self) -> bool:
        return bool(self._shown)

    @property
    def collapsed(self) -> bool:
        return bool(self._collapsed)

    @property
    def preview_id(self) -> int | None:
        return self._preview_id

    def apply_state(self, state: dict | None) -> None:
        state = state if isinstance(state, dict) else {}
        draft = state.get("draft")
        if not state.get("visible") or not isinstance(draft, dict) or not draft.get("rows"):
            self._data = None
            self._rect_logical = None
            self._hide()
            return
        try:
            l, t, w, h = [float(x) for x in (state.get("rect") or (0, 0, 1920, 1080))]
        except Exception:
            l, t, w, h = 0.0, 0.0, 1920.0, 1080.0
        dpr = self._dpr_for(l, t)
        self._dpr = dpr
        self._rect_logical = (l / dpr, t / dpr, w / dpr, h / dpr)
        session = draft.get("session")
        if session != self._session:
            # 新一轮选人：重置预览 / 拖动 / 收起 / 关闭记忆
            self._session = session
            self._preview_id = None
            self._collapsed = False
            self._offset = [0.0, 0.0]
            self._closed_session = None
        if draft is not self._last_data:
            self._last_data = draft
            # 英雄/长凳/队友变化（新 payload）→ 自动回到跟随当前英雄
            self._preview_id = None
        if self._closed_session is not None and session == self._closed_session:
            self._data = None
            self._hide()
            return
        self._data = draft
        self._place()
        if not self._shown:
            self._shown = True
            self.show()
            self._make_noactivate()
        self.update()

    def _hide(self) -> None:
        if self._shown:
            self._shown = False
            self.hide()
        self._geom = (0, 0, 0, 0)
        self._hits = []

    def _dpr_for(self, x: float, y: float) -> float:
        try:
            scr = QGuiApplication.screenAt(QPointF(x, y).toPoint()) or QGuiApplication.primaryScreen()
            return float(scr.devicePixelRatio()) if scr else 1.0
        except Exception:
            return 1.0

    def _make_noactivate(self) -> None:
        """Windows：可点击但不激活、不抢游戏焦点、不进 Alt+Tab。"""
        try:
            hwnd = int(self.winId())
            user32 = ctypes.windll.user32
            GWL_EXSTYLE = -20
            WS_EX_NOACTIVATE = 0x08000000
            WS_EX_TOOLWINDOW = 0x00000080
            ex = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
            user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020)
            user32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
        except Exception:
            pass

    # ------------------------------------------------------------ data helpers
    def _local_id(self) -> int | None:
        d = self._data or {}
        try:
            if d.get("local_id") is not None:
                return int(d["local_id"])
        except Exception:
            pass
        for r in (d.get("heroes") or d.get("rows") or []):
            if isinstance(r, dict) and r.get("is_local") and r.get("id") is not None:
                try:
                    return int(r["id"])
                except Exception:
                    return None
        return None

    def _heroes(self) -> list[dict]:
        d = self._data or {}
        hs = [h for h in (d.get("heroes") or []) if isinstance(h, dict)]
        if hs:
            return hs
        return [r for r in (d.get("rows") or []) if isinstance(r, dict)]

    def _hero(self, cid) -> dict | None:
        try:
            cid = int(cid)
        except Exception:
            return None
        for h in self._heroes():
            if h.get("id") is None:
                continue
            try:
                if int(h["id"]) == cid:
                    return h
            except Exception:
                continue
        return None

    def _preview_hero(self) -> dict | None:
        if self._preview_id is None:
            return None
        if self._local_id() is not None and self._preview_id == self._local_id():
            return None
        return self._hero(self._preview_id)

    def _visible_rows(self) -> list[dict]:
        d = self._data or {}
        rows = [r for r in (d.get("rows") or []) if isinstance(r, dict)]
        # 当前英雄即使不在前 N 名，也补在最后一行，保证随时看得到自己的推荐
        if self._local_id() is not None and not any(r.get("is_local") for r in rows):
            lh = self._hero(self._local_id())
            if lh is not None:
                rows = rows + [lh]
        return rows

    def _calc_size(self) -> tuple[float, float]:
        if self._collapsed:
            return float(self.COLLAPSED_W), float(self.COLLAPSED_H)
        W = float(self.WIDTH)
        body = self.DETAIL_H if self._preview_hero() is not None else (
            len(self._visible_rows()) * self.ROW_H + max(0, len(self._visible_rows()) - 1) * self.GAP)
        H = 8.0 + self.HEAD_H + self.TABS_H + 6.0 + body + 8.0 + 18.0 + 8.0
        return W, max(float(self.COLLAPSED_H), H)

    def _place(self) -> None:
        if not self._rect_logical:
            return
        l, t, w, h = self._rect_logical
        W, H = self._calc_size()
        x = l + 14.0 + self._offset[0]
        y = t + max(12.0, h * 0.09) + self._offset[1]
        min_x, max_x = l + 6.0, l + w - W - 6.0
        min_y, max_y = t + 6.0, t + h - H - 6.0
        if max_x >= min_x:
            x = min(max(x, min_x), max_x)
        if max_y >= min_y:
            y = min(max(y, min_y), max_y)
        geo = (int(round(x)), int(round(y)), int(round(W)), int(round(H)))
        if geo != self._geom:
            self._geom = geo
            self.setGeometry(*geo)

    # ------------------------------------------------------------------ actions
    def preview_hero(self, cid: int | None) -> None:
        """预览指定英雄；None 或当前英雄 → 恢复跟随当前英雄。"""
        local = self._local_id()
        if cid is None:
            self._preview_id = None
        else:
            try:
                cid = int(cid)
            except Exception:
                return
            if local is not None and cid == local:
                self._preview_id = None
            elif self._hero(cid) is not None:
                self._preview_id = cid
        self._hover = None
        self._place()
        self.update()

    def set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = bool(collapsed)
        self._hover = None
        self._place()
        self.update()

    def close_for_session(self) -> None:
        """本（轮）选人不再弹；session 变化后由 apply_state 自动恢复。"""
        self._closed_session = self._session
        self._data = None
        self._hide()

    def _clicked(self, act: str, arg) -> None:
        if act == "close":
            self.close_for_session()
        elif act == "collapse":
            self.set_collapsed(not self._collapsed)
        elif act == "follow":
            self.preview_hero(None)
        elif act == "hero":
            self.preview_hero(arg)

    # ------------------------------------------------------------------ events
    def _hit_key(self, pos) -> str | None:
        for rect, act, arg in reversed(self._hits):
            if rect.contains(pos):
                return f"{act}:{arg}"
        return None

    def _set_hover(self, key: str | None) -> None:
        if key != self._hover:
            self._hover = key
            self.update()

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            event.accept()
            return
        pos = event.position()
        for rect, act, arg in reversed(self._hits):
            if rect.contains(pos):
                self._clicked(act, arg)
                event.accept()
                return
        # 标题栏 / 收起胶囊空白处 → 拖动
        if self._collapsed or pos.y() <= self.HEAD_H + 4.0:
            self._dragging = True
            self._drag_origin = event.globalPosition()
            self._drag_offset0 = (self._offset[0], self._offset[1])
            self._set_hover(None)
        event.accept()

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._dragging and self._drag_origin is not None:
            d = event.globalPosition() - self._drag_origin
            self._offset[0] = self._drag_offset0[0] + d.x()
            self._offset[1] = self._drag_offset0[1] + d.y()
            self._place()
            event.accept()
            return
        self._set_hover(self._hit_key(event.position()))
        event.accept()

    def mouseReleaseEvent(self, event):  # noqa: N802
        self._dragging = False
        self._drag_origin = None
        event.accept()

    def leaveEvent(self, event):  # noqa: N802
        if not self._dragging:
            self._set_hover(None)
        super().leaveEvent(event)

    # ------------------------------------------------------------------ paint
    def paintEvent(self, _event):  # noqa: N802
        d = self._data
        if not d:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        W, H = float(self.width()), float(self.height())
        self._hits = []
        if self._collapsed:
            self._paint_collapsed(p, W, H, d)
        else:
            self._paint_expanded(p, W, H, d)
        p.end()

    @staticmethod
    def _frame(p: QPainter, W: float, H: float, r: float) -> None:
        body = _rrect(0.6, 0.6, W - 1.2, H - 1.2, r)
        grad = QLinearGradient(0, 0, 0, H)
        grad.setColorAt(0.0, _BG_TOP)
        grad.setColorAt(0.55, _BG_MID)
        grad.setColorAt(1.0, _BG_BOT)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(grad))
        p.drawPath(body)
        # 顶部高光细线（玻璃感）
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_qc(255, 255, 255, 26), 1.0))
        p.drawLine(QPointF(r + 2, 1.8), QPointF(W - r - 2, 1.8))
        # 外描边
        p.setPen(QPen(_BORDER, 1.1))
        p.drawPath(body)

    @staticmethod
    def _grip(p: QPainter, x: float, cy: float, color: QColor | None = None) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color or _qc(142, 169, 185, 185))
        for row in range(3):
            for col in range(2):
                p.drawEllipse(QPointF(x + col * 4.6, cy - 4.6 + row * 4.6), 1.35, 1.35)

    @staticmethod
    def _btn_box(p: QPainter, rect: QRectF, hover: bool, kind: str, color: QColor) -> None:
        """右上角小方按钮（– / ＋ / ×），矢量绘制不依赖字体符号。"""
        p.setPen(QPen(_qc(255, 255, 255, 34), 1.0) if not hover else QPen(_qc(111, 230, 214, 130), 1.0))
        p.setBrush(_qc(255, 255, 255, 22) if hover else _qc(255, 255, 255, 10))
        p.drawPath(_rrect(rect.x(), rect.y(), rect.width(), rect.height(), 7.0))
        cx, cy = rect.center().x(), rect.center().y()
        p.setPen(QPen(color if hover else _qc(color.red(), color.green(), color.blue(), 200), 1.7,
                      Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        if kind == "close":
            p.drawLine(QPointF(cx - 4.4, cy - 4.4), QPointF(cx + 4.4, cy + 4.4))
            p.drawLine(QPointF(cx + 4.4, cy - 4.4), QPointF(cx - 4.4, cy + 4.4))
        elif kind == "plus":
            p.drawLine(QPointF(cx - 4.6, cy), QPointF(cx + 4.6, cy))
            p.drawLine(QPointF(cx, cy - 4.6), QPointF(cx, cy + 4.6))
        else:  # minus
            p.drawLine(QPointF(cx - 4.6, cy), QPointF(cx + 4.6, cy))

    @staticmethod
    def _diamond_badge(p: QPainter, cx: float, cy: float, r: float, rank, main: bool = True) -> None:
        g = QLinearGradient(cx - r, cy - r, cx + r, cy + r)
        if main:
            g.setColorAt(0.0, _qc(180, 250, 242))
            g.setColorAt(1.0, _qc(52, 150, 168))
        else:
            g.setColorAt(0.0, _qc(96, 168, 178))
            g.setColorAt(1.0, _qc(28, 84, 98))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawPath(_diamond(cx, cy, r))
        p.setFont(_ui_font(9.5 if r >= 10 else 8.5, bold=True))
        p.setPen(_INK if main else _TEAL_HI)
        p.drawText(QRectF(cx - r, cy - r, r * 2, r * 2), Qt.AlignmentFlag.AlignCenter, str(rank))

    def _draw_score(self, p: QPainter, right_x: float, top: float, h: float, row: dict,
                    local: bool = False) -> float:
        """在 right_x 处右对齐画「基准 → 粗估」，返回最左端 x。"""
        base = str(row.get("base_txt") or "")
        est = str(row.get("est_txt") or "")
        if not (base and est):
            f = _ui_font(10, bold=True)
            txt = str(row.get("score") or "")
            w = float(QFontMetrics(f).horizontalAdvance(txt))
            p.setFont(f)
            p.setPen(_TEAL_HI if local else _TEAL)
            p.drawText(QRectF(right_x - w - 2, top, w + 2, h),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, txt)
            return right_x - w - 2
        f_est = _ui_font(11.5, bold=True)
        f_base = _ui_font(8.5)
        w_est = float(QFontMetrics(f_est).horizontalAdvance(est))
        p.setFont(f_est)
        p.setPen(_TEAL_HI if local else _qc(170, 245, 238))
        p.drawText(QRectF(right_x - w_est - 2, top, w_est + 2, h),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, est)
        x = right_x - w_est - 6.0
        f_arrow = _ui_font(8.5, bold=True)
        aw = float(QFontMetrics(f_arrow).horizontalAdvance("→"))
        p.setFont(f_arrow)
        p.setPen(_DIM)
        p.drawText(QRectF(x - aw - 2, top, aw + 2, h),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, "→")
        x -= aw + 6.0
        w_base = float(QFontMetrics(f_base).horizontalAdvance(base))
        p.setFont(f_base)
        p.setPen(_MUTED)
        p.drawText(QRectF(x - w_base - 2, top, w_base + 2, h),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, base)
        return x - w_base - 2

    def _paint_expanded(self, p: QPainter, W: float, H: float, d: dict) -> None:
        PAD = self.PAD
        self._frame(p, W, H, 14.0)

        # ---------------- header
        hy = 8.0
        self._grip(p, PAD + 3.0, hy + 15.0)
        title = str(d.get("title") or "选人组合推荐")
        main, sub = (title.split(" · ", 1) + [""])[:2]
        # 右侧按钮先算位置
        btn = 22.0
        close_r = QRectF(W - PAD - btn, hy + 4.0, btn, btn)
        col_r = QRectF(close_r.x() - 4.0 - btn, hy + 4.0, btn, btn)
        preview = self._preview_hero()
        follow_txt = "回到我" if preview is not None else "跟随我"
        f_follow = _ui_font(8.5, bold=True)
        fw = float(QFontMetrics(f_follow).horizontalAdvance(follow_txt)) + 22.0
        follow_r = QRectF(col_r.x() - 8.0 - fw, hy + 4.0, fw, btn)

        f_title = _ui_font(12, bold=True)
        fm_t = QFontMetrics(f_title)
        tx = PAD + 18.0
        p.setFont(f_title)
        p.setPen(_TEAL_HI)
        mw = float(fm_t.horizontalAdvance(main))
        p.drawText(QRectF(tx, hy, mw + 2, self.HEAD_H), self._FLAGS, _elide(fm_t, main, max(40.0, follow_r.x() - tx - 8)))
        f_sub = _ui_font(8.5)
        fm_s = QFontMetrics(f_sub)
        sx = tx + mw + 8.0
        sub_avail = follow_r.x() - 8.0 - sx
        if sub and sub_avail > 40:
            p.setFont(f_sub)
            p.setPen(_qc(156, 190, 204))
            p.drawText(QRectF(sx, hy, sub_avail, self.HEAD_H), self._FLAGS,
                       _elide(fm_s, sub.replace("选人组合推荐 · ", ""), sub_avail))

        # 跟随我 / 回到我 按钮
        fh = self._hover == "follow:None"
        if preview is None:
            p.setPen(QPen(_qc(111, 230, 214, 160 if fh else 90), 1.0))
            p.setBrush(_qc(111, 230, 214, 46 if fh else 28))
        else:
            p.setPen(QPen(_qc(255, 195, 122, 190 if fh else 120), 1.0))
            p.setBrush(_qc(255, 195, 122, 52 if fh else 28))
        p.drawPath(_rrect(follow_r.x(), follow_r.y(), follow_r.width(), follow_r.height(), 7.0))
        dot_col = _TEAL if preview is None else _WARM
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(dot_col)
        dy = follow_r.center().y()
        p.drawEllipse(QPointF(follow_r.x() + 10.0, dy), 2.6, 2.6)
        p.setFont(f_follow)
        p.setPen(_TEAL_HI if preview is None else _WARM)
        p.drawText(QRectF(follow_r.x() + 16.0, follow_r.y(), follow_r.width() - 18.0, follow_r.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, follow_txt)
        self._hits.append((follow_r, "follow", None))

        self._btn_box(p, col_r, self._hover == "collapse:None", "minus", _TEAL_HI)
        self._hits.append((col_r, "collapse", None))
        self._btn_box(p, close_r, self._hover == "close:None", "close", _qc(255, 170, 160))
        self._hits.append((close_r, "close", None))

        # ---------------- 英雄标签：换英雄看推荐
        ty = hy + self.HEAD_H
        f_lab = _ui_font(8.5, bold=True)
        p.setFont(f_lab)
        p.setPen(_qc(120, 180, 194))
        lab = "换英雄看推荐"
        lw = float(QFontMetrics(f_lab).horizontalAdvance(lab))
        p.drawText(QRectF(PAD, ty, lw + 2, self.TABS_H), self._FLAGS, lab)
        cx = PAD + lw + 8.0
        right_limit = W - PAD
        heroes = self._heroes()
        local_id = self._local_id()
        active_id = self._preview_id if preview is not None else local_id
        f_chip = _ui_font(8.5, bold=True)
        fm_chip = QFontMetrics(f_chip)
        drawn = 0
        for h in heroes:
            if h.get("id") is None:
                continue
            try:
                hid = int(h["id"])
            except Exception:
                continue
            name = str(h.get("name") or "")
            txt = name + (" · 你" if hid == local_id else "")
            cw = float(fm_chip.horizontalAdvance(txt)) + 18.0
            if cx + cw > right_limit:
                break
            cr = QRectF(cx, ty + 2.0, cw, self.TABS_H - 4.0)
            on = hid == active_id
            hv = self._hover == f"hero:{hid}"
            if on:
                p.setPen(QPen(_qc(111, 230, 214, 190 if not hv else 230), 1.0))
                p.setBrush(_qc(111, 230, 214, 54 if hv else 36))
            else:
                p.setPen(QPen(_qc(255, 255, 255, 40 if hv else 26), 1.0))
                p.setBrush(_qc(255, 255, 255, 26 if hv else 13))
            p.drawPath(_rrect(cr.x(), cr.y(), cr.width(), cr.height(), 9.0))
            p.setFont(f_chip)
            p.setPen(_TEAL_HI if on else _qc(184, 212, 224))
            p.drawText(cr, Qt.AlignmentFlag.AlignCenter, txt)
            self._hits.append((cr, "hero", hid))
            cx += cw + 6.0
            drawn += 1
        if drawn < len([h for h in heroes if h.get("id") is not None]):
            p.setFont(_ui_font(8.5))
            p.setPen(_DIM)
            p.drawText(QRectF(cx + 2, ty, 40, self.TABS_H), self._FLAGS, f"+{len(heroes) - drawn}")

        # ---------------- body
        by = ty + self.TABS_H + 6.0
        if preview is not None:
            self._paint_detail(p, W, by, preview, local_id)
            body_bottom = by + self.DETAIL_H
        else:
            rows = self._visible_rows()
            for i, r in enumerate(rows):
                ry = by + i * (self.ROW_H + self.GAP)
                rr = QRectF(PAD, ry, W - PAD * 2, self.ROW_H)
                is_local = bool(r.get("is_local"))
                rid = r.get("id")
                hv = rid is not None and self._hover == f"hero:{rid}"
                self._paint_row(p, rr, r, is_local, hv)
                if rid is not None:
                    self._hits.append((rr, "hero", rid))
            body_bottom = by + len(rows) * self.ROW_H + max(0, len(rows) - 1) * self.GAP

        # ---------------- footer
        footer = str(d.get("footer") or "")
        if footer:
            f_foot = _ui_font(8)
            fy = body_bottom + 7.0
            p.setFont(f_foot)
            p.setPen(_DIM)
            p.drawText(QRectF(PAD, fy, W - PAD * 2, 16.0), self._FLAGS,
                       _elide(QFontMetrics(f_foot), footer, W - PAD * 2))

    def _paint_row(self, p: QPainter, rr: QRectF, r: dict, local: bool, hover: bool) -> None:
        x, y, w, h = rr.x(), rr.y(), rr.width(), rr.height()
        # 底色（当前英雄：青色玻璃高亮；其他：白玻璃）
        grad = QLinearGradient(x, y, x + w, y + h)
        if local:
            grad.setColorAt(0.0, _qc(24, 86, 98, 232 if hover else 220))
            grad.setColorAt(1.0, _qc(10, 38, 52, 220))
        else:
            a0 = 28 if hover else 16
            grad.setColorAt(0.0, _qc(255, 255, 255, a0))
            grad.setColorAt(1.0, _qc(255, 255, 255, max(8, a0 - 8)))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(grad))
        p.drawPath(_rrect(x, y, w, h, 11.0))
        # 描边
        p.setBrush(Qt.BrushStyle.NoBrush)
        if local:
            p.setPen(QPen(_qc(111, 230, 214, 155 if not hover else 210), 1.1))
        else:
            p.setPen(QPen(_qc(255, 255, 255, 44 if hover else 28), 1.0))
        p.drawPath(_rrect(x, y, w, h, 11.0))
        if local or hover:
            g2 = QLinearGradient(0, y + 10, 0, y + h - 10)
            g2.setColorAt(0.0, _qc(190, 255, 248, 235))
            g2.setColorAt(1.0, _qc(82, 210, 200, 180))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(g2))
            p.drawPath(_rrect(x + 1.4, y + 11.0, 3.2, h - 22.0, 1.6))

        # 排名徽章
        rk = r.get("rank") or "?"
        self._diamond_badge(p, x + 28.0, y + 26.0, 11.8, rk, main=local)

        nx = x + 50.0
        right = x + w - 11.0
        # 名称 + 「你」
        f_name = _ui_font(12, bold=True)
        fm_name = QFontMetrics(f_name)
        name = str(r.get("name") or "")
        # 右侧分数占位
        est = str(r.get("est_txt") or "")
        base = str(r.get("base_txt") or "")
        f_est = _ui_font(11.5, bold=True)
        f_base = _ui_font(8.5)
        f_arrow = _ui_font(8.5, bold=True)
        if base and est:
            score_w = (float(QFontMetrics(f_est).horizontalAdvance(est)) + 6.0
                       + float(QFontMetrics(f_arrow).horizontalAdvance("→")) + 6.0
                       + float(QFontMetrics(f_base).horizontalAdvance(base)))
        else:
            score_w = float(QFontMetrics(f_est).horizontalAdvance(str(r.get("score") or "")))
        name_avail = max(20.0, right - score_w - 10.0 - nx - (26.0 if local else 0.0))
        p.setFont(f_name)
        p.setPen(_TEAL_HI if local else _TEXT)
        shown = _elide(fm_name, name, name_avail)
        ny = y + 10.0
        p.drawText(QRectF(nx, ny, name_avail, 21.0), self._FLAGS, shown)
        if local:
            cx = nx + float(fm_name.horizontalAdvance(shown)) + 6.0
            chip = QRectF(cx, ny + 3.0, 20.0, 15.0)
            p.setPen(QPen(_qc(111, 230, 214, 150), 1.0))
            p.setBrush(_qc(111, 230, 214, 60))
            p.drawPath(_rrect(chip.x(), chip.y(), chip.width(), chip.height(), 6.0))
            p.setFont(_ui_font(7.5, bold=True))
            p.setPen(_TEAL_HI)
            p.drawText(chip, Qt.AlignmentFlag.AlignCenter, "你")
        self._draw_score(p, right, ny, 21.0, r, local)

        # 三档海克斯摘要（三格微卡：上排 稀有度 + 收益，下排 海克斯名）
        sy = y + 34.0
        slots = {str(s.get("rarity")): s for s in (r.get("slots") or []) if isinstance(s, dict)}
        avail = right - nx
        if avail > 90:
            gap = 6.0
            pw = (avail - gap * 2) / 3.0
            f_r = _ui_font(7.5, bold=True)
            f_n = _ui_font(8.8)
            fm_n = QFontMetrics(f_n)
            f_l = _ui_font(8.2, bold=True)
            fm_l = QFontMetrics(f_l)
            for j, rar in enumerate(_RARITY_ORDER):
                px = nx + j * (pw + gap)
                pr = QRectF(px, sy, pw, 34.0)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(_qc(255, 255, 255, 12))
                p.drawPath(_rrect(pr.x(), pr.y(), pr.width(), pr.height(), 7.0))
                col = _RARITY[rar]
                cn = _RARITY_CN[rar]
                s = slots.get(rar)
                if not s:
                    p.setFont(f_r)
                    p.setPen(_qc(col.red(), col.green(), col.blue(), 150))
                    p.drawText(QRectF(px + 7.0, sy + 2.0, pw - 10.0, 15.0), self._FLAGS, f"{cn} · 无样本")
                    p.setFont(f_n)
                    p.setPen(_DIM)
                    p.drawText(QRectF(px + 7.0, sy + 17.0, pw - 12.0, 15.0), self._FLAGS, "—")
                    continue
                # 上排：彩色圆点 + 稀有度 + 收益（右对齐）
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(col)
                p.drawEllipse(QPointF(px + 8.5, sy + 10.0), 2.2, 2.2)
                p.setFont(f_r)
                p.setPen(col)
                p.drawText(QRectF(px + 13.0, sy + 2.0, pw - 16.0, 15.0), self._FLAGS, cn)
                lift = str(s.get("lift") or "")
                lw = float(fm_l.horizontalAdvance(lift))
                p.setFont(f_l)
                p.setPen(_GREEN if lift.startswith("+") else _RED)
                p.drawText(QRectF(px + pw - 6.0 - lw, sy + 2.0, lw + 2.0, 15.0),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, lift)
                # 下排：海克斯名（整格宽度，超长省略）
                p.setFont(f_n)
                p.setPen(_qc(232, 246, 251))
                p.drawText(QRectF(px + 7.0, sy + 17.0, pw - 12.0, 15.0), self._FLAGS,
                           _elide(fm_n, str(s.get("name") or ""), pw - 12.0))

        # 核心装 + 队友搭配
        cy = y + 74.0
        syn = str(r.get("synergy") or "")
        f_syn = _ui_font(8.2)
        fm_syn = QFontMetrics(f_syn)
        f_lab = _ui_font(7.8, bold=True)
        lab = "核心"
        lw2 = float(QFontMetrics(f_lab).horizontalAdvance(lab))
        core = r.get("core")
        if isinstance(core, list) and core:
            core_txt = " + ".join(str(c) for c in core)
        else:
            core_txt = "样本不足" if not r.get("items") or "样本不足" in str(r.get("items")) else str(r.get("items") or "")
        syn_w = float(fm_syn.horizontalAdvance(syn)) if syn else 0.0
        core_avail = max(20.0, right - syn_w - 8.0 - (nx + lw2 + 6.0))
        p.setFont(f_lab)
        p.setPen(_qc(122, 180, 194))
        p.drawText(QRectF(nx, cy, lw2 + 2.0, 16.0), self._FLAGS, lab)
        f_core = _ui_font(9.2)
        p.setFont(f_core)
        p.setPen(_TEXT if core else _DIM)
        p.drawText(QRectF(nx + lw2 + 6.0, cy, core_avail, 16.0), self._FLAGS,
                   _elide(QFontMetrics(f_core), core_txt, core_avail))
        if syn:
            p.setFont(f_syn)
            p.setPen(_WARM)
            p.drawText(QRectF(right - syn_w - 2.0, cy, syn_w + 2.0, 16.0),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, syn)

    def _paint_detail(self, p: QPainter, W: float, by: float, hero: dict, local_id: int | None) -> None:
        PAD = self.PAD
        x, y, w, h = PAD, by, W - PAD * 2, self.DETAIL_H
        right = x + w - 12.0
        grad = QLinearGradient(x, y, x + w, y + h)
        grad.setColorAt(0.0, _qc(24, 86, 98, 226))
        grad.setColorAt(0.6, _qc(11, 42, 56, 222))
        grad.setColorAt(1.0, _qc(7, 24, 36, 220))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(grad))
        p.drawPath(_rrect(x, y, w, h, 12.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_qc(111, 230, 214, 130), 1.1))
        p.drawPath(_rrect(x, y, w, h, 12.0))

        # 标题行：排名 + 名字 + 预览标签 + 右侧分数
        self._diamond_badge(p, x + 27.0, y + 26.0, 11.5, hero.get("rank") or "?", main=True)
        f_name = _ui_font(12.5, bold=True)
        fm_name = QFontMetrics(f_name)
        name = str(hero.get("name") or "")
        nx = x + 48.0
        p.setFont(f_name)
        p.setPen(_TEAL_HI)
        nw = min(float(fm_name.horizontalAdvance(name)), right - nx - 100.0)
        p.drawText(QRectF(nx, y + 13.0, nw + 2.0, 26.0), self._FLAGS, _elide(fm_name, name, nw))
        px = nx + float(fm_name.horizontalAdvance(_elide(fm_name, name, nw))) + 8.0
        pill = QRectF(px, y + 18.0, 46.0, 17.0)
        p.setPen(QPen(_qc(255, 195, 122, 150), 1.0))
        p.setBrush(_qc(255, 195, 122, 34))
        p.drawPath(_rrect(pill.x(), pill.y(), pill.width(), pill.height(), 6.0))
        p.setFont(_ui_font(7.5, bold=True))
        p.setPen(_WARM)
        p.drawText(pill, Qt.AlignmentFlag.AlignCenter, "预览")
        self._draw_score(p, right, y + 13.0, 26.0, hero, False)
        # 分隔线
        p.setPen(QPen(_qc(255, 255, 255, 20), 1.0))
        p.drawLine(QPointF(x + 14.0, y + 46.0), QPointF(right, y + 46.0))

        # 海克斯三档
        p.setFont(_ui_font(8.5, bold=True))
        p.setPen(_TEAL)
        p.drawText(QRectF(x + 14.0, y + 52.0, 120.0, 16.0), self._FLAGS, "海克斯三档")
        slots = {str(s.get("rarity")): s for s in (hero.get("slots") or []) if isinstance(s, dict)}
        f_r = _ui_font(8.0, bold=True)
        f_n = _ui_font(10.0)
        f_l = _ui_font(10.0, bold=True)
        for j, rar in enumerate(_RARITY_ORDER):
            ry = y + 71.0 + j * 25.0
            rr = QRectF(x + 14.0, ry, w - 26.0, 21.0)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_qc(255, 255, 255, 12))
            p.drawPath(_rrect(rr.x(), rr.y(), rr.width(), rr.height(), 6.0))
            col = _RARITY[rar]
            cn = _RARITY_CN[rar]
            chip = QRectF(rr.x() + 3.0, ry + 2.0, 42.0, 17.0)
            p.setBrush(_qc(col.red(), col.green(), col.blue(), 44))
            p.drawPath(_rrect(chip.x(), chip.y(), chip.width(), chip.height(), 5.0))
            p.setFont(f_r)
            p.setPen(col)
            p.drawText(chip, Qt.AlignmentFlag.AlignCenter, cn)
            s = slots.get(rar)
            if not s:
                p.setFont(f_n)
                p.setPen(_DIM)
                p.drawText(QRectF(rr.x() + 52.0, ry, rr.width() - 60.0, 21.0), self._FLAGS, "无足够样本")
                continue
            lift = str(s.get("lift") or "")
            lw = float(QFontMetrics(f_l).horizontalAdvance(lift))
            lx = rr.x() + rr.width() - 8.0 - lw
            p.setFont(f_l)
            p.setPen(_GREEN if lift.startswith("+") else _RED)
            p.drawText(QRectF(lx, ry, lw + 2.0, 21.0),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, lift)
            nw2 = lx - 8.0 - (rr.x() + 52.0)
            p.setFont(f_n)
            p.setPen(_TEXT)
            p.drawText(QRectF(rr.x() + 52.0, ry, nw2, 21.0), self._FLAGS,
                       _elide(QFontMetrics(f_n), str(s.get("name") or ""), nw2))

        # 核心装
        ky = y + 152.0
        f_lab = _ui_font(8.5, bold=True)
        p.setFont(f_lab)
        p.setPen(_qc(122, 180, 194))
        p.drawText(QRectF(x + 14.0, ky, 50.0, 18.0), self._FLAGS, "核心装")
        core = [str(c) for c in (hero.get("core") or []) if str(c)]
        core_txt = " + ".join(core) if core else "样本不足"
        f_c = _ui_font(10.0)
        cw = right - (x + 14.0 + 50.0)
        p.setFont(f_c)
        p.setPen(_TEXT if core else _DIM)
        p.drawText(QRectF(x + 14.0 + 50.0, ky, cw, 18.0), self._FLAGS,
                   _elide(QFontMetrics(f_c), core_txt, cw))

        # 队友搭配
        sy = y + 173.0
        p.setFont(f_lab)
        p.setPen(_qc(122, 180, 194))
        p.drawText(QRectF(x + 14.0, sy, 50.0, 18.0), self._FLAGS, "队友搭配")
        syn_items = [s for s in (hero.get("synergy_items") or []) if isinstance(s, dict)]
        if syn_items:
            syn_txt = " · ".join(f"{s.get('name')} {s.get('lift')}" for s in syn_items)
            syn_col = _WARM
        else:
            syn_txt = "无（队友未选或样本不足）"
            syn_col = _DIM
        p.setFont(f_c)
        p.setPen(syn_col)
        p.drawText(QRectF(x + 14.0 + 50.0, sy, cw, 18.0), self._FLAGS,
                   _elide(QFontMetrics(f_c), syn_txt, cw))

        # 提示
        note = "正在预览该英雄的推荐（不改变游戏内选择）· 点上方「回到我」或「你」标签恢复跟随"
        f_note = _ui_font(7.8)
        p.setFont(f_note)
        p.setPen(_DIM)
        p.drawText(QRectF(x + 14.0, y + 196.0, w - 26.0, 16.0), self._FLAGS,
                   _elide(QFontMetrics(f_note), note, w - 26.0))

    def _paint_collapsed(self, p: QPainter, W: float, H: float, d: dict) -> None:
        PAD = 12.0
        self._frame(p, W, H, 11.0)
        cy = H / 2.0
        self._grip(p, PAD + 2.0, cy)
        # 右侧按钮
        btn = 22.0
        close_r = QRectF(W - PAD - btn + 2.0, cy - btn / 2.0, btn, btn)
        exp_r = QRectF(close_r.x() - 4.0 - btn, cy - btn / 2.0, btn, btn)
        self._btn_box(p, exp_r, self._hover == "collapse:None", "plus", _TEAL_HI)
        self._hits.append((exp_r, "collapse", None))
        self._btn_box(p, close_r, self._hover == "close:None", "close", _qc(255, 170, 160))
        self._hits.append((close_r, "close", None))

        tx = PAD + 16.0
        avail = exp_r.x() - 8.0 - tx
        p.setFont(_ui_font(8.0, bold=True))
        p.setPen(_qc(120, 180, 194))
        lab = "推荐"
        lw = float(QFontMetrics(_ui_font(8.0, bold=True)).horizontalAdvance(lab))
        p.drawText(QRectF(tx, 0, lw + 2, H), self._FLAGS, lab)
        rows = self._visible_rows()
        top = rows[0] if rows else {}
        preview = self._preview_hero()
        if preview is not None:
            top = preview
        txt = f"#{top.get('rank', '?')} {top.get('name', '')}"
        est = str(top.get("est_txt") or "")
        f_top = _ui_font(10, bold=True)
        fm_top = QFontMetrics(f_top)
        x2 = tx + lw + 6.0
        tw = min(float(fm_top.horizontalAdvance(txt)), max(20.0, exp_r.x() - 8.0 - x2 - 46.0))
        p.setFont(f_top)
        p.setPen(_TEAL_HI)
        shown = _elide(fm_top, txt, tw)
        p.drawText(QRectF(x2, 0, tw + 2.0, H), self._FLAGS, shown)
        x3 = x2 + float(fm_top.horizontalAdvance(shown)) + 6.0
        if est and x3 < exp_r.x() - 30.0:
            p.setFont(_ui_font(8.5, bold=True))
            p.setPen(_TEAL)
            p.drawText(QRectF(x3, 0, exp_r.x() - 6.0 - x3, H), self._FLAGS, est)
