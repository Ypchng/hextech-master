"""界面主题（极光玻璃 / 海克斯金 LOL）测试：色板映射、QSS 切换、设置页皮肤卡、模块配色联动。"""
from __future__ import annotations

import copy
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from aramhelper import home as home_mod  # noqa: E402
from aramhelper import theme  # noqa: E402
from aramhelper import winapi  # noqa: E402
from aramhelper.config import DEFAULTS, load_config  # noqa: E402

_APP = None


def _app() -> QApplication:
    global _APP
    app = QApplication.instance()
    if app is None:
        app = QApplication(["aram-helper-test-theme"])
        app.setStyle("Fusion")
    _APP = app
    return app


@pytest.fixture(autouse=True)
def _reset_theme():
    theme.set_current(theme.AURORA)
    yield
    theme.set_current(theme.AURORA)


def test_defaults_and_theme_ids():
    assert DEFAULTS["ui"]["theme"] == "aurora"
    assert theme.IDS == ("aurora", "lol")
    assert theme.normalize("LOL") == "lol"
    assert theme.normalize("nope") == "aurora"
    assert theme.normalize(None) == "aurora"


def test_lol_mapping_moves_aurora_palette_to_hextech():
    theme.set_current("lol")
    assert theme.current() == "lol" and theme.is_lol()
    # 青绿主强调 → 海克斯金
    r, g, b = theme.map_rgb((111, 230, 214))
    assert r > 150 and g > 130 and b < 150 and r > b
    # 深青底 → 更深的海克斯蓝（且红分量很低）
    dr, dg, db = theme.map_rgb((7, 20, 29))
    assert dr <= 12 and dg <= 20 and db <= 36
    # 纯白 / 纯黑保持
    assert theme.map_rgb((255, 255, 255)) == (255, 255, 255)
    assert theme.map_rgb((0, 0, 0)) == (0, 0, 0)
    # 棱彩紫保留色相
    pr, pg, pb = theme.map_rgb((196, 165, 255))
    assert pb > pr and pb > pg

    # QColor 包装保留 alpha
    q = theme.qc(111, 230, 214, 125)
    assert isinstance(q, QColor) and q.alpha() == 125
    assert (q.red(), q.green(), q.blue()) == (r, g, b)
    # 半透明白（玻璃高光）→ 半透暖金
    w = theme.qc(255, 255, 255, 32)
    assert w.alpha() == 32 and w.red() > w.blue()

    # CSS 字符串：hex / rgba 均被映射；半透明白变暖金描边
    css = theme.tint_str("color:#6fe6d6; background:rgba(255,255,255,0.08); border:1px solid #1d3a4a;")
    assert "#6fe6d6" not in css and "rgba(200, 170, 110, 0.08)" in css
    assert "#1d3a4a" not in css

    # 极光主题下是恒等映射
    theme.set_current("aurora")
    assert theme.map_rgb((111, 230, 214)) == (111, 230, 214)
    s = "color:#6fe6d6; background:rgba(255,255,255,0.08);"
    assert theme.tint_str(s) == s
    qa = theme.qc(111, 230, 214, 125)
    assert (qa.red(), qa.green(), qa.blue(), qa.alpha()) == (111, 230, 214, 125)


def test_main_qss_switches_by_theme():
    theme.set_current("aurora")
    assert home_mod.main_qss() == home_mod.QSS
    theme.set_current("lol")
    qss = home_mod.main_qss()
    assert qss == home_mod.QSS_LOL
    assert "#010a13" in qss and "#c8aa6e" in qss
    assert "6fe6d6" not in qss
    assert home_mod.theme.dialog_css() != ""
    assert "200,170,110" in theme.dialog_css().replace(" ", "")


