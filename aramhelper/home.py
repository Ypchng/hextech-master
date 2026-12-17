"""主页面（PySide6 普通窗口）：首页 / 海克斯图鉴 / 英雄流派 / 设置。

- 首页：助手启停、游戏与数据状态、低档高配榜快捷入口
- 海克斯图鉴：全部海克斯按 棱彩/黄金/白银 筛选 + 搜索；详情含机制说明、知识库提醒、核心玩法、适配英雄
- 英雄流派：选英雄 → 流派与出装、各档最佳海克斯、低档高配、核心玩法、避坑提醒
- 设置：三选一流派面板风格（带真实渲染预览）与提醒/评分开关，写入 config.json 立即生效

助手本体（OCR + 浮窗）在同一进程内由「启动助手」拉起，与浮窗共用一份 cfg。
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QIcon, QLinearGradient, QPainter, QPainterPath,
                           QPen, QPixmap, QRadialGradient)
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QDialog, QDoubleSpinBox, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu,
    QMessageBox, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSpinBox, QStackedWidget,
    QSystemTrayIcon, QVBoxLayout, QWidget,
)

from . import archetypes as arch_mod
from . import auto as auto_mod
from . import combos as combos_mod
from . import gameinfo, knowledge, liveclient, rating, synergy
from . import __version__ as APP_VERSION
from . import preflight as preflight_mod
from . import updater
from . import theme
from .config import load_config, save_config
from .data import DataStore
from .overlay import OverlayBridge, OverlayWindow, _app_icon, _ui_font
from .paths import fmt_pct, find_data
from .draftwin import DraftWindow
from .sidebar import SidebarWindow

# ------------------------------------------------------------------ palette
C_BG = "#07141d"
C_PANEL = "#06121a"
C_CARD = "#0f2634"
C_CARD2 = "#123040"
C_BORDER = "#1d3a4a"
C_TEXT = "#e8f4f9"
C_MUTED = "#8ea9b9"
C_DIM = "#5f7b8c"
C_GOLD = "#6fe6d6"          # 极光主强调色（青绿；沿用旧变量名，避免大面积改动）
C_GOLD_HI = "#c3fff7"       # 高亮强调（浅青）
C_WARM = "#f2c27c"          # 暖金：稀有度「黄金」/ 关键暖色点缀
C_WARM_HI = "#ffe3b5"
C_GREEN = "#63e6cf"
C_RED = "#ff8a80"
C_AMBER = "#ffc37a"
C_CYAN = "#9ccfff"
C_PURPLE = "#c4a5ff"

RARITY = [
    ("kPrismatic", "棱彩", C_PURPLE),
    ("kGold", "黄金", C_WARM),
    ("kSilver", "白银", "#c3d2e3"),
]
RARITY_COLOR = {k: c for k, _n, c in RARITY}
RARITY_NAME = {k: n for k, n, _c in RARITY}
RARITY_ORDER = {k: i for i, (k, _n, _c) in enumerate(RARITY)}
SEV_STYLE = {
    "invalid": ("无效", C_RED, "rgba(255,138,128,0.14)"),
    "caution": ("注意", C_AMBER, "rgba(255,195,122,0.14)"),
    "synergy": ("绝配", C_GREEN, "rgba(99,230,207,0.14)"),
}
# Data Dragon 英雄定位（多重属性：如婕拉 Mage + Support）
ROLE_ZH = {"Tank": "坦克", "Fighter": "战士", "Assassin": "刺客",
           "Mage": "法师", "Marksman": "射手", "Support": "辅助"}
ROLE_ORDER = ("Tank", "Fighter", "Assassin", "Mage", "Marksman", "Support")
ROLE_FILTERS = [(k, ROLE_ZH[k]) for k in ROLE_ORDER]
MELEE_MAX_RANGE = 300   # ≤300 近战，>300 远程

QSS = f"""
QWidget {{ color: {C_TEXT}; font-size: 13px; }}
QMainWindow {{ background: {C_BG}; }}
QWidget#root {{ background: transparent; }}
QWidget#sidebar {{ background: rgba(6, 18, 26, 0.70); border-right: 1px solid rgba(255,255,255,0.07); }}
QLabel#brandTitle {{ color: #f5fcff; font-size: 14px; font-weight: 800; letter-spacing: 1px; }}
QLabel#brandSub {{ color: {C_DIM}; font-size: 11px; }}
QLabel#pageTitle {{ font-size: 26px; font-weight: 800; color: #f5fcff; letter-spacing: 1px; }}
QLabel#pageSub {{ color: {C_MUTED}; font-size: 13px; }}
QLabel#eyebrow {{ color: {C_GOLD}; font-size: 10px; font-weight: 700; letter-spacing: 3px; }}
QPushButton#navBtn {{
    text-align: left; padding: 10px 14px; border-radius: 12px;
    background: transparent; color: #9fbccb; border: 1px solid transparent; font-size: 13.5px;
}}
QPushButton#navBtn:hover {{ background: rgba(255,255,255,0.045); color: {C_TEXT}; }}
QPushButton#navBtn:checked {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(111,230,214,0.20), stop:1 rgba(127,185,255,0.06));
    color: #d9fffa; border: 1px solid rgba(111,230,214,0.38); font-weight: 700;
}}
QFrame#card, QFrame#panel {{
    background: qlineargradient(x1:0, y1:0, x2:0.35, y2:1, stop:0 rgba(255,255,255,0.078), stop:1 rgba(255,255,255,0.028));
    border: 1px solid rgba(255,255,255,0.125); border-radius: 18px;
}}
QFrame#cardHi {{
    background: qlineargradient(x1:0, y1:0, x2:0.4, y2:1, stop:0 rgba(111,230,214,0.11), stop:1 rgba(127,185,255,0.05));
    border: 1px solid rgba(111,230,214,0.26); border-radius: 16px;
}}
QFrame#comboCard {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 rgba(111,230,214,0.10), stop:1 rgba(255,190,120,0.08));
    border: 1px solid rgba(111,230,214,0.26); border-radius: 16px;
}}
QFrame#updateCard {{
    background: rgba(255,190,120,0.08); border: 1px solid rgba(255,190,120,0.34); border-radius: 16px;
}}
QFrame#champBanner {{ border-radius: 18px; background: #0f2a3a; }}
QFrame#archCard {{ background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.09); border-radius: 14px; }}
QFrame#archCard[weak="true"] {{ border: 1px solid rgba(255,138,128,0.30); background: rgba(255,138,128,0.035); }}
QFrame#noteCard {{ background: rgba(255,255,255,0.035); border: 1px solid rgba(255,255,255,0.09); border-radius: 14px; }}
QFrame#statTile {{ background: rgba(255,255,255,0.045); border: 1px solid rgba(255,255,255,0.085); border-radius: 10px; }}
QLabel#sectionTitle {{ font-size: 15px; font-weight: 800; color: {C_GOLD_HI}; letter-spacing: 0.5px; }}
QLabel#muted {{ color: #9db9c9; font-size: 13px; }}
QLabel#dim {{ color: {C_DIM}; font-size: 12px; }}
QFrame[row="true"] {{ background: transparent; border-radius: 10px; }}
QFrame[row="true"]:hover {{ background: rgba(111,230,214,0.08); }}
QPushButton[role="primary"] {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #6fe6d6, stop:1 #7fb9ff);
    color: #04222b; border: none; border-radius: 11px;
    padding: 9px 22px; font-weight: 800; font-size: 13.5px;
}}
QPushButton[role="primary"]:hover {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #8bf2e5, stop:1 #9ccbff); }}
QPushButton[role="primary"]:disabled {{ background: rgba(255,255,255,0.08); color: #54707e; }}
QPushButton[role="secondary"] {{
    background: rgba(255,255,255,0.06); color: #e3f2f8; border: 1px solid rgba(255,255,255,0.14); border-radius: 11px;
    padding: 9px 20px; font-size: 13.5px;
}}
QPushButton[role="secondary"]:hover {{ background: rgba(255,255,255,0.11); border-color: rgba(111,230,214,0.35); }}
QPushButton[role="secondary"]:disabled {{ color: #4e6674; border-color: rgba(255,255,255,0.06); }}
QPushButton[role="ghost"] {{
    background: rgba(255,255,255,0.045); color: #b3ccd9; border: 1px solid rgba(255,255,255,0.11); border-radius: 20px;
    padding: 6px 14px; font-size: 12px;
}}
QPushButton[role="ghost"]:hover {{ background: rgba(255,255,255,0.09); color: {C_TEXT}; border-color: rgba(111,230,214,0.32); }}
QPushButton[role="ghost"]:checked {{ background: rgba(111,230,214,0.16); color: #c3fff7; border: 1px solid rgba(111,230,214,0.55); font-weight: 700; }}
QLineEdit {{
    background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.13); border-radius: 12px;
    padding: 8px 14px; color: {C_TEXT}; selection-background-color: rgba(111,230,214,0.45);
}}
QLineEdit:focus {{ border: 1px solid rgba(111,230,214,0.65); background: rgba(255,255,255,0.07); }}
QListWidget {{ background: transparent; border: none; outline: 0; }}
QListWidget::item {{ border-radius: 10px; margin: 1px 0px; }}
QListWidget::item:hover {{ background: rgba(255,255,255,0.05); }}
QListWidget::item:selected {{ background: rgba(111,230,214,0.14); }}
QScrollArea {{ background: transparent; border: none; }}
QWidget#scrollBody {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: rgba(255,255,255,0.16); border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: rgba(111,230,214,0.40); }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
QCheckBox {{ spacing: 9px; color: #d5e7ef; }}
QCheckBox::indicator {{ width: 17px; height: 17px; border-radius: 5px; border: 1px solid rgba(255,255,255,0.22); background: rgba(255,255,255,0.05); }}
QCheckBox::indicator:hover {{ border-color: rgba(111,230,214,0.55); }}
QCheckBox::indicator:checked {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #6fe6d6, stop:1 #7fb9ff); border-color: transparent; }}
QSpinBox, QDoubleSpinBox, QComboBox {{
    background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.14); border-radius: 10px;
    padding: 5px 10px; color: {C_TEXT}; min-width: 80px;
}}
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {{
    width: 16px; background: rgba(255,255,255,0.04); border: none;
}}
QFrame#styleCard {{ background: rgba(255,255,255,0.035); border: 2px solid rgba(255,255,255,0.10); border-radius: 16px; }}
QFrame#styleCard[selected="true"] {{ border: 2px solid {C_GOLD}; background: rgba(111,230,214,0.09); }}
QPushButton[role="chip"] {{
    background: rgba(255,255,255,0.045); color: #b3ccd9; border: 1px solid rgba(255,255,255,0.11); border-radius: 10px;
    padding: 5px 8px; font-size: 12px;
}}
QPushButton[role="chip"]:hover {{ background: rgba(255,255,255,0.09); color: {C_TEXT}; }}
QPushButton[role="chip"]:checked {{
    background: rgba(111,230,214,0.16); color: #c3fff7; border: 1px solid rgba(111,230,214,0.55); font-weight: 700;
}}
QToolTip {{ background: #0c2230; color: {C_TEXT}; border: 1px solid rgba(111,230,214,0.35); padding: 5px 8px; }}
"""
# 「海克斯金（LOL 风格）」：深海克斯蓝底 + 金色描边/CTA + 海克斯青点缀（更方正的金属面板）
QSS_LOL = """
QWidget { color: #f0e6d2; font-size: 13px; }
QMainWindow { background: #010a13; }
QWidget#root { background: transparent; }
QWidget#sidebar { background: rgba(1, 10, 19, 0.84); border-right: 1px solid rgba(200, 170, 110, 0.22); }
QLabel#brandTitle { color: #f0e6d2; font-size: 14px; font-weight: 800; letter-spacing: 1px; }
QLabel#brandSub { color: #8c7a53; font-size: 11px; }
QLabel#pageTitle { font-size: 26px; font-weight: 800; color: #f0e6d2; letter-spacing: 1px; }
QLabel#pageSub { color: #a09b8c; font-size: 13px; }
QLabel#eyebrow { color: #c8aa6e; font-size: 10px; font-weight: 700; letter-spacing: 3px; }
QPushButton#navBtn {
    text-align: left; padding: 10px 14px; border-radius: 6px;
    background: transparent; color: #a09b8c; border: 1px solid transparent; font-size: 13.5px;
}
QPushButton#navBtn:hover { background: rgba(200, 170, 110, 0.08); color: #f0e6d2; }
QPushButton#navBtn:checked {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(200, 170, 110, 0.26), stop:1 rgba(10, 200, 185, 0.08));
    color: #f0e6d2; border: 1px solid rgba(200, 170, 110, 0.55); font-weight: 700;
}
QFrame#card, QFrame#panel {
    background: qlineargradient(x1:0, y1:0, x2:0.35, y2:1, stop:0 rgba(18, 36, 62, 0.92), stop:1 rgba(8, 18, 34, 0.92));
    border: 1px solid rgba(120, 90, 40, 0.72); border-radius: 10px;
}
QFrame#cardHi {
    background: qlineargradient(x1:0, y1:0, x2:0.4, y2:1, stop:0 rgba(200, 170, 110, 0.16), stop:1 rgba(10, 200, 185, 0.07));
    border: 1px solid rgba(200, 170, 110, 0.50); border-radius: 10px;
}
QFrame#comboCard {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 rgba(200, 170, 110, 0.14), stop:1 rgba(10, 200, 185, 0.08));
    border: 1px solid rgba(200, 170, 110, 0.48); border-radius: 10px;
}
QFrame#updateCard {
    background: rgba(200, 170, 110, 0.10); border: 1px solid rgba(200, 170, 110, 0.48); border-radius: 10px;
}
QFrame#champBanner { border-radius: 12px; background: #0a1b2e; }
QFrame#archCard { background: rgba(12, 26, 46, 0.85); border: 1px solid rgba(120, 90, 40, 0.55); border-radius: 8px; }
QFrame#archCard[weak="true"] { border: 1px solid rgba(232, 64, 87, 0.45); background: rgba(232, 64, 87, 0.06); }
QFrame#noteCard { background: rgba(12, 26, 46, 0.85); border: 1px solid rgba(120, 90, 40, 0.50); border-radius: 8px; }
QFrame#statTile { background: rgba(10, 20, 40, 0.75); border: 1px solid rgba(120, 90, 40, 0.55); border-radius: 6px; }
QLabel#sectionTitle { font-size: 15px; font-weight: 800; color: #e8d5a8; letter-spacing: 0.5px; }
QLabel#muted { color: #a09b8c; font-size: 13px; }
QLabel#dim { color: #6f6a5c; font-size: 12px; }
QFrame[row="true"] { background: transparent; border-radius: 6px; }
QFrame[row="true"]:hover { background: rgba(200, 170, 110, 0.10); }
QPushButton[role="primary"] {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #e0c27f, stop:0.5 #c8aa6e, stop:1 #8a6a2e);
    color: #0a1428; border: 1px solid #785a28; border-radius: 6px;
    padding: 9px 22px; font-weight: 800; font-size: 13.5px;
}
QPushButton[role="primary"]:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #f0d795, stop:0.5 #d9bd82, stop:1 #a07d3c);
}
QPushButton[role="primary"]:disabled { background: rgba(200, 170, 110, 0.12); color: #5f5847; border-color: rgba(120, 90, 40, 0.35); }
QPushButton[role="secondary"] {
    background: rgba(10, 20, 40, 0.85); color: #cdbe91; border: 1px solid rgba(200, 170, 110, 0.45); border-radius: 6px;
    padding: 9px 20px; font-size: 13.5px;
}
QPushButton[role="secondary"]:hover { background: rgba(200, 170, 110, 0.16); border-color: #c8aa6e; color: #f0e6d2; }
QPushButton[role="secondary"]:disabled { color: #5f5847; border-color: rgba(120, 90, 40, 0.28); }
QPushButton[role="ghost"] {
    background: rgba(200, 170, 110, 0.08); color: #cdbe91; border: 1px solid rgba(200, 170, 110, 0.30); border-radius: 14px;
    padding: 6px 14px; font-size: 12px;
}
QPushButton[role="ghost"]:hover { background: rgba(200, 170, 110, 0.16); color: #f0e6d2; border-color: rgba(200, 170, 110, 0.60); }
QPushButton[role="ghost"]:checked { background: rgba(200, 170, 110, 0.22); color: #f0e6d2; border: 1px solid #c8aa6e; font-weight: 700; }
QLineEdit {
    background: rgba(10, 20, 40, 0.9); border: 1px solid rgba(120, 90, 40, 0.7); border-radius: 6px;
    padding: 8px 14px; color: #f0e6d2; selection-background-color: rgba(200, 170, 110, 0.45);
}
QLineEdit:focus { border: 1px solid #c8aa6e; background: rgba(14, 28, 52, 0.95); }
QListWidget { background: transparent; border: none; outline: 0; }
QListWidget::item { border-radius: 6px; margin: 1px 0px; }
QListWidget::item:hover { background: rgba(200, 170, 110, 0.08); }
QListWidget::item:selected { background: rgba(200, 170, 110, 0.20); color: #f0e6d2; }
QScrollArea { background: transparent; border: none; }
QWidget#scrollBody { background: transparent; }
QScrollBar:vertical { background: transparent; width: 8px; margin: 2px; }
QScrollBar::handle:vertical { background: rgba(200, 170, 110, 0.28); border-radius: 4px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: rgba(200, 170, 110, 0.55); }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QCheckBox { spacing: 9px; color: #d9cfb8; }
QCheckBox::indicator { width: 17px; height: 17px; border-radius: 3px; border: 1px solid rgba(200, 170, 110, 0.55); background: rgba(10, 20, 40, 0.85); }
QCheckBox::indicator:hover { border-color: #c8aa6e; }
QCheckBox::indicator:checked { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #e0c27f, stop:1 #a07d3c); border-color: #785a28; }
QSpinBox, QDoubleSpinBox, QComboBox {
    background: rgba(10, 20, 40, 0.9); border: 1px solid rgba(120, 90, 40, 0.7); border-radius: 6px;
    padding: 5px 10px; color: #f0e6d2; min-width: 80px;
}
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {
    width: 16px; background: rgba(200, 170, 110, 0.10); border: none;
}
QFrame#styleCard { background: rgba(10, 20, 40, 0.55); border: 2px solid rgba(120, 90, 40, 0.45); border-radius: 10px; }
QFrame#styleCard[selected="true"] { border: 2px solid #c8aa6e; background: rgba(200, 170, 110, 0.10); }
QPushButton[role="chip"] {
    background: rgba(200, 170, 110, 0.08); color: #cdbe91; border: 1px solid rgba(200, 170, 110, 0.30); border-radius: 6px;
    padding: 5px 8px; font-size: 12px;
}
QPushButton[role="chip"]:hover { background: rgba(200, 170, 110, 0.16); color: #f0e6d2; }
QPushButton[role="chip"]:checked { background: rgba(200, 170, 110, 0.22); color: #f0e6d2; border: 1px solid #c8aa6e; font-weight: 700; }
QToolTip { background: #0a1428; color: #f0e6d2; border: 1px solid #785a28; padding: 5px 8px; }
"""


def main_qss() -> str:
    """当前界面主题的主样式（极光玻璃 / 海克斯金 LOL）。"""
    return QSS_LOL if theme.is_lol() else QSS


# ------------------------------------------------------------------ helpers
def _sep() -> QFrame:
    f = QFrame()
    f.setFixedHeight(1)
    f.setStyleSheet(theme.sep_css())
    return f


def _label(text: str = "", *, name: str | None = None, color: str | None = None,
           size: int | None = None, bold: bool = False, wrap: bool = False) -> QLabel:
    lab = QLabel(text)
    if name:
        lab.setObjectName(name)
    css = []
    if color:
        css.append(f"color:{color};")
    if size:
        css.append(f"font-size:{size}px;")
    if bold:
        css.append("font-weight:700;")
    if css:
        lab.setStyleSheet(theme.tint_str("".join(css)))
    lab.setWordWrap(wrap)
    return lab


def _eyebrow(text: str) -> QLabel:
    """页面标题上方的小字眉标（极光玻璃风格：大写英文 + 中文分组）。"""
    lab = _label(text, name="eyebrow")
    return lab


def _chip(text: str, color: str, bg: str) -> QLabel:
    lab = QLabel(text)
    lab.setStyleSheet(theme.tint_str(
        f"color:{color}; background:{bg}; border:1px solid {color};"
        "border-radius:8px; padding:1px 8px; font-size:11px; font-weight:600;"
    ))
    lab.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    return lab


def _sev_chip(severity: str) -> QLabel:
    txt, col, bg = SEV_STYLE.get(severity, (severity, C_MUTED, "rgba(255,255,255,0.06)"))
    return _chip(txt, col, bg)


def _row_widget(title: str, right: str = "", dot_color: str | None = None,
                right_color: str | None = None) -> QWidget:
    w = QWidget()
    w.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
    w.setStyleSheet(theme.tint_str("background: transparent;"))
    lay = QHBoxLayout(w)
    lay.setContentsMargins(12, 7, 12, 7)
    lay.setSpacing(8)
    if dot_color:
        d = QLabel("◆")
        d.setStyleSheet(theme.tint_str(f"color:{dot_color}; font-size:10px; background:transparent;"))
        d.setFixedWidth(12)
        lay.addWidget(d)
    t = QLabel(title)
    t.setStyleSheet(theme.tint_str(f"color:{C_TEXT}; font-size:13px; background:transparent;"))
    lay.addWidget(t, 1)
    if right:
        r = QLabel(right)
        r.setStyleSheet(theme.tint_str(f"color:{right_color or C_MUTED}; font-size:12px; background:transparent;"))
        lay.addWidget(r, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    return w


class ClickRow(QFrame):
    """可点击的统计行（hover 高亮，点击回调）。"""

    def __init__(self, on_click=None, parent=None):
        super().__init__(parent)
        self.setProperty("row", True)
        self._cb = on_click
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(12, 8, 12, 8)
        self.lay.setSpacing(8)

    def add(self, text: str, color: str = C_TEXT, width: int | None = None, bold: bool = False,
            stretch: int = 0, align_right: bool = False) -> QLabel:
        lab = QLabel(text)
        css = f"color:{color}; background:transparent; font-size:13px;"
        if bold:
            css += "font-weight:700;"
        lab.setStyleSheet(theme.tint_str(css))
        if width:
            lab.setFixedWidth(width)
        al = (Qt.AlignmentFlag.AlignRight if align_right else Qt.AlignmentFlag.AlignLeft) | Qt.AlignmentFlag.AlignVCenter
        self.lay.addWidget(lab, stretch, al)
        return lab

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._cb:
            self._cb()
        super().mouseReleaseEvent(event)


def _stat_line(name: str, value: str, color: str = C_TEXT) -> QWidget:
    w = QWidget()
    w.setStyleSheet(theme.tint_str("background: transparent;"))
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(8)
    n = QLabel(name)
    n.setStyleSheet(theme.tint_str(f"color:{C_MUTED}; font-size:12px; background:transparent;"))
    n.setFixedWidth(86)
    v = QLabel(value)
    v.setStyleSheet(theme.tint_str(f"color:{color}; font-size:12px; background:transparent;"))
    v.setWordWrap(True)
    lay.addWidget(n, 0, Qt.AlignmentFlag.AlignTop)
    lay.addWidget(v, 1)
    return w


def _nav_icon() -> QIcon:
    """侧栏导航用的小金菱形图标（不依赖字体符号）。"""
    pm = QPixmap(26, 26)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(theme.qc(C_GOLD))
    p.drawPolygon([QPointF(13, 3), QPointF(23, 13), QPointF(13, 23), QPointF(3, 13)])
    p.end()
    return QIcon(pm)


class StyleCard(QFrame):
    """设置页里可选中的风格预览卡（点击回调）。"""

    def __init__(self, style: str, on_click):
        super().__init__()
        self.setObjectName("styleCard")
        self._style = style
        self._on_click = on_click
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._on_click(self._style)
        super().mouseReleaseEvent(event)


def _clear_layout(lay) -> None:
    while lay.count():
        item = lay.takeAt(0)
        w = item.widget()
        if w is not None:
            w.deleteLater()
        elif item.layout() is not None:
            _clear_layout(item.layout())


def _meta_info() -> dict:
    try:
        return json.loads(find_data("meta.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def _augment_icon_label(aid: int, size: int = 92) -> QLabel:
    """海克斯的符文样式图标（官方 augment 图标，随 data/augment_icons 本地只读）。"""
    lab = QLabel()
    lab.setFixedSize(size, size)
    lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lab.setStyleSheet(theme.tint_str(f"background:#0A1C27; border:1px solid #1D3A4A; border-radius:{max(10, size // 6)}px;"))
    try:
        path = find_data("augment_icons", f"{int(aid)}.png")
        if path.exists():
            pm = QPixmap(str(path))
            if not pm.isNull():
                lab.setPixmap(pm.scaled(size - 16, size - 16, Qt.AspectRatioMode.KeepAspectRatio,
                                       Qt.TransformationMode.SmoothTransformation))
    except Exception:
        pass
    return lab


_SPLASH_PM: dict[str, QPixmap] = {}


def champion_splash_pixmap(alias: str) -> QPixmap:
    alias = str(alias or "")
    if not alias:
        return QPixmap()
    if alias in _SPLASH_PM:
        return _SPLASH_PM[alias]
    pm = QPixmap()
    try:
        p = find_data("champions_splash", f"{alias}.jpg")
        if p.exists():
            pm = QPixmap(str(p))
    except Exception:
        pm = QPixmap()
    _SPLASH_PM[alias] = pm
    return pm


class ChampionBanner(QFrame):
    """英雄流派页顶部横幅：英雄原画背景 + 渐变遮罩，文字叠在上面。"""

    def __init__(self, pm: QPixmap, parent=None):
        super().__init__(parent)
        self._pm = pm
        self.setObjectName("champBanner")
        self.setFixedHeight(172)
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(24, 20, 24, 18)
        self._lay.setSpacing(8)

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = self.rect()
        path = QPainterPath()
        path.addRoundedRect(r.x() + 0.5, r.y() + 0.5, r.width() - 1.0, r.height() - 1.0, 14, 14)
        p.setClipPath(path)
        if self._pm is not None and not self._pm.isNull():
            scaled = self._pm.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                     Qt.TransformationMode.SmoothTransformation)
            p.drawPixmap((self.width() - scaled.width()) // 2, (self.height() - scaled.height()) // 2, scaled)
            g = QLinearGradient(0, 0, self.width() * 0.92, 0)
            g.setColorAt(0.0, theme.qc(9, 13, 20, 242))
            g.setColorAt(0.48, theme.qc(9, 13, 20, 178))
            g.setColorAt(1.0, theme.qc(9, 13, 20, 36))
            p.fillRect(r, g)
            g2 = QLinearGradient(0, self.height() * 0.58, 0, self.height())
            g2.setColorAt(0.0, theme.qc(13, 18, 25, 0))
            g2.setColorAt(1.0, theme.qc(13, 18, 25, 210))
            p.fillRect(r, g2)
        else:
            g = QLinearGradient(0, 0, self.width(), self.height())
            g.setColorAt(0.0, theme.qc("#16405A"))
            g.setColorAt(1.0, theme.qc("#0B1C28"))
            p.fillRect(r, g)
        p.setClipping(False)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(theme.line_qc())
        p.drawRoundedRect(r.x() + 0.5, r.y() + 0.5, r.width() - 1.0, r.height() - 1.0, 14, 14)
        p.end()

    def add_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        self._lay.addLayout(row)
        return row

    def add_stretch(self) -> None:
        self._lay.addStretch(1)


# ------------------------------------------------------------------ pages
class HomePage(QWidget):
    def __init__(self, home: "HomeWindow"):
        super().__init__()
        self.home = home
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("scrollBody")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(32, 24, 32, 18)
        lay.setSpacing(12)

        lay.addWidget(_eyebrow("OVERVIEW · 总览"))
        lay.addWidget(_label("总览", name="pageTitle"))
        lay.addWidget(_label("海克斯大乱斗本地助手 · 只读官方本地接口与屏幕识别，不读内存、不注入、不改游戏文件", name="pageSub"))

        # 开箱自检 / 首次引导条（首次打开或自检发现问题时显示）
        self.ob_frame = QFrame()
        self.ob_frame.setObjectName("cardHi")
        ol = QHBoxLayout(self.ob_frame)
        ol.setContentsMargins(14, 9, 14, 9)
        ol.setSpacing(10)
        self.ob_dot = QLabel("●")
        self.ob_dot.setStyleSheet(theme.tint_str(f"color:{C_AMBER}; font-size:12px;"))
        self.ob_text = _label("", color="#E3F3F8", size=12, wrap=True)
        self.btn_guide = QPushButton("首次引导")
        self.btn_guide.setProperty("role", "ghost")
        self.btn_guide.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_guide.clicked.connect(lambda _=False: self.home.show_first_run())
        self.btn_recheck = QPushButton("重新自检")
        self.btn_recheck.setProperty("role", "ghost")
        self.btn_recheck.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_recheck.clicked.connect(lambda _=False: self.recheck_onboard())
        ol.addWidget(self.ob_dot)
        ol.addWidget(self.ob_text, 1)
        ol.addWidget(self.btn_guide)
        ol.addWidget(self.btn_recheck)
        lay.addWidget(self.ob_frame)
        # 新版提醒横幅（后台检查到 GitHub Releases 有更新时显示）
        self.up_frame = QFrame()
        self.up_frame.setObjectName("updateCard")
        ul = QHBoxLayout(self.up_frame)
        ul.setContentsMargins(14, 9, 14, 9)
        ul.setSpacing(10)
        self.up_badge = QLabel("↑")
        self.up_badge.setStyleSheet(theme.tint_str(f"color:{C_GOLD}; font-size:16px; font-weight:700;"))
        self.up_text = _label("", color=C_GOLD_HI, size=13, bold=True, wrap=True)
        self.btn_up_view = QPushButton("更新内容")
        self.btn_up_view.setProperty("role", "ghost")
        self.btn_up_view.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_up_view.clicked.connect(lambda _=False: self.home.show_update_notes())
        self.btn_up_now = QPushButton("立即更新")
        self.btn_up_now.setProperty("role", "primary")
        self.btn_up_now.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_up_now.clicked.connect(lambda _=False: self.home.update_now())
        self.btn_up_ignore = QPushButton("忽略此版本")
        self.btn_up_ignore.setProperty("role", "ghost")
        self.btn_up_ignore.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_up_ignore.clicked.connect(lambda _=False: self.home.ignore_update())
        ul.addWidget(self.up_badge)
        ul.addWidget(self.up_text, 1)
        ul.addWidget(self.btn_up_view)
        ul.addWidget(self.btn_up_now)
        ul.addWidget(self.btn_up_ignore)
        self.up_frame.hide()
        lay.addWidget(self.up_frame)
        self._checks: list[dict] = []
        self._checks_at = 0.0

        # 状态 + 启停
        row = QHBoxLayout()
        row.setSpacing(12)
        self.card_assist = self._status_card("助手状态", "●", C_DIM, "未启动")
        self.card_game = self._status_card("游戏状态", "●", C_DIM, "检测中…")
        row.addWidget(self.card_assist["frame"], 1)
        row.addWidget(self.card_game["frame"], 1)

        btn_col = QVBoxLayout()
        btn_col.setSpacing(8)
        self.btn_start = QPushButton("启动助手")
        self.btn_start.setProperty("role", "primary")
        self.btn_start.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_start.clicked.connect(self.home.start_assistant)
        self.btn_stop = QPushButton("停止助手")
        self.btn_stop.setProperty("role", "secondary")
        self.btn_stop.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_stop.clicked.connect(self.home.stop_assistant)
        btn_col.addWidget(self.btn_start)
        btn_col.addWidget(self.btn_stop)
        row.addLayout(btn_col)
        lay.addLayout(row)

        # 数据概览 + 使用说明
        row2 = QHBoxLayout()
        row2.setSpacing(12)
        card_info = QFrame()
        card_info.setObjectName("card")
        il = QVBoxLayout(card_info)
        il.setContentsMargins(18, 16, 18, 16)
        il.setSpacing(7)
        il.addWidget(_label("版本数据", name="sectionTitle"))
        store = home.store
        kb = home.kb
        counts = {k: 0 for k, _n, _c in RARITY}
        for a in store.augments.values():
            counts[a.rarity] = counts.get(a.rarity, 0) + 1
        meta = _meta_info()
        self.info_lines = [
            ("当前版本", f"v{APP_VERSION} · 开源仓库 github.com/{updater.REPO}（MIT）", C_MUTED),
            ("数据版本", f"AramMeta {store.patch or '—'}（Data Dragon {meta.get('ddv') or '—'}）", C_TEXT),
            ("海克斯", f"{len(store.augments)} 个 · 棱彩 {counts.get('kPrismatic', 0)} / 黄金 {counts.get('kGold', 0)}"
                     f" / 白银 {counts.get('kSilver', 0)}", C_TEXT),
            ("英雄", f"{len(store.champions)} 个（含流派详情与海克斯适配统计）", C_TEXT),
            ("知识库", f"{len(kb.issues)} 条无效/避坑/绝配提醒 · {len(kb.cores)} 个核心玩法（更新 {kb.updated or '—'}）", C_GOLD_HI),
            ("适配矩阵", (f"{len(store.augments)} 海克斯 × {len(store.champions)} 英雄（AramMeta augment-stats）"
                         if home.syn.available else "未下载 augment-stats.json（运行 fetch-data 后可用）"), C_TEXT),
            ("抓取时间", str(meta.get("fetched_at") or "—"), C_MUTED),
        ]
        for name, val, col in self.info_lines:
            il.addWidget(_stat_line(name, val, col))
        row2.addWidget(card_info, 1)

        card_tip = QFrame()
        card_tip.setObjectName("card")
        tl = QVBoxLayout(card_tip)
        tl.setContentsMargins(18, 16, 18, 16)
        tl.setSpacing(8)
        tl.addWidget(_label("怎么用", name="sectionTitle"))
        tips = [
            "① 选人阶段：打开游戏客户端，左侧出现可选英雄的组合推荐（英雄 + 海克斯套餐 + 核心两件）。",
            "② 三选一：三张卡牌上方显示评分徽章与 ★ 绝配 / 注意·无效 提醒，左侧列出本局英雄流派与出装。",
            "③ 阵亡/开商店：右侧显示下一件装备；敌方拿到强海克斯时顶部弹出预警。",
            "④ 本页面：海克斯图鉴可按稀有度查看最新海克斯；英雄流派页可选择英雄查看最好用的流派与装备搭配。",
        ]
        for t in tips:
            lab = _label(t, color="#C6DFE9", wrap=True)
            lab.setStyleSheet(theme.tint_str("color:#B4CFDC; font-size:12px;"))
            tl.addWidget(lab)
        tl.addStretch(1)
        row2.addWidget(card_tip, 1)
        lay.addLayout(row2)

        # 低档高配榜
        card_gems = QFrame()
        card_gems.setObjectName("card")
        gl = QVBoxLayout(card_gems)
        gl.setContentsMargins(16, 14, 16, 12)
        gl.setSpacing(6)
        head = QHBoxLayout()
        head.addWidget(_label("低档高配 · 黄金/白银里的隐藏强牌", name="sectionTitle"))
        head.addStretch(1)
        head.addWidget(_label("本命 lift ≥ +3% 且适应度 ≥ 90，按收益排序", name="dim"))
        gl.addLayout(head)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        gems = home.syn.gems(limit=8) if home.syn.available else []
        if not gems:
            gl.addWidget(_label("暂无适配数据（缺少 augment-stats.json，可运行 fetch-data 下载）。", name="muted"))
        for i, g in enumerate(gems):
            aug = store.augment(g["augment"])
            if aug is None:
                continue
            rar_col = RARITY_COLOR.get(aug.rarity, C_GOLD)
            wrap = QFrame()
            wrap.setObjectName("cardHi")
            wl = QVBoxLayout(wrap)
            wl.setContentsMargins(2, 2, 2, 2)
            row = ClickRow(lambda aid=aug.id: home.goto_augment(aid))
            row.add("◆", rar_col, width=14)
            row.add(aug.name, rar_col, width=136, bold=True)
            row.add(RARITY_NAME.get(aug.rarity, ""), C_DIM, width=34)
            row.add(g["name"], C_TEXT, bold=True)
            row.add(f"lift {fmt_pct(g['lift'])}", C_GREEN, bold=True)
            row.add(f"适应度 {g['fit']:.0f}", C_MUTED)
            row.add("›", C_DIM, width=10)
            wl.addWidget(row)
            grid.addWidget(wrap, i // 2, i % 2)
        gl.addLayout(grid)
        gl.addStretch(1)
        gl.addWidget(_label("低档高配 = 非棱彩海克斯中，本命 lift ≥ +3%、适应度 ≥ 90 的英雄×海克斯组合（样本 ≥ 800 局）。点击任意一行查看该海克斯的完整适配榜。",
                            name="dim", wrap=True))
        lay.addWidget(card_gems)
        lay.addStretch(1)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        self._league_t = 0.0
        self._league_v = False
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick_status)
        self._timer.start(2500)
        self.refresh_status()

    def _tick_status(self) -> None:
        try:
            if not self.isVisible():
                return
        except Exception:
            return
        self.refresh_status()

    def _status_card(self, title: str, dot: str, dot_col: str, text: str) -> dict:
        fr = QFrame()
        fr.setObjectName("card")
        v = QVBoxLayout(fr)
        v.setContentsMargins(16, 13, 16, 13)
        v.setSpacing(4)
        t = _label(title, color=C_MUTED, size=12)
        row = QHBoxLayout()
        row.setSpacing(8)
        d = QLabel(dot)
        d.setStyleSheet(theme.tint_str(f"color:{dot_col}; font-size:16px;"))
        s = _label(text, size=16, bold=True)
        row.addWidget(d)
        row.addWidget(s)
        row.addStretch(1)
        v.addWidget(t)
        v.addLayout(row)
        return {"frame": fr, "dot": d, "text": s}

    def refresh_status(self) -> None:
        h = self.home
        try:
            on = h.assistant_running()
        except Exception:
            on = False
        if on:
            self.card_assist["dot"].setStyleSheet(theme.tint_str(f"color:{C_GREEN}; font-size:16px;"))
            self.card_assist["text"].setText("运行中" if h._mutex_ok else "另一实例运行中")
            sub = "正在监测选人/对局" if h.cfg.get("overlay", {}).get("enabled", True) else "浮窗已关闭（仅后台监测）"
            self.card_assist["text"].setToolTip(sub)
        elif not h._mutex_ok:
            self.card_assist["dot"].setStyleSheet(theme.tint_str(f"color:{C_AMBER}; font-size:16px;"))
            self.card_assist["text"].setText("其他实例运行中")
        else:
            self.card_assist["dot"].setStyleSheet(theme.tint_str(f"color:{C_DIM}; font-size:16px;"))
            self.card_assist["text"].setText("未启动")
        now_t = time.time()
        if now_t - getattr(self, "_league_t", 0.0) >= 5.0:
            try:
                self._league_v = auto_mod.league_running()
            except Exception:
                self._league_v = False
            self._league_t = now_t
        league = bool(getattr(self, "_league_v", False))
        if league:
            self.card_game["dot"].setStyleSheet(theme.tint_str(f"color:{C_GREEN}; font-size:16px;"))
            self.card_game["text"].setText("英雄联盟运行中")
        else:
            self.card_game["dot"].setStyleSheet(theme.tint_str(f"color:{C_DIM}; font-size:16px;"))
            self.card_game["text"].setText("未检测到游戏")
        can_ctl = h._mutex_ok
        self.btn_start.setEnabled(can_ctl and not on)
        self.btn_stop.setEnabled(can_ctl and on)
        self._refresh_onboard()

    # ------------------------------------------------------------ onboarding
    def recheck_onboard(self) -> None:
        self.home._checks_cache = None
        self._checks_at = 0.0
        self.refresh_status()

    def _refresh_onboard(self) -> None:
        h = self.home
        self._checks = h.current_checks()
        checks = self._checks or []
        guided = bool((h.cfg.get("home") or {}).get("guided", False))
        has_problem = any(c.get("level") in ("error", "warn") for c in checks)
        if not guided or has_problem:
            self.ob_frame.show()
            err = any(c.get("level") == "error" for c in checks)
            self.ob_dot.setStyleSheet(theme.tint_str(
                f"color:{C_RED if err else (C_AMBER if has_problem else C_GREEN)}; font-size:12px;"))
            txt = preflight_mod.summary_line(checks)
            self.ob_text.setText(("首次使用 · 30 秒上手：" + txt) if not guided else ("开箱自检：" + txt))
            self.btn_guide.setText("首次引导" if not guided else "查看自检")
        else:
            self.ob_frame.hide()

    # ------------------------------------------------------------ update banner
    def show_update(self, res: dict) -> None:
        man = (res or {}).get("manifest") or {}
        latest = str((res or {}).get("latest") or man.get("version") or "")
        cur = str(APP_VERSION)
        txt = f"发现新版本 v{latest}（当前 v{cur}）"
        if res.get("forced"):
            txt = "必须更新 · " + txt
        pub = str(man.get("published_at") or "")
        if pub:
            txt += f" · {pub[:10]} 发布"
        mb = updater.size_mb(man)
        if mb:
            txt += f" · {mb}"
        self.up_text.setText(txt)
        self.btn_up_now.setEnabled(True)
        self.btn_up_view.setEnabled(True)
        self.btn_up_ignore.setEnabled(True)
        self.btn_up_ignore.setVisible(not bool(res.get("forced")))
        self.up_frame.show()

    def hide_update(self) -> None:
        self.up_frame.hide()

    def set_update_progress(self, done: int, total: int) -> None:
        mb_done = done / 1024 / 1024
        if total > 0:
            pct = min(100, int(done * 100 / total))
            self.up_text.setText(f"正在下载新版本… {mb_done:.1f} / {total / 1024 / 1024:.1f} MB（{pct}%）")
        else:
            self.up_text.setText(f"正在下载新版本… {mb_done:.1f} MB")


class AugmentsPage(QWidget):
    def __init__(self, home: "HomeWindow"):
        super().__init__()
        self.home = home
        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 26, 32, 22)
        lay.setSpacing(14)
        lay.addWidget(_eyebrow("CODEX · 海克斯图鉴"))
        lay.addWidget(_label("海克斯图鉴", name="pageTitle"))
        self.sub = _label("", name="pageSub")
        lay.addWidget(self.sub)

        # 属性标签筛选（多选 = 同时满足）：参考 AramMeta 分类 + 游戏内描述整理
        kb = self.home.kb
        self._tags: list[str] = []
        self.tag_btns: dict[str, QPushButton] = {}
        self.tag_bar = QFrame()
        self.tag_bar.setObjectName("panel")
        tbl = QVBoxLayout(self.tag_bar)
        tbl.setContentsMargins(12, 9, 12, 9)
        tbl.setSpacing(6)
        thead = QHBoxLayout()
        thead.setSpacing(8)
        thead.addWidget(_label("属性标签", color=C_GOLD, size=12, bold=True))
        self.tag_hint = _label("多选 = 同时满足（交集）", name="dim")
        thead.addWidget(self.tag_hint)
        thead.addStretch(1)
        self.tag_clear_btn = QPushButton("清空标签")
        self.tag_clear_btn.setProperty("role", "ghost")
        self.tag_clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tag_clear_btn.clicked.connect(lambda _=False: self.clear_tags())
        thead.addWidget(self.tag_clear_btn)
        tbl.addLayout(thead)
        defs = kb.tag_defs()
        if defs:
            grid = QGridLayout()
            grid.setHorizontalSpacing(6)
            grid.setVerticalSpacing(6)
            for i, td in enumerate(defs):
                b = QPushButton(td["name"])
                b.setProperty("role", "chip")
                b.setCheckable(True)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                if td.get("desc"):
                    b.setToolTip(td["desc"])
                b.clicked.connect(self._on_tag_clicked)
                self.tag_btns[td["key"]] = b
                grid.addWidget(b, i // 9, i % 9)
            for col in range(9):
                grid.setColumnStretch(col, 1)
            tbl.addLayout(grid)
        else:
            tbl.addWidget(_label("未找到 data/knowledge/tags.json（运行 scripts/build_tags.py 生成）", name="dim"))
        lay.addWidget(self.tag_bar)

        body = QHBoxLayout()
        body.setSpacing(14)
        left = QFrame()
        left.setObjectName("panel")
        left.setFixedWidth(340)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(12, 12, 12, 12)
        ll.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索海克斯名称 / 描述…")
        self.search.textChanged.connect(self.refresh_list)
        ll.addWidget(self.search)
        filt = QHBoxLayout()
        filt.setSpacing(6)
        self.filter_group = QButtonGroup(self)
        self.filter_group.setExclusive(True)
        self._rarity = ""
        for key, name, _c in [("", "全部", "")] + RARITY:
            b = QPushButton(name)
            b.setProperty("role", "ghost")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            if key == "":
                b.setChecked(True)
            b.clicked.connect(lambda _=False, k=key: self.set_filter(k))
            self.filter_group.addButton(b)
            filt.addWidget(b)
        ll.addLayout(filt)
        self.count = _label("", name="muted")
        ll.addWidget(self.count)
        self.list = QListWidget()
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.currentRowChanged.connect(self._on_row)
        ll.addWidget(self.list, 1)
        body.addWidget(left)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body.addWidget(self.scroll, 1)
        lay.addLayout(body, 1)
        self._host: QWidget | None = None
        self._rows: list[int] = []
        self.refresh_list()

    def set_filter(self, key: str) -> None:
        self._rarity = key
        self.refresh_list()

    # ---- 属性标签（多选取交集）
    def selected_tags(self) -> list[str]:
        return [k for k, b in self.tag_btns.items() if b.isChecked()]

    def _on_tag_clicked(self, *_a) -> None:
        self.refresh_list()

    def set_tags(self, keys) -> None:
        want = set(keys or ())
        for k, b in self.tag_btns.items():
            b.setChecked(k in want)
        self.refresh_list()

    def clear_tags(self) -> None:
        for b in self.tag_btns.values():
            b.setChecked(False)
        self.refresh_list()

    def refresh_list(self) -> None:
        store = self.home.store
        kb = self.home.kb
        q = self.search.text().strip().lower()
        tags = self.selected_tags()
        self._tags = tags
        if tags:
            self.tag_hint.setText("同时满足：" + " ∩ ".join(kb.tag_name(k) for k in tags))
        else:
            self.tag_hint.setText("多选 = 同时满足（交集）")
        augs = []
        for a in store.augments.values():
            if self._rarity and a.rarity != self._rarity:
                continue
            a_tags = kb.tags_for_augment(a.id)
            if tags and not set(tags).issubset(set(a_tags)):
                continue
            if q:
                tnames = " ".join(kb.tag_name(k) for k in a_tags).lower()
                if q not in a.name.lower() and q not in a.name_tw.lower() and q not in a.name_en.lower() \
                        and q not in a.desc.lower() and q not in tnames:
                    continue
            augs.append(a)
        augs.sort(key=lambda a: (-a.games, a.name))
        self._rows = [a.id for a in augs]
        self.list.blockSignals(True)
        self.list.clear()
        if not augs:
            it = QListWidgetItem("没有同时满足所选条件的结果，试试减少标签或点「清空标签」")
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            it.setSizeHint(QSize(0, 56))
            self.list.addItem(it)
        for a in augs:
            it = QListWidgetItem()
            it.setData(Qt.ItemDataRole.UserRole, a.id)
            it.setSizeHint(QSize(0, 46))
            tnames = "、".join(kb.tag_names_for_augment(a.id))
            if tnames:
                it.setToolTip("属性标签：" + tnames)
            col = RARITY_COLOR.get(a.rarity, C_MUTED)
            lift_col = C_GREEN if a.lift >= 0 else C_RED
            it_w = _row_widget(a.name, f"{fmt_pct(a.lift)} · {a.wr * 100:.0f}%", dot_color=col, right_color=lift_col)
            self.list.addItem(it)
            self.list.setItemWidget(it, it_w)
        self.list.blockSignals(False)
        total = len(store.augments)
        extra = ""
        if self._rarity:
            extra += f" · {RARITY_NAME.get(self._rarity, self._rarity)}"
        if tags:
            extra += f" · 标签×{len(tags)}"
        self.count.setText(f"显示 {len(augs)} / {total} 个海克斯{extra}（按热度排序）")
        self.sub.setText(f"收录 AramMeta {store.patch} 全部海克斯：名称、国服描述、全局胜率 / lift、知识库提醒与英雄适配榜；可按属性标签筛选")
        shown = getattr(self, "_shown_aug", None)
        if shown is not None and self._rows and shown not in self._rows:
            self.list.setCurrentRow(0)

    def _on_row(self, row: int) -> None:
        if 0 <= row < len(self._rows):
            self.show_augment(self._rows[row])

    def goto_augment(self, aid: int) -> None:
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self._rarity = ""
        for b in self.filter_group.buttons():
            b.setChecked(b.text() == "全部")
        for b in self.tag_btns.values():
            b.setChecked(False)
        self._tags = []
        self.refresh_list()
        if aid in self._rows:
            idx = self._rows.index(aid)
            self.list.setCurrentRow(idx)
            if self.list.currentRow() == idx and getattr(self, "_shown_aug", None) != aid:
                self.show_augment(aid)
        else:
            self.show_augment(aid)

    def show_augment(self, aid: int) -> None:
        store = self.home.store
        kb = self.home.kb
        syn = self.home.syn
        aug = store.augment(aid)
        if aug is None:
            return
        self._shown_aug = aid
        host = QWidget()
        host.setObjectName("scrollBody")
        v = QVBoxLayout(host)
        v.setContentsMargins(0, 0, 8, 12)
        v.setSpacing(12)

        # 标题：符文样式图标 + 名称 / 稀有度 / 英文名
        head = QHBoxLayout()
        head.setSpacing(14)
        head.addWidget(_augment_icon_label(aid, 94), 0, Qt.AlignmentFlag.AlignTop)
        tcol = QVBoxLayout()
        tcol.setSpacing(5)
        trow = QHBoxLayout()
        trow.setSpacing(10)
        title = QLabel(aug.name)
        rcol = RARITY_COLOR.get(aug.rarity, C_GOLD)
        title.setStyleSheet(theme.tint_str(f"color:{rcol}; font-size:26px; font-weight:700;"))
        trow.addWidget(title)
        trow.addWidget(_chip(RARITY_NAME.get(aug.rarity, rating.rarity_cn(aug.rarity)), rcol, "rgba(255,255,255,0.05)"))
        trow.addWidget(_chip("符文样式", C_MUTED, "rgba(255,255,255,0.04)"))
        trow.addStretch(1)
        tcol.addLayout(trow)
        en = aug.name_en + (f" · 台服：{aug.name_tw}" if aug.name_tw and aug.name_tw != aug.name else "")
        en_lab = _label(en, name="dim")
        tcol.addWidget(en_lab)
        tcol.addStretch(1)
        head.addLayout(tcol, 1)
        v.addLayout(head)
        aug_tag_keys = kb.tags_for_augment(aid)
        if aug_tag_keys:
            tr = QHBoxLayout()
            tr.setSpacing(6)
            tr.addWidget(_label("属性标签", color=C_MUTED, size=11))
            for key in aug_tag_keys:
                tr.addWidget(_chip(kb.tag_name(key), "#8FD0E8", "rgba(127,185,255,0.10)"))
            tr.addStretch(1)
            v.addLayout(tr)

        # 数据 chips
        chips = QHBoxLayout()
        chips.setSpacing(8)
        for lab, val, col in [
            ("全局胜率", f"{aug.wr * 100:.1f}%", C_TEXT),
            ("相对期望", fmt_pct(aug.lift), C_GREEN if aug.lift >= 0 else C_RED),
            ("选取率", f"{aug.pick * 100:.1f}%", C_TEXT),
            ("样本", f"{aug.games:,} 局", C_MUTED),
        ]:
            fr = QFrame()
            fr.setObjectName("cardHi")
            fl = QVBoxLayout(fr)
            fl.setContentsMargins(12, 8, 12, 8)
            fl.setSpacing(1)
            fl.addWidget(_label(lab, color=C_MUTED, size=11))
            fl.addWidget(_label(val, color=col, size=15, bold=True))
            chips.addWidget(fr)
        chips.addStretch(1)
        v.addLayout(chips)

        # 描述
        if aug.desc:
            card = QFrame()
            card.setObjectName("card")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(16, 14, 16, 14)
            cl.addWidget(_label("游戏内描述", name="sectionTitle", size=13))
            cl.addWidget(_label(aug.desc, color="#D4EAF1", wrap=True))
            v.addWidget(card)

        # 特殊联动（拿到就爽）：与哪些海克斯 1+1>2 + 一句话高燃提示
        links = combos_mod.combos_with(store, aid)
        if links:
            v.addWidget(_label("特殊联动（拿到就爽）", name="sectionTitle"))
            for c in links:
                card = QFrame()
                card.setObjectName("comboCard")
                cl = QVBoxLayout(card)
                cl.setContentsMargins(14, 12, 14, 12)
                cl.setSpacing(6)
                h = QHBoxLayout()
                h.setSpacing(8)
                h.addWidget(_label(f"★ {c.get('title')}", color=C_GOLD_HI, size=15, bold=True))
                pname = c.get("partner_name") or ""
                pid = c.get("partner_id")
                b = QPushButton(f"搭配：{pname}  ›")
                b.setProperty("role", "ghost")
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                if pid:
                    b.clicked.connect(lambda _=False, x=pid: self.home.goto_augment(x))
                h.addWidget(b)
                h.addWidget(_chip(str(c.get("short") or ""), C_AMBER, "rgba(255,195,122,0.10)"))
                h.addStretch(1)
                cl.addLayout(h)
                cl.addWidget(_label(str(c.get("hype") or ""), color=C_GOLD_HI, size=14, bold=True, wrap=True))
                cl.addWidget(_label(str(c.get("detail") or ""), color="#BFE2EB", size=12, wrap=True))
                v.addWidget(card)

        # 知识库提醒
        issues = kb.issues_for_augment(aid)
        if issues:
            v.addWidget(_label("知识库提醒（无效 / 避坑 / 绝配）", name="sectionTitle"))
            for it in issues:
                card = QFrame()
                card.setObjectName("noteCard")
                cl = QVBoxLayout(card)
                cl.setContentsMargins(14, 12, 14, 12)
                cl.setSpacing(5)
                h = QHBoxLayout()
                h.setSpacing(8)
                h.addWidget(_sev_chip(it.severity))
                h.addWidget(_label(it.title, bold=True, wrap=True), 1)
                cl.addLayout(h)
                if it.detail:
                    cl.addWidget(_label(it.detail, color="#B4CFDC", wrap=True, size=12))
                who = "通用机制" if it.is_global else "适用英雄：" + "、".join(it.champion_names)
                meta = f"{who} · 来源：{it.source or '社区整理'}" + (f"（{it.date}）" if it.date else "")
                cl.addWidget(_label(meta, name="dim", wrap=True))
                if it.champion_names and not it.is_global:
                    # 可点击跳到英雄流派
                    hb = QHBoxLayout()
                    for cname in it.champion_names[:6]:
                        cid = self.home.champ_id_by_name(cname)
                        if not cid:
                            continue
                        b = QPushButton(cname + "  ›")
                        b.setProperty("role", "ghost")
                        b.setCursor(Qt.CursorShape.PointingHandCursor)
                        b.clicked.connect(lambda _=False, c=cid: self.home.goto_champion(c))
                        hb.addWidget(b)
                    hb.addStretch(1)
                    cl.addLayout(hb)
                v.addWidget(card)

        # 核心玩法
        core = kb.core_by_augment(aid)
        if core is not None:
            v.addWidget(_label(f"核心玩法 · {core.title}", name="sectionTitle"))
            card = QFrame()
            card.setObjectName("card")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(16, 14, 16, 14)
            cl.setSpacing(7)
            if core.tagline:
                cl.addWidget(_label(core.tagline, color=C_GOLD_HI, bold=True))
            if core.summary:
                cl.addWidget(_label(core.summary, color="#B4CFDC", wrap=True, size=12))
            for e in core.champions:
                row = QFrame()
                row.setObjectName("noteCard")
                rl = QVBoxLayout(row)
                rl.setContentsMargins(12, 9, 12, 9)
                rl.setSpacing(4)
                hh = QHBoxLayout()
                hh.addWidget(_label(e.champion_name, color=C_GOLD_HI, size=14, bold=True))
                hh.addStretch(1)
                btn = QPushButton("查看英雄流派 ›")
                btn.setProperty("role", "ghost")
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                cid = e.champion
                btn.clicked.connect(lambda _=False, c=cid: self.home.goto_champion(c))
                hh.addWidget(btn)
                rl.addLayout(hh)
                if e.why:
                    rl.addWidget(_label("为什么强：" + e.why, color="#D4EAF1", wrap=True, size=12))
                if e.items:
                    rl.addWidget(_label("推荐出装：" + " → ".join(e.items), color=C_GOLD_HI, wrap=True, size=12))
                if e.followups:
                    rl.addWidget(_label("后续海克斯：" + " / ".join(e.followups), color="#9CC9DD", wrap=True, size=12))
                if e.tip:
                    rl.addWidget(_label("提示：" + e.tip, color="#9FB0C7", wrap=True, size=12))
                cl.addWidget(row)
            v.addWidget(card)

        # 适配英雄 Top
        if syn.available:
            v.addWidget(_label("适配英雄 Top（本英雄拿它的收益在所有英雄里的位置）", name="sectionTitle"))
            tops = syn.top_champions(aid, n=10, min_games=300)
            if tops:
                box = QFrame()
                box.setObjectName("card")
                bl = QVBoxLayout(box)
                bl.setContentsMargins(8, 8, 8, 8)
                bl.setSpacing(1)
                hdr = ClickRow()
                hdr.setCursor(Qt.CursorShape.ArrowCursor)
                hdr.add("英雄", C_DIM, width=96)
                hdr.add("本命 lift", C_DIM, width=84)
                hdr.add("适应度", C_DIM, width=66)
                hdr.add("胜率", C_DIM, width=64)
                hdr.add("选取率", C_DIM, width=64)
                hdr.add("样本", C_DIM, stretch=1)
                bl.addWidget(hdr)
                for r in tops:
                    heat = (r.get("fit") or 0) >= 90
                    row = ClickRow(lambda c=r["champion"]: self.home.goto_champion(c))
                    row.add(r["name"], C_GOLD_HI if heat else C_TEXT, width=96, bold=heat)
                    row.add(fmt_pct(r["lift"]), C_GREEN if r["lift"] >= 0 else C_RED, width=84, bold=True)
                    fit = r.get("fit")
                    row.add(f"{fit:.0f}" if fit is not None else "—", C_GREEN if heat else C_MUTED, width=66)
                    row.add(f"{r['wr'] * 100:.1f}%", C_TEXT, width=64)
                    row.add(f"{r['pick'] * 100:.0f}%", C_MUTED, width=64)
                    row.add(f"{r['g']:,} 局", C_MUTED, stretch=1)
                    bl.addWidget(row)
                bl.addWidget(_label("本命 lift = 该英雄拿这件海克斯的胜率 − 该英雄整体胜率；适应度 = 该英雄 lift 在拿过它的英雄里的百分位（0~99，样本<200 不计）。点击英雄查看流派。",
                                    name="dim", wrap=True))
                v.addWidget(box)
            else:
                v.addWidget(_label("样本不足，暂无适配英雄榜。", name="muted"))

        v.addStretch(1)
        if self._host is not None:
            self._host.deleteLater()
        self._host = host
        self.scroll.setWidget(host)
        self.scroll.verticalScrollBar().setValue(0)


class ChampionsPage(QWidget):
    def __init__(self, home: "HomeWindow"):
        super().__init__()
        self.home = home
        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 26, 32, 22)
        lay.setSpacing(14)
        lay.addWidget(_eyebrow("CHAMPIONS · 英雄流派"))
        lay.addWidget(_label("英雄流派与装备搭配", name="pageTitle"))
        lay.addWidget(_label("选择英雄 → 查看该英雄当前版本最好用的流派、核心装与成型顺序、各档最佳海克斯与避坑提醒",
                             name="pageSub"))

        # 筛选：游戏内定位（Data Dragon tags，可多选并集，双定位英雄两边都出现）+ 近战/远程
        self._roles: set[str] = set()
        self._range = ""
        bar = QFrame()
        bar.setObjectName("panel")
        bl = QVBoxLayout(bar)
        bl.setContentsMargins(12, 9, 12, 9)
        bl.setSpacing(6)

        row1 = QHBoxLayout()
        row1.setSpacing(6)
        row1.addWidget(_label("游戏定位", color=C_GOLD, size=12, bold=True))
        self.role_hint = _label("可多选 · 匹配任一定位（双定位英雄两边都会出现，如婕拉 法师/辅助）", name="dim")
        row1.addWidget(self.role_hint, 1)
        self.role_all_btn = QPushButton("全部")
        self.role_all_btn.setProperty("role", "chip")
        self.role_all_btn.setCheckable(True)
        self.role_all_btn.setChecked(True)
        self.role_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.role_all_btn.clicked.connect(self.clear_roles)
        row1.addWidget(self.role_all_btn)
        self.role_btns: dict[str, QPushButton] = {}
        for key, name in ROLE_FILTERS:
            b = QPushButton(name)
            b.setProperty("role", "chip")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(f"Data Dragon 定位：{name}；多重定位英雄在多个分类里都会出现")
            b.clicked.connect(lambda _=False, k=key: self._toggle_role(k))
            self.role_btns[key] = b
            row1.addWidget(b)
        bl.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(6)
        row2.addWidget(_label("攻击距离", color=C_GOLD, size=12, bold=True))
        self.range_hint = _label("按 Data Dragon 攻击距离划分（≤300 近战 / >300 远程）", name="dim")
        row2.addWidget(self.range_hint, 1)
        self.range_btns: dict[str, QPushButton] = {}
        for key, name in [("", "全部"), ("melee", "近战"), ("ranged", "远程")]:
            b = QPushButton(name)
            b.setProperty("role", "chip")
            b.setCheckable(True)
            b.setChecked(key == "")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self._set_range(k))
            self.range_btns[key] = b
            row2.addWidget(b)
        bl.addLayout(row2)
        lay.addWidget(bar)

        body = QHBoxLayout()
        body.setSpacing(14)
        left = QFrame()
        left.setObjectName("panel")
        left.setFixedWidth(300)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(12, 12, 12, 12)
        ll.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索英雄名 / 称号（如 卡莎、塔姆）…")
        self.search.textChanged.connect(self.refresh_list)
        ll.addWidget(self.search)
        self.count = _label("", name="muted")
        ll.addWidget(self.count)
        self.list = QListWidget()
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.currentRowChanged.connect(self._on_row)
        ll.addWidget(self.list, 1)
        body.addWidget(left)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body.addWidget(self.scroll, 1)
        lay.addLayout(body, 1)
        self._host: QWidget | None = None
        self._rows: list[int] = []
        self.refresh_list()

    # ---- 定位 / 攻击距离筛选
    def clear_roles(self, *_a) -> None:
        self._roles.clear()
        for b in self.role_btns.values():
            b.setChecked(False)
        self.role_all_btn.setChecked(True)
        self.refresh_list()

    def _toggle_role(self, key: str) -> None:
        b = self.role_btns.get(key)
        if b is None:
            return
        if b.isChecked():
            self._roles.add(key)
        else:
            self._roles.discard(key)
        self.role_all_btn.setChecked(not self._roles)
        self.refresh_list()

    def set_roles(self, keys) -> None:
        want = {str(k) for k in (keys or ()) if str(k) in self.role_btns}
        self._roles = want
        for k, b in self.role_btns.items():
            b.setChecked(k in want)
        self.role_all_btn.setChecked(not want)
        self.refresh_list()

    def _set_range(self, key: str) -> None:
        self._range = key if key in self.range_btns else ""
        for k, b in self.range_btns.items():
            b.setChecked(k == self._range)
        self.refresh_list()

    def set_range(self, key: str) -> None:
        self._set_range(key or "")

    def refresh_list(self) -> None:
        store = self.home.store
        q = self.search.text().strip().lower()
        roles = set(self._roles)
        rng = self._range
        if roles:
            self.role_hint.setText("匹配任一：" + " / ".join(ROLE_ZH[k] for k in ROLE_ORDER if k in roles))
        else:
            self.role_hint.setText("可多选 · 匹配任一定位（双定位英雄两边都会出现，如婕拉 法师/辅助）")
        champs = []
        for c in store.champions.values():
            if roles and not roles.intersection(c.tags):
                continue
            if rng == "melee" and not (0 < c.attack_range <= MELEE_MAX_RANGE):
                continue
            if rng == "ranged" and not (c.attack_range > MELEE_MAX_RANGE):
                continue
            if q:
                role_txt = " ".join(ROLE_ZH.get(t, t) for t in c.tags).lower()
                if q not in c.name.lower() and q not in c.title.lower() and q not in c.name_en.lower() \
                        and q not in c.alias.lower() and q not in role_txt:
                    continue
            champs.append(c)
        champs.sort(key=lambda c: c.name)
        self._rows = [c.id for c in champs]
        self.list.blockSignals(True)
        self.list.clear()
        if not champs:
            it = QListWidgetItem("没有符合条件的英雄，试试减少定位或点「全部」")
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            it.setSizeHint(QSize(0, 56))
            self.list.addItem(it)
        for c in champs:
            it = QListWidgetItem()
            it.setData(Qt.ItemDataRole.UserRole, c.id)
            it.setSizeHint(QSize(0, 44))
            wr_col = C_GREEN if c.base_wr >= 0.5 else C_MUTED
            rtxt = "/".join(ROLE_ZH[t] for t in ROLE_ORDER if t in c.tags) or "—"
            w = _row_widget(f"{c.name} · {rtxt}", f"{c.base_wr * 100:.1f}%", right_color=wr_col)
            self.list.addItem(it)
            self.list.setItemWidget(it, w)
        self.list.blockSignals(False)
        extra = ""
        if roles:
            extra += " · " + "/".join(ROLE_ZH[k] for k in ROLE_ORDER if k in roles)
        if rng:
            extra += " · " + ("近战" if rng == "melee" else "远程")
        self.count.setText(f"显示 {len(champs)} / {len(store.champions)} 个英雄{extra}（按名称）")
        shown = getattr(self, "_shown_cid", None)
        if shown is not None and self._rows and shown not in self._rows:
            self.list.setCurrentRow(0)

    def _on_row(self, row: int) -> None:
        if 0 <= row < len(self._rows):
            self.show_champion(self._rows[row])

    def goto_champion(self, cid: int) -> None:
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self._roles.clear()
        for b in self.role_btns.values():
            b.setChecked(False)
        self.role_all_btn.setChecked(True)
        self._range = ""
        for k, b in self.range_btns.items():
            b.setChecked(k == "")
        self.refresh_list()
        if cid in self._rows:
            idx = self._rows.index(cid)
            self.list.setCurrentRow(idx)
            if self.list.currentRow() == idx and getattr(self, "_shown_cid", None) != cid:
                self.show_champion(cid)

    def _section(self, v: QVBoxLayout, text: str, note: str = "") -> None:
        h = QHBoxLayout()
        h.addWidget(_label(text, name="sectionTitle"))
        if note:
            h.addWidget(_label(note, name="dim"))
        h.addStretch(1)
        v.addLayout(h)

    def show_champion(self, cid: int) -> None:
        store = self.home.store
        kb = self.home.kb
        syn = self.home.syn
        ch = store.champion(cid)
        if ch is None:
            return
        self._shown_cid = int(cid)
        host = QWidget()
        host.setObjectName("scrollBody")
        v = QVBoxLayout(host)
        v.setContentsMargins(0, 0, 8, 14)
        v.setSpacing(10)

        # 顶部横幅：英雄原画背景 + 渐变遮罩（让玩家一眼知道自己在看哪个英雄）
        banner = ChampionBanner(champion_splash_pixmap(ch.alias))
        r1 = banner.add_row()
        title = QLabel(ch.name)
        title.setStyleSheet(theme.tint_str(f"color:{C_GOLD_HI}; font-size:30px; font-weight:700; background:transparent;"))
        r1.addWidget(title)
        t_lab = _label(f"{ch.title} · {ch.alias}", color="#DCEFF5", size=13)
        t_lab.setStyleSheet(theme.tint_str("color:#DCEFF5; font-size:13px; background:transparent;"))
        r1.addWidget(t_lab)
        for t in ROLE_ORDER:
            if t in ch.tags:
                r1.addWidget(_chip(ROLE_ZH[t], C_CYAN, "rgba(111,230,214,0.14)"))
        if ch.attack_range:
            r1.addWidget(_chip("远程" if ch.attack_range > MELEE_MAX_RANGE else "近战",
                               "#CBE3EC", "rgba(255,255,255,0.08)"))
            r1.addWidget(_label(f"攻击距离 {ch.attack_range}",
                                color="#B4CFDC", size=12))
        r1.addStretch(1)
        r2 = banner.add_row()
        wr_col = C_GREEN if ch.base_wr >= 0.5 else C_RED
        r2.addWidget(_chip(f"基础胜率 {ch.base_wr * 100:.1f}%", wr_col, "rgba(255,255,255,0.08)"))
        r2.addWidget(_chip(f"样本 {ch.base_games:,} 局", "#CBE3EC", "rgba(255,255,255,0.08)"))
        r2.addWidget(_chip(f"数据 AramMeta {store.patch}", "#CBE3EC", "rgba(255,255,255,0.08)"))
        r2.addStretch(1)
        banner.add_stretch()
        v.addWidget(banner)

        # ---------------- 流派与装备
        self._section(v, "流派与装备搭配", "按选取率排序 · 核心装 → 成型顺序")
        archs = arch_mod.list_archetypes(store, cid, {"archetypes": {"max": 4, "min_group_games": 300}})
        if not archs:
            v.addWidget(_label("暂无该英雄的流派数据（AramMeta 未收录或样本不足）。", name="muted"))
        for a in archs:
            weak = a.lift < -0.02
            card = QFrame()
            card.setObjectName("archCard")
            card.setProperty("weak", "true" if weak else "false")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(16, 12, 16, 12)
            cl.setSpacing(5)
            h = QHBoxLayout()
            h.setSpacing(8)
            h.addWidget(_label(f"#{a.rank}", color=C_GOLD if not weak else "#D99B9B", size=16, bold=True))
            h.addWidget(_label(a.name, color=C_GOLD_HI if a.rank == 1 else C_TEXT, size=15, bold=True))
            tag_col = C_GOLD if a.tag == "主流" else (C_RED if weak else "#8FC9E6")
            h.addWidget(_chip(a.tag, tag_col, "rgba(255,255,255,0.04)"))
            h.addStretch(1)
            h.addWidget(_label(f"选取 {a.pick * 100:.0f}% · 胜率 {a.wr * 100:.1f}% · lift {fmt_pct(a.lift)} · {a.games:,} 局",
                                color=C_GREEN if not weak else C_RED, size=12))
            cl.addLayout(h)
            if a.core:
                core_row = QHBoxLayout()
                core_row.setSpacing(6)
                lbl = _label("核心装", color=C_GOLD, size=12, bold=True)
                lbl.setFixedWidth(56)
                core_row.addWidget(lbl)
                for it in a.core:
                    core_row.addWidget(_chip(it, C_GOLD_HI, "rgba(111,230,214,0.10)"))
                core_row.addStretch(1)
                cl.addLayout(core_row)
            seq = list(a.core) + list(a.continuation) + ([a.boots] if a.boots else [])
            if seq:
                order_row = QHBoxLayout()
                order_row.setSpacing(6)
                lbl2 = _label("成型顺序", color=C_MUTED, size=12)
                lbl2.setFixedWidth(56)
                order_row.addWidget(lbl2)
                lab = _label(" → ".join(seq), color="#CBE3EC", size=12, wrap=True)
                order_row.addWidget(lab, 1)
                cl.addLayout(order_row)
            v.addWidget(card)

        # ---------------- 核心玩法（知识库）
        cores = kb.cores_for_champion(cid)
        if cores:
            self._section(v, "核心玩法（围绕该海克斯出装与选技能）")
            for core, e in cores:
                card = QFrame()
                card.setObjectName("card")
                cl = QVBoxLayout(card)
                cl.setContentsMargins(16, 14, 16, 14)
                cl.setSpacing(6)
                h = QHBoxLayout()
                core_title = _label(f"★ {core.augment_name} · {core.title}", color=C_GREEN, size=15, bold=True)
                core_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
                h.addWidget(core_title, 1)
                b = QPushButton("查看海克斯 ›")
                b.setProperty("role", "ghost")
                b.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.clicked.connect(lambda _=False, aid=core.augment: self.home.goto_augment(aid))
                h.addWidget(b)
                cl.addLayout(h)
                if e.why:
                    cl.addWidget(_label("为什么强：" + e.why, color="#D4EAF1", wrap=True, size=12))
                if e.items:
                    cl.addWidget(_label("推荐出装：" + " → ".join(e.items), color=C_GOLD_HI, wrap=True, size=12))
                if e.followups:
                    cl.addWidget(_label("后续海克斯：" + " / ".join(e.followups), color="#9CC9DD", wrap=True, size=12))
                if e.tip:
                    cl.addWidget(_label("提示：" + e.tip, color="#9FB0C7", wrap=True, size=12))
                v.addWidget(card)

        # ---------------- 特殊联动（拿到就爽）
        try:
            combo_rows = [c for c in combos_mod.all_combos(store, ch.name)
                          if all(syn.can_roll(cid, x) is not False for x in c["ids"])]
        except Exception:
            combo_rows = []
        if combo_rows:
            self._section(v, "特殊联动（拿到就爽）", "两张凑齐 1+1>2 · 带一句话玩法提示")
            for c in combo_rows:
                card = QFrame()
                card.setObjectName("comboCard")
                cl = QVBoxLayout(card)
                cl.setContentsMargins(14, 11, 14, 11)
                cl.setSpacing(5)
                h = QHBoxLayout()
                h.setSpacing(8)
                h.addWidget(_label(f"★ {c.get('title')}", color=C_GOLD_HI, size=15, bold=True))
                h.addWidget(_label(" + ".join(c.get("names") or []), color="#C7E8F0", size=13))
                h.addWidget(_chip(str(c.get("short") or ""), C_AMBER, "rgba(255,195,122,0.10)"))
                if c.get("champ_hype"):
                    h.addWidget(_chip("本英雄专属", C_GREEN, "rgba(99,230,207,0.12)"))
                h.addStretch(1)
                cl.addLayout(h)
                cl.addWidget(_label(str(c.get("hype") or ""), color=C_GOLD_HI if c.get("champ_hype") else "#9FD4FF",
                                    size=14, bold=True, wrap=True))
                cl.addWidget(_label(str(c.get("detail") or ""), color="#BFE2EB", size=12, wrap=True))
                v.addWidget(card)

        # ---------------- 最佳海克斯（三档）
        if syn.available:
            self._section(v, "最佳海克斯（本命收益）", "lift = 拿它的胜率 − 该英雄基础胜率；适应度是本命收益在全体英雄中的百分位")
            for rar, rname, rcol in RARITY:
                rows = syn.top_for_champion(cid, rar, n=3, min_games=1000)
                if not rows:
                    continue
                box = QFrame()
                box.setObjectName("card")
                bl = QVBoxLayout(box)
                bl.setContentsMargins(12, 10, 12, 10)
                bl.setSpacing(2)
                hh = QHBoxLayout()
                hh.addWidget(_chip(rname, rcol, "rgba(255,255,255,0.04)"))
                hh.addStretch(1)
                bl.addLayout(hh)
                for r in rows:
                    note = kb.card_note(cid, r["id"])
                    row = ClickRow(lambda aid=r["id"]: self.home.goto_augment(aid))
                    row.add("★" if (r.get("fit") or 0) >= 90 else "·",
                            C_GREEN if (r.get("fit") or 0) >= 90 else C_DIM, width=14)
                    row.add(r["name"], C_GOLD_HI if (r.get("fit") or 0) >= 90 else C_TEXT, width=130, bold=True)
                    row.add(f"lift {fmt_pct(r['lift'])}", C_GREEN if r["lift"] >= 0 else C_RED, width=92, bold=True)
                    fit = r.get("fit")
                    row.add(f"适应度 {fit:.0f}" if fit is not None else "适应度 —",
                            C_GREEN if (fit or 0) >= 90 else C_MUTED, width=78)
                    row.add(f"胜率 {r['wr'] * 100:.1f}%", C_TEXT, width=92)
                    row.add(f"{r['g']:,} 局", C_MUTED, width=78)
                    if note:
                        sev = note.get("severity", "caution")
                        row.add({"invalid": "无效", "caution": "注意", "synergy": "绝配"}.get(sev, sev),
                                {"invalid": C_RED, "caution": C_AMBER, "synergy": C_GREEN}.get(sev, C_MUTED),
                                width=44, bold=True)
                    row.add("", stretch=1)
                    bl.addWidget(row)
                v.addWidget(box)

            # 低档高配
            outs = syn.outliers(cid, n=4)
            if outs:
                self._section(v, "低档高配（黄金/白银但特别适合本英雄）")
                box = QFrame()
                box.setObjectName("card")
                bl = QVBoxLayout(box)
                bl.setContentsMargins(12, 10, 12, 10)
                bl.setSpacing(2)
                for r in outs:
                    rcol = RARITY_COLOR.get(r["rarity"], C_GOLD)
                    row = ClickRow(lambda aid=r["id"]: self.home.goto_augment(aid))
                    row.add("◆", rcol, width=14)
                    row.add(r["name"], rcol, width=130, bold=True)
                    row.add(RARITY_NAME.get(r["rarity"], ""), C_MUTED, width=36)
                    row.add(f"lift {fmt_pct(r['lift'])}", C_GREEN, width=92, bold=True)
                    fit = r.get("fit")
                    row.add(f"适应度 {fit:.0f}" if fit is not None else "", C_GREEN, width=78)
                    row.add(f"胜率 {r['wr'] * 100:.1f}%", C_TEXT, width=92)
                    row.add(f"{r['g']:,} 局", C_MUTED, width=78)
                    row.add("★" if kb.core_for(cid, r["id"]) else "", C_GOLD_HI, width=16, bold=True)
                    row.add("", stretch=1)
                    bl.addWidget(row)
                v.addWidget(box)

        # ---------------- 避坑提醒
        issues = kb.issues_for_champion(cid)
        avoid = syn.avoid(cid, n=5) if syn.available else []
        self._section(v, "避坑与联动提醒", "英雄专属的无效/注意项会同步给三选一评分降权；★ 绝配为核心玩法联动")
        if not issues and not avoid:
            v.addWidget(_label("暂无该英雄专属的避坑条目；通用机制可到「海克斯图鉴」里看对应海克斯。", name="muted"))
        for it in issues:
            card = QFrame()
            card.setObjectName("noteCard")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(12, 9, 12, 9)
            cl.setSpacing(4)
            h = QHBoxLayout()
            h.setSpacing(8)
            h.addWidget(_sev_chip(it.severity))
            h.addWidget(_label(it.title, bold=True, wrap=True), 1)
            for aid in it.augments[:3]:
                ag = store.augment(aid)
                if ag is None:
                    continue
                b = QPushButton(ag.name + " ›")
                b.setProperty("role", "ghost")
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.clicked.connect(lambda _=False, a=aid: self.home.goto_augment(a))
                h.addWidget(b)
            cl.addLayout(h)
            if it.detail:
                cl.addWidget(_label(it.detail, color="#B4CFDC", wrap=True, size=12))
            cl.addWidget(_label(f"来源：{it.source or '社区整理'}" + (f"（{it.date}）" if it.date else ""), name="dim", wrap=True))
            v.addWidget(card)
        if avoid:
            box = QFrame()
            box.setObjectName("card")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(12, 10, 12, 10)
            bl.setSpacing(2)
            bl.addWidget(_label("数据上本命收益为负的海克斯（样本 ≥ 1500 局）", color=C_MUTED, size=12))
            for r in avoid:
                rcol = RARITY_COLOR.get(r["rarity"], C_MUTED)
                row = ClickRow(lambda aid=r["id"]: self.home.goto_augment(aid))
                row.add("▼", C_RED, width=14)
                row.add(r["name"], C_TEXT, width=130)
                row.add(RARITY_NAME.get(r["rarity"], ""), C_MUTED, width=36)
                row.add(f"lift {fmt_pct(r['lift'])}", C_RED, width=92, bold=True)
                row.add(f"胜率 {r['wr'] * 100:.1f}%", C_TEXT, width=92)
                row.add(f"{r['g']:,} 局", C_MUTED, width=78)
                row.add("", stretch=1)
                bl.addWidget(row)
            v.addWidget(box)

        v.addStretch(1)
        if self._host is not None:
            self._host.deleteLater()
        self._host = host
        self.scroll.setWidget(host)
        self.scroll.verticalScrollBar().setValue(0)


class LivePage(QWidget):
    """对局实时：本人实时血量/属性/技能 + 双方装备/等级/召唤师技能/KDA/阵亡（Live Client Data 只读）。

    数据能力（实测国服海克斯大乱斗 KIWI）：
    - 本人：当前/最大生命、法力、全部战斗属性、金币、技能等级、装备、召唤师技能；
    - 我方队友 / 敌方：英雄、定位、等级、装备、召唤师技能、KDA、补刀、阵亡与复活倒计时；
    - 非本人没有实时血蓝；符文在该模式接口为空 —— 界面会如实说明，不编造。
    """

    _polled = Signal(object, object)   # (snap, records) 后台轮询 → 界面线程

    def __init__(self, home: "HomeWindow"):
        super().__init__()
        self.home = home
        self._view = None
        self._snap = None
        self._host: QWidget | None = None
        self._last_snap = None
        self._last_records = None
        self._polled_once = False
        self._rendered_sig = None
        self._poll_thread: threading.Thread | None = None
        self._poll_stop = threading.Event()
        self._poll_wake = threading.Event()
        self._closed = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 26, 32, 22)
        lay.setSpacing(14)
        lay.addWidget(_eyebrow("LIVE · 对局实时"))
        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(_label("对局实时", name="pageTitle"))
        head.addStretch(1)
        self.updated = _label("", name="dim")
        head.addWidget(self.updated)
        self.btn_refresh = QPushButton("立即刷新")
        self.btn_refresh.setProperty("role", "ghost")
        self.btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_refresh.clicked.connect(lambda _=False: self.refresh_now(manual=True))
        head.addWidget(self.btn_refresh)
        lay.addLayout(head)
        self.sub = _label("官方 Live Client Data 本地只读接口 · 进入对局后自动显示", name="pageSub")
        lay.addWidget(self.sub)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        lay.addWidget(self.scroll, 1)
        self._show_empty()
        self._rendered_sig = ("empty", None)
        self._polled.connect(self._on_polled, Qt.ConnectionType.QueuedConnection)

    # ------------------------------------------------------------ data flow
    # 性能：HTTP 拉取放在后台线程（不卡界面）；界面线程只在数据真的变了才重建页面；
    # 切到本页先立刻显示缓存，再等后台结果——不会「点一下卡半秒」。
    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self.ensure_poller()
        self._poll_wake.set()
        if self._polled_once:
            self._render_latest(auto=False)

    def ensure_poller(self) -> None:
        if self._closed:
            return
        if self._poll_thread is not None and self._poll_thread.is_alive():
            return
        self._poll_stop.clear()
        self._poll_thread = threading.Thread(target=self._poll_loop, daemon=True, name="live-poller")
        self._poll_thread.start()

    def stop_poller(self) -> None:
        self._closed = True
        self._poll_stop.set()
        self._poll_wake.set()

    def _poll_loop(self) -> None:
        while not self._poll_stop.is_set():
            t0 = time.time()
            snap = None
            records = None
            try:
                snap = liveclient.fetch(timeout=0.9)
            except Exception:
                snap = None
            try:
                w = getattr(self.home, "worker", None)
                if w is not None:
                    recs = w.self_pick_records()
                    if recs:
                        records = recs
            except Exception:
                records = None
            if self._poll_stop.is_set():
                break
            try:
                self._polled.emit(snap, records)
            except Exception:
                pass
            self._poll_wake.wait(max(0.35, 1.5 - (time.time() - t0)))
            self._poll_wake.clear()

    def _on_polled(self, snap, records) -> None:
        self._last_snap = snap
        self._last_records = records
        self._polled_once = True
        if self._closed:
            return
        try:
            visible = self.isVisible()
        except Exception:
            visible = False
        if not visible:
            return
        self.updated.setText("自动刷新 " + time.strftime("%H:%M:%S"))
        self._render_latest(auto=True)

    def refresh_now(self, manual: bool = False) -> None:
        """非阻塞刷新：唤醒后台轮询；有缓存先显示缓存（测试/自检仍可直接调 show_snapshot）。"""
        self.ensure_poller()
        self._poll_wake.set()
        if manual:
            self.updated.setText("刷新中… " + time.strftime("%H:%M:%S"))
        if self._polled_once:
            self._render_latest(auto=False)

    def _render_latest(self, auto: bool = False) -> None:
        snap, records = self._last_snap, self._last_records
        if snap is None:
            # 无对局：只有当前不是空页时才重绘空页（避免每次轮询重建）
            if self._rendered_sig != ("empty", None):
                self._rendered_sig = ("empty", None)
                self._view = None
                self._show_empty()
            return
        self._render_snapshot(snap, records, force=False)

    def show_snapshot(self, snap, records=None) -> None:
        """同步展示给定快照（测试 / 离线渲染用）。"""
        self._last_snap = snap
        if records is not None:
            self._last_records = records
        self._polled_once = True
        self._render_snapshot(snap, records, force=True)

    def _render_snapshot(self, snap, records=None, force: bool = False) -> None:
        self._snap = snap
        if snap is None:
            if force or self._rendered_sig != ("empty", None):
                self._rendered_sig = ("empty", None)
                self._view = None
                self._show_empty()
            return
        if records is None:
            w = getattr(self.home, "worker", None)
            if w is not None:
                try:
                    recs = w.self_pick_records()
                    if recs:
                        records = recs
                except Exception:
                    records = None
        self._last_records = records
        self._view = gameinfo.build_live_view(self.home.store, snap, picked=records,
                                              cfg=getattr(self.home, "cfg", None))
        sig = self._view_sig(self._view)
        if not force and sig == self._rendered_sig:
            if getattr(self._view, "available", False):
                self.sub.setText(f"{self._view.mode} · {self._view.time_text} · 对局中 · 后台自动刷新（只读官方本地接口）")
            return
        self._rendered_sig = sig
        self._show_view(self._view)

    @staticmethod
    def _view_sig(view) -> tuple:
        """判断「界面需要重建」的轻量签名：忽略游戏时钟文本，只看会显示的数据。"""
        if not getattr(view, "available", False):
            return ("empty", getattr(view, "message", None))
        me = view.me
        parts: list = ["ok", round(view.gold), round(view.health, 1), round(view.max_health, 1),
                       round(view.resource), view.resource_label, view.mode,
                       tuple(view.stat_rows), tuple(view.events)]
        if me is not None:
            parts += [me.name, me.level, me.kda, me.cs, tuple(me.spells),
                      tuple((i.name, i.count) for i in me.items), tuple(view.abilities)]
        for p in list(view.allies) + list(view.enemies):
            parts.append((p.name, p.level, p.kda, p.cs, p.is_dead, round(p.respawn, 0), p.player_name,
                          tuple((i.name, i.count) for i in p.items), tuple(p.spells)))
        parts.append(tuple((a.get("id"), a.get("source")) for a in view.augments))
        parts.append(tuple(c.get("id") for c in view.combos))
        parts.append(tuple((x.get("name"), x.get("owned"), x.get("can_roll")) for x in view.champ_augments))
        parts.append(tuple((a.get("rank"), a.get("name")) for a in view.archetypes))
        plan = view.core_plan
        parts.append(bool(plan))
        if plan:
            parts.append(tuple((n.get("name"), n.get("can_roll"), n.get("special")) for n in plan.get("next") or []))
            parts.append(plan.get("title"))
        return tuple(parts)

    def _set_body(self, host: QWidget) -> None:
        sb = self.scroll.verticalScrollBar()
        pos = sb.value() if self._host is not None else 0
        if self._host is not None:
            self._host.deleteLater()
        self._host = host
        self.scroll.setWidget(host)
        if pos:
            sb.setValue(pos)

    # ------------------------------------------------------------ empty state
    def _show_empty(self, message: str | None = None) -> None:
        self._view = None
        self.sub.setText("官方 Live Client Data 本地只读接口 · 进入对局后自动显示（不读内存、不注入、不改游戏文件）")
        host = QWidget()
        host.setObjectName("scrollBody")
        v = QVBoxLayout(host)
        v.setContentsMargins(0, 4, 8, 12)
        v.setSpacing(12)

        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(20, 18, 20, 18)
        cl.setSpacing(8)
        cl.addWidget(_label("未检测到进行中的对局", color=C_TEXT, size=18, bold=True))
        cl.addWidget(_label(message or "进入海克斯大乱斗对局后，此页每 1.5 秒自动刷新；也可以先点右上角「立即刷新」。",
                             name="muted", wrap=True))
        cl.addWidget(_sep())
        rows = [
            ("可以获取 · 本人",
             "实时生命 / 法力、攻击力 / 法强 / 护甲 / 魔抗 / 攻速 / 技能急速 / 暴击 / 移速、金币、技能与技能等级、装备、KDA、召唤师技能",
             C_GREEN),
            ("可以获取 · 我方队友 与 敌方",
             "英雄、定位、等级、装备、召唤师技能、KDA / 补刀、是否阵亡与复活倒计时（实测双方 10 人都有，对应记分板公开信息）",
             C_GREEN),
            ("获取不到 · 非本人血条 / 蓝条",
             "官方本地接口只提供 activePlayer 的实时战斗属性，队友和敌方没有当前血量 / 法力；符文在该模式下实测为空。"
             "本工具不读内存、不截屏猜血条",
             C_AMBER),
            ("部分可获取 · 本人已选海克斯（推断）",
             "官方接口不返回已选海克斯，聊天也没有选取广播。开启助手后，本工具在三选一界面用「卡面 OCR + 鼠标点击位置」"
             "推断你点了哪张卡（来源标为「三选一点击」），并据此给出核心玩法、后续优先海克斯与出装方向；"
             "敌方海克斯目前没有可靠来源，无法获取。",
             C_AMBER),
        ]
        for title, desc, col in rows:
            r = QFrame()
            r.setObjectName("noteCard")
            rl = QVBoxLayout(r)
            rl.setContentsMargins(14, 12, 14, 12)
            rl.setSpacing(4)
            rl.addWidget(_label(title, color=col, size=13, bold=True))
            rl.addWidget(_label(desc, color="#B4CFDC", wrap=True, size=12))
            cl.addWidget(r)
        cl.addWidget(_label("数据来源：https://127.0.0.1:2999/liveclientdata/allgamedata"
                            "（英雄联盟对局客户端自带的本地只读 HTTP 接口，仅在对局进行中可访问）",
                            name="dim", wrap=True))
        v.addWidget(card)
        v.addStretch(1)
        self._set_body(host)

    # ------------------------------------------------------------ live state
    def _show_view(self, view) -> None:
        self._view = view
        if not view.available:
            self._show_empty(view.message)
            return
        self.sub.setText(f"{view.mode} · {view.time_text} · 对局中 · 每 1.5 秒自动刷新（只读官方本地接口）")
        host = QWidget()
        host.setObjectName("scrollBody")
        v = QVBoxLayout(host)
        v.setContentsMargins(0, 4, 8, 12)
        v.setSpacing(12)
        me = view.me

        # ---------------- 本人卡片
        self_card = QFrame()
        self_card.setObjectName("card")
        sl = QVBoxLayout(self_card)
        sl.setContentsMargins(18, 16, 18, 16)
        sl.setSpacing(10)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(_label("我", color=C_MUTED, size=12))
        name_txt = me.name if me is not None else "未识别到本人玩家"
        top.addWidget(_label(name_txt, color=C_GOLD_HI, size=19, bold=True))
        if me is not None:
            for r in me.roles:
                top.addWidget(_chip(r, C_CYAN, "rgba(111,230,214,0.08)"))
            top.addWidget(_chip(f"Lv.{me.level}", C_TEXT, "rgba(255,255,255,0.05)"))
            top.addWidget(_chip(f"KDA {me.kda}", C_TEXT, "rgba(255,255,255,0.05)"))
            top.addWidget(_chip(f"补刀 {me.cs}", C_MUTED, "rgba(255,255,255,0.04)"))
        top.addStretch(1)
        top.addWidget(_label(f"金币 {view.gold:.0f}", color=C_GOLD_HI, size=13, bold=True))
        sl.addLayout(top)

        cols = QHBoxLayout()
        cols.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(8)
        if view.max_health > 0:
            hp_pct = view.health_pct
            hp_col = C_RED if hp_pct <= 0.25 else (C_AMBER if hp_pct <= 0.55 else "#3ECFB8")
            left.addLayout(self._bar_row("生命", hp_pct, hp_col,
                                         f"{view.health:.0f} / {view.max_health:.0f}（{hp_pct * 100:.0f}%）"))
        else:
            left.addWidget(_label("实时生命：接口未返回", name="muted"))
        if view.max_resource > 0 and view.resource_label:
            left.addLayout(self._bar_row(view.resource_label, view.resource_pct, "#68B8FF",
                                         f"{view.resource:.0f} / {view.max_resource:.0f}"))
        if me is not None and me.items:
            items = "  ·  ".join(f"{i.name}×{i.count}" if i.count > 1 else i.name for i in me.items)
            left.addWidget(_label("装备：" + items, color=C_GOLD_HI, wrap=True, size=12))
        else:
            left.addWidget(_label("装备：无", color=C_MUTED, size=12))
        if me is not None and me.spells:
            left.addWidget(_label("召唤师技能：" + " / ".join(me.spells), color="#B4CFDC", size=12))
        if view.abilities:
            ab_txt = "   ".join(f"{slot} {name}" + (f" Lv.{lv}" if lv >= 0 else "")
                                for slot, name, lv in view.abilities)
            left.addWidget(_label("技能：" + ab_txt, color="#B4CFDC", wrap=True, size=12))
        cols.addLayout(left, 5)

        if view.stat_rows:
            grid = QGridLayout()
            grid.setHorizontalSpacing(8)
            grid.setVerticalSpacing(8)
            for i, (k, val) in enumerate(view.stat_rows):
                tile = QFrame()
                tile.setObjectName("statTile")
                tl = QVBoxLayout(tile)
                tl.setContentsMargins(10, 6, 10, 6)
                tl.setSpacing(1)
                tl.addWidget(_label(k, color=C_MUTED, size=11))
                tl.addWidget(_label(val, color=C_TEXT, size=14, bold=True))
                grid.addWidget(tile, i // 4, i % 4)
            for c in range(4):
                grid.setColumnStretch(c, 1)
            cols.addLayout(grid, 6)
        sl.addLayout(cols)
        v.addWidget(self_card)

        # ---------------- 海克斯：本人已选 + 核心玩法 / 后续推荐
        v.addWidget(self._picks_card(view))
        # ---------------- 本英雄可刷海克斯 + 强势流派
        v.addWidget(self._champ_pool_card(view))

        # ---------------- 对局动态
        if view.events:
            ev_card = QFrame()
            ev_card.setObjectName("card")
            el = QVBoxLayout(ev_card)
            el.setContentsMargins(16, 12, 16, 12)
            el.setSpacing(4)
            el.addWidget(_label("对局动态", name="sectionTitle", size=13))
            for t, txt in view.events[:6]:
                row = QHBoxLayout()
                row.setSpacing(8)
                row.addWidget(_label(t, color=C_DIM, size=12))
                lab = _label(txt, color="#CBE3EC", size=12)
                lab.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
                row.addWidget(lab, 1)
                el.addLayout(row)
            v.addWidget(ev_card)

        # ---------------- 双方阵容
        teams = QHBoxLayout()
        teams.setSpacing(12)
        teams.addWidget(self._team_col("我方", view.allies, C_GREEN,
                                       "本人实时属性见上方；队友无实时血条（官方接口只给本人）"), 1)
        teams.addWidget(self._team_col("敌方", view.enemies, C_RED,
                                       "装备 / 等级 / 技能 / 阵亡为公开面板信息，无实时血条"), 1)
        v.addLayout(teams)
        v.addStretch(1)
        self._set_body(host)

    def _picks_card(self, view) -> QFrame:
        """本人已选海克斯 + 核心玩法 / 特殊联动（后续优先、出装方向、要点与高燃提示）。"""
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(_label("本局海克斯 · 已选与核心玩法", name="sectionTitle", size=16))
        head.addStretch(1)
        head.addWidget(_label("来源如实标注 · 只读", name="dim"))
        lay.addLayout(head)

        augs = list(view.augments or [])
        if not augs:
            lay.addWidget(_label("尚未记录到本人已选海克斯。", color=C_MUTED, size=13))
            lay.addWidget(_label(
                "助手运行中时，在三选一界面用鼠标左键点卡即可记录（来源标「三选一点击」）；"
                "键盘选卡或没开助手时不会记录，以游戏内为准。",
                name="muted", wrap=True))
        else:
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addWidget(_label("已选（识别错了？点卡片上的「移除」）：", color=C_MUTED, size=13))
            for a in augs:
                col = RARITY_COLOR.get(a.get("rarity") or "", C_TEXT)
                aid = int(a.get("id") or 0)
                btn = QPushButton(f"{a['name']} · {a.get('source_label') or '未知'} · 移除")
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setToolTip("识别错了？点一下把它从「已选」里移除（只影响本工具的搭配建议）")
                btn.setStyleSheet(theme.tint_str(
                    f"QPushButton {{ color:{col}; background:rgba(255,255,255,0.05); border:1px solid {col};"
                    " border-radius:8px; padding:3px 9px; font-size:11px; font-weight:600; }"
                    "QPushButton:hover { background:rgba(255,138,128,0.20); color:#FFE4DF; border-color:#FF9A90; }"
                ))
                btn.clicked.connect(lambda _=False, x=aid: self.home.remove_pick(x))
                row.addWidget(btn)
            row.addStretch(1)
            lay.addLayout(row)

        # 已凑齐的特殊联动：最显眼的金橙高亮 + 一句话高燃提示
        for c in list(view.combos or []):
            box = QFrame()
            box.setObjectName("comboCard")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(14, 12, 14, 12)
            bl.setSpacing(5)
            hr = QHBoxLayout()
            hr.setSpacing(8)
            hr.addWidget(_label(f"★ {c.get('hype') or c.get('title')}", color=C_GOLD_HI, size=17, bold=True, wrap=True), 1)
            hr.addWidget(_chip(str(c.get("title") or "特殊联动"), C_AMBER, "rgba(255,195,122,0.14)"))
            bl.addLayout(hr)
            bl.addWidget(_label(f"{' + '.join(c.get('names') or [])} → {c.get('detail') or ''}",
                                color="#D5EDF3", size=12, wrap=True))
            lay.addWidget(box)

        plan = view.core_plan
        if plan:
            box = QFrame()
            box.setObjectName("noteCard")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(14, 12, 14, 12)
            bl.setSpacing(8)
            special_only = bool(plan.get("special_only"))
            title_txt = str(plan.get("title") or plan.get("augment") or "")
            t = QHBoxLayout()
            t.setSpacing(8)
            if special_only:
                show_title = title_txt.replace("特殊联动 · ", "")
                t.addWidget(_label(f"特殊联动：{show_title}", color=C_AMBER, size=15, bold=True))
            else:
                t.addWidget(_label(f"核心玩法：{title_txt}", color=C_GREEN, size=15, bold=True))
            if plan.get("augment"):
                t.addWidget(_chip(f"已选 {plan['augment']}", C_GREEN if not special_only else C_AMBER,
                                  "rgba(99,230,207,0.10)" if not special_only else "rgba(255,195,122,0.10)"))
            if plan.get("generic") and not special_only:
                t.addWidget(_chip("本英雄无专属条目 · 通用建议", C_AMBER, "rgba(255,195,122,0.10)"))
            t.addStretch(1)
            bl.addLayout(t)
            if special_only and plan.get("why"):
                bl.addWidget(_label(str(plan["why"]), color=C_GOLD_HI, size=15, bold=True, wrap=True))
            elif plan.get("tagline"):
                bl.addWidget(_label(str(plan["tagline"]), color="#E4F4F9", size=12, wrap=True))
            if not special_only and plan.get("why"):
                bl.addWidget(_label("为什么适合你：" + str(plan["why"]), color="#CFE7EF", size=12, wrap=True))
            elif not special_only and plan.get("summary"):
                bl.addWidget(_label(str(plan["summary"]), color="#CFE7EF", size=12, wrap=True))

            nxt = plan.get("next") or []
            if nxt:
                bl.addWidget(_label("后续优先（拿到就选 / 后续三选一优先找）：", color=C_MUTED, size=13))
                for x in nxt:
                    col = RARITY_COLOR.get(x.get("rarity") or "", C_TEXT)
                    if x.get("can_roll"):
                        pool_txt = "本英雄池可刷"
                    elif x.get("can_roll") is None:
                        pool_txt = "池子未确认"
                    else:
                        pool_txt = "当前池子不在列表"
                    lift = x.get("lift")
                    if x.get("special"):
                        nr = QHBoxLayout()
                        nr.setSpacing(8)
                        nr.addWidget(_label(f"★ {x['name']}", color=col, size=14, bold=True))
                        nr.addWidget(_chip(RARITY_NAME.get(x.get("rarity"), ""), col, "rgba(255,255,255,0.04)"))
                        nr.addWidget(_chip(f"特殊联动 · {x.get('combo_title') or ''}", C_AMBER, "rgba(255,195,122,0.12)"))
                        nr.addWidget(_label(pool_txt, name="dim"))
                        nr.addStretch(1)
                        bl.addLayout(nr)
                        bl.addWidget(_label(f"{x.get('combo_hype') or ''}  {x.get('combo_detail') or ''}",
                                            color="#C3E3EC", size=12, wrap=True))
                    else:
                        nr = QHBoxLayout()
                        nr.setSpacing(8)
                        txt = (f"{x['name']}（{RARITY_NAME.get(x.get('rarity'), '')} · {pool_txt}"
                               + (f" · {fmt_pct(lift)}" if lift is not None else "") + "）")
                        nr.addWidget(_chip(txt, col, "rgba(255,255,255,0.04)"))
                        if x.get("why"):
                            nr.addWidget(_label(str(x["why"]), name="dim"))
                        nr.addStretch(1)
                        bl.addLayout(nr)
            else:
                bl.addWidget(_label("后续优先：暂无核心搭档条目（可参考下方本英雄适配榜）", name="muted", wrap=True))

            if plan.get("items"):
                ir = QHBoxLayout()
                ir.setSpacing(8)
                ir.addWidget(_label("出装方向：", color=C_MUTED, size=13))
                for it in plan["items"]:
                    ir.addWidget(_chip(str(it), C_GOLD_HI, "rgba(111,230,214,0.08)"))
                ir.addStretch(1)
                bl.addLayout(ir)

            more = plan.get("more") or []
            if more:
                mr = QHBoxLayout()
                mr.setSpacing(8)
                mr.addWidget(_label("其他高适配：", color=C_MUTED, size=13))
                for x in more:
                    col = RARITY_COLOR.get(x.get("rarity") or "", C_TEXT)
                    mr.addWidget(_chip(f"{x['name']}（{RARITY_NAME.get(x.get('rarity'), '')} "
                                       f"{fmt_pct(x.get('lift') or 0.0)}）", col, "rgba(255,255,255,0.04)"))
                mr.addStretch(1)
                bl.addLayout(mr)

            if plan.get("tip"):
                bl.addWidget(_label("要点：" + str(plan["tip"]), color="#C3F5EE", size=12, wrap=True))
            lay.addWidget(box)
        elif augs:
            lay.addWidget(_label("已选海克斯暂无核心玩法条目；继续选择时可参考下方「本英雄可刷海克斯」。",
                                 name="muted", wrap=True))
        return card

    def _champ_pool_card(self, view) -> QFrame:
        """当前英雄能刷到 / 高适配的海克斯 + 强势流派（出装玩法）。"""
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(9)
        me = view.me
        cname = me.name if me is not None else "当前英雄"
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(_label(f"{cname} · 可刷海克斯 & 强势流派", name="sectionTitle", size=16))
        head.addStretch(1)
        head.addWidget(_label("本轮英雄专属", name="dim"))
        lay.addLayout(head)

        rows = list(view.champ_augments or [])
        if rows:
            lay.addWidget(_label("按本英雄胜率提升（lift）排序；标「本英雄可刷」的才是该英雄刷得到的。",
                                 name="muted", wrap=True))
            for x in rows:
                row = QHBoxLayout()
                row.setSpacing(8)
                col = RARITY_COLOR.get(x.get("rarity") or "", C_TEXT)
                name_lab = _label(f"{x['name']}", color=col, size=13, bold=True)
                name_lab.setMinimumWidth(150)
                row.addWidget(name_lab)
                row.addWidget(_chip(RARITY_NAME.get(x.get("rarity"), ""), col, "rgba(255,255,255,0.04)"))
                lift = float(x.get("lift") or 0.0)
                row.addWidget(_label(f"提升 {fmt_pct(lift)}", color=C_GREEN if lift >= 0 else C_RED,
                                     size=12, bold=True))
                if x.get("fit") is not None:
                    row.addWidget(_label(f"适配度 {x['fit']:.0f}", color="#BDD6E1", size=12))
                row.addWidget(_label(f"{int(x.get('g') or 0)} 局", name="dim"))
                if x.get("owned"):
                    row.addWidget(_chip("已选", C_GOLD_HI, "rgba(111,230,214,0.12)"))
                elif x.get("can_roll"):
                    row.addWidget(_chip("本英雄可刷", C_GREEN, "rgba(99,230,207,0.10)"))
                elif x.get("can_roll") is None:
                    row.addWidget(_label("池子未确认", name="dim"))
                row.addStretch(1)
                lay.addLayout(row)
        else:
            lay.addWidget(_label("暂无该英雄的海克斯适配样本（AramMeta 数据未覆盖）。", name="muted", wrap=True))

        lay.addSpacing(2)
        lay.addWidget(_sep())
        lay.addWidget(_label("强势流派（出装 / 玩法）", color=C_GOLD, size=14, bold=True))
        archs = list(view.archetypes or [])
        if archs:
            for a in archs:
                box = QFrame()
                box.setObjectName("noteCard")
                bl = QVBoxLayout(box)
                bl.setContentsMargins(12, 10, 12, 10)
                bl.setSpacing(4)
                h = QHBoxLayout()
                h.setSpacing(8)
                h.addWidget(_label(f"#{a['rank']} {a['name']}", color=C_TEXT, size=14, bold=True))
                if a.get("tag"):
                    h.addWidget(_chip(str(a["tag"]), C_GREEN if a.get("strong") else C_AMBER,
                                      "rgba(255,255,255,0.04)"))
                h.addWidget(_label(f"选取 {float(a.get('pick') or 0) * 100:.0f}% · 胜率 "
                                   f"{float(a.get('wr') or 0) * 100:.1f}% · {fmt_pct(float(a.get('lift') or 0.0))}",
                                   color=C_MUTED, size=12))
                h.addStretch(1)
                bl.addLayout(h)
                line = ""
                if a.get("core"):
                    line = "核心：" + " + ".join(a["core"])
                if a.get("next"):
                    line += ("   →   后续：" if line else "后续：") + " → ".join(a["next"])
                if line:
                    bl.addWidget(_label(line, color="#CFE7EF", size=12, wrap=True))
                lay.addWidget(box)
        else:
            lay.addWidget(_label("暂无该英雄的流派样本（英雄详情 itemClusters 为空）。", name="muted", wrap=True))
        return card

    def _bar_row(self, name: str, pct: float, color: str, text: str) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        lab = _label(name, color=C_MUTED, size=12)
        lab.setFixedWidth(40)
        row.addWidget(lab)
        bar = QProgressBar()
        bar.setRange(0, 1000)
        bar.setValue(int(max(0.0, min(1.0, pct)) * 1000))
        bar.setTextVisible(False)
        bar.setFixedHeight(12)
        bar.setStyleSheet(theme.tint_str(
            "QProgressBar { background:#0C1F2B; border:1px solid #1D3A4A; border-radius:6px; }"
            f"QProgressBar::chunk {{ background:{color}; border-radius:5px; }}"
        ))
        row.addWidget(bar, 1)
        val = _label(text, color=C_TEXT, size=12)
        val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        val.setMinimumWidth(130)
        row.addWidget(val)
        return row

    def _team_col(self, title: str, players, color: str, note: str) -> QWidget:
        col = QWidget()
        col.setStyleSheet(theme.tint_str("background: transparent;"))
        cl = QVBoxLayout(col)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(8)
        h = QHBoxLayout()
        h.setSpacing(8)
        h.addWidget(_label(f"{title} · {len(players)} 人", color=color, size=15, bold=True))
        h.addStretch(1)
        cl.addLayout(h)
        cl.addWidget(_label(note, name="dim", wrap=True))
        for p in players:
            cl.addWidget(self._player_card(p))
        if not players:
            cl.addWidget(_label("等待对局数据…", name="muted"))
        cl.addStretch(1)
        return col

    def _player_card(self, p) -> QFrame:
        card = QFrame()
        card.setObjectName("cardHi" if p.is_local else "card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(12, 9, 12, 9)
        lay.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(6)
        if p.is_local:
            top.addWidget(_chip("我", C_GOLD_HI, "rgba(111,230,214,0.14)"))
        top.addWidget(_label(p.name, color=C_GOLD_HI if p.is_local else C_TEXT, size=15, bold=True))
        if p.roles:
            top.addWidget(_label("/".join(p.roles), color=C_MUTED, size=11))
        top.addWidget(_label(f"Lv.{p.level}", color=C_TEXT, size=12))
        top.addStretch(1)
        if p.is_dead:
            top.addWidget(_chip(f"阵亡 · 复活 {max(0.0, p.respawn):.0f}s", C_RED, "rgba(255,138,128,0.14)"))
        top.addWidget(_label(f"KDA {p.kda}", color=C_TEXT, size=12, bold=True))
        lay.addLayout(top)
        if p.player_name:
            sub = _label(f"玩家：{p.player_name}    补刀 {p.cs}", name="dim")
            sub.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            lay.addWidget(sub)
        if p.items:
            items = "  ·  ".join(f"{i.name}×{i.count}" if i.count > 1 else i.name for i in p.items)
            lay.addWidget(_label("装备：" + items, color=C_GOLD_HI, wrap=True, size=12))
        else:
            lay.addWidget(_label("装备：无", color=C_MUTED, size=12))
        if p.spells:
            lay.addWidget(_label("召唤师技能：" + " / ".join(p.spells), color="#B4CFDC", size=12))
        return card


def render_style_pixmap(store: DataStore, style: str, out_w: int = 276, out_h: int = 266) -> QPixmap:
    """用浮窗真实的流派面板绘制逻辑离屏渲染一张预览图（裁剪面板区域并缩放）。"""
    Wc, Hc = 2000.0, 460.0
    state = arch_mod.overlay_state(store, 223, {"archetypes": {"style": style, "max": 3}})
    helper = OverlayWindow({})
    img = QPixmap(int(Wc), int(Hc))
    img.fill(theme.qc("#0C1E2B"))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    g = QLinearGradient(0, 0, 0, Hc)
    g.setColorAt(0.0, theme.qc("#123040"))
    g.setColorAt(1.0, theme.qc("#0B1320"))
    p.fillRect(0, 0, int(Wc), int(Hc), g)
    if state:
        helper._paint_archetypes(p, Wc, Hc, state)
    p.end()
    crop = img.copy(0, 12, 412, 396)
    return crop.scaled(out_w, out_h, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)


def theme_preview_pixmap(tid: str, out_w: int = 300, out_h: int = 112) -> QPixmap:
    """设置页「界面风格」卡的离屏小预览（壁纸 + 侧栏 + 卡片 + 主按钮）。"""
    spec = theme.PREVIEW.get(theme.normalize(tid), theme.PREVIEW[theme.AURORA])
    W, H = 300, 112
    img = QPixmap(W, H)
    img.fill(QColor(0, 0, 0, 0))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    clip = QPainterPath()
    clip.addRoundedRect(0.5, 0.5, W - 1.0, H - 1.0, 12.0, 12.0)
    p.setClipPath(clip)
    p.setPen(Qt.PenStyle.NoPen)
    g = QLinearGradient(0, 0, W, H)
    g.setColorAt(0.0, QColor(spec["bg"][0]))
    g.setColorAt(0.55, QColor(spec["bg"][1]))
    g.setColorAt(1.0, QColor(spec["bg"][2]))
    p.fillRect(0, 0, W, H, g)
    for i, (fx, fy) in enumerate(((0.12, 0.1), (0.92, 0.95))):
        col = spec["glow"][i]
        rg = QRadialGradient(QPointF(W * fx, H * fy), max(W, H) * 0.75)
        edge = QColor(*col)
        edge.setAlpha(0)
        rg.setColorAt(0.0, QColor(*col))
        rg.setColorAt(1.0, edge)
        p.fillRect(0, 0, W, H, rg)
    # 侧栏
    p.fillRect(0, 0, 58, H, QColor(*spec["sidebar"]))
    p.setBrush(QColor(spec["accent"]))
    p.drawRoundedRect(12, 14, 10, 10, 3, 3)
    for i in range(3):
        p.setBrush(QColor(spec["accent"]) if i == 0 else QColor(255, 255, 255, 36))
        p.drawRoundedRect(10, 36 + i * 16, 30 if i == 0 else 24, 7, 3, 3)
    # 标题占位
    p.setBrush(QColor(spec["text"]))
    p.drawRoundedRect(74, 16, 86, 9, 4, 4)
    p.setBrush(QColor(spec["muted"]))
    p.drawRoundedRect(74, 30, 140, 5, 3, 3)
    # 两张卡片
    rad = theme.pick(9.0, 5.0)
    for i in range(2):
        cx = 74 + i * 112
        p.setBrush(QColor(*spec["card"]))
        p.setPen(QPen(QColor(*spec["card_border"]), 1.0))
        p.drawRoundedRect(QRectF(cx, 44, 102, 34), rad, rad)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(spec["accent_hi"]))
        p.drawRoundedRect(int(cx + 8), 51, 34, 5, 3, 3)
        p.setBrush(QColor(spec["muted"]))
        p.drawRoundedRect(int(cx + 8), 61, 74, 4, 2, 2)
        p.drawRoundedRect(int(cx + 8), 69, 56, 4, 2, 2)
    # 主按钮 + 次要按钮
    bg = QLinearGradient(74, 86, 148, 102)
    bg.setColorAt(0.0, QColor(spec["btn"][0]))
    bg.setColorAt(1.0, QColor(spec["btn"][1]))
    p.setBrush(bg)
    p.drawRoundedRect(74, 86, 68, 18, rad, rad)
    p.setBrush(QColor(255, 255, 255, 26))
    p.setPen(QPen(QColor(*spec["card_border"]), 1.0))
    p.drawRoundedRect(150, 86, 46, 18, rad, rad)
    p.setClipping(False)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(0.5, 0.5, W - 1.0, H - 1.0, 12.0, 12.0)
    p.end()
    if (out_w, out_h) != (W, H):
        img = img.scaled(out_w, out_h, Qt.AspectRatioMode.KeepAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    return img


class SettingsPage(QWidget):
    def __init__(self, home: "HomeWindow"):
        super().__init__()
        self.home = home
        outer = QVBoxLayout(self)
        outer.setContentsMargins(32, 26, 32, 22)
        outer.setSpacing(14)
        outer.addWidget(_eyebrow("SETTINGS · 设置"))
        outer.addWidget(_label("设置", name="pageTitle"))
        outer.addWidget(_label("修改后点击「保存设置」写入 config.json 并对正在运行的助手立即生效", name="pageSub"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("scrollBody")
        v = QVBoxLayout(body)
        v.setContentsMargins(0, 0, 8, 16)
        v.setSpacing(12)

        # ---- 界面风格（皮肤）
        v.addWidget(_label("界面风格", name="sectionTitle"))
        v.addWidget(_label("整套界面（主页 / 侧边栏 / 浮窗）的配色皮肤。点击卡片立即切换并保存，浮窗与侧栏同步换色：",
                           name="muted"))
        theme_row = QHBoxLayout()
        theme_row.setSpacing(12)
        self.theme_cards: dict[str, QFrame] = {}
        for tid, tname, tdesc in theme.THEMES:
            tcard = StyleCard(tid, lambda tid_: self._pick_theme(tid_))
            tcl = QVBoxLayout(tcard)
            tcl.setContentsMargins(12, 12, 12, 12)
            tcl.setSpacing(6)
            tprev = QLabel()
            tprev.setAlignment(Qt.AlignmentFlag.AlignCenter)
            tprev.setPixmap(theme_preview_pixmap(tid, 300, 112))
            tcl.addWidget(tprev)
            tcl.addWidget(_label(tname, color=C_GOLD_HI, size=14, bold=True))
            tcl.addWidget(_label(tdesc, name="muted", wrap=True))
            theme_row.addWidget(tcard, 1)
            self.theme_cards[tid] = tcard
        v.addLayout(theme_row)

        # ---- 流派面板风格
        v.addWidget(_label("三选一浮窗 · 流派面板风格", name="sectionTitle"))
        v.addWidget(_label("左侧流派面板的皮肤（三选一卡面出现时显示）。点击卡片切换，上方为真实渲染预览：", name="muted"))
        cards_row = QHBoxLayout()
        cards_row.setSpacing(12)
        self.style_cards: dict[str, QFrame] = {}
        self._style_buttons: dict[str, QPushButton] = {}
        style_meta = [
            ("hextech", "A · 海克斯切角", "深青切角卡片 + 双层青线 + 菱形排名徽章"),
            ("glass", "B · 极光琉璃", "独立玻璃卡 + 极光渐变描边 + 奖牌 + 数据胶囊"),
            ("hud", "C · 斜切 HUD", "无大底板斜切条 + 大号编号，最轻量"),
        ]
        for style, name, desc in style_meta:
            card = StyleCard(style, lambda s: self._pick_style(s))
            cl = QVBoxLayout(card)
            cl.setContentsMargins(12, 12, 12, 12)
            cl.setSpacing(8)
            prev = QLabel()
            prev.setAlignment(Qt.AlignmentFlag.AlignCenter)
            prev.setPixmap(render_style_pixmap(home.store, style, 276, 266))
            prev.setStyleSheet(theme.tint_str("background: transparent;"))
            cl.addWidget(prev)
            cl.addWidget(_label(name, color=C_GOLD_HI, size=14, bold=True))
            cl.addWidget(_label(desc, name="muted", wrap=True))
            cards_row.addWidget(card, 1)
            self.style_cards[style] = card
        v.addLayout(cards_row)

        # ---- 提醒与评分
        v.addWidget(_label("提醒与评分", name="sectionTitle"))
        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 12, 16, 12)
        cl.setSpacing(9)
        self.cb_notes = QCheckBox("三选一卡面显示提醒条（★ 绝配 / 注意 · 无效）")
        self.cb_penalty = QCheckBox("无效/注意海克斯评分降权（避免把对本英雄无效的海克斯推荐成 #1）")
        self.cb_overlay = QCheckBox("启用屏幕浮窗提示（关闭后助手仍在后台监测并写日志）")
        self.cb_sidebar = QCheckBox("对局内显示可折叠「流派侧边栏」（推荐出装 + 海克斯 + 一句话爽点）")
        self.cb_sidebar.setToolTip("贴在游戏右侧的小竖条：点开看本局英雄的流派出装/推荐海克斯/爽点，点「收起」折叠；展开状态会记住")
        self.cb_celebration = QCheckBox("对局内神卡高光时刻（落章动画 / 粒子 / 本局高光）")
        self.cb_celebration.setToolTip("拿到真正超出预期的本命神卡（适配 + 收益双高）时，卡位落章 + 标题 + 粒子，并在侧边栏累计本局高光；普通卡不出，不挡鼠标、最长约 1.6 秒")
        self.cb_celebration_sound = QCheckBox("神卡提示音（内置合成短音效，可单独关闭）")
        self.cb_celebration_sound.setToolTip("命定神卡三音上行 / 封神时刻五音收束，约 0.4 秒；仅在本机播放，不需要联网或音频素材")
        self.cb_autostart = QCheckBox("打开主页面时自动启动助手（下次启动生效）")
        for cb in (self.cb_notes, self.cb_penalty, self.cb_overlay, self.cb_sidebar,
                   self.cb_celebration, self.cb_celebration_sound, self.cb_autostart):
            cl.addWidget(cb)
        cl.addWidget(_sep())
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        self.sp_toast = QSpinBox()
        self.sp_toast.setRange(3, 30)
        self.sp_toast.setSuffix(" 秒")
        self.sp_toast.setToolTip("敌方拿到强海克斯时顶部预警的显示时长")
        self.sp_arch = QSpinBox()
        self.sp_arch.setRange(1, 5)
        self.sp_arch.setSuffix(" 个")
        self.sp_arch.setToolTip("流派面板最多列出几个流派（按选取率）")
        self.sp_reroll = QDoubleSpinBox()
        self.sp_reroll.setRange(-5.0, 5.0)
        self.sp_reroll.setSingleStep(0.5)
        self.sp_reroll.setDecimals(1)
        self.sp_reroll.setSuffix(" %")
        self.sp_reroll.setToolTip("三张里最好的一张也低于该评分时建议重随")
        labels = [
            ("敌方预警显示时长", self.sp_toast),
            ("流派面板最多显示", self.sp_arch),
            ("重随建议阈值", self.sp_reroll),
        ]
        for i, (txt, w) in enumerate(labels):
            grid.addWidget(_label(txt, color="#C6DFE9", size=12), i, 0)
            grid.addWidget(w, i, 1, Qt.AlignmentFlag.AlignLeft)
        grid.setColumnStretch(2, 1)
        cl.addLayout(grid)
        v.addWidget(card)

        btns = QHBoxLayout()
        self.btn_save = QPushButton("保存设置")
        self.btn_save.setProperty("role", "primary")
        self.btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save.clicked.connect(self.apply_settings)
        self.btn_reload = QPushButton("撤销修改")
        self.btn_reload.setProperty("role", "secondary")
        self.btn_reload.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reload.clicked.connect(self.load_values)
        self.save_hint = _label("", name="muted")
        btns.addWidget(self.btn_save)
        btns.addWidget(self.btn_reload)
        btns.addWidget(self.save_hint, 1)
        v.addLayout(btns)

        # ---- 数据
        v.addWidget(_label("数据与更新", name="sectionTitle"))
        card2 = QFrame()
        card2.setObjectName("card")
        cl2 = QVBoxLayout(card2)
        cl2.setContentsMargins(16, 12, 16, 12)
        cl2.setSpacing(8)
        self.data_info = _label("", name="muted", wrap=True)
        cl2.addWidget(self.data_info)
        row = QHBoxLayout()
        self.btn_update = QPushButton("联网更新数据")
        self.btn_update.setProperty("role", "secondary")
        self.btn_update.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_update.clicked.connect(self.update_data)
        row.addWidget(self.btn_update)
        self.btn_guide = QPushButton("开箱自检 / 首次使用引导")
        self.btn_guide.setProperty("role", "secondary")
        self.btn_guide.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_guide.setToolTip("检查内置数据/OCR/助手/浮窗，并查看三步上手说明（其他玩家拿到 exe 直接可用）")
        self.btn_guide.clicked.connect(lambda _=False: self.home.show_first_run())
        row.addWidget(self.btn_guide)
        self.update_log = _label("", name="muted", wrap=True)
        row.addWidget(self.update_log, 1)
        cl2.addLayout(row)
        cl2.addWidget(_label("数据来源：AramMeta（arammeta.com）公开聚合统计；知识库由社区攻略与实测整理，随版本可能变化，仅供参考。",
                             name="dim", wrap=True))
        v.addWidget(card2)

        # ---- 关于与更新
        v.addWidget(_label("关于与更新", name="sectionTitle"))
        card3 = QFrame()
        card3.setObjectName("card")
        cl3 = QVBoxLayout(card3)
        cl3.setContentsMargins(16, 12, 16, 12)
        cl3.setSpacing(8)
        self.ver_info = _label("", name="muted", wrap=True)
        cl3.addWidget(self.ver_info)
        row3 = QHBoxLayout()
        row3.setSpacing(10)
        self.btn_check_update = QPushButton("检查更新")
        self.btn_check_update.setProperty("role", "secondary")
        self.btn_check_update.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_check_update.clicked.connect(lambda _=False: self.home.start_update_check(manual=True))
        row3.addWidget(self.btn_check_update)
        self.btn_release_page = QPushButton("打开发布页")
        self.btn_release_page.setProperty("role", "ghost")
        self.btn_release_page.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_release_page.clicked.connect(lambda _=False: QDesktopServices.openUrl(QUrl(updater.RELEASES_URL)))
        row3.addWidget(self.btn_release_page)
        self.cb_update_auto = QCheckBox("启动时自动检查更新（24 小时至多一次，后台静默）")
        row3.addWidget(self.cb_update_auto, 1)
        cl3.addLayout(row3)
        self.ver_log = _label("", name="dim", wrap=True)
        cl3.addWidget(self.ver_log)
        v.addWidget(card3)
        v.addStretch(1)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        self._cur_style = "hextech"
        self._cur_theme = theme.current()
        self.load_values()

    def _mark_theme(self, tid: str) -> None:
        self._cur_theme = tid
        for t, card in self.theme_cards.items():
            card.setProperty("selected", "true" if t == tid else "false")
            card.style().unpolish(card)
            card.style().polish(card)

    def _pick_theme(self, tid: str) -> None:
        """点击界面风格卡：先落盘当前表单，再切换皮肤并重建界面（立即生效）。"""
        tid = theme.normalize(tid)
        if tid == theme.current() and theme.normalize((self.home.cfg.get("ui") or {}).get("theme")) == tid:
            self._mark_theme(tid)
            return
        try:
            self.apply_settings()
        except Exception:
            pass
        self.home.apply_theme(tid, persist=True)

    def _pick_style(self, style: str) -> None:
        self._cur_style = style
        for s, card in self.style_cards.items():
            card.setProperty("selected", "true" if s == style else "false")
            card.style().unpolish(card)
            card.style().polish(card)

    def load_values(self) -> None:
        cfg = self.home.cfg
        arch = cfg.setdefault("archetypes", {})
        ov = cfg.setdefault("overlay", {})
        kn = cfg.setdefault("knowledge", {})
        th = cfg.setdefault("thresholds", {})
        hm = cfg.setdefault("home", {})
        up = cfg.setdefault("update", {})
        style = str(arch.get("style") or "hextech")
        self._pick_style(style if style in self.style_cards else "hextech")
        self._mark_theme(theme.normalize((cfg.get("ui") or {}).get("theme")))
        self.cb_notes.setChecked(bool(kn.get("card_notes", True)))
        self.cb_penalty.setChecked(bool(kn.get("penalize_invalid", True)))
        self.cb_overlay.setChecked(bool(ov.get("enabled", True)))
        self.cb_sidebar.setChecked(bool(ov.get("sidebar", True)))
        cel = cfg.setdefault("celebration", {})
        self.cb_celebration.setChecked(bool(cel.get("enabled", True)))
        self.cb_celebration_sound.setChecked(bool(cel.get("sound", True)))
        self.cb_autostart.setChecked(bool(hm.get("auto_start", True)))
        self.cb_update_auto.setChecked(bool(up.get("enabled", True)) and bool(up.get("check_on_start", True)))
        self._refresh_version_info()
        self.sp_toast.setValue(int(ov.get("toast_seconds", 7)))
        self.sp_arch.setValue(int(arch.get("max", 3)))
        try:
            self.sp_reroll.setValue(float(th.get("reroll_if_best_below", -0.01)) * 100.0)
        except Exception:
            self.sp_reroll.setValue(-1.0)
        self.save_hint.setText("")
        self._refresh_data_info()

    def _refresh_data_info(self) -> None:
        store = self.home.store
        meta = _meta_info()
        self.data_info.setText(
            f"当前数据：AramMeta {store.patch or '—'} · 海克斯 {len(store.augments)} 个 · 英雄 {len(store.champions)} 个 · "
            f"知识库 {len(self.home.kb.issues)} 条提醒 / {len(self.home.kb.cores)} 个核心玩法 · "
            f"上次抓取 {meta.get('fetched_at') or '—'}"
        )

    def _refresh_version_info(self) -> None:
        self.ver_info.setText(f"当前版本 v{APP_VERSION} · MIT 开源 · 仓库 github.com/{updater.REPO}")
        st = updater.load_state()
        last = st.get("last_check")
        res = st.get("last_result") if isinstance(st.get("last_result"), dict) else None
        if not last:
            self.ver_log.setText("尚未检查更新（打开主页面后会自动后台检查一次，不拖慢界面）")
            return
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(float(last)))
        if res and res.get("available") and updater.is_newer(str(res.get("latest") or ""), APP_VERSION):
            txt = f"上次检查：{when} · 发现新版本 v{res.get('latest')}"
        else:
            txt = f"上次检查：{when} · 已是最新"
        self.ver_log.setText(txt)

    def apply_settings(self) -> None:
        cfg = self.home.cfg
        arch = cfg.setdefault("archetypes", {})
        ov = cfg.setdefault("overlay", {})
        kn = cfg.setdefault("knowledge", {})
        th = cfg.setdefault("thresholds", {})
        hm = cfg.setdefault("home", {})
        up = cfg.setdefault("update", {})
        arch["style"] = self._cur_style
        arch["max"] = int(self.sp_arch.value())
        cfg.setdefault("ui", {})["theme"] = theme.current()
        kn["card_notes"] = bool(self.cb_notes.isChecked())
        kn["penalize_invalid"] = bool(self.cb_penalty.isChecked())
        ov["enabled"] = bool(self.cb_overlay.isChecked())
        ov["sidebar"] = bool(self.cb_sidebar.isChecked())
        cel = cfg.setdefault("celebration", {})
        cel["enabled"] = bool(self.cb_celebration.isChecked())
        cel["sound"] = bool(self.cb_celebration_sound.isChecked())
        ov["toast_seconds"] = int(self.sp_toast.value())
        th["reroll_if_best_below"] = round(float(self.sp_reroll.value()) / 100.0, 4)
        hm["auto_start"] = bool(self.cb_autostart.isChecked())
        up["enabled"] = bool(self.cb_update_auto.isChecked())
        up["check_on_start"] = bool(self.cb_update_auto.isChecked())
        ok = save_config(cfg)
        self.home.on_settings_changed()
        self.save_hint.setText("已保存并生效" if ok else "写入 config.json 失败（可能无写入权限）")
        self.save_hint.setStyleSheet(theme.tint_str(f"color:{C_GREEN if ok else C_RED}; font-size:12px;"))

    def update_data(self) -> None:
        if getattr(self, "_updating", False):
            return
        self._updating = True
        self.btn_update.setEnabled(False)
        self.update_log.setText("正在联网更新数据（约 10MB，可能需要半分钟）…")
        from .fetch_data import fetch_all
        import threading

        logs: list[str] = []

        def worker():
            try:
                ok = fetch_all(force=True, log=lambda s: logs.append(str(s)))
            except Exception as exc:  # pragma: no cover
                logs.append(f"更新失败：{exc}")
                ok = False
            self._update_done = (ok, logs)

        self._update_done = None
        threading.Thread(target=worker, daemon=True).start()
        self._poll_update()

    def _poll_update(self) -> None:
        if self._update_done is None:
            QTimer.singleShot(300, self._poll_update)
            return
        ok, logs = self._update_done
        self._updating = False
        self.btn_update.setEnabled(True)
        self.update_log.setText(("更新完成，重启主页面后刷新图鉴/流派数据。" if ok else "更新未完全成功：")
                                + (logs[-1] if logs else ""))
        self.update_log.setStyleSheet(theme.tint_str(f"color:{C_GREEN if ok else C_AMBER}; font-size:12px;"))


def _clear_layout(lay) -> None:
    while lay.count():
        item = lay.takeAt(0)
        w = item.widget()
        if w is not None:
            w.deleteLater()
        else:
            sub = item.layout()
            if sub is not None:
                _clear_layout(sub)


class FirstRunDialog(QDialog):
    """首次使用引导 + 开箱自检：其他玩家拿到 exe 不需要试玩校准/跑探针。"""

    STEPS = (
        ("1", "双击 exe，直接打开主页面",
         "内置全部数据（海克斯 / 英雄 / 流派详情 / 图标 / 原画 / 知识库），已自动在后台启动助手；"
         "看右下角托盘图标即可，无需命令行、无需先打一局采集。"),
        ("2", "游戏显示设为「无边框」或「窗口化」",
         "独占全屏下浮窗盖不上去、也截不到卡面；这是唯一需要确认的游戏设置。"),
        ("3", "直接进选人 / 对局，不用试玩校准",
         "选人显示组合推荐；三选一显示评分徽章 + 左侧流派面板；对局右侧常驻可折叠「流派侧边栏」，"
         "点开就是推荐出装、推荐海克斯和一句话爽点。"),
    )

    def __init__(self, home: "HomeWindow", parent=None):
        super().__init__(parent or home)
        self.home = home
        self.setWindowTitle("开箱即用 · 首次使用引导")
        self.setModal(True)
        self.setMinimumWidth(620)
        self.setStyleSheet(main_qss() + theme.dialog_css())
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 22, 26, 20)
        lay.setSpacing(12)
        lay.addWidget(_label("开箱即用 · 不用试玩校准", color=C_GOLD_HI, size=22, bold=True))
        lay.addWidget(_label(
            "其他玩家拿到 exe 双击就能用：默认比例已按真实对局调好，数据随包内置，"
            "后台自动识别选人/对局。下面是当前电脑的开箱自检结果。", name="muted", wrap=True))

        card = QFrame()
        card.setObjectName("card")
        cv = QVBoxLayout(card)
        cv.setContentsMargins(18, 14, 18, 14)
        cv.setSpacing(10)
        cv.addWidget(_label("三步上手", name="sectionTitle"))
        for num, title, desc in self.STEPS:
            row = QHBoxLayout()
            row.setSpacing(12)
            badge = QLabel(num)
            badge.setFixedSize(26, 26)
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setStyleSheet(theme.tint_str(
                f"background:#123B44; color:{C_GOLD_HI}; border:1px solid #2B7C8A; border-radius:13px;"
                "font-size:13px; font-weight:700;"))
            row.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
            tv = QVBoxLayout()
            tv.setSpacing(2)
            tv.addWidget(_label(title, color=C_TEXT, size=13, bold=True, wrap=True))
            tv.addWidget(_label(desc, color="#A3C0CF", size=12, wrap=True))
            row.addLayout(tv, 1)
            cv.addLayout(row)
        lay.addWidget(card)

        card2 = QFrame()
        card2.setObjectName("card")
        cv2 = QVBoxLayout(card2)
        cv2.setContentsMargins(18, 14, 18, 14)
        cv2.setSpacing(8)
        head = QHBoxLayout()
        head.addWidget(_label("开箱自检", name="sectionTitle"))
        self.summary = _label("", color=C_GREEN, size=12)
        head.addWidget(self.summary, 1)
        cv2.addLayout(head)
        self.checks_box = QVBoxLayout()
        self.checks_box.setSpacing(7)
        cv2.addLayout(self.checks_box)
        lay.addWidget(card2)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        btns.addStretch(1)
        self.btn_recheck = QPushButton("重新自检")
        self.btn_recheck.setProperty("role", "secondary")
        self.btn_recheck.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_recheck.clicked.connect(self.recheck)
        self.btn_go = QPushButton("开始使用")
        self.btn_go.setProperty("role", "primary")
        self.btn_go.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_go.clicked.connect(self.accept)
        btns.addWidget(self.btn_recheck)
        btns.addWidget(self.btn_go)
        lay.addLayout(btns)
        self.set_checks(self.home.current_checks(force=True))

    def set_checks(self, checks: list[dict]) -> None:
        _clear_layout(self.checks_box)
        err = any(c.get("level") == "error" for c in checks)
        warn = any(c.get("level") == "warn" for c in checks)
        ok_all = not err and not warn
        self.summary.setText(preflight_mod.summary_line(checks))
        self.summary.setStyleSheet(theme.tint_str(
            f"color:{C_GREEN if ok_all else (C_RED if err else C_AMBER)}; font-size:12px;"))
        for c in checks:
            lvl = str(c.get("level") or "info")
            col = {"ok": C_GREEN, "warn": C_AMBER, "error": C_RED}.get(lvl, "#7FC6FF")
            mark = {"ok": "√", "warn": "!", "error": "!"}.get(lvl, "·")
            row = QHBoxLayout()
            row.setSpacing(10)
            dot = QLabel(mark)
            dot.setFixedWidth(16)
            dot.setStyleSheet(theme.tint_str(f"color:{col}; font-size:13px; font-weight:700;"))
            dot.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
            row.addWidget(dot)
            tv = QVBoxLayout()
            tv.setSpacing(1)
            tv.addWidget(_label(str(c.get("title") or ""), color=C_TEXT, size=12.5, bold=True))
            detail = _label(str(c.get("detail") or ""), color="#A3C0CF", size=12, wrap=True)
            tv.addWidget(detail)
            row.addLayout(tv, 1)
            self.checks_box.addLayout(row)

    def recheck(self) -> None:
        self.set_checks(self.home.current_checks(force=True))

    def accept(self) -> None:  # noqa: D401
        self.home.mark_guided()
        super().accept()


class HomeWindow(QMainWindow):
    updateChecked = Signal(object, bool)
    updateProgress = Signal(int, int)
    updateDownloaded = Signal(str)
    updateFailed = Signal(str)

    def __init__(self, store: DataStore, cfg: dict):
        super().__init__()
        self.store = store
        self.cfg = cfg
        self.kb = knowledge.get_kb()
        self.syn = synergy.get_synergy(store)
        theme.set_current((cfg.get("ui") or {}).get("theme"))
        self.setWindowTitle("海克斯大乱斗助手")
        self.setWindowIcon(_app_icon())
        self.resize(1220, 780)
        self.setMinimumSize(1060, 680)
        self.setStyleSheet(main_qss())
        self.worker = None
        self._really_quit = False
        self._tray = None
        self._tray_menu = None
        self._tray_hint_shown = False

        from . import winapi
        try:
            winapi.enable_dpi_awareness()
        except Exception:
            pass
        self._mutex_ok = bool(winapi.acquire_mutex(r"Local\AramHelperApp"))
        self.bridge = OverlayBridge()
        self.overlay = OverlayWindow(cfg)
        self.sidebar = SidebarWindow(cfg, on_persist=self._persist_sidebar)
        self.draftwin = DraftWindow(cfg)
        self.bridge.stateChanged.connect(self._on_state, Qt.ConnectionType.QueuedConnection)
        self._checks_cache: tuple[float, list[dict]] | None = None
        self._update_result: dict | None = None
        self._update_checking = False
        self._update_downloading = False
        self.updateChecked.connect(self._on_update_checked)
        self.updateProgress.connect(self._on_update_progress)
        self.updateDownloaded.connect(self._on_update_downloaded)
        self.updateFailed.connect(self._on_update_failed)

        self._build_ui()
        self._setup_tray()

        if self._mutex_ok:
            if bool((cfg.get("home") or {}).get("auto_start", True)):
                QTimer.singleShot(150, self.start_assistant)
        else:
            self.page_home.refresh_status()

    def _build_ui(self) -> None:
        """构建/重建主界面：左侧导航 + 五个页面（切换皮肤时整体重建以应用新配色）。"""
        # --- root layout
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(210)
        sl = QVBoxLayout(sidebar)
        sl.setContentsMargins(14, 18, 14, 14)
        sl.setSpacing(6)

        brand = QHBoxLayout()
        brand.setSpacing(10)
        icon_lab = QLabel()
        icon_lab.setPixmap(_app_icon().pixmap(34, 34))
        icon_lab.setStyleSheet(theme.tint_str("background: transparent;"))
        brand.addWidget(icon_lab)
        bv = QVBoxLayout()
        bv.setSpacing(0)
        bv.addWidget(_label("海克斯大乱斗助手", name="brandTitle"))
        bv.addWidget(_label(f"AramMeta {self.store.patch or '—'} · 本地版", name="brandSub"))
        brand.addLayout(bv)
        sl.addLayout(brand)
        sl.addSpacing(16)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.pages: list[QWidget] = []
        self.nav_btns: list[QPushButton] = []

        self.stack = QStackedWidget()
        self.page_home = HomePage(self)
        self.page_live = LivePage(self)
        self.page_augs = AugmentsPage(self)
        self.page_champs = ChampionsPage(self)
        self.page_settings = SettingsPage(self)
        self.idx_home, self.idx_live, self.idx_augs, self.idx_champs, self.idx_settings = 0, 1, 2, 3, 4
        nav_icon = _nav_icon()
        for i, (text, page) in enumerate([
            ("总览", self.page_home),
            ("对局实时", self.page_live),
            ("海克斯图鉴", self.page_augs),
            ("英雄流派", self.page_champs),
            ("设置", self.page_settings),
        ]):
            b = QPushButton(f" {text}")
            b.setObjectName("navBtn")
            b.setIcon(nav_icon)
            b.setIconSize(QSize(13, 13))
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, idx=i: self.goto_page(idx))
            self.nav_group.addButton(b)
            self.nav_btns.append(b)
            sl.addWidget(b)
            self.pages.append(page)
            self.stack.addWidget(page)
        sl.addStretch(1)
        sl.addWidget(_label(f"知识库 {self.kb.updated or '—'}\n只读 · 不读内存 · 不注入", name="dim"))
        h.addWidget(sidebar)
        h.addWidget(self.stack, 1)

        self.nav_btns[0].setChecked(True)
        self.stack.setCurrentIndex(0)

    def apply_theme(self, name: str, persist: bool = True) -> str:
        """切换界面皮肤（极光玻璃 / 海克斯金 LOL）：保存设置、重建主页并让浮窗/侧栏重绘。"""
        name = theme.set_current(name)
        ui = self.cfg.setdefault("ui", {})
        changed = ui.get("theme") != name
        ui["theme"] = name
        if persist and changed:
            try:
                save_config(self.cfg)
            except Exception:
                pass
        self.setStyleSheet(main_qss())
        self._rebuild_ui()
        for w in (self.overlay, self.sidebar, self.draftwin):
            try:
                w.update()
            except Exception:
                pass
        return name

    def _rebuild_ui(self) -> None:
        cur = 0
        stack = getattr(self, "stack", None)
        if stack is not None:
            cur = int(stack.currentIndex())
        live = getattr(self, "page_live", None)
        if live is not None:
            try:
                live.stop_poller()
            except Exception:
                pass
        old = self.takeCentralWidget()
        if old is not None:
            try:
                old.hide()
                old.setParent(None)
                old.deleteLater()
            except Exception:
                pass
        self._build_ui()
        self._checks_cache = None
        idx = min(max(cur, 0), len(self.nav_btns) - 1)
        self.goto_page(idx)
        try:
            self.page_home.refresh_status()
        except Exception:
            pass
        self.update()

    def paintEvent(self, event):  # noqa: N802
        """背景绘制：当前皮肤（极光玻璃 / 海克斯金）底色渐变 + 径向光晕。"""
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        theme.paint_backdrop(p, self.rect())
        p.end()

    # ------------------------------------------------------------ navigation
    def goto_page(self, idx: int) -> None:
        idx = int(idx)
        if not (0 <= idx < len(self.nav_btns)):
            return
        self.nav_btns[idx].setChecked(True)
        self.stack.setCurrentIndex(idx)
        if idx == self.idx_home:
            self.page_home.refresh_status()
        elif idx == self.idx_live:
            self.page_live.refresh_now()      # 非阻塞：唤醒后台轮询 + 先显示缓存

    def goto_augment(self, aid: int) -> None:
        self.goto_page(self.idx_augs)
        self.page_augs.goto_augment(aid)

    def goto_champion(self, cid: int) -> None:
        self.goto_page(self.idx_champs)
        self.page_champs.goto_champion(cid)

    def champ_id_by_name(self, name: str) -> int | None:
        try:
            return self.store.match_champion(name)
        except Exception:
            return None

    # ------------------------------------------------------------- assistant
    def assistant_running(self) -> bool:
        return bool(self.worker is not None and self.worker.is_alive())

    def start_assistant(self) -> None:
        if self.assistant_running():
            return
        if not self._mutex_ok:
            self.page_home.refresh_status()
            return
        from .app import HelperWorker, setup_logging
        try:
            setup_logging(console=False)
        except Exception:
            pass
        self.worker = HelperWorker(self.store, self.cfg, emit=self.bridge.stateChanged.emit, console=False)
        self.worker.start()
        self._checks_cache = None
        self.page_home._checks_at = 0.0
        self.page_home.refresh_status()

    def stop_assistant(self) -> None:
        w = self.worker
        self.worker = None
        if w is not None:
            try:
                w.stop()
                w.join(2.0)
            except Exception:
                pass
        try:
            self.overlay.apply_state({"visible": False})
        except Exception:
            pass
        try:
            self.sidebar.apply_state({"visible": False})
        except Exception:
            pass
        try:
            self.draftwin.apply_state(None)
        except Exception:
            pass
        self._checks_cache = None
        self.page_home._checks_at = 0.0
        self.page_home.refresh_status()

    def _persist_sidebar(self, expanded: bool) -> None:
        """侧边栏展开/收起状态持久化到 config.json（下一局/重启保持）。"""
        try:
            self.cfg.setdefault("overlay", {})["sidebar_expanded"] = bool(expanded)
            save_config(self.cfg)
        except Exception:
            pass

    def remove_pick(self, aug_id: int) -> bool:
        """移除被误记为「已选」的海克斯（对局实时页已选标签上的 ✕）。"""
        w = self.worker
        if w is None or not hasattr(w, "remove_pick"):
            return False
        try:
            ok = bool(w.remove_pick(aug_id))
        except Exception:
            ok = False
        if ok:
            try:
                self.page_live.refresh_now()
            except Exception:
                pass
            try:
                self.page_home.refresh_status()
            except Exception:
                pass
        return ok

    def current_checks(self, force: bool = False) -> list[dict]:
        """开箱自检结果（4 秒缓存；force=True 重新检查）。"""
        now = time.time()
        cache = self._checks_cache
        if cache is not None and not force and now - cache[0] < 4.0:
            return cache[1]
        page = getattr(self, "page_home", None)
        if page is not None and now - getattr(page, "_league_t", 0.0) < 5.0:
            league = bool(getattr(page, "_league_v", False))
        else:
            try:
                league = auto_mod.league_running()
            except Exception:
                league = False
        checks = preflight_mod.run_checks(
            self.store, self.cfg, self.kb,
            running=self.assistant_running(), mutex_ok=self._mutex_ok, league_running=league,
        )
        self._checks_cache = (now, checks)
        return checks

    def mark_guided(self) -> None:
        self.cfg.setdefault("home", {})["guided"] = True
        save_config(self.cfg)
        self._checks_cache = None
        try:
            self.page_home.refresh_status()
        except Exception:
            pass

    def show_first_run(self) -> None:
        """首次使用引导 / 开箱自检弹窗（其他玩家拿到 exe 第一次打开时自动弹一次）。"""
        try:
            dlg = FirstRunDialog(self, self)
            dlg.exec()
        except Exception:
            pass

    def _on_state(self, state) -> None:
        if not isinstance(state, dict):
            return
        if not bool((self.cfg.get("overlay") or {}).get("enabled", True)):
            self.overlay.apply_state({"visible": False})
            self.sidebar.apply_state({"visible": False})
            self.draftwin.apply_state(None)
            return
        # 选人阶段：可交互推荐浮窗接管（可关闭/收起/拖动/换英雄预览）；穿透 overlay 不再重复绘制
        draft = state.get("draft")
        if state.get("visible") and isinstance(draft, dict) and draft.get("rows"):
            self.overlay.apply_state({"visible": False})
            self.sidebar.apply_state({"visible": False})
            try:
                self.draftwin.apply_state(state)
            except Exception:
                pass
            return
        try:
            self.draftwin.apply_state(None)
        except Exception:
            pass
        self.overlay.apply_state(state)
        try:
            self.sidebar.apply_state(state)
        except Exception:
            pass

    def on_settings_changed(self) -> None:
        ov = self.cfg.get("overlay") or {}
        if not bool(ov.get("enabled", True)):
            self.overlay.apply_state({"visible": False})
            self.sidebar.apply_state({"visible": False})
            self.draftwin.apply_state(None)
        else:
            self.overlay.update()
            if not bool(ov.get("sidebar", True)):
                self.sidebar.apply_state({"visible": False})
            else:
                self.sidebar.update()
        self._checks_cache = None
        self.page_home.refresh_status()

    # ------------------------------------------------------------------ update
    def auto_check_update(self) -> None:
        up = self.cfg.get("update") or {}
        if not (bool(up.get("enabled", True)) and bool(up.get("check_on_start", True))):
            return
        self.start_update_check(manual=False)

    def start_update_check(self, manual: bool = False) -> None:
        """后台线程检查 GitHub Releases 是否有新版本（不阻塞界面，失败静默）。"""
        if self._update_checking:
            if manual:
                try:
                    self.page_settings.ver_log.setText("正在检查更新…")
                except Exception:
                    pass
            return
        if not manual and not bool((self.cfg.get("update") or {}).get("enabled", True)):
            return
        self._update_checking = True
        try:
            if manual:
                self.page_settings.btn_check_update.setEnabled(False)
                self.page_settings.ver_log.setText("正在检查更新…")
        except Exception:
            pass
        up = self.cfg.get("update") or {}
        try:
            interval = float(up.get("interval_hours", updater.DEFAULT_INTERVAL_HOURS) or updater.DEFAULT_INTERVAL_HOURS)
        except Exception:
            interval = updater.DEFAULT_INTERVAL_HOURS

        def work() -> None:
            try:
                res = updater.check_for_update(force=manual, interval_hours=interval)
            except Exception as exc:  # pragma: no cover - 防御
                res = {"ok": False, "error": str(exc), "available": False,
                       "current": APP_VERSION, "latest": "", "manifest": None}
            self.updateChecked.emit(res, bool(manual))

        threading.Thread(target=work, name="update-check", daemon=True).start()

    def _on_update_checked(self, res, manual: bool) -> None:
        self._update_checking = False
        try:
            self.page_settings.btn_check_update.setEnabled(True)
        except Exception:
            pass
        if not isinstance(res, dict):
            return
        res = dict(res)
        latest = str(res.get("latest") or "")
        cur = APP_VERSION
        res["current"] = cur
        res["available"] = bool(res.get("available")) and bool(latest) and updater.is_newer(latest, cur)
        self._update_result = res
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(float(res.get("checked_at") or time.time())))
        if not res.get("ok"):
            err = res.get("error") or "未知错误"
            try:
                self.page_settings.ver_log.setText(f"检查更新失败：{err}")
            except Exception:
                pass
            if manual:
                QMessageBox.warning(self, "检查更新失败", f"{err}\n\n可在设置里点「打开发布页」手动下载最新版。")
            return
        latest = str(res.get("latest") or "")
        cur = str(res.get("current") or APP_VERSION)
        if not res.get("available"):
            self.page_home.hide_update()
            try:
                self.page_settings.ver_log.setText(f"已是最新版本 v{cur} · {when} 检查")
            except Exception:
                pass
            if manual:
                QMessageBox.information(self, "已是最新版本", f"当前 v{cur} 已是最新版本。")
            return
        if manual:
            # 手动检查说明用户主动想看新版：清掉忽略标记
            st = updater.load_state()
            if st.get("ignored_version") == latest:
                st.pop("ignored_version", None)
                updater.save_state(st)
        if not manual and updater.is_ignored(res):
            self.page_home.hide_update()
            try:
                self.page_settings.ver_log.setText(f"发现 v{latest}（已忽略此版本）· {when} 检查")
            except Exception:
                pass
            return
        self.page_home.show_update(res)
        try:
            self.page_settings.ver_log.setText(f"发现新版本 v{latest}（当前 v{cur}）· {when} 检查")
        except Exception:
            pass
        if not manual and self._tray is not None:
            try:
                self._tray.showMessage(f"发现新版本 v{latest}", "打开助手首页即可查看更新内容并一键更新。",
                                       QSystemTrayIcon.MessageIcon.Information, 6000)
            except Exception:
                pass

    def show_update_notes(self) -> None:
        res = self._update_result or {}
        man = res.get("manifest") or {}
        latest = res.get("latest") or man.get("version") or ""
        box = QMessageBox(self)
        box.setWindowTitle(f"v{latest} 更新内容")
        box.setIcon(QMessageBox.Icon.Information)
        notes = str(man.get("notes") or "暂无更新说明，可前往发布页查看。").strip()
        pub = str(man.get("published_at") or "")[:16].replace("T", "  ")
        body = f"版本 v{latest}" + (f" · {pub} 发布" if pub else "") + "\n\n" + notes
        box.setText(body)
        box.setInformativeText(f"发布页：{man.get('html_url') or updater.RELEASES_URL}")
        open_btn = box.addButton("打开发布页", QMessageBox.ButtonRole.ActionRole)
        box.addButton("关闭", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is open_btn:
            QDesktopServices.openUrl(QUrl(str(man.get("html_url") or updater.RELEASES_URL)))

    def ignore_update(self) -> None:
        res = self._update_result or {}
        latest = str(res.get("latest") or "")
        if not latest or res.get("forced"):
            return
        updater.ignore_version(latest)
        self.page_home.hide_update()
        try:
            self.page_settings.ver_log.setText(f"已忽略 v{latest}；后续版本仍会提示，也可随时手动检查更新。")
        except Exception:
            pass

    def update_now(self) -> None:
        res = self._update_result or {}
        man = res.get("manifest")
        if not isinstance(man, dict) or self._update_downloading:
            return
        latest = str(res.get("latest") or man.get("version") or "")
        if not updater.is_newer(latest, APP_VERSION):
            # 缓存/旧清单里的目标版本不新于当前实际版本：拦截，避免反复下载覆盖同一个版本
            self._update_result = None
            self.page_home.hide_update()
            try:
                self.page_settings.ver_log.setText(f"当前已是最新版本 v{APP_VERSION}，正在重新检查更新…")
            except Exception:
                pass
            self.start_update_check(manual=True)
            return
        self._update_downloading = True
        self.page_home.btn_up_now.setEnabled(False)
        self.page_home.btn_up_view.setEnabled(False)
        self.page_home.btn_up_ignore.setEnabled(False)
        self.page_home.set_update_progress(0, 0)

        def work() -> None:
            try:
                path = updater.download_update(
                    man, progress=lambda d, t: self.updateProgress.emit(int(d), int(t)))
                self.updateDownloaded.emit(str(path))
            except Exception as exc:
                self.updateFailed.emit(str(exc))

        threading.Thread(target=work, name="update-download", daemon=True).start()

    def _on_update_progress(self, done: int, total: int) -> None:
        self.page_home.set_update_progress(int(done), int(total))

    def _on_update_downloaded(self, path: str) -> None:
        self._update_downloading = False
        for b in (self.page_home.btn_up_now, self.page_home.btn_up_view, self.page_home.btn_up_ignore):
            b.setEnabled(True)
        if self._update_result:
            self.page_home.show_update(self._update_result)
        latest = (self._update_result or {}).get("latest") or ""
        ans = QMessageBox.question(
            self, "更新已就绪",
            f"新版本 v{latest} 已下载并通过 SHA256 校验。\n\n"
            "是否立即重启助手：关闭当前窗口 → 自动替换为新版 → 重新打开？\n"
            "（选「否」则保留当前版本；下次仍会提示更新）",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        try:
            script = updater.schedule_install(path)
            updater.run_installer(script)
        except Exception as exc:
            QMessageBox.warning(self, "无法自动替换", f"{exc}\n\n可手动把下载好的文件替换到程序目录。")
            return
        self.quit_app()

    def _on_update_failed(self, message: str) -> None:
        self._update_downloading = False
        for b in (self.page_home.btn_up_now, self.page_home.btn_up_view, self.page_home.btn_up_ignore):
            b.setEnabled(True)
        if self._update_result:
            self.page_home.show_update(self._update_result)
        QMessageBox.warning(self, "更新失败", f"{message}\n\n可点「更新内容」打开页面手动下载。")

    # ------------------------------------------------------------------ tray
    def _setup_tray(self) -> None:
        try:
            if not QSystemTrayIcon.isSystemTrayAvailable():
                return
            tray = QSystemTrayIcon(_app_icon(), self)
            tray.setToolTip("海克斯大乱斗助手")
            menu = QMenu()
            menu.addAction("显示主页面", lambda *_: self._show_from_tray())
            menu.addAction("启动助手", lambda *_: self.start_assistant())
            menu.addAction("停止助手", lambda *_: self.stop_assistant())
            menu.addSeparator()
            menu.addAction("退出", lambda *_: self.quit_app())
            tray.setContextMenu(menu)
            tray.activated.connect(self._tray_activated)
            tray.show()
            self._tray = tray
            self._tray_menu = menu
        except Exception:
            self._tray = None

    def _tray_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._show_from_tray()

    def _show_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit_app(self) -> None:
        self._really_quit = True
        try:
            self.page_live.stop_poller()
        except Exception:
            pass
        try:
            self.sidebar.apply_state({"visible": False})
        except Exception:
            pass
        self.stop_assistant()
        if self._tray is not None:
            try:
                self._tray.hide()
            except Exception:
                pass
        self.close()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def closeEvent(self, event):  # noqa: N802
        if not self._really_quit and self._tray is not None and bool((self.cfg.get("overlay") or {}).get("tray", True)):
            event.ignore()
            self.hide()
            if not self._tray_hint_shown:
                self._tray_hint_shown = True
                try:
                    self._tray.showMessage("海克斯大乱斗助手", "已最小化到托盘，右键托盘图标可退出。",
                                           QSystemTrayIcon.MessageIcon.Information, 3000)
                except Exception:
                    pass
            return
        self.stop_assistant()
        if self._tray is not None:
            try:
                self._tray.hide()
            except Exception:
                pass
        event.accept()


def run_home(store: DataStore, cfg: dict | None = None, smoke_png: str | None = None) -> int:
    """主页面入口：创建 QApplication、应用样式与字体并进入事件循环。

    smoke_png: 自检用（打包后验证 exe 能否正常起界面），截一张主页面图后自动退出。
    """
    cfg = cfg if cfg is not None else load_config()
    if smoke_png:
        cfg.setdefault("home", {})["auto_start"] = False
    app = QApplication.instance() or QApplication(["aram-helper-home"])
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    app.setWindowIcon(_app_icon())
    app.setFont(_ui_font(10))
    win = HomeWindow(store, cfg)
    win.show()
    if not smoke_png:
        # 启动 4 秒后后台检查 GitHub Releases 是否有新版本（24h 节流、失败静默）
        QTimer.singleShot(4000, win.auto_check_update)
    if not smoke_png and not bool((cfg.get("home") or {}).get("guided", False)):
        # 首次打开（其他玩家拿到 exe 第一次运行）：自动弹一次开箱引导 + 自检
        QTimer.singleShot(350, win.show_first_run)
    if smoke_png:
        out = Path(smoke_png)

        def _snap() -> None:
            info = []
            self_kb = len(win.kb.issues)
            try:
                out.parent.mkdir(parents=True, exist_ok=True)
                win.grab().save(str(out))
                info.append("gui_ok")
            except Exception as exc:  # pragma: no cover
                info.append(f"gui_err {type(exc).__name__}: {exc}")
            try:
                from PIL import Image as _PILImage
                from . import ocr as _ocr
                lines = _ocr.recognize(_PILImage.new("RGBA", (96, 36), (12, 18, 28, 255)),
                                       lang="zh-Hans", upscale=1.0)
                info.append(f"ocr_ok lines={len(lines)}")
            except Exception as exc:  # pragma: no cover
                info.append(f"ocr_err {type(exc).__name__}: {exc}")
            try:
                from . import paths as _paths
                info.append(f"frozen={_paths.is_frozen()} data={_paths.DATA_DIR.exists()} "
                            f"kb={self_kb} tags={len(win.kb.aug_tags)} augs={len(win.store.augments)} "
                            f"syn={win.syn.available}")
            except Exception as exc:  # pragma: no cover
                info.append(f"info_err {exc}")
            try:
                from .app import HelperWorker
                HelperWorker(win.store, win.cfg, emit=lambda _s: None, console=False)
                info.append("worker_import_ok")
            except Exception as exc:  # pragma: no cover
                info.append(f"worker_err {type(exc).__name__}: {exc}")
            try:
                from .capture import Capturer
                cap = Capturer()
                cap.close()
                info.append("capture_ok")
            except Exception as exc:  # pragma: no cover
                info.append(f"capture_err {type(exc).__name__}: {exc}")
            try:
                win.goto_page(win.idx_live)
                lp = win.page_live
                lp.ensure_poller()
                lp._poll_wake.set()
                _t0 = time.time()
                while not lp._polled_once and time.time() - _t0 < 1.2:
                    app.processEvents()
                    time.sleep(0.02)
                app.processEvents()
                live_png = out.with_name(out.stem + "_live.png")
                lp.grab().save(str(live_png))
                info.append("live_page_ok")
            except Exception as exc:  # pragma: no cover
                info.append(f"live_page_err {type(exc).__name__}: {exc}")
            try:
                from . import data as _data
                from . import paths as _paths
                simp = _data.to_simplified("混傷暴擊盧登的回聲 遠程 劍聖")
                if simp == "混伤暴击卢登的回声 远程 剑圣":
                    info.append("simp_ok")
                else:
                    info.append(f"simp_err {simp}")
                icons = len(list(_paths.find_data("augment_icons").glob("*.png")))
                splash = len(list(_paths.find_data("champions_splash").glob("*.jpg")))
                info.append(f"icons={icons} splash={splash}")
            except Exception as exc:  # pragma: no cover
                info.append(f"res_err {type(exc).__name__}: {exc}")
            try:
                # 用离线样本验证「已选海克斯 → 核心玩法 / 本英雄可刷海克斯」渲染链路（冻结包内模块齐全）
                from types import SimpleNamespace
                from . import liveclient as _lc
                raw = {
                    "activePlayer": {"summonerName": "我#1", "riotId": "我#1", "level": 3, "currentGold": 100.0,
                                     "championStats": {"currentHealth": 800.0, "maxHealth": 880.0,
                                                       "resourceType": "MANA", "resourceValue": 200.0,
                                                       "resourceMax": 399.0},
                                     "abilities": {}},
                    "allPlayers": [{
                        "championName": "河流之王", "rawChampionName": "game_character_displayname_TahmKench",
                        "team": "CHAOS", "level": 3, "summonerName": "我#1", "riotId": "我#1",
                        "items": [], "scores": {}, "summonerSpells": {},
                    }],
                    "events": [], "gameData": {"gameMode": "KIWI", "gameTime": 60.0, "mapName": "Map12"},
                }
                win.worker = SimpleNamespace(self_pick_records=lambda: [
                    {"aug_id": 1029, "source": "click", "at": 0.0}])
                try:
                    win.page_live.show_snapshot(_lc.parse(raw))
                finally:
                    win.worker = None
                v = win.page_live._view
                if v is not None and v.core_plan and v.champ_augments:
                    info.append("live_pick_ok")
                else:
                    info.append("live_pick_err empty plan/pool")
            except Exception as exc:  # pragma: no cover
                info.append(f"live_pick_err {type(exc).__name__}: {exc}")
            try:
                from . import preflight as _pf
                from . import champguide as _cg
                checks = _pf.run_checks(win.store, win.cfg, win.kb, running=False,
                                        mutex_ok=True, league_running=False)
                bad = [c for c in checks if c.get("key") in ("data", "ocr") and not c.get("ok")]
                info.append("preflight_ok" if not bad else "preflight_err " + ";".join(
                    f"{c['key']}:{str(c.get('detail'))[:50]}" for c in bad))
                payload = _cg.build_sidebar(win.store, win.cfg, win.store.match_champion("易"),
                                            [1058, 1029])
                sb = win.sidebar
                ok_sb = bool(payload and payload.get("archs") and payload.get("augments") and payload.get("hype"))
                if ok_sb:
                    sb.on_persist = None
                    sb.apply_state({"visible": True, "rect": (0, 0, 1600, 900), "sidebar": payload})
                    app.processEvents()
                    sb._expanded = False
                    sb._place()
                    sb.update()
                    app.processEvents()
                    sb.grab().save(str(out.with_name(out.stem + "_sidebar_collapsed.png")))
                    sb._expanded = True
                    sb._place()
                    sb.update()
                    app.processEvents()
                    sb.grab().save(str(out.with_name(out.stem + "_sidebar.png")))
                    ok_sb = bool(sb._shown and sb.expanded)
                    sb.apply_state({"visible": False})
                    app.processEvents()
                info.append("sidebar_ok" if ok_sb else "sidebar_err")
            except Exception as exc:  # pragma: no cover
                info.append(f"sidebar_err {type(exc).__name__}: {exc}")
            try:
                from . import updater as _upd
                _sc = _upd.build_installer_script("a.exe", "b.exe", 1)
                if (_upd.is_newer("99.0.0", _upd.current_version())
                        and not _upd.is_newer("0.0.1", _upd.current_version())
                        and "Copy-Item" in _sc and "Get-Process" in _sc
                        and _upd.is_ignored is not None):
                    info.append("upd_ok")
                else:
                    info.append("upd_err")
            except Exception as exc:  # pragma: no cover
                info.append(f"upd_err {type(exc).__name__}: {exc}")
            try:
                out.with_suffix(".txt").write_text("\n".join(info), encoding="utf-8")
            except Exception:
                pass
            win.quit_app()

        QTimer.singleShot(1600, _snap)

    # 只有主页面窗口负责退出：Ctrl+C 时也清理助手线程
    import signal

    def _sig(*_a):
        win.quit_app()

    try:
        signal.signal(signal.SIGINT, _sig)
    except Exception:
        pass
    timer = QTimer()
    timer.timeout.connect(lambda: None)
    timer.start(300)
    return int(app.exec())
