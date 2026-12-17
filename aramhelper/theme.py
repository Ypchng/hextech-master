"""界面主题（皮肤）：极光玻璃 / 海克斯金（LOL 风格）。

实现思路：
- 代码里写的默认色板就是「极光玻璃」（深青底 + 青绿极光）；
- 切到其它主题时，由 `qc()`（QColor 构造）与 `tint_str()`（CSS 字符串）把极光色板
  映射到目标主题色板；程序入口的 QSS 另由 home.main_qss() 提供专属样式，视觉更完整。
- 绘制层（主页面背景 / 横幅 / 侧栏 / 浮窗 / 选人浮窗）在创建颜色时统一走本模块，
  模块级 QColor 常量通过 on_change() 回调在切换时重算并触发重绘。
"""
from __future__ import annotations

import colorsys
import re

from PySide6.QtGui import QColor

AURORA = "aurora"
LOL = "lol"

# (id, 中文名, 一句话描述) —— 设置页「界面风格」卡片顺序
THEMES = (
    (AURORA, "极光玻璃", "深青毛玻璃 + 青绿极光，清爽通透"),
    (LOL, "海克斯金（LOL）", "深海克斯蓝 + 金色描边 + 海克斯青，客户端风格"),
)
IDS = tuple(t[0] for t in THEMES)

_current = AURORA
_listeners: list = []

# 背景自绘参数：(base 0/0.55/1 渐变三色, [(fx, fy, fr, rgba), ...] 径向光晕)
_BACKDROP = {
    AURORA: (
        ("#081c26", "#06141f", "#081a2e"),
        ((0.04, 0.02, 0.98, (52, 196, 186, 92)),
         (0.98, 1.00, 0.88, (88, 132, 255, 78)),
         (0.58, 0.45, 0.60, (56, 120, 160, 20))),
    ),
    LOL: (
        ("#020b16", "#071426", "#04101e"),
        ((0.03, 0.00, 0.92, (200, 170, 110, 44)),
         (1.00, 1.00, 0.88, (10, 200, 185, 30)),
         (0.50, 0.46, 0.62, (30, 82, 132, 26))),
    ),
}

# 设置页风格卡预览色板
PREVIEW = {
    AURORA: {
        "bg": ("#0a2130", "#071722", "#081a2e"),
        "glow": ((52, 196, 186, 120), (88, 132, 255, 90)),
        "card": (16, 38, 52, 235), "card_border": (255, 255, 255, 40),
        "accent": "#6fe6d6", "accent_hi": "#c3fff7",
        "text": "#e8f4f9", "muted": "#8ea9b9",
        "btn": ("#6fe6d6", "#7fb9ff"), "btn_text": "#04222b",
        "sidebar": (6, 18, 26, 180),
    },
    LOL: {
        "bg": ("#0a1a2e", "#061120", "#030b15"),
        "glow": ((200, 170, 110, 70), (10, 200, 185, 46)),
        "card": (13, 31, 54, 240), "card_border": (120, 90, 40, 200),
        "accent": "#c8aa6e", "accent_hi": "#f0e6d2",
        "text": "#f0e6d2", "muted": "#a09b8c",
        "btn": ("#e0c27f", "#8a6a2e"), "btn_text": "#0a1428",
        "sidebar": (1, 10, 19, 215),
    },
}


def normalize(name) -> str:
    n = str(name or "").strip().lower()
    return n if n in IDS else AURORA


def current() -> str:
    return _current


def set_current(name) -> str:
    """切换当前主题并通知已注册的重算回调。"""
    global _current
    n = normalize(name)
    if n == _current:
        return _current
    _current = n
    _MAP_CACHE.clear()
    for cb in list(_listeners):
        try:
            cb(n)
        except Exception:
            pass
    return _current


def on_change(cb) -> None:
    if cb not in _listeners:
        _listeners.append(cb)


def _mix(a, b, t):
    return (int(round(a[0] + (b[0] - a[0]) * t)),
            int(round(a[1] + (b[1] - a[1]) * t)),
            int(round(a[2] + (b[2] - a[2]) * t)))


