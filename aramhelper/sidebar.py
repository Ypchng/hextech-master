"""对局内可折叠「流派侧边栏」（右侧常驻、可点击、不抢焦点）。

- 收起：贴在游戏客户区右侧的小竖条（英雄首字 + 竖排「流派」+ 展开箭头）
- 点开：显示 一句话玩法爽点 / 流派推荐出装（可切换流派）/ 推荐海克斯 / 已选与下一步
- 再点「收起」回到小竖条；展开状态写入 config.json（overlay.sidebar_expanded），下一局/重启保持
- 窗口带 WS_EX_NOACTIVATE：点击不会把游戏切出前台，也不影响键盘操作
"""
from __future__ import annotations

import ctypes

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFontMetrics, QGuiApplication, QLinearGradient, QPainter,
                          QPainterPath, QPen)
from PySide6.QtWidgets import QWidget

from . import theme as _theme
from .overlay import _ui_font
from .theme import qc as _qc

# 配色（极光玻璃为基准色板；_qc 按当前皮肤映射，切换主题时重算）
_GOLD_HI = _GOLD = _GOLD_DIM = _TEXT = _MUTED = _DIM = _GREEN = _AMBER = _RED = None
_RARITY_COL: dict = {}


def _load_colors() -> None:
    global _GOLD_HI, _GOLD, _GOLD_DIM, _TEXT, _MUTED, _DIM, _GREEN, _AMBER, _RED, _RARITY_COL
    _GOLD_HI = _qc(195, 255, 247)
    _GOLD = _qc(111, 230, 214)
    _GOLD_DIM = _qc(86, 168, 172)
    _TEXT = _qc(232, 244, 249)
    _MUTED = _qc(142, 169, 185)
    _DIM = _qc(95, 123, 140)
    _GREEN = _qc(99, 230, 207)
    _AMBER = _qc(255, 195, 122)
    _RED = _qc(255, 138, 128)
    _RARITY_COL = {
        "kPrismatic": _qc(196, 165, 255),
        "kGold": _qc(242, 194, 124),
        "kSilver": _qc(195, 210, 227),
    }


_load_colors()
_theme.on_change(lambda _n: _load_colors())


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
    if width <= 8:
        return ""
    return fm.elidedText(str(text or ""), Qt.TextElideMode.ElideRight, int(width))


