"""透明置顶浮窗（PySide6）：点击穿透、不抢焦点、不挡操作。

只画这些东西：
- 对局内：卡面徽章（#1 推荐 +4.6%）、重随横幅、敌方强强化 toast、阵亡时的出装小面板
- 选人阶段：左侧「选人组合推荐」面板（候选英雄 + 海克斯套餐 + 核心两件 + 队友搭配）
"""
from __future__ import annotations

import ctypes
import time

from PySide6.QtCore import QObject, QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QBrush, QColor, QFont, QFontDatabase, QFontMetrics, QGuiApplication,
                           QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF)
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

from .paths import ASSETS_DIR

_TRAY_REFS: list = []   # 托盘图标 / 菜单必须保活，否则会被回收

_FONT_FAMILY: str | None = None


def _ui_font(point_size: int, bold: bool = False) -> QFont:
    """选一个能显示中文的字体（真实 Windows 下直接用微软雅黑；offscreen 测试时手动加载字体文件）。"""
    global _FONT_FAMILY
    if _FONT_FAMILY is None:
        for fam in ("Microsoft YaHei UI", "Microsoft YaHei", "SimHei", "SimSun"):
            if QFontDatabase.hasFamily(fam):
                _FONT_FAMILY = fam
                break
        if _FONT_FAMILY is None:
            for path in (r"C://Windows//Fonts//msyh.ttc", r"C://Windows//Fonts//simhei.ttf"):
                fid = QFontDatabase.addApplicationFont(path)
                fams = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
                if fams:
                    _FONT_FAMILY = fams[0]
                    break
        if _FONT_FAMILY is None:
            _FONT_FAMILY = "Microsoft YaHei UI"
    f = QFont(_FONT_FAMILY)
    f.setPointSizeF(float(point_size))
    f.setBold(bold)
    return f

_BADGE_COLORS = {
    "best": ((24, 148, 88, 235), (255, 255, 255)),
    "second": ((38, 42, 52, 220), (235, 238, 244)),
    "low": ((150, 48, 48, 220), (255, 245, 245)),
    "plain": ((38, 42, 52, 210), (225, 228, 235)),
}

# 卡面知识库提醒配色： (图标类型, 底色, 文字色, 强调色)
# 图标用矢量绘制（三角感叹号 / 四角星），不依赖字体是否包含 ⚠ 字符
_NOTE_COLORS = {
    "invalid": ("warn", (96, 26, 30, 240), (255, 232, 226), (255, 108, 94)),
    "caution": ("warn", (88, 58, 14, 238), (255, 240, 210), (255, 190, 80)),
    "synergy": ("star", (12, 66, 58, 238), (216, 255, 240), (92, 238, 192)),
}


def _star_path(cx: float, cy: float, r_out: float, r_in: float) -> QPainterPath:
    """四角星（菱形凹边），用于「绝配/核心」提醒图标。"""
    import math
    pts = []
    for i in range(8):
        ang = -math.pi / 2 + i * math.pi / 4
        r = r_out if i % 2 == 0 else r_in
        pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    return _poly_path(pts)


# --------------------------------------------------------------- 绘图小工具
def _poly_path(points) -> QPainterPath:
    path = QPainterPath()
    path.moveTo(float(points[0][0]), float(points[0][1]))
    for x, y in points[1:]:
        path.lineTo(float(x), float(y))
    path.closeSubpath()
    return path


def _cut_path(x: float, y: float, w: float, h: float, cut: float) -> QPainterPath:
    """四角 45° 切角的八边形（海克斯卡片轮廓）。"""
    c = max(0.0, min(cut, w / 2.0, h / 2.0))
    return _poly_path([
        (x + c, y), (x + w - c, y), (x + w, y + c), (x + w, y + h - c),
        (x + w - c, y + h), (x + c, y + h), (x, y + h - c), (x, y + c),
    ])


def _diamond_path(cx: float, cy: float, rx: float, ry: float | None = None) -> QPainterPath:
    ry = rx if ry is None else ry
    return _poly_path([(cx, cy - ry), (cx + rx, cy), (cx, cy + ry), (cx - rx, cy)])