def _hsv(h: float, s: float, v: float):
    r, g, b = colorsys.hsv_to_rgb(h, max(0.0, min(1.0, s)), max(0.0, min(1.0, v)))
    return (int(round(r * 255)), int(round(g * 255)), int(round(b * 255)))


_NAVY_LO = (1, 10, 19)
_NAVY_HI = (22, 52, 84)
_NEUTRAL = (
    (0.30, (92, 91, 87)),
    (0.55, (160, 155, 140)),
    (0.75, (205, 190, 145)),
    (0.95, (240, 230, 210)),
)


def _ramp(v: float):
    if v <= _NEUTRAL[0][0]:
        return _NEUTRAL[0][1]
    for (t0, c0), (t1, c1) in zip(_NEUTRAL, _NEUTRAL[1:]):
        if v <= t1:
            u = (v - t0) / max(1e-6, (t1 - t0))
            return _mix(c0, c1, u)
    return _NEUTRAL[-1][1]


_MAP_CACHE: dict = {}


def map_rgb(rgb) -> tuple[int, int, int]:
    """极光玻璃色板 → 当前主题色板。极光主题原样返回。"""
    if _current == AURORA:
        return rgb
    key = (rgb[0], rgb[1], rgb[2])
    hit = _MAP_CACHE.get(key)
    if hit is not None:
        return hit
    out = _map_to_lol(*key)
    _MAP_CACHE[key] = out
    return out


def _map_to_lol(r: int, g: int, b: int) -> tuple[int, int, int]:
    # 纯白 / 纯黑保持（粒子、遮罩、阴影）
    if (r, g, b) in ((255, 255, 255), (0, 0, 0)):
        return (r, g, b)
    h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
    hd = h * 360.0
    # 1) 暗部 / 面板底色 → 海克斯深蓝（带一点原色相残留，避免全同色）
    if v < 0.42:
        t = max(0.0, min(1.0, (v - 0.05) / 0.37))
        base = _mix(_NAVY_LO, _NAVY_HI, t)
        if s > 0.35 and (hd <= 55 or hd >= 100):
            raw = _hsv(h, min(1.0, s * 0.9), min(1.0, v * 0.95))
            return _mix(base, raw, 0.16)
        return base
    # 2) 低饱和冷灰 / 灰白 → 暖灰金（LOL 的米白 / 灰金文字体系）；保留紫等彩色
    if s < 0.38 and (s < 0.10 or 185.0 <= hd <= 245.0):
        if v > 0.985 and s < 0.04:
            return (240, 230, 210)
        return _ramp(v)
    # 3) 青绿 / 绿（极光成功色）→ 海克斯青绿
    if 136.0 <= hd < 163.0:
        return _hsv(168.0 / 360.0, max(0.45, min(0.72, s)), min(0.95, v * 0.95))
    # 4) 青 / 青绿主强调 → 金色（主按钮、导航选中、强调文字）
    if 163.0 <= hd < 196.0:
        return _hsv(41.0 / 360.0, max(0.38, min(0.58, s * 0.85)), max(0.30, min(0.92, v * 0.88)))
    # 5) 蓝 / 天蓝辅助 → 亮蓝走海克斯青，中暗蓝走钢蓝
    if 196.0 <= hd <= 252.0:
        if v > 0.80 and s > 0.35:
            return _hsv(182.0 / 360.0, max(0.60, min(0.85, s * 1.25)), min(0.90, v * 0.90))
        return _hsv(200.0 / 360.0, max(0.28, min(0.55, s * 0.95)), min(0.72, v * 0.90))
    # 6) 红 / 玫红 → LOL 猩红
    if hd >= 328.0 or hd < 12.0:
        return _hsv(355.0 / 360.0, min(0.80, max(0.52, s + 0.16)), min(0.94, v * 0.92))
    # 7) 暖金 / 琥珀 → 保持金色，略降饱和更贴海克斯金
    if 12.0 <= hd <= 64.0:
        return _hsv(40.0 / 360.0, max(0.35, min(0.60, s * 0.88)), min(0.92, v * 0.92))
    # 8) 紫 / 其余：保留色相，略微提升饱和（棱彩紫）
    return _hsv(h, min(1.0, s * 1.06), v)