def test_graphics_modules_reload_palette_on_theme_change():
    from aramhelper import draftwin, sidebar

    theme.set_current("aurora")
    assert (sidebar._GOLD.red(), sidebar._GOLD.green(), sidebar._GOLD.blue()) == (111, 230, 214)
    assert (draftwin._BG_TOP.red(), draftwin._BG_TOP.green(), draftwin._BG_TOP.blue(), draftwin._BG_TOP.alpha()) == (16, 44, 58, 244)

    theme.set_current("lol")
    exp = theme.map_rgb((111, 230, 214))
    assert (sidebar._GOLD.red(), sidebar._GOLD.green(), sidebar._GOLD.blue()) == exp
    assert sidebar._RARITY_COL["kGold"].red() > 150
    d_top = draftwin._BG_TOP
    assert (d_top.red(), d_top.green(), d_top.blue()) <= (25, 40, 70) and d_top.alpha() == 244
    assert draftwin._RARITY["kGold"].blue() < 160

    theme.set_current("aurora")
    assert (sidebar._GOLD.red(), sidebar._GOLD.green(), sidebar._GOLD.blue()) == (111, 230, 214)


def test_theme_preview_pixmap_both_themes():
    _app()
    theme.set_current("aurora")
    pa = home_mod.theme_preview_pixmap("aurora", 300, 112)
    pl = home_mod.theme_preview_pixmap("lol", 300, 112)
    assert not pa.isNull() and not pl.isNull()
    assert (pa.width(), pa.height()) == (300, 112)
    assert pa.toImage() != pl.toImage()


@pytest.fixture()
def win(store, monkeypatch):
    _app()
    monkeypatch.setattr(winapi, "acquire_mutex", lambda name: True)
    cfg = copy.deepcopy(load_config())
    cfg.setdefault("home", {})["auto_start"] = False
    cfg.setdefault("ui", {})["theme"] = "aurora"
    w = home_mod.HomeWindow(store, cfg)
    w.resize(1220, 780)
    yield w
    try:
        w.stop_assistant()
        w.close()
    except Exception:
        pass


def test_settings_theme_cards_switch_rebuilds_and_persists(win, monkeypatch):
    saved: list[dict] = []
    monkeypatch.setattr(home_mod, "save_config", lambda cfg, path=None: saved.append(copy.deepcopy(cfg)) or True)

    win.goto_page(win.idx_settings)
    s = win.page_settings
    assert list(s.theme_cards.keys()) == ["aurora", "lol"]
    assert s.theme_cards["aurora"].property("selected") == "true"
    assert s.theme_cards["lol"].property("selected") == "false"
    old_page = s

    # 点击「海克斯金（LOL）」卡片 → 立即切换、写配置、重建页面（仍停留设置页）
    s._pick_theme("lol")
    _app().processEvents()
    assert theme.current() == "lol" and theme.is_lol()
    assert win.cfg["ui"]["theme"] == "lol"
    assert saved and saved[-1]["ui"]["theme"] == "lol"
    assert win.page_settings is not old_page
    assert win.stack.currentIndex() == win.idx_settings
    s2 = win.page_settings
    assert s2.theme_cards["lol"].property("selected") == "true"
    assert s2.theme_cards["aurora"].property("selected") == "false"
    assert win.styleSheet() == home_mod.QSS_LOL

    # 点回「极光玻璃」→ 再重建并恢复
    s2._pick_theme("aurora")
    _app().processEvents()
    assert theme.current() == "aurora"
    assert win.cfg["ui"]["theme"] == "aurora"
    assert win.styleSheet() == home_mod.QSS

    # 重复点击当前主题不应重建
    s3 = win.page_settings
    s3._pick_theme("aurora")
    assert win.page_settings is s3


def test_settings_save_writes_current_theme(win, monkeypatch):
    saved: list[dict] = []
    monkeypatch.setattr(home_mod, "save_config", lambda cfg, path=None: saved.append(copy.deepcopy(cfg)) or True)
    win.apply_theme("lol", persist=False)
    _app().processEvents()
    assert win.cfg["ui"]["theme"] == "lol"
    s = win.page_settings
    s.apply_settings()
    assert saved and saved[-1]["ui"]["theme"] == "lol"


def test_apply_theme_invalid_name_falls_back_to_aurora(win):
    out = win.apply_theme("bogus", persist=False)
    assert out == "aurora" and theme.current() == "aurora"
    assert win.cfg["ui"]["theme"] == "aurora"