def _rrect_path(x: float, y: float, w: float, h: float, r: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(QRectF(x, y, w, h), r, r)
    return path


def _lin(x1: float, y1: float, x2: float, y2: float, stops) -> QLinearGradient:
    g = QLinearGradient(x1, y1, x2, y2)
    for pos, color in stops:
        g.setColorAt(pos, color)
    return g


def _shadow_text(p: QPainter, rect: QRectF, flags, text: str, color: QColor,
                 shadow: QColor = QColor(0, 0, 0, 190), dy: float = 1.2) -> None:
    """带 1px 下投影的文字（叠在游戏画面上也能看清，不需要大底板）。"""
    if not text:
        return
    p.setPen(shadow)
    p.drawText(rect.translated(0, dy), flags, text)
    p.setPen(color)
    p.drawText(rect, flags, text)


def _arch_core_items(r: dict) -> list[str]:
    items = r.get("core_items")
    if isinstance(items, list) and items:
        return [str(x) for x in items if str(x)]
    txt = str(r.get("core") or "")
    for pfx in ("核心 ", "核心"):
        if txt.startswith(pfx):
            txt = txt[len(pfx):]
            break
    return [x.strip() for x in txt.split("+") if x.strip() and "样本不足" not in x]


def _arch_next_items(r: dict) -> list[str]:
    items = r.get("next_items")
    if isinstance(items, list):
        return [str(x) for x in items if str(x)]
    txt = str(r.get("next") or "")
    if txt.startswith("后续"):
        txt = txt[2:].strip()
    return [x.strip() for x in txt.replace("→", "|").split("|") if x.strip()]


def _arch_stat_parts(r: dict) -> tuple[str, str]:
    if r.get("pick") is not None and r.get("wr") is not None:
        try:
            return (f"选 {float(r['pick']) * 100:.0f}%", f"胜 {float(r['wr']) * 100:.1f}%")
        except Exception:
            pass
    return str(r.get("stats") or ""), ""


def _arch_name_width(r: dict, fm_name: QFontMetrics, fm_tag: QFontMetrics,
                     tag_pad: float = 12.0) -> float:
    w = float(fm_name.horizontalAdvance(str(r.get("name") or "")))
    tag = str(r.get("tag") or "")
    if tag:
        w += 6.0 + fm_tag.horizontalAdvance(tag) + tag_pad
    return w


def _draw_inline_items(p: QPainter, x: float, y: float, limit: float, items: list[str],
                       font: QFont, fm: QFontMetrics, text_color: QColor, sep_color: QColor,
                       sep: str = " + ") -> float:
    """从 x 起顺序画装备名（超宽自动省略/截断），返回结束 x。"""
    p.setFont(font)
    cx = x
    for j, it in enumerate(items):
        if j > 0:
            ws = float(fm.horizontalAdvance(sep))
            if cx + ws > limit:
                return cx
            p.setPen(sep_color)
            p.drawText(QRectF(cx, y, ws, 18.0),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, sep)
            cx += ws
        avail = limit - cx
        if avail <= 12.0:
            return cx
        shown = fm.elidedText(it, Qt.TextElideMode.ElideRight, int(avail))
        w = float(fm.horizontalAdvance(shown))
        p.setPen(text_color)
        p.drawText(QRectF(cx, y, w + 2.0, 18.0),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, shown)
        cx += w
        if w < fm.horizontalAdvance(it):
            return cx
    return cx


def _wrap_lines(fm: QFontMetrics, text: str, max_w: float, max_lines: int = 3) -> list[str]:
    """按像素宽度折行（CJK 逐字），超过 max_lines 时末行加省略号。"""
    s = str(text or "")
    if not s:
        return []
    lines: list[str] = []
    cur = ""
    overflow = False
    for ch in s:
        if ch == "\n":
            lines.append(cur)
            cur = ""
        elif fm.horizontalAdvance(cur + ch) <= max_w:
            cur += ch
        else:
            if cur:
                lines.append(cur)
            cur = ch
        if len(lines) >= max_lines:
            overflow = True
            break
    if not overflow:
        if cur or not lines:
            lines.append(cur)
        return lines[:max_lines]
    last = lines[-1] + cur if lines else cur
    while last and fm.horizontalAdvance(last + "…") > max_w:
        last = last[:-1]
    out = lines[:max_lines]
    if not out:
        out = [last + "…"]
    else:
        out[-1] = last + "…"
    return out


class OverlayBridge(QObject):
    stateChanged = Signal(object)


class OverlayWindow(QWidget):
    def __init__(self, cfg: dict):
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.cfg = cfg
        self._state: dict = {"visible": False}
        self._dpr = 1.0
        self._geom = (0, 0, 1, 1)
        self._shown = False
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(300)

    # ------------------------------------------------------------------ state
    def apply_state(self, state: dict) -> None:
        if not isinstance(state, dict) or not state.get("visible"):
            self._state = {"visible": False}
            if self._shown:
                self.hide()
                self._shown = False
            return
        rect = tuple(state.get("rect") or (0, 0, 1, 1))
        l, t, w, h = [float(x) for x in rect]
        self._dpr = self._dpr_for(l, t)
        geo = (int(round(l / self._dpr)), int(round(t / self._dpr)),
               max(1, int(round(w / self._dpr))), max(1, int(round(h / self._dpr))))
        if geo != self._geom:
            self._geom = geo
            self.setGeometry(*geo)
        self._state = state
        if not self._shown:
            self._shown = True
            self.show()
            self._make_noactivate()
            # 防止某些情况下 show() 抢焦点
            self.repaint()
        self.update()

    def _dpr_for(self, x: float, y: float) -> float:
        try:
            scr = QGuiApplication.screenAt(QPoint(int(x), int(y))) or QGuiApplication.primaryScreen()
            return float(scr.devicePixelRatio()) if scr else 1.0
        except Exception:
            return 1.0

    def _make_noactivate(self) -> None:
        try:
            hwnd = int(self.winId())
            user32 = ctypes.windll.user32
            GWL_EXSTYLE = -20
            WS_EX_NOACTIVATE = 0x08000000
            WS_EX_TRANSPARENT = 0x00000020
            WS_EX_TOOLWINDOW = 0x00000080
            ex = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex | WS_EX_NOACTIVATE | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW)
            user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020)
            user32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
        except Exception:
            pass

    def _tick(self) -> None:
        st = self._state
        if not st.get("visible"):
            return
        toast = st.get("toast")
        expired = bool(toast and time.time() > float(toast.get("until") or 0))
        if expired != getattr(self, "_toast_expired", False):
            self._toast_expired = expired
            self.update()

    # ------------------------------------------------------------------ paint
    def paintEvent(self, _event) -> None:  # noqa: N802
        st = self._state
        if not st.get("visible"):
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        dpr = self._dpr or 1.0
        W, H = float(self.width()), float(self.height())

        # 0) 选人阶段：组合推荐面板（左侧）
        draft = st.get("draft")
        if isinstance(draft, dict) and draft.get("rows"):
            self._paint_draft(p, W, H, draft)

        # 0.5) 对局三选一：英雄流派面板（左侧，按选取率列 2~3 个出装/玩法流派）
        arch = st.get("archetypes")
        if isinstance(arch, dict) and arch.get("rows"):
            self._paint_archetypes(p, W, H, arch)

        # 1) 卡面徽章
        for b in st.get("badges") or []:
            text = str(b.get("text") or "")
            if not text:
                continue
            cx = float(b.get("cx") or 0) / dpr
            top = float(b.get("top") or 0) / dpr
            kind = str(b.get("kind") or "plain")
            bg, fg = _BADGE_COLORS.get(kind, _BADGE_COLORS["plain"])
            font = _ui_font(10, bold=(kind == "best"))
            p.setFont(font)
            fm = QFontMetrics(font)
            bw = fm.horizontalAdvance(text) + 18
            bh = 26
            x = max(4.0, min(cx - bw / 2.0, max(4.0, W - bw - 4.0)))
            y = max(4.0, top - bh - 6.0)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(*bg))
            p.drawRoundedRect(QRectF(x, y, bw, bh), 8, 8)
            p.setPen(QColor(*fg))
            p.drawText(QRectF(x, y, bw, bh), Qt.AlignmentFlag.AlignCenter, text)

            # 1.5) 知识库提醒：无效/注意（三角叹号）/ 绝配（四角星），叠在评分徽章正上方
            warn = str(b.get("warn") or "")
            if warn:
                wk = str(b.get("warn_kind") or "caution")
                mark_kind, wbg, wfg, wbar = _NOTE_COLORS.get(wk, _NOTE_COLORS["caution"])
                wfont = _ui_font(8, bold=True)
                p.setFont(wfont)
                wfm = QFontMetrics(wfont)
                mark_w = 13.0
                wtxt = wfm.elidedText(warn, Qt.TextElideMode.ElideRight, 170)
                tw = float(wfm.horizontalAdvance(wtxt))
                ww = 7.0 + mark_w + 4.0 + tw + 10.0
                wh = 22.0
                wx = max(4.0, min(cx - ww / 2.0, max(4.0, W - ww - 4.0)))
                wy = max(4.0, y - wh - 4.0)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(*wbg))
                p.drawRoundedRect(QRectF(wx, wy, ww, wh), 7, 7)
                p.setBrush(QColor(*wbar))
                p.drawRoundedRect(QRectF(wx + 1.0, wy + 4.0, 3.0, wh - 8.0), 1.5, 1.5)
                # 矢量图标
                mx, my = wx + 7.0 + mark_w / 2.0, wy + wh / 2.0
                if mark_kind == "star":
                    p.setBrush(QColor(*wbar))
                    p.drawPath(_star_path(mx, my, 6.0, 2.4))
                else:
                    p.setBrush(QColor(*wbar))
                    p.setPen(QPen(QColor(*wbar), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                                  Qt.PenJoinStyle.RoundJoin))
                    tri = _poly_path([(mx, my - 5.2), (mx + 5.6, my + 4.6), (mx - 5.6, my + 4.6)])
                    p.drawPath(tri)
                    p.setPen(Qt.PenStyle.NoPen)
                    p.drawPath(tri)
                    p.setFont(_ui_font(6.5, bold=True))
                    p.setPen(QColor(28, 14, 10))
                    p.drawText(QRectF(mx - 5.0, my - 1.6, 10.0, 7.5), Qt.AlignmentFlag.AlignCenter, "!")
                p.setFont(wfont)
                p.setPen(QColor(*wfg))
                p.drawText(QRectF(wx + 7.0 + mark_w + 4.0, wy, tw + 6.0, wh),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, wtxt)

        # 2) 重随建议横幅（出现于卡面下方）
        banner = st.get("banner")
        if banner and banner.get("text"):
            font = _ui_font(9)
            p.setFont(font)
            fm = QFontMetrics(font)
            text = str(banner["text"])
            bw = fm.horizontalAdvance(text) + 24
            bh = 26
            x = max(4.0, (W - bw) / 2.0)
            y = max(4.0, float(banner.get("y") or (H * 0.80)) / dpr)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(120, 82, 20, 225) if banner.get("warn") else QColor(24, 32, 44, 215))
            p.drawRoundedRect(QRectF(x, y, bw, bh), 8, 8)
            p.setPen(QColor(255, 245, 230))
            p.drawText(QRectF(x, y, bw, bh), Qt.AlignmentFlag.AlignCenter, text)

        # 3) 出装面板（右侧中下）
        lines = [str(s) for s in (st.get("build_lines") or []) if s]
        if lines:
            font = _ui_font(9)
            p.setFont(font)
            fm = QFontMetrics(font)
            tw = max(fm.horizontalAdvance(s) for s in lines)
            bw = tw + 24
            bh = 20 * len(lines) + 14
            x = max(8.0, W - bw - 20.0)
            y = max(8.0, H * 0.56)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(16, 19, 26, 188))
            p.drawRoundedRect(QRectF(x, y, bw, bh), 10, 10)
            p.setPen(QColor(232, 236, 244))
            for i, s in enumerate(lines):
                p.drawText(QRectF(x + 12, y + 8 + i * 20, tw + 4, 20),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, s)

        # 4) 预警/提醒 toast（顶部居中；按 kind 配色：enemy 红 / combo 橙 / core 绿）
        toast = st.get("toast")
        if toast and time.time() <= float(toast.get("until") or 0):
            text = str(toast.get("text") or "")
            if text:
                kind = str(toast.get("kind") or "enemy")
                if kind == "core":
                    bg, accent, fg = (16, 28, 24, 235), (95, 224, 166), (232, 252, 244)
                elif kind == "combo":
                    bg, accent, fg = (32, 20, 12, 238), (255, 160, 82), (255, 244, 232)
                else:
                    bg, accent, fg = (28, 18, 22, 232), (235, 86, 70), (255, 240, 236)
                font = _ui_font(11, bold=True)
                p.setFont(font)
                fm = QFontMetrics(font)
                max_tw = max(120.0, W - 40.0 - 44.0)
                lines = _wrap_lines(fm, text, max_tw, max_lines=3)
                tw = max(fm.horizontalAdvance(s) for s in lines)
                bw = min(W - 40.0, tw + 44.0)
                line_h = float(fm.height()) + 2.0
                bh = line_h * len(lines) + 18.0
                x = (W - bw) / 2.0
                y = 64.0
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(*bg))
                p.drawRoundedRect(QRectF(x, y, bw, bh), 10, 10)
                p.setBrush(QColor(*accent))
                p.drawRoundedRect(QRectF(x, y, 5, bh), 3, 3)
                p.setPen(QColor(*fg))
                for i, s in enumerate(lines):
                    p.drawText(QRectF(x + 14, y + 9 + i * line_h, bw - 22, line_h),
                               Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, s)

        p.end()

    # ---------------------------------------------------------- archetypes panel
    def _paint_archetypes(self, p: QPainter, W: float, H: float, data: dict) -> None:
        rows = [r for r in (data.get("rows") or []) if isinstance(r, dict)]
        if not rows:
            return
        style = str(data.get("style") or ((self.cfg.get("archetypes") or {}).get("style")) or "hextech").lower()
        if style == "glass":
            self._arch_glass(p, W, H, data, rows)
        elif style == "hud":
            self._arch_hud(p, W, H, data, rows)
        else:
            self._arch_hextech(p, W, H, data, rows)

    @staticmethod
    def _arch_head(data: dict) -> tuple[str, str]:
        """返回（英雄名标题, 右侧小字）。"""
        champ = str(data.get("champion") or "").strip()
        if not champ:
            title = str(data.get("title") or "")
            champ = title.split("·")[0].strip() if "·" in title else title
        return f"{champ} · 本局流派" if champ else "本局流派", "按选取率"

    # ---- 方案 A：海克斯金（深蓝底 + 45° 切角卡片 + 金线 + 菱形排名徽章）
    def _arch_hextech(self, p: QPainter, W: float, H: float, data: dict, rows: list[dict]) -> None:
        GOLD_HI = QColor(255, 233, 184)
        GOLD_DIM = QColor(154, 128, 82)
        TXT = QColor(233, 237, 245)
        DIM = QColor(140, 156, 178)
        GREEN = QColor(114, 240, 180)
        RED = QColor(224, 134, 134)
        footer = str(data.get("footer") or "")

        f_title = _ui_font(13.5, bold=True)
        f_small = _ui_font(8.5)
        f_name = _ui_font(13, bold=True)
        f_stat = _ui_font(9.5)
        f_tag = _ui_font(8.5, bold=True)
        f_rank = _ui_font(10.5, bold=True)
        f_core = _ui_font(11)
        f_lbl = _ui_font(9)
        f_next = _ui_font(10)
        fm_title = QFontMetrics(f_title)
        fm_small = QFontMetrics(f_small)
        fm_name = QFontMetrics(f_name)
        fm_stat = QFontMetrics(f_stat)
        fm_tag = QFontMetrics(f_tag)
        fm_rank = QFontMetrics(f_rank)
        fm_core = QFontMetrics(f_core)
        fm_lbl = QFontMetrics(f_lbl)
        fm_next = QFontMetrics(f_next)

        pad = 18.0
        row_h = 86.0
        head_h = 46.0
        x0 = 14.0
        y0 = max(12.0, H * 0.05)
        avail = max(300.0, W * 0.232 - 16.0)
        head_txt, small_txt = self._arch_head(data)
        vx_off = 40.0          # 「核心 / 后续」文字相对面板内的缩进

        inner = pad * 2 + 20.0 + fm_title.horizontalAdvance(head_txt) + 14.0 + fm_small.horizontalAdvance(small_txt)
        inner = max(inner, pad * 2 + fm_small.horizontalAdvance(footer))
        for r in rows:
            pick_t, win_t = _arch_stat_parts(r)
            stats_w = fm_stat.horizontalAdvance(pick_t) + (10.0 + fm_stat.horizontalAdvance(win_t) if win_t else 0.0)
            inner = max(inner,
                        pad + 36.0 + _arch_name_width(r, fm_name, fm_tag, 12.0) + 14.0 + stats_w + pad,
                        pad + vx_off + fm_core.horizontalAdvance(" + ".join(_arch_core_items(r))) + pad,
                        pad + vx_off + fm_next.horizontalAdvance(" → ".join(_arch_next_items(r))) + pad,
                        pad + vx_off + fm_core.horizontalAdvance(str(r.get("core") or "")) + pad)
        pw = min(avail, max(352.0, inner))
        ph = head_h + row_h * len(rows) + (32.0 if footer else 8.0)

        # 底板：切角八边形 + 深蓝纵向渐变 + 双层金线
        panel = _cut_path(x0, y0, pw, ph, 15.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(_lin(0, y0, 0, y0 + ph, [
            (0.0, QColor(21, 31, 49, 246)), (0.55, QColor(12, 19, 32, 242)), (1.0, QColor(8, 13, 22, 240))])))
        p.drawPath(panel)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(206, 170, 100, 200), 1.2))
        p.drawPath(panel)
        p.setPen(QPen(QColor(206, 170, 100, 42), 0.8))
        p.drawPath(_cut_path(x0 + 3.8, y0 + 3.8, pw - 7.6, ph - 7.6, 12.0))

        # 标题：金菱形 + 金色标题 + 右侧小字
        tcy = y0 + 22.5
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(_lin(x0 + pad, tcy - 6, x0 + pad + 13, tcy + 6, [
            (0.0, QColor(255, 238, 190)), (1.0, QColor(184, 138, 64))])))
        p.drawPath(_diamond_path(x0 + pad + 6.5, tcy, 6.5))
        p.setBrush(QColor(26, 19, 8))
        p.drawPath(_diamond_path(x0 + pad + 6.5, tcy, 2.3))
        p.setFont(f_title)
        p.setPen(GOLD_HI)
        sw = float(fm_small.horizontalAdvance(small_txt))
        tw = max(40.0, pw - pad * 2 - 20.0 - sw - 12.0)
        p.drawText(QRectF(x0 + pad + 20.0, y0 + 9.0, tw, 27.0),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   fm_title.elidedText(head_txt, Qt.TextElideMode.ElideRight, int(tw)))
        p.setFont(f_small)
        p.setPen(QColor(170, 148, 104))
        p.drawText(QRectF(x0 + pw - pad - sw - 2.0, y0 + 9.0, sw + 2.0, 27.0),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, small_txt)
        ly = y0 + 40.5
        p.setPen(QPen(QBrush(_lin(x0 + pad, 0, x0 + pw - pad, 0, [
            (0.0, QColor(214, 176, 102, 130)), (0.6, QColor(214, 176, 102, 42)), (1.0, QColor(214, 176, 102, 0))])), 1.0))
        p.drawLine(QPointF(x0 + pad, ly), QPointF(x0 + pw - pad, ly))

        yy = y0 + head_h
        for i, r in enumerate(rows):
            main = (i == 0)
            weak = bool(r.get("weak"))
            if main:
                p.setPen(QPen(QColor(214, 176, 102, 100), 1.0))
                p.setBrush(QBrush(_lin(x0 + 8, 0, x0 + pw - 8, 0, [
                    (0.0, QColor(62, 50, 25, 236)), (0.45, QColor(26, 31, 40, 232)), (1.0, QColor(16, 22, 34, 216))])))
                p.drawPath(_cut_path(x0 + 8, yy + 3, pw - 16, row_h - 6, 7.0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(_lin(0, yy + 12, 0, yy + row_h - 12, [
                    (0.0, QColor(255, 230, 170)), (1.0, QColor(172, 128, 58))])))
                p.drawRoundedRect(QRectF(x0 + 13.0, yy + 12.0, 3.2, row_h - 24.0), 1.6, 1.6)
            elif i > 0:
                p.setPen(QPen(QColor(255, 255, 255, 16), 1.0))
                p.drawLine(QPointF(x0 + pad, yy + 2.0), QPointF(x0 + pw - pad, yy + 2.0))

            # 菱形排名徽章
            rcx, rcy = x0 + pad + 13.0, yy + 29.0
            if main:
                p.setPen(QPen(QColor(255, 240, 200, 190), 1.0))
                p.setBrush(QBrush(_lin(rcx - 13, rcy - 13, rcx + 13, rcy + 13, [
                    (0.0, QColor(255, 228, 160)), (0.5, QColor(214, 168, 84)), (1.0, QColor(152, 110, 46))])))
                p.drawPath(_diamond_path(rcx, rcy, 13.0))
                rank_col = QColor(28, 19, 4)
            else:
                p.setPen(QPen(QColor(152, 130, 86, 200), 1.0))
                p.setBrush(QColor(16, 24, 38, 255))
                p.drawPath(_diamond_path(rcx, rcy, 13.0))
                rank_col = QColor(172, 150, 142) if weak else QColor(214, 176, 102)
            p.setFont(f_rank)
            p.setPen(rank_col)
            p.drawText(QRectF(rcx - 12.0, rcy - 12.0, 24.0, 24.0), Qt.AlignmentFlag.AlignCenter,
                       str(r.get("rank") or (i + 1)))

            # 右侧统计（选率 + 胜率）
            pick_t, win_t = _arch_stat_parts(r)
            p.setFont(f_stat)
            rx = x0 + pw - pad
            if win_t:
                wwin = float(fm_stat.horizontalAdvance(win_t))
                p.setPen(GREEN if (main and not weak) else (RED if weak else QColor(196, 208, 224)))
                p.drawText(QRectF(rx - wwin, yy + 15.0, wwin, 24.0),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, win_t)
                rx -= wwin + 10.0
            if pick_t:
                wpick = float(fm_stat.horizontalAdvance(pick_t))
                p.setPen(QColor(196, 174, 128) if not weak else QColor(152, 136, 130))
                p.drawText(QRectF(rx - wpick, yy + 15.0, wpick, 24.0),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, pick_t)
                rx -= wpick
            stats_left = rx

            # 名字 + 标签胶囊
            nx = x0 + pad + 36.0
            name = str(r.get("name") or "")
            tag = str(r.get("tag") or "")
            tag_w = (float(fm_tag.horizontalAdvance(tag)) + 13.0) if tag else 0.0
            name_avail = max(40.0, stats_left - 10.0 - nx - (tag_w + 7.0 if tag else 0.0))
            p.setFont(f_name)
            p.setPen(GOLD_HI if main else (QColor(196, 176, 176) if weak else TXT))
            shown = fm_name.elidedText(name, Qt.TextElideMode.ElideRight, int(name_avail))
            p.drawText(QRectF(nx, yy + 14.0, name_avail, 24.0),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, shown)
            if tag:
                tx = nx + float(fm_name.horizontalAdvance(shown)) + 8.0
                ty = yy + 18.0
                pill = _rrect_path(tx, ty, tag_w, 18.0, 4.0)
                p.setPen(Qt.PenStyle.NoPen)
                if main:
                    p.setBrush(QColor(224, 182, 100))
                    tc = QColor(28, 20, 6)
                elif weak:
                    p.setBrush(QColor(96, 40, 44, 205))
                    tc = QColor(232, 158, 158)
                else:
                    p.setBrush(QColor(58, 74, 98, 195))
                    tc = QColor(190, 205, 226)
                p.drawPath(pill)
                p.setFont(f_tag)
                p.setPen(tc)
                p.drawText(QRectF(tx, ty, tag_w, 18.0), Qt.AlignmentFlag.AlignCenter, tag)

            # 核心装
            limit = x0 + pw - pad
            cy = yy + 46.0
            vx = x0 + pad + vx_off
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(214, 176, 102, 220))
            p.drawPath(_diamond_path(x0 + pad + 5.0, cy + 10.0, 3.2))
            p.setFont(f_lbl)
            p.setPen(QColor(162, 136, 86))
            p.drawText(QRectF(x0 + pad + 13.0, cy, 28.0, 20.0),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "核心")
            core_items = _arch_core_items(r)
            if core_items:
                _draw_inline_items(p, vx, cy, limit, core_items, f_core, fm_core,
                                   QColor(226, 232, 242), GOLD_DIM, " + ")
            else:
                p.setFont(f_core)
                p.setPen(DIM)
                p.drawText(QRectF(vx, cy, limit - vx, 20.0),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                           fm_core.elidedText(str(r.get("core") or ""), Qt.TextElideMode.ElideRight,
                                              int(max(20.0, limit - vx))))

            # 后续装
            nxt = _arch_next_items(r)
            if nxt:
                ny = yy + 67.0
                p.setFont(f_lbl)
                p.setPen(QColor(134, 146, 166))
                p.drawText(QRectF(x0 + pad + 13.0, ny, 28.0, 18.0),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "后续")
                p.setFont(f_next)
                p.setPen(QColor(156, 174, 198))
                ntext = " → ".join(nxt)
                p.drawText(QRectF(vx, ny, limit - vx, 18.0),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                           fm_next.elidedText(ntext, Qt.TextElideMode.ElideRight, int(max(20.0, limit - vx))))
            yy += row_h

        if footer:
            fy = y0 + head_h + row_h * len(rows) + 4.0
            p.setPen(QPen(QColor(255, 255, 255, 16), 1.0))
            p.drawLine(QPointF(x0 + pad, fy), QPointF(x0 + pw - pad, fy))
            p.setFont(f_small)
            p.setPen(QColor(114, 126, 146))
            p.drawText(QRectF(x0 + pad, fy + 5.0, pw - pad * 2, 18.0),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       fm_small.elidedText(footer, Qt.TextElideMode.ElideRight, int(pw - pad * 2)))

    # ---- 方案 B：琉璃卡（每行独立圆角玻璃卡 + 渐变描边 + 奖牌排名 + 数据胶囊）
    def _arch_glass(self, p: QPainter, W: float, H: float, data: dict, rows: list[dict]) -> None:
        TXT = QColor(240, 244, 250)
        footer = str(data.get("footer") or "")
        f_tag = _ui_font(9.5, bold=True)
        f_title = _ui_font(13.5, bold=True)
        f_small = _ui_font(8.5)
        f_name = _ui_font(12.5, bold=True)
        f_stat = _ui_font(9)
        f_rank = _ui_font(10.5, bold=True)
        f_core = _ui_font(11)
        f_lbl = _ui_font(9)
        f_next = _ui_font(10)
        fm_tag = QFontMetrics(f_tag)
        fm_title = QFontMetrics(f_title)
        fm_small = QFontMetrics(f_small)
        fm_name = QFontMetrics(f_name)
        fm_stat = QFontMetrics(f_stat)
        fm_rank = QFontMetrics(f_rank)
        fm_core = QFontMetrics(f_core)
        fm_lbl = QFontMetrics(f_lbl)
        fm_next = QFontMetrics(f_next)

        pad = 16.0
        left = 60.0
        card_h = 92.0
        gap = 10.0
        head_h = 42.0
        x0 = 14.0
        y0 = max(12.0, H * 0.05)
        avail = max(300.0, W * 0.232 - 16.0)
        head_txt, small_txt = self._arch_head(data)
        badge_w = float(fm_tag.horizontalAdvance("流派")) + 18.0
        vx_off = 36.0

        title_w = badge_w + 10.0 + fm_title.horizontalAdvance(head_txt) + 12.0 + fm_small.horizontalAdvance(small_txt)
        inner = 0.0
        for r in rows:
            pick_t, win_t = _arch_stat_parts(r)
            stats_w = 0.0
            if pick_t:
                stats_w += fm_stat.horizontalAdvance(pick_t) + 18.0
            if win_t:
                stats_w += fm_stat.horizontalAdvance(win_t) + 18.0
            if pick_t and win_t:
                stats_w += 5.0
            inner = max(inner,
                        _arch_name_width(r, fm_name, fm_tag, 12.0) + 14.0 + stats_w,
                        vx_off + fm_core.horizontalAdvance(" + ".join(_arch_core_items(r))),
                        vx_off + fm_next.horizontalAdvance(" → ".join(_arch_next_items(r))))
        pw = min(avail, max(348.0, max(left + inner, title_w) + pad))
        pw = min(pw, avail)

        # 顶部：青绿胶囊徽章 + 标题 + 右侧小字（带阴影，不用大底板）
        by = y0 + 4.0
        badge = _rrect_path(x0, by, badge_w, 22.0, 6.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(_lin(x0, by, x0 + badge_w, by + 22.0, [
            (0.0, QColor(72, 234, 186)), (1.0, QColor(44, 156, 238))])))
        p.drawPath(badge)
        p.setFont(f_tag)
        p.setPen(QColor(6, 24, 22))
        p.drawText(QRectF(x0, by, badge_w, 22.0), Qt.AlignmentFlag.AlignCenter, "流派")

        tx = x0 + badge_w + 10.0
        sw = float(fm_small.horizontalAdvance(small_txt))
        tw = max(40.0, pw - (tx - x0) - sw - 12.0)
        p.setFont(f_title)
        _shadow_text(p, QRectF(tx, y0 + 2.0, tw, 26.0),
                     Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                     fm_title.elidedText(head_txt, Qt.TextElideMode.ElideRight, int(tw)), QColor(246, 248, 252))
        p.setFont(f_small)
        _shadow_text(p, QRectF(x0 + pw - sw - 2.0, y0 + 2.0, sw + 2.0, 26.0),
                     Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, small_txt, QColor(198, 214, 234))

        cy = y0 + head_h
        for i, r in enumerate(rows):
            main = (i == 0)
            weak = bool(r.get("weak"))
            if main:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(_lin(x0, cy, x0 + pw, cy + card_h, [
                    (0.0, QColor(84, 236, 190, 240)), (0.55, QColor(70, 172, 255, 230)),
                    (1.0, QColor(126, 132, 255, 205))])))
                p.drawPath(_rrect_path(x0, cy, pw, card_h, 14.0))
                inset = 1.7
            else:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(255, 255, 255, 30))
                p.drawPath(_rrect_path(x0, cy, pw, card_h, 14.0))
                inset = 1.2
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(_lin(0, cy, 0, cy + card_h, [
                (0.0, QColor(32, 49, 78, 236) if main else QColor(26, 39, 62, 226)),
                (0.55, QColor(19, 31, 51, 228) if main else QColor(18, 28, 46, 218)),
                (1.0, QColor(12, 21, 36, 224) if main else QColor(12, 20, 33, 212))])))
            p.drawPath(_rrect_path(x0 + inset, cy + inset, pw - inset * 2, card_h - inset * 2, 14.0 - inset))
            p.setPen(QPen(QBrush(_lin(x0 + 22, 0, x0 + pw - 22, 0, [
                (0.0, QColor(255, 255, 255, 0)), (0.5, QColor(255, 255, 255, 56 if main else 26)),
                (1.0, QColor(255, 255, 255, 0))])), 1.0))
            p.drawLine(QPointF(x0 + 20, cy + 2.6), QPointF(x0 + pw - 20, cy + 2.6))

            # 左侧稀有度竖条
            if main:
                bar = _lin(0, cy + 16, 0, cy + card_h - 16, [(0.0, QColor(84, 240, 194)), (1.0, QColor(58, 144, 255))])
            elif weak:
                bar = _lin(0, cy + 16, 0, cy + card_h - 16, [(0.0, QColor(190, 104, 104)), (1.0, QColor(112, 64, 74))])
            else:
                bar = _lin(0, cy + 16, 0, cy + card_h - 16, [(0.0, QColor(132, 158, 214)), (1.0, QColor(76, 98, 150))])
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(bar))
            p.drawRoundedRect(QRectF(x0 + 11.0, cy + 16.0, 4.5, card_h - 32.0), 2.2, 2.2)

            # 奖牌排名圆徽
            mcx, mcy = x0 + 42.0, cy + 28.0
            if main:
                medal = _lin(mcx - 13, mcy - 13, mcx + 13, mcy + 13, [
                    (0.0, QColor(255, 231, 164)), (1.0, QColor(198, 150, 68))])
                mc = QColor(30, 21, 6)
            elif weak:
                medal = _lin(mcx - 13, mcy - 13, mcx + 13, mcy + 13, [
                    (0.0, QColor(190, 158, 152)), (1.0, QColor(124, 92, 90))])
                mc = QColor(26, 16, 16)
            else:
                medal = _lin(mcx - 13, mcy - 13, mcx + 13, mcy + 13, [
                    (0.0, QColor(234, 242, 253)), (1.0, QColor(140, 158, 190))])
                mc = QColor(16, 24, 38)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(medal))
            p.drawEllipse(QPointF(mcx, mcy), 13.0, 13.0)
            p.setFont(f_rank)
            p.setPen(mc)
            p.drawText(QRectF(mcx - 12.0, mcy - 12.0, 24.0, 24.0), Qt.AlignmentFlag.AlignCenter,
                       str(r.get("rank") or (i + 1)))

            # 右侧数据胶囊
            pick_t, win_t = _arch_stat_parts(r)
            rx = x0 + pw - pad
            ny = cy + 11.0
            p.setFont(f_stat)
            if win_t:
                win_col = (QColor(118, 240, 184) if (main and not weak)
                           else (QColor(236, 140, 140) if weak else QColor(186, 206, 234)))
                win_bg = (QColor(46, 190, 140, 62) if (main and not weak)
                          else (QColor(170, 64, 64, 72) if weak else QColor(90, 110, 146, 72)))
                cw = float(fm_stat.horizontalAdvance(win_t)) + 20.0
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(win_bg)
                p.drawPath(_rrect_path(rx - cw, ny, cw, 21.0, 10.5))
                p.setPen(win_col)
                p.drawText(QRectF(rx - cw, ny, cw, 21.0), Qt.AlignmentFlag.AlignCenter, win_t)
                rx -= cw + 5.0
            if pick_t:
                pick_col = QColor(226, 200, 148) if main else QColor(190, 208, 234)
                pick_bg = QColor(212, 172, 98, 48) if main else QColor(86, 106, 142, 72)
                cw = float(fm_stat.horizontalAdvance(pick_t)) + 20.0
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(pick_bg)
                p.drawPath(_rrect_path(rx - cw, ny, cw, 21.0, 10.5))
                p.setPen(pick_col)
                p.drawText(QRectF(rx - cw, ny, cw, 21.0), Qt.AlignmentFlag.AlignCenter, pick_t)
                rx -= cw
            stats_left = rx

            # 名字 + 标签胶囊
            nx = x0 + left
            name = str(r.get("name") or "")
            tag = str(r.get("tag") or "")
            tag_w = (float(fm_tag.horizontalAdvance(tag)) + 12.0) if tag else 0.0
            name_avail = max(40.0, stats_left - 8.0 - nx - (tag_w + 6.0 if tag else 0.0))
            p.setFont(f_name)
            p.setPen(QColor(255, 238, 194) if main else (QColor(196, 180, 184) if weak else TXT))
            shown = fm_name.elidedText(name, Qt.TextElideMode.ElideRight, int(name_avail))
            p.drawText(QRectF(nx, ny, name_avail, 23.0),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, shown)
            if tag:
                tx = nx + float(fm_name.horizontalAdvance(shown)) + 7.0
                ty = ny + 2.0
                p.setPen(Qt.PenStyle.NoPen)
                if main:
                    p.setBrush(QColor(64, 220, 170, 74))
                    tc = QColor(126, 246, 200)
                elif weak:
                    p.setBrush(QColor(170, 70, 70, 76))
                    tc = QColor(238, 158, 158)
                else:
                    p.setBrush(QColor(96, 130, 200, 74))
                    tc = QColor(174, 202, 246)
                p.drawPath(_rrect_path(tx, ty, tag_w, 18.0, 9.0))
                p.setFont(f_tag)
                p.setPen(tc)
                p.drawText(QRectF(tx, ty, tag_w, 18.0), Qt.AlignmentFlag.AlignCenter, tag)

            # 核心装 / 后续
            limit = x0 + pw - pad
            ky = cy + 45.0
            ky2 = cy + 69.0
            vx = nx + vx_off
            p.setFont(f_lbl)
            p.setPen(QColor(128, 168, 210) if not weak else QColor(158, 142, 150))
            p.drawText(QRectF(nx, ky, 32.0, 19.0),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "核心")
            core_items = _arch_core_items(r)
            if core_items:
                _draw_inline_items(p, vx, ky, limit, core_items, f_core, fm_core,
                                   QColor(232, 238, 248), QColor(146, 168, 202), " + ")
            else:
                p.setFont(f_core)
                p.setPen(QColor(144, 156, 174))
                p.drawText(QRectF(vx, ky, limit - vx, 19.0),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                           fm_core.elidedText(str(r.get("core") or ""), Qt.TextElideMode.ElideRight,
                                              int(max(20.0, limit - vx))))
            nxt = _arch_next_items(r)
            if nxt:
                p.setFont(f_lbl)
                p.setPen(QColor(122, 142, 168))
                p.drawText(QRectF(nx, ky2, 32.0, 18.0),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "后续")
                p.setFont(f_next)
                p.setPen(QColor(164, 182, 206))
                ntext = " → ".join(nxt)
                p.drawText(QRectF(vx, ky2, limit - vx, 18.0),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                           fm_next.elidedText(ntext, Qt.TextElideMode.ElideRight, int(max(20.0, limit - vx))))
            cy += card_h + gap

        if footer:
            fy = cy - gap + 8.0
            p.setFont(f_small)
            _shadow_text(p, QRectF(x0 + 4.0, fy, pw, 18.0),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                         fm_small.elidedText(footer, Qt.TextElideMode.ElideRight, int(pw)),
                         QColor(158, 172, 194))

    # ---- 方案 C：斜切 HUD（无大底板 + 平行四边形斜带 + 大号金色编号 + 更高透明感）
    def _arch_hud(self, p: QPainter, W: float, H: float, data: dict, rows: list[dict]) -> None:
        TXT = QColor(238, 242, 249)
        footer = str(data.get("footer") or "")
        f_tag = _ui_font(9.5, bold=True)
        f_title = _ui_font(13.5, bold=True)
        f_small = _ui_font(8.5)
        f_name = _ui_font(13, bold=True)
        f_stat = _ui_font(9.5)
        f_rank = _ui_font(15, bold=True)
        f_core = _ui_font(11)
        f_lbl = _ui_font(9)
        f_next = _ui_font(10)
        fm_tag = QFontMetrics(f_tag)
        fm_title = QFontMetrics(f_title)
        fm_small = QFontMetrics(f_small)
        fm_name = QFontMetrics(f_name)
        fm_stat = QFontMetrics(f_stat)
        fm_rank = QFontMetrics(f_rank)
        fm_core = QFontMetrics(f_core)
        fm_lbl = QFontMetrics(f_lbl)
        fm_next = QFontMetrics(f_next)

        pad = 16.0
        left = 62.0
        row_h = 76.0
        gap = 8.0
        head_h = 40.0
        x0 = 14.0
        y0 = max(12.0, H * 0.05)
        avail = max(300.0, W * 0.232 - 16.0)
        head_txt, small_txt = self._arch_head(data)
        lbl_w = float(fm_tag.horizontalAdvance("流派")) + 20.0
        vx_off = 36.0

        title_w = lbl_w + 10.0 + fm_title.horizontalAdvance(head_txt) + 12.0 + fm_small.horizontalAdvance(small_txt)
        inner = 0.0
        for r in rows:
            pick_t, win_t = _arch_stat_parts(r)
            stats_w = fm_stat.horizontalAdvance(pick_t) + (8.0 + fm_stat.horizontalAdvance(win_t) if win_t else 0.0)
            inner = max(inner,
                        vx_off + _arch_name_width(r, fm_name, fm_tag, 12.0) + 12.0 + stats_w,
                        vx_off + fm_core.horizontalAdvance(" · ".join(_arch_core_items(r))),
                        vx_off + fm_next.horizontalAdvance(" → ".join(_arch_next_items(r))))
        pw = min(avail, max(342.0, max(left + inner, title_w) + pad))
        pw = min(pw, avail)

        # 顶部：金色切角「流派」标签 + 白字标题 + 小字
        tp = _cut_path(x0, y0 + 1.0, lbl_w, 23.0, 5.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(_lin(x0, y0 + 1, x0 + lbl_w, y0 + 24, [
            (0.0, QColor(246, 214, 138)), (1.0, QColor(196, 148, 68))])))
        p.drawPath(tp)
        p.setFont(f_tag)
        p.setPen(QColor(26, 18, 4))
        p.drawText(QRectF(x0, y0 + 1.0, lbl_w, 23.0), Qt.AlignmentFlag.AlignCenter, "流派")

        tx = x0 + lbl_w + 10.0
        sw = float(fm_small.horizontalAdvance(small_txt))
        tw = max(40.0, pw - (tx - x0) - sw - 12.0)
        p.setFont(f_title)
        _shadow_text(p, QRectF(tx, y0, tw, 26.0),
                     Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                     fm_title.elidedText(head_txt, Qt.TextElideMode.ElideRight, int(tw)), QColor(246, 248, 252))
        p.setFont(f_small)
        _shadow_text(p, QRectF(x0 + pw - sw - 2.0, y0, sw + 2.0, 26.0),
                     Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, small_txt, QColor(200, 214, 234))

        yy = y0 + head_h
        for i, r in enumerate(rows):
            main = (i == 0)
            weak = bool(r.get("weak"))
            bar = _poly_path([(x0 + 8.0, yy), (x0 + pw, yy),
                              (x0 + pw - 8.0, yy + row_h), (x0, yy + row_h)])
            if main:
                grad = _lin(x0, yy, x0 + pw, yy, [
                    (0.0, QColor(16, 60, 64, 238)), (0.5, QColor(12, 31, 48, 218)),
                    (1.0, QColor(10, 20, 34, 118))])
            elif weak:
                grad = _lin(x0, yy, x0 + pw, yy, [(0.0, QColor(46, 25, 31, 224)), (1.0, QColor(14, 16, 24, 116))])
            else:
                grad = _lin(x0, yy, x0 + pw, yy, [(0.0, QColor(16, 25, 41, 228)), (1.0, QColor(10, 16, 26, 118))])
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(grad))
            p.drawPath(bar)
            # 左侧强调斜条
            acc = _poly_path([(x0 + 8.0, yy), (x0 + 11.5, yy),
                              (x0 + 3.5, yy + row_h), (x0, yy + row_h)])
            if main:
                p.setBrush(QBrush(_lin(0, yy, 0, yy + row_h, [
                    (0.0, QColor(116, 248, 200)), (1.0, QColor(46, 158, 236))])))
            elif weak:
                p.setBrush(QColor(168, 86, 86, 232))
            else:
                p.setBrush(QColor(94, 124, 172, 224))
            p.drawPath(acc)

            # 大号编号
            p.setFont(f_rank)
            p.setPen(QColor(255, 224, 152) if main else (QColor(160, 138, 138) if weak else QColor(128, 146, 174)))
            p.drawText(QRectF(x0 + 20.0, yy + 7.0, 36.0, 26.0),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, f"{i + 1:02d}")

            # 右侧统计
            pick_t, win_t = _arch_stat_parts(r)
            p.setFont(f_stat)
            rx = x0 + pw - 16.0
            if win_t:
                wwin = float(fm_stat.horizontalAdvance(win_t))
                p.setPen(QColor(116, 240, 182) if (main and not weak)
                         else (QColor(226, 136, 136) if weak else QColor(202, 214, 230)))
                p.drawText(QRectF(rx - wwin, yy + 8.0, wwin, 22.0),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, win_t)
                rx -= wwin + 9.0
            if pick_t:
                wpick = float(fm_stat.horizontalAdvance(pick_t))
                p.setPen(QColor(178, 192, 212) if not weak else QColor(150, 138, 144))
                p.drawText(QRectF(rx - wpick, yy + 8.0, wpick, 22.0),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, pick_t)
                rx -= wpick
            stats_left = rx

            # 名字 + 彩色标签
            nx = x0 + left
            name = str(r.get("name") or "")
            tag = str(r.get("tag") or "")
            tag_w = (float(fm_tag.horizontalAdvance(tag)) + 10.0) if tag else 0.0
            name_avail = max(40.0, stats_left - 8.0 - nx - tag_w)
            p.setFont(f_name)
            p.setPen(QColor(255, 238, 196) if main else (QColor(190, 172, 174) if weak else TXT))
            shown = fm_name.elidedText(name, Qt.TextElideMode.ElideRight, int(name_avail))
            p.drawText(QRectF(nx, yy + 8.0, name_avail, 23.0),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, shown)
            if tag:
                tx = nx + float(fm_name.horizontalAdvance(shown)) + 8.0
                p.setFont(f_tag)
                p.setPen(QColor(240, 200, 120) if main else (QColor(216, 140, 140) if weak else QColor(146, 172, 208)))
                p.drawText(QRectF(tx, yy + 9.0, tag_w, 21.0),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, tag)

            # 核心 / 后续
            limit = x0 + pw - 16.0
            vx = nx + vx_off
            ky = yy + 36.0
            ky2 = yy + 57.0
            p.setFont(f_lbl)
            p.setPen(QColor(138, 150, 170))
            p.drawText(QRectF(nx, ky, 32.0, 18.0),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "核心")
            core_items = _arch_core_items(r)
            if core_items:
                _draw_inline_items(p, vx, ky, limit, core_items, f_core, fm_core,
                                   QColor(228, 234, 244), QColor(136, 152, 176), " · ")
            else:
                p.setFont(f_core)
                p.setPen(QColor(140, 152, 170))
                p.drawText(QRectF(vx, ky, limit - vx, 18.0),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                           fm_core.elidedText(str(r.get("core") or ""), Qt.TextElideMode.ElideRight,
                                              int(max(20.0, limit - vx))))
            nxt = _arch_next_items(r)
            if nxt:
                p.setFont(f_lbl)
                p.setPen(QColor(120, 134, 156))
                p.drawText(QRectF(nx, ky2, 32.0, 17.0),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "后续")
                p.setFont(f_next)
                p.setPen(QColor(156, 174, 198))
                ntext = " → ".join(nxt)
                p.drawText(QRectF(vx, ky2, limit - vx, 17.0),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                           fm_next.elidedText(ntext, Qt.TextElideMode.ElideRight, int(max(20.0, limit - vx))))
            yy += row_h + gap

        if footer:
            fy = yy + 4.0
            p.setFont(f_small)
            _shadow_text(p, QRectF(x0 + 4.0, fy, pw, 18.0),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                         fm_small.elidedText(footer, Qt.TextElideMode.ElideRight, int(pw)),
                         QColor(150, 164, 186))

    # ------------------------------------------------------------ draft panel
    def _paint_draft(self, p: QPainter, W: float, H: float, draft: dict) -> None:
        rows = [r for r in (draft.get("rows") or []) if isinstance(r, dict)]
        title = str(draft.get("title") or "")
        footer = str(draft.get("footer") or "")
        if not rows:
            return
        f_title = _ui_font(10, bold=True)
        f_name = _ui_font(11, bold=True)
        f_score = _ui_font(10, bold=True)
        f_sub = _ui_font(9)
        f_foot = _ui_font(8)
        fm_title = QFontMetrics(f_title)
        fm_name = QFontMetrics(f_name)
        fm_score = QFontMetrics(f_score)
        fm_sub = QFontMetrics(f_sub)
        fm_foot = QFontMetrics(f_foot)

        pad = 16.0
        row_h = 66.0
        # 先量宽度：标题、页脚、以及每行的三段文字
        inner = max(fm_title.horizontalAdvance(title), fm_foot.horizontalAdvance(footer))
        for r in rows:
            name_txt = f"#{r.get('rank')} {r.get('name')}" + ("  【你】" if r.get("is_local") else "")
            w1 = fm_name.horizontalAdvance(name_txt) + 20 + fm_score.horizontalAdvance(str(r.get("score") or ""))
            w2 = fm_sub.horizontalAdvance(str(r.get("augs") or ""))
            w3 = fm_sub.horizontalAdvance(str(r.get("items") or ""))
            if r.get("synergy"):
                w3 += 24 + fm_sub.horizontalAdvance(str(r.get("synergy")))
            inner = max(inner, w1, w2, w3)
        pw = min(max(320.0, W - 28.0), inner + pad * 2)
        x0 = 14.0
        y0 = max(12.0, H * 0.09)
        ph = 10 + 28 + row_h * len(rows) + (22 if footer else 4) + 8

        # 底板
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(13, 17, 25, 214))
        p.drawRoundedRect(QRectF(x0, y0, pw, ph), 12, 12)
        # 标题
        p.setFont(f_title)
        p.setPen(QColor(236, 240, 248))
        p.drawText(QRectF(x0 + pad, y0 + 10, pw - pad * 2, 22),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, title)

        yy = y0 + 38.0
        for i, r in enumerate(rows):
            best = (i == 0)
            if best:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(24, 58, 44, 175))
                p.drawRoundedRect(QRectF(x0 + 6, yy - 2, pw - 12, row_h - 4), 8, 8)
                p.setBrush(QColor(62, 196, 128))
                p.drawRoundedRect(QRectF(x0 + 6, yy - 2, 4, row_h - 4), 2, 2)

            name_txt = f"#{r.get('rank')} {r.get('name')}" + ("  【你】" if r.get("is_local") else "")
            p.setFont(f_name)
            p.setPen(QColor(130, 232, 176) if best else QColor(238, 242, 250))
            p.drawText(QRectF(x0 + pad, yy, pw - pad * 2, 20),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, name_txt)
            p.setFont(f_score)
            p.setPen(QColor(170, 240, 210) if best else QColor(140, 210, 250))
            p.drawText(QRectF(x0 + pad, yy, pw - pad * 2, 20),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, str(r.get("score") or ""))

            p.setFont(f_sub)
            p.setPen(QColor(200, 207, 219))
            p.drawText(QRectF(x0 + pad, yy + 21, pw - pad * 2, 17),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, str(r.get("augs") or ""))
            p.setPen(QColor(172, 190, 214))
            p.drawText(QRectF(x0 + pad, yy + 39, pw - pad * 2, 17),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, str(r.get("items") or ""))
            syn = str(r.get("synergy") or "")
            if syn:
                p.setPen(QColor(255, 212, 128))
                p.drawText(QRectF(x0 + pad, yy + 39, pw - pad * 2, 17),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, syn)
            yy += row_h

        if footer:
            p.setFont(f_foot)
            p.setPen(QColor(142, 150, 164))
            p.drawText(QRectF(x0 + pad, yy - 2, pw - pad * 2, 18),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, footer)