def tint_qc(c: QColor) -> QColor:
    """把极光色 QColor 映射到当前主题（已是当前主题则原样返回）。"""
    if c is None or _current == AURORA:
        return c
    r, g, b, a = c.red(), c.green(), c.blue(), c.alpha()
    if (r, g, b) == (255, 255, 255):
        if a < 250:  # 半透明白（玻璃高光 / 描边）→ 半透暖金
            return QColor(200, 170, 110, a)
        return c
    nr, ng, nb = map_rgb((r, g, b))
    if (nr, ng, nb) == (r, g, b):
        return c
    return QColor(nr, ng, nb, a)


def qc(*args, **kwargs) -> QColor:
    """替代 QColor(r, g, b[, a] / "#hex" / ...)：构造后按当前主题映射。"""
    return tint_qc(QColor(*args, **kwargs))


_HEX_RE = re.compile(r"#([0-9a-fA-F]{6})\b")
_RGBA_RE = re.compile(
    r"rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})(?:\s*,\s*([0-9]*\.?[0-9]+))?\s*\)"
)


def tint_str(s: str) -> str:
    """把 CSS / 样式表字符串里的极光色值映射到当前主题。"""
    if _current == AURORA or not s:
        return s
    if "#" not in s and "rgb" not in s:
        return s

    def _hx(m):
        v = m.group(1)
        rgb = (int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16))
        nr, ng, nb = map_rgb(rgb)
        return "#%02x%02x%02x" % (nr, ng, nb)

    def _rgba(m):
        r, g, b = int(m.group(1)), int(m.group(2)), int(m.group(3))
        a = m.group(4)
        if a is None:
            nr, ng, nb = map_rgb((r, g, b))
            return f"rgb({nr}, {ng}, {nb})"
        if (r, g, b) == (255, 255, 255):
            nr, ng, nb = (r, g, b) if float(a) >= 0.99 else (200, 170, 110)
        else:
            nr, ng, nb = map_rgb((r, g, b))
        return f"rgba({nr}, {ng}, {nb}, {a})"

    return _RGBA_RE.sub(_rgba, _HEX_RE.sub(_hx, s))


def pick(aurora, lol):
    """按当前主题二选一（非颜色的小配置 / 圆角等）。"""
    return lol if _current == LOL else aurora


def is_lol() -> bool:
    return _current == LOL


# ------------------------------------------------------------------ painting
def paint_backdrop(painter, rect) -> None:
    """主窗口背景：当前主题底色渐变 + 两团极光/光晕。"""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QLinearGradient, QRadialGradient

    base_cols, glows = _BACKDROP.get(_current, _BACKDROP[AURORA])
    w, h = rect.width(), rect.height()
    if w <= 0 or h <= 0:
        return
    base = QLinearGradient(0, 0, w, h)
    base.setColorAt(0.0, QColor(base_cols[0]))
    base.setColorAt(0.55, QColor(base_cols[1]))
    base.setColorAt(1.0, QColor(base_cols[2]))
    painter.fillRect(rect, base)
    span = float(max(w, h))
    for fx, fy, fr, col in glows:
        g = QRadialGradient(QPointF(w * fx, h * fy), span * fr)
        edge = QColor(*col)
        edge.setAlpha(0)
        g.setColorAt(0.0, QColor(*col))
        g.setColorAt(1.0, edge)
        painter.fillRect(rect, g)


def dialog_css() -> str:
    """首次引导弹窗玻璃底（极光 / 海克斯深蓝金边）。"""
    if _current == LOL:
        return ("QDialog { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, "
                "stop:0 #12233a, stop:0.55 #0a1428, stop:1 #06101f); "
                "border: 1px solid rgba(200,170,110,0.55); border-radius: 14px; }")
    return ("QDialog { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, "
            "stop:0 #0c2532, stop:0.55 #071722, stop:1 #0a1c30); "
            "border: 1px solid rgba(111,230,214,0.30); border-radius: 18px; }")


def sep_css() -> str:
    return "background: #5b4721; border: none;" if _current == LOL else "background: #163648; border: none;"


def line_qc() -> QColor:
    """自绘卡片的 1px 描边线颜色（极光：深青蓝；LOL：暗金）。"""
    return QColor(120, 90, 40) if _current == LOL else QColor("#23485E")