class SidebarWindow(QWidget):
    COLLAPSED_W = 44
    COLLAPSED_H = 138
    EXPANDED_W = 344
    PAD = 16.0

    def __init__(self, cfg: dict, on_persist=None):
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
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cfg = cfg
        self.on_persist = on_persist
        self._expanded = bool((cfg.get("overlay") or {}).get("sidebar_expanded", False))
        self._data: dict | None = None
        self._last_data: dict | None = None     # 上一次收到过的 payload（同一对象不重置用户选的流派页）
        self._rect_logical: tuple[float, float, float, float] | None = None
        self._dpr = 1.0
        self._shown = False
        self._geom = (0, 0, 0, 0)
        self._arch_idx = 0
        self._last_champ = None
        self._hits: list[tuple[QRectF, str, object]] = []
        self._hover: str | None = None

    # ------------------------------------------------------------------ state
    def enabled(self) -> bool:
        ov = self.cfg.get("overlay") or {}
        return bool(ov.get("enabled", True)) and bool(ov.get("sidebar", True))

    @property
    def expanded(self) -> bool:
        return bool(self._expanded)

    def apply_state(self, state: dict | None) -> None:
        state = state if isinstance(state, dict) else {}
        data = state.get("sidebar")
        if not state.get("visible") or not isinstance(data, dict) or not self.enabled():
            self._data = None
            self._rect_logical = None
            if self._shown:
                self.hide()
                self._shown = False
                self._geom = (0, 0, 0, 0)
            return
        if data.get("champion") != self._last_champ:
            self._last_champ = data.get("champion")
            self._arch_idx = 0
        if data is not self._last_data:
            # 数据变了（已选/装备/英雄变化）→ 默认跳到与当前装备最契合的流派；同一份数据重发不抢用户手动切换
            self._last_data = data
            try:
                cur = int(data.get("current") or 0)
            except Exception:
                cur = 0
            archs = data.get("archs") or []
            self._arch_idx = max(0, min(cur, len(archs) - 1)) if archs else 0
        rect = state.get("rect") or (0, 0, 1920, 1080)
        try:
            l, t, w, h = [float(x) for x in rect]
        except Exception:
            l, t, w, h = 0.0, 0.0, 1920.0, 1080.0
        dpr = self._dpr_for(l, t)
        self._dpr = dpr
        self._rect_logical = (l / dpr, t / dpr, w / dpr, h / dpr)
        self._data = data
        self._place()
        if not self._shown:
            self._shown = True
            self.show()
            self._make_noactivate()
        self.update()

    def _dpr_for(self, x: float, y: float) -> float:
        try:
            scr = QGuiApplication.screenAt(QPoint(int(x), int(y))) or QGuiApplication.primaryScreen()
            return float(scr.devicePixelRatio()) if scr else 1.0
        except Exception:
            return 1.0

    def _make_noactivate(self) -> None:
        """Windows：不激活、不进 Alt+Tab，但保留鼠标点击（不能设 WS_EX_TRANSPARENT）。"""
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

    # ----------------------------------------------------------------- layout
    def _expanded_height(self) -> int:
        d = self._data or {}
        archs = d.get("archs") or []
        recs = d.get("augments") or []
        n = min(5, len(recs))
        picks = d.get("picks") or []
        h = 10 + 40 + 78
        sm = d.get("run_summary") or {}
        if isinstance(sm, dict) and sm.get("title"):
            h += 26
            if sm.get("combos"):
                h += 18
        if archs:
            if len(archs) > 1:
                h += 32
            h += 22 + 24 + 26 + 12
            if d.get("enemy_note"):
                h += 18
        h += 22
        if recs and d.get("advice"):
            h += 18
        h += 30 * n + 6
        if picks:
            nxt_lines = min(2, len([x for x in (d.get("next") or []) if isinstance(x, dict)]))
            if d.get("plan_items"):
                nxt_lines += 1
            h += 20 + 22 * max(1, nxt_lines)
        h += 20 + 8
        return int(h)

    def _place(self) -> None:
        if not self._rect_logical:
            return
        l, t, w, h = self._rect_logical
        if self._expanded:
            W = min(float(self.EXPANDED_W), max(280.0, w - 24.0))
            H = min(float(self._expanded_height()), max(180.0, h - 24.0))
        else:
            W, H = float(self.COLLAPSED_W), float(self.COLLAPSED_H)
        margin = 10.0
        x = l + w - W - margin
        y = t + max(44.0, min(h * 0.13, 140.0))
        geo = (int(round(x)), int(round(y)), max(1, int(round(W))), max(1, int(round(H))))
        if geo != self._geom:
            self._geom = geo
            self.setGeometry(*geo)

    # ---------------------------------------------------------------- events
    def _set_hover(self, key: str | None) -> None:
        if key != self._hover:
            self._hover = key
            self.update()

    def mouseMoveEvent(self, event):  # noqa: N802
        pos = event.position()
        hit = None
        for rect, act, arg in reversed(self._hits):
            if rect.contains(pos):
                hit = f"{act}:{arg}"
                break
        self._set_hover(hit)

    def leaveEvent(self, event):  # noqa: N802
        self._set_hover(None)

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
        event.accept()

    def _clicked(self, act: str, arg) -> None:
        if act == "toggle":
            self._expanded = not self._expanded
            try:
                self.cfg.setdefault("overlay", {})["sidebar_expanded"] = bool(self._expanded)
            except Exception:
                pass
            if callable(self.on_persist):
                try:
                    self.on_persist(self._expanded)
                except Exception:
                    pass
            self._hover = None
            self._place()
            self.update()
        elif act == "arch":
            try:
                idx = int(arg)
            except Exception:
                return
            archs = (self._data or {}).get("archs") or []
            if 0 <= idx < len(archs):
                self._arch_idx = idx
                self.update()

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
        if not self._expanded:
            self._paint_collapsed(p, W, H, d)
        else:
            self._paint_expanded(p, W, H, d)
        p.end()

    def _paint_collapsed(self, p: QPainter, W: float, H: float, d: dict) -> None:
        body = _rrect(0.5, 0.5, W - 1.0, H - 1.0, 12.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QLinearGradient(0, 0, 0, H)))
        grad = QLinearGradient(0, 0, 0, H)
        grad.setColorAt(0.0, _qc(15, 40, 54, 244))
        grad.setColorAt(1.0, _qc(7, 20, 30, 240))
        p.setBrush(QBrush(grad))
        p.drawPath(body)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_qc(111, 230, 214, 150), 1.1))
        p.drawPath(body)

        cx = W / 2.0
        # 英雄首字圆徽
        name = str(d.get("champion") or "?")
        cy = 25.0
        p.setPen(QPen(_qc(195, 255, 247, 195), 1.0))
        g2 = QLinearGradient(cx - 13, cy - 13, cx + 13, cy + 13)
        g2.setColorAt(0.0, _qc(170, 250, 240))
        g2.setColorAt(1.0, _qc(52, 150, 164))
        p.setBrush(QBrush(g2))
        p.drawEllipse(QPointF(cx, cy), 13.0, 13.0)
        p.setFont(_ui_font(12, bold=True))
        p.setPen(_qc(4, 34, 43))
        p.drawText(QRectF(cx - 13, cy - 13, 26, 26), Qt.AlignmentFlag.AlignCenter, name[:1])

        # 竖排「流派」
        f_ch = _ui_font(11.5, bold=True)
        p.setFont(f_ch)
        p.setPen(_GOLD_HI)
        for i, ch in enumerate("流派"):
            p.drawText(QRectF(0, 46.0 + i * 19.0, W, 19.0), Qt.AlignmentFlag.AlignCenter, ch)
        # 底部展开箭头
        p.setFont(_ui_font(15, bold=True))
        p.setPen(_qc(195, 255, 247) if self._hover == "toggle:None" else _GOLD)
        p.drawText(QRectF(0, H - 32.0, W, 22.0), Qt.AlignmentFlag.AlignCenter, "‹")
        self._hits.append((QRectF(0, 0, W, H), "toggle", None))

    def _paint_expanded(self, p: QPainter, W: float, H: float, d: dict) -> None:
        PAD = self.PAD
        # 底板
        body = _rrect(0.5, 0.5, W - 1.0, H - 1.0, 14.0)
        p.setPen(Qt.PenStyle.NoPen)
        grad = QLinearGradient(0, 0, 0, H)
        grad.setColorAt(0.0, _qc(14, 38, 52, 246))
        grad.setColorAt(0.55, _qc(8, 24, 36, 244))
        grad.setColorAt(1.0, _qc(6, 17, 27, 242))
        p.setBrush(QBrush(grad))
        p.drawPath(body)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_qc(111, 230, 214, 140), 1.1))
        p.drawPath(body)

        y = 10.0
        # ---------------- header
        f_name = _ui_font(14.5, bold=True)
        fm_name = QFontMetrics(f_name)
        title = str(d.get("title") or "")
        name = str(d.get("champion") or "?")
        chip_w, chip_h = 50.0, 24.0
        chip = QRectF(W - PAD - chip_w, y + 4.0, chip_w, chip_h)
        chip_hover = self._hover == "toggle:None"
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_qc(18, 58, 70, 230) if not chip_hover else _qc(28, 88, 100, 240))
        p.drawPath(_rrect(chip.x(), chip.y(), chip.width(), chip.height(), 7.0))
        p.setFont(_ui_font(10, bold=True))
        p.setPen(_GOLD_HI)
        p.drawText(chip, Qt.AlignmentFlag.AlignCenter, "收起 ›")
        self._hits.append((chip, "toggle", None))

        # 英雄名 + 称号
        avail = W - PAD * 2 - chip_w - 10.0
        p.setFont(f_name)
        p.setPen(_GOLD_HI)
        head = f"{name} · 本局推荐"
        p.drawText(QRectF(PAD, y, avail, 20.0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   _elide(fm_name, head, avail))
        p.setFont(_ui_font(9.5))
        p.setPen(_MUTED)
        p.drawText(QRectF(PAD, y + 19.0, avail, 15.0),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   _elide(QFontMetrics(_ui_font(9.5)), title, avail))
        y += 40.0

        # ---------------- 一句话爽点
        card = QRectF(PAD, y, W - PAD * 2, 70.0)
        g = QLinearGradient(card.x(), card.y(), card.x() + card.width(), card.y() + card.height())
        g.setColorAt(0.0, _qc(22, 80, 90, 232))
        g.setColorAt(1.0, _qc(10, 40, 54, 224))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawPath(_rrect(card.x(), card.y(), card.width(), card.height(), 10.0))
        p.setBrush(_qc(111, 230, 214))
        p.drawPath(_rrect(card.x() + 1.0, card.y() + 9.0, 3.5, card.height() - 18.0, 1.7))
        p.setFont(_ui_font(8.5, bold=True))
        p.setPen(_qc(111, 230, 214))
        p.drawText(QRectF(card.x() + 14.0, card.y() + 6.0, 120.0, 15.0),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "★ 一句话爽点")
        f_hype = _ui_font(13.5, bold=True)
        p.setFont(f_hype)
        p.setPen(_qc(226, 255, 251))
        hype = str(d.get("hype") or "")
        hype_rect = QRectF(card.x() + 14.0, card.y() + 22.0, card.width() - 26.0, 22.0)
        p.drawText(hype_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   _elide(QFontMetrics(f_hype), hype, hype_rect.width()))
        p.setFont(_ui_font(9))
        p.setPen(_qc(170, 212, 222))
        sub_rect = QRectF(card.x() + 14.0, card.y() + 46.0, card.width() - 26.0, 16.0)
        p.drawText(sub_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   _elide(QFontMetrics(_ui_font(9)), str(d.get("hype_sub") or ""), sub_rect.width()))
        y += 78.0

        # ---------------- 本局高光（神卡次数 / 本命收益合计 / 称号 / 联动进度）
        summary = d.get("run_summary") or {}
        if isinstance(summary, dict) and summary.get("title"):
            box = QRectF(PAD, y, W - PAD * 2, 22.0)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_qc(16, 52, 66, 200))
            p.drawPath(_rrect(box.x(), box.y(), box.width(), box.height(), 8.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(_qc(111, 230, 214, 90), 1.0))
            p.drawPath(_rrect(box.x(), box.y(), box.width(), box.height(), 8.0))
            f_lbl = _ui_font(9, bold=True)
            label = "本局高光"
            lw = float(QFontMetrics(f_lbl).horizontalAdvance(label))
            p.setFont(f_lbl)
            p.setPen(_GOLD_HI)
            p.drawText(QRectF(box.x() + 8.0, box.y(), lw + 2.0, box.height()),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, label)
            parts: list[str] = []
            t3n = int(summary.get("t3") or 0)
            t2n = int(summary.get("t2") or 0)
            if t3n:
                parts.append(f"封神 ×{t3n}")
            if t2n:
                parts.append(f"命定 ×{t2n}")
            parts.append(f"欧气 {summary.get('luck_txt') or '+0.0%'}")
            if summary.get("title"):
                parts.append(str(summary.get("title")))
            val = " · ".join(parts)
            f_val = _ui_font(9)
            fxv = box.x() + 8.0 + lw + 8.0
            fw_avail = box.width() - (8.0 + lw + 8.0) - 8.0
            p.setFont(f_val)
            p.setPen(_qc(220, 255, 250))
            p.drawText(QRectF(fxv, box.y(), fw_avail, box.height()),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       _elide(QFontMetrics(f_val), val, fw_avail))
            y += 26.0
            combos_rows = [c for c in (summary.get("combos") or []) if isinstance(c, dict)]
            if combos_rows:
                c0 = combos_rows[0]
                ctitle = str(c0.get("title") or "特殊联动")
                if c0.get("complete"):
                    ctxt = f"联动 · {ctitle} 已成型（{' + '.join(str(x) for x in (c0.get('names') or []))}）"
                else:
                    miss = c0.get("missing") or []
                    miss_txt = str(miss[0]) if miss else "搭档"
                    ctxt = f"联动 · {ctitle} {int(c0.get('have') or 0)}/{int(c0.get('need') or 2)}，差 {miss_txt}"
                f_c = _ui_font(8.5)
                p.setFont(f_c)
                p.setPen(_AMBER)
                p.drawText(QRectF(PAD + 8.0, y, W - PAD * 2 - 8.0, 18.0),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                           _elide(QFontMetrics(f_c), ctxt, W - PAD * 2 - 8.0))
                y += 18.0

        archs = [a for a in (d.get("archs") or []) if isinstance(a, dict)]
        if archs:
            idx = max(0, min(self._arch_idx, len(archs) - 1))
            if len(archs) > 1:
                gap = 6.0
                tw = (W - PAD * 2 - gap * (len(archs) - 1)) / len(archs)
                f_tab = _ui_font(9.5, bold=True)
                fm_tab = QFontMetrics(f_tab)
                for i, a in enumerate(archs):
                    tr = QRectF(PAD + i * (tw + gap), y, tw, 26.0)
                    sel = i == idx
                    ah = self._hover == f"arch:{i}"
                    p.setPen(QPen(_qc(111, 230, 214, 210 if sel else 70), 1.0))
                    if sel:
                        p.setBrush(_qc(22, 78, 90, 238) if not ah else _qc(32, 104, 116, 244))
                    else:
                        p.setBrush(_qc(16, 42, 58, 220) if not ah else _qc(24, 58, 78, 236))
                    p.drawPath(_rrect(tr.x(), tr.y(), tr.width(), tr.height(), 8.0))
                    p.setFont(f_tab)
                    p.setPen(_GOLD_HI if sel else _qc(176, 206, 220))
                    label = f"{a.get('rank', i + 1)} {str(a.get('name', '')).replace(' / ', '/')}"
                    p.drawText(tr.adjusted(6, 0, -6, 0), Qt.AlignmentFlag.AlignCenter,
                               _elide(fm_tab, label, tw - 12.0))
                    self._hits.append((tr, "arch", i))
                y += 32.0
            arch = archs[idx]
            weak = bool(arch.get("weak"))
            # 流派名 + 数据
            f_st = _ui_font(9.5)
            fm_st = QFontMetrics(f_st)
            stat_txt = f"{arch.get('stats', '')} · {arch.get('tag', '')}"
            if arch.get("hint"):
                stat_txt += f" · {arch.get('hint')}"
            stat_w = min(float(fm_st.horizontalAdvance(stat_txt)), W - PAD * 2 - 70.0)
            p.setFont(f_st)
            p.setPen(_RED if weak else (_qc(178, 206, 220)))
            p.drawText(QRectF(W - PAD - stat_w - 2.0, y, stat_w + 2.0, 20.0),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                       _elide(fm_st, stat_txt, stat_w))
            if len(archs) == 1:
                f_an = _ui_font(11, bold=True)
                p.setFont(f_an)
                p.setPen(_qc(195, 255, 247) if not weak else _RED)
                p.drawText(QRectF(PAD, y, W - PAD * 2 - stat_w - 10.0, 20.0),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                           _elide(QFontMetrics(f_an), str(arch.get("name") or ""),
                                  W - PAD * 2 - stat_w - 10.0))
            y += 22.0
            # 核心装
            f_items = _ui_font(11, bold=True)
            fm_items = QFontMetrics(f_items)
            f_lbl = _ui_font(9)
            limit = W - PAD
            p.setFont(f_lbl)
            p.setPen(_qc(122, 152, 170))
            p.drawText(QRectF(PAD, y, 30.0, 20.0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "核心")
            core = [str(x) for x in (arch.get("core") or []) if str(x)]
            core_view = [c for c in (arch.get("core_view") or []) if isinstance(c, dict)]
            if core_view:
                core_txt = " + ".join(
                    str(c.get("name") or "") + ("（已出）" if c.get("owned") else "")
                    for c in core_view if str(c.get("name") or "")
                ) or "按常见出装"
            else:
                core_txt = " + ".join(core) if core else "按常见出装"
            p.setFont(f_items)
            p.setPen(_qc(236, 246, 250))
            p.drawText(QRectF(PAD + 32.0, y, limit - PAD - 32.0, 20.0),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       _elide(fm_items, core_txt, limit - PAD - 32.0))
            y += 24.0
            # 下一件 / 后续 + 鞋（已出核心会标「（已出）」，并从缺的下一件开始排）
            nxt = [str(x) for x in ((arch.get("next_view") or arch.get("next") or [])) if str(x)]
            f_next = _ui_font(10)
            p.setFont(f_lbl)
            p.setPen(_qc(122, 152, 170))
            nx_x = PAD + 44.0
            p.drawText(QRectF(PAD, y, 42.0, 20.0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       str(arch.get("next_label") or "后续"))
            p.setFont(f_next)
            p.setPen(_qc(176, 212, 232))
            p.drawText(QRectF(nx_x, y, limit - nx_x, 20.0),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       _elide(QFontMetrics(f_next), " → ".join(nxt) if nxt else "—", limit - nx_x))
            y += 26.0
            enemy_note = str(d.get("enemy_note") or "")
            if enemy_note:
                f_en = _ui_font(8.5)
                p.setFont(f_en)
                p.setPen(_qc(255, 195, 122))
                p.drawText(QRectF(PAD, y - 2.0, W - PAD * 2, 18.0),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                           _elide(QFontMetrics(f_en), "应对 " + enemy_note, W - PAD * 2))
                y += 18.0
            p.setPen(QPen(_qc(255, 255, 255, 20), 1.0))
            p.drawLine(QPointF(PAD, y + 2.0), QPointF(W - PAD, y + 2.0))
            y += 12.0

        # ---------------- 推荐海克斯
        p.setFont(_ui_font(11, bold=True))
        p.setPen(_GOLD)
        p.drawText(QRectF(PAD, y, 100.0, 18.0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   "推荐海克斯")
        f_note = _ui_font(8.5)
        p.setFont(f_note)
        p.setPen(_DIM)
        p.drawText(QRectF(W - PAD - 120.0, y, 120.0, 18.0),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, "本命 lift · ★联动")
        y += 22.0
        recs = [r for r in (d.get("augments") or []) if isinstance(r, dict)][:5]
        advice = str(d.get("advice") or "")
        if recs and advice:
            f_adv = _ui_font(8.5)
            p.setFont(f_adv)
            p.setPen(_qc(156, 196, 214))
            p.drawText(QRectF(PAD, y - 2.0, W - PAD * 2, 18.0),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       _elide(QFontMetrics(f_adv), "思路：" + advice, W - PAD * 2))
            y += 18.0
        if not recs:
            p.setFont(_ui_font(10))
            p.setPen(_MUTED)
            p.drawText(QRectF(PAD, y, W - PAD * 2, 26.0),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "暂无该英雄适配数据")
            y += 30.0
        f_aug = _ui_font(11, bold=True)
        fm_aug = QFontMetrics(f_aug)
        f_small = _ui_font(9)
        for r in recs:
            col = _RARITY_COL.get(str(r.get("rarity") or ""), _qc(190, 212, 226))
            cy = y + 15.0
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawPath(_diamond(PAD + 5.0, cy, 4.6))
            # 右侧：已选 / lift
            owned = bool(r.get("owned"))
            right_txt = "已选√" if owned else str(r.get("lift_txt") or "")
            p.setFont(f_small)
            p.setPen(_GOLD_HI if owned else _GREEN)
            rw = float(QFontMetrics(f_small).horizontalAdvance(right_txt))
            p.drawText(QRectF(W - PAD - rw - 2.0, y, rw + 2.0, 30.0),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, right_txt)
            # 中间：名称 + ★联动标签
            star = str(r.get("star") or "")
            star_w = 0.0
            if star:
                f_star = _ui_font(8.5, bold=True)
                star_txt = f"★{star}"
                star_w = min(float(QFontMetrics(f_star).horizontalAdvance(star_txt)) + 12.0, 96.0)
            name_x = PAD + 16.0
            name_w = W - PAD - rw - 12.0 - name_x - (star_w + 6.0 if star else 0.0)
            p.setFont(f_aug)
            p.setPen(_qc(215, 242, 246) if owned else _TEXT)
            p.drawText(QRectF(name_x, y, name_w, 30.0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       _elide(fm_aug, str(r.get("name") or ""), name_w))
            if star and star_w > 0:
                sx = W - PAD - rw - 10.0 - star_w
                pill = QRectF(sx, y + 6.0, star_w, 18.0)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(_qc(111, 230, 214, 48))
                p.drawPath(_rrect(pill.x(), pill.y(), pill.width(), pill.height(), 6.0))
                p.setFont(_ui_font(8.5, bold=True))
                p.setPen(_qc(195, 255, 247))
                p.drawText(pill, Qt.AlignmentFlag.AlignCenter,
                           _elide(QFontMetrics(_ui_font(8.5, bold=True)), f"★{star}", star_w - 6.0))
            y += 30.0
        y += 6.0

        # ---------------- 已选 / 下一步
        picks = [p_ for p_ in (d.get("picks") or []) if isinstance(p_, dict)]
        if picks:
            f_pick = _ui_font(10.5, bold=True)
            p.setFont(f_pick)
            p.setPen(_GOLD_HI)
            names = " · ".join(str(x.get("name") or "") for x in picks)
            txt = "已选：" + names
            p.drawText(QRectF(PAD, y, W - PAD * 2, 20.0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       _elide(QFontMetrics(f_pick), txt, W - PAD * 2))
            y += 20.0
            nxt_rows = [n for n in (d.get("next") or []) if isinstance(n, dict)][:2]
            f_next2 = _ui_font(9.5)
            lines: list[tuple[str, bool]] = []
            for i, n0 in enumerate(nxt_rows):
                prefix = "下一步：" if i == 0 else "备选："
                ntxt = prefix + str(n0.get("name") or "")
                if n0.get("special") and n0.get("combo_title"):
                    ntxt += f"（特殊联动 · {n0.get('combo_title')}）"
                lines.append((ntxt, bool(n0.get("special"))))
            plan_items = [str(x) for x in (d.get("plan_items") or []) if str(x)]
            if plan_items:
                lines.append(("出装方向：" + " / ".join(plan_items), False))
            if not lines:
                y += 22.0
            for ltxt, special in lines:
                p.setFont(f_next2)
                if special:
                    p.setPen(_AMBER)
                elif ltxt.startswith("出装方向"):
                    p.setPen(_qc(195, 255, 247))
                else:
                    p.setPen(_qc(190, 212, 226))
                p.drawText(QRectF(PAD, y, W - PAD * 2, 20.0),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                           _elide(QFontMetrics(f_next2), ltxt, W - PAD * 2))
                y += 22.0

        # ---------------- footer
        f_foot = _ui_font(8.5)
        p.setFont(f_foot)
        p.setPen(_DIM)
        foot = str(d.get("footer") or "")
        p.drawText(QRectF(PAD, y, W - PAD * 2, 18.0),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   _elide(QFontMetrics(f_foot), foot, W - PAD * 2))