def _app_icon() -> QIcon:
    path = ASSETS_DIR / "aramhelper.ico"
    try:
        if path.exists():
            icon = QIcon(str(path))
            if not icon.isNull():
                return icon
    except Exception:
        pass
    pm = QPixmap(64, 64)
    pm.fill(QColor(0, 0, 0, 0))
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(16, 30, 38))
    p.drawRoundedRect(QRectF(2, 2, 60, 60), 14, 14)
    p.setPen(QColor(88, 224, 160))
    p.setFont(_ui_font(28, bold=True))
    p.drawText(QRectF(2, 2, 60, 60), Qt.AlignmentFlag.AlignCenter, "海")
    p.end()
    return QIcon(pm)


def _setup_tray(app: QApplication, on_quit) -> QSystemTrayIcon | None:
    """系统托盘图标：让无控制台启动的助手有可见入口（右键退出）。不可用时静默跳过。"""
    try:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return None
        icon = _app_icon()
        tray = QSystemTrayIcon(icon, app)
        tray.setToolTip("海克斯大乱斗助手（右键退出）")
        menu = QMenu()
        act_quit = menu.addAction("退出助手")
        act_quit.triggered.connect(lambda *_: on_quit())
        tray.setContextMenu(menu)
        tray.show()
        _TRAY_REFS.append((tray, menu))
        QTimer.singleShot(500, lambda: tray.showMessage(
            "海克斯大乱斗助手已启动",
            "选人时显示组合推荐，对局中显示海克斯评分与出装；右键托盘图标可退出。",
            QSystemTrayIcon.MessageIcon.Information, 4500,
        ))
        return tray
    except Exception:
        return None


def run_overlay(worker_factory, cfg: dict) -> int:
    """启动 Qt 浮窗 + 后台工作线程。worker_factory(emit_state) -> Thread。"""
    from . import winapi
    winapi.enable_dpi_awareness()

    app = QApplication.instance() or QApplication(["aram-helper"])
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(_app_icon())
    bridge = OverlayBridge()
    window = OverlayWindow(cfg)
    window.setWindowIcon(_app_icon())
    bridge.stateChanged.connect(window.apply_state, Qt.ConnectionType.QueuedConnection)

    worker = worker_factory(bridge.stateChanged.emit)
    worker.start()

    import signal

    def _quit(*_a):
        try:
            worker.stop()
        except Exception:
            pass
        try:
            for tray, _menu in _TRAY_REFS:
                tray.hide()
        except Exception:
            pass
        app.quit()

    if (cfg.get("overlay") or {}).get("tray", True) is not False:
        _setup_tray(app, _quit)

    signal.signal(signal.SIGINT, _quit)
    # 让 Python 能及时处理 Ctrl+C
    timer = QTimer()
    timer.timeout.connect(lambda: None)
    timer.start(200)

    rc = app.exec()
    try:
        worker.stop()
    except Exception:
        pass
    return int(rc)
