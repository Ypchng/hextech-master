"""选人组合推荐浮窗（可交互 DraftWindow）测试：关闭/收起/拖动/换英雄预览/跟随我/新 session 恢复/主页路由。"""
from __future__ import annotations

import copy
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from aramhelper import draft, lcu  # noqa: E402
from aramhelper.config import load_config  # noqa: E402
from aramhelper.draftwin import DraftWindow  # noqa: E402

_APP = None


def _app() -> QApplication:
    global _APP
    app = QApplication.instance()
    if app is None:
        app = QApplication(["aram-helper-test-draftwin"])
        app.setStyle("Fusion")
    _APP = app
    return app


def _session():
    return {
        "localPlayerCellId": 2,
        "myTeam": [
            {"cellId": 1, "championId": 0, "championPickIntent": 901},
            {"cellId": 2, "championId": 0, "championPickIntent": 223},
            {"cellId": 3, "championId": 21, "championPickIntent": 0},
            {"cellId": 4, "championId": 0, "championPickIntent": 0},
        ],
        "benchChampions": [{"championId": 10, "enabled": True}, {"championId": 22, "enabled": True},
                           {"championId": 157, "enabled": True}],
    }


def _payload(store, session: int = 1) -> dict:
    st = lcu.parse_select_state(_session())
    d = draft.overlay_state(store, st, {"draft": {"overlay_rows": 3}})
    assert d is not None
    d["session"] = session
    return d


def _state(payload: dict, rect=(0, 0, 1600, 900)) -> dict:
    return {"visible": True, "rect": rect, "draft": payload}


def _hit(win: DraftWindow, act: str, arg=None, *, skip: int = 0):
    win.grab()   # 触发 paintEvent 建立热区
    found = [(r, a, g) for (r, a, g) in win._hits if a == act and (arg is None or g == arg)]
    assert found, f"未找到热区 {act}:{arg}"
    return found[skip][0]


def _click_hit(win: DraftWindow, act: str, arg=None):
    r = _hit(win, act, arg)
    QTest.mouseClick(win, Qt.MouseButton.LeftButton, pos=r.center().toPoint())
    _app().processEvents()


def test_draft_payload_has_heroes_and_slots(store):
    d = _payload(store, 1)
    assert d["local_id"] == 223 and d["total"] >= 4
    assert len(d["rows"]) == 3                       # overlay_rows 截断仍保留
    assert len(d["heroes"]) >= 4
    h = next(x for x in d["heroes"] if x["is_local"])
    assert h["id"] == 223 and h["base_txt"].endswith("%") and h["est_txt"].endswith("%")
    assert [s["rarity"] for s in h["slots"]] == ["kPrismatic", "kGold", "kSilver"]
    assert all(s["rarity_cn"] in ("棱彩", "黄金", "白银") and s["name"] and s["lift"] for s in h["slots"])
    assert h["core"] == ["心之钢", "狂徒铠甲"]
    assert {s["name"] for s in h["synergy_items"]} == {"斯莫德", "厄运小姐"}


def test_draftwindow_follow_preview_and_follow_back(store):
    _app()
    win = DraftWindow({})
    payload = _payload(store, 1)
    win.apply_state(_state(payload))
    _app().processEvents()
    assert win.visible_now and not win.collapsed
    assert win.geometry().x() == 14 and win.geometry().y() == int(900 * 0.09)
    assert win.width() == DraftWindow.WIDTH
    assert win.preview_id is None
    # 跟随态：展示前 3 名 + 补上当前英雄（若不在前 3）
    rows = win._visible_rows()
    assert any(r.get("is_local") for r in rows)
    win.grab()
    heroes = [h for h in payload["heroes"]]
    local = next(h for h in heroes if h["is_local"])
    other = next(h for h in heroes if not h["is_local"])
    # 点其他英雄标签 → 预览其推荐（窗口变高为详情卡）
    h_follow = win.height()
    _click_hit(win, "hero", other["id"])
    assert win.preview_id == other["id"]
    assert win.height() != h_follow
    win.grab()
    # 预览态下「跟随我」按钮变为「回到我」，点击恢复
    _click_hit(win, "follow")
    assert win.preview_id is None
    assert win.height() == h_follow
    # 点自己标签 / 再次预览后点行内当前英雄，都恢复跟随
    win.preview_hero(other["id"])
    assert win.preview_id == other["id"]
    _click_hit(win, "follow")
    win.preview_hero(other["id"])
    win.preview_hero(local["id"])
    assert win.preview_id is None
    # 预览不存在的英雄无效果
    win.preview_hero(999999)
    assert win.preview_id is None
    win.close_for_session()


def test_draftwindow_new_payload_auto_follows_local(store):
    _app()
    win = DraftWindow({})
    payload = _payload(store, 1)
    win.apply_state(_state(payload))
    other = next(h for h in payload["heroes"] if not h["is_local"])
    win.preview_hero(other["id"])
    assert win.preview_id == other["id"]
    # 同一 session 但 LCU 数据变化（新 payload 对象）→ 自动回到跟随当前英雄
    d2 = copy.deepcopy(payload)
    win.apply_state(_state(d2))
    assert win.preview_id is None
    # 当前英雄换人（新 session）→ 跟随新的 local
    st2 = lcu.parse_select_state({"localPlayerCellId": 1,
                                  "myTeam": [{"cellId": 1, "championId": 10},
                                             {"cellId": 2, "championId": 223}],
                                  "benchChampions": [{"championId": 22}]})
    d3 = draft.overlay_state(store, st2, {"draft": {"overlay_rows": 3}})
    d3["session"] = 2
    win.preview_hero(next(h for h in d2["heroes"] if not h["is_local"])["id"])
    win.apply_state(_state(d3, (100, 50, 1280, 720)))
    assert win.preview_id is None
    assert win._local_id() == 10
    win.close_for_session()


def test_draftwindow_collapse_expand_and_geometry_clamp(store):
    _app()
    win = DraftWindow({})
    payload = _payload(store, 1)
    win.apply_state(_state(payload))
    _app().processEvents()
    h_expanded = win.height()
    # 收起成胶囊
    _click_hit(win, "collapse")
    assert win.collapsed and win.width() == DraftWindow.COLLAPSED_W and win.height() == DraftWindow.COLLAPSED_H
    # 再展开
    _click_hit(win, "collapse")
    assert not win.collapsed and win.width() == DraftWindow.WIDTH and win.height() == h_expanded
    # 拖动标题栏 → 位置改变
    x0, y0 = win.x(), win.y()
    QTest.mousePress(win, Qt.MouseButton.LeftButton, pos=QPoint(220, 16))
    QTest.mouseMove(win, QPoint(260, 46))
    QTest.mouseRelease(win, Qt.MouseButton.LeftButton, pos=QPoint(260, 46))
    _app().processEvents()
    assert win._offset[0] > 20 and win._offset[1] > 15
    assert win.x() > x0 and win.y() > y0
    # 拖出客户区 → 仍被限制在游戏客户区内
    win._offset = [5000.0, 5000.0]
    win._place()
    assert win.x() + win.width() <= 1600 - 6 + 1
    assert win.y() + win.height() <= 900 - 6 + 1
    # 收起态也能拖动
    win._offset = [0.0, 0.0]
    win._place()
    win.set_collapsed(True)
    _app().processEvents()
    QTest.mousePress(win, Qt.MouseButton.LeftButton, pos=QPoint(120, win.height() // 2))
    QTest.mouseMove(win, QPoint(150, win.height() // 2 + 20))
    QTest.mouseRelease(win, Qt.MouseButton.LeftButton, pos=QPoint(150, win.height() // 2 + 20))
    assert win._offset[0] > 10 and win._offset[1] > 5
    win.close_for_session()


def test_draftwindow_close_only_for_current_session(store):
    _app()
    win = DraftWindow({})
    payload = _payload(store, 1)
    win.apply_state(_state(payload))
    _app().processEvents()
    assert win.visible_now
    # × 关闭：本轮不再弹
    _click_hit(win, "close")
    assert not win.visible_now and win._session == 1
    win.apply_state(_state(payload))
    assert not win.visible_now
    win.apply_state(_state(copy.deepcopy(payload)))
    assert not win.visible_now
    # 临时不可见（切到别的程序）不影响关闭记忆；回来后仍关闭
    win.apply_state({"visible": False})
    win.apply_state(_state(payload))
    assert not win.visible_now
    # 新一轮选人（新 session）→ 自动恢复显示且回到默认跟随/展开
    other = next(h for h in payload["heroes"] if not h["is_local"])
    win._closed_session = 1
    d2 = copy.deepcopy(payload)
    d2["session"] = 2
    win._preview_id = other["id"]
    win._collapsed = True
    win.apply_state(_state(d2))
    _app().processEvents()
    assert win.visible_now and win.preview_id is None and not win.collapsed
    assert win.geometry().x() == 14
    # 非选人状态（无 draft）→ 隐藏
    win.apply_state({"visible": True, "rect": (0, 0, 1600, 900)})
    assert not win.visible_now
    win.close_for_session()


def test_home_routes_draft_state_to_draft_window(store, monkeypatch):
    from aramhelper import home as home_mod
    from aramhelper import winapi

    _app()
    monkeypatch.setattr(winapi, "acquire_mutex", lambda name: True)
    cfg = copy.deepcopy(load_config())
    cfg.setdefault("home", {})["auto_start"] = False
    cfg.setdefault("overlay", {})["enabled"] = True
    w = home_mod.HomeWindow(store, cfg)
    try:
        payload = _payload(store, 1)
        w._on_state(_state(payload))
        _app().processEvents()
        assert w.draftwin.visible_now
        assert w.overlay._shown is False           # 选人阶段穿透 overlay 不再重复画推荐
        other = next(h for h in payload["heroes"] if not h["is_local"])
        w.draftwin.preview_hero(other["id"])
        assert w.draftwin.preview_id == other["id"]
        # 进入对局（状态带 badges/sidebar 而无 draft）→ 浮窗收起，overlay 接管
        w._on_state({"visible": True, "rect": (0, 0, 1600, 900), "badges": [], "sidebar": None})
        _app().processEvents()
        assert not w.draftwin.visible_now
        assert w.overlay._shown is True
        # 关掉浮窗总开关 → 选人推荐浮窗也隐藏
        cfg["overlay"]["enabled"] = False
        w._on_state(_state(payload))
        _app().processEvents()
        assert not w.draftwin.visible_now
    finally:
        try:
            w.draftwin.close()
            w.overlay.close()
            w.sidebar.close()
            w.stop_assistant()
            w.close()
        except Exception:
            pass


def test_worker_select_session_epoch_and_draft_window_reopen(store, monkeypatch, tmp_path):
    """选人轮次编号：同一轮内不变；离开再进入 ChampSelect → session+1，关闭过的推荐浮窗自动恢复。"""
    from aramhelper import draft as draft_mod
    from aramhelper import winapi
    from aramhelper.app import HelperWorker

    _app()
    monkeypatch.setattr(draft_mod, "LOG_DIR", tmp_path)

    class FakeLcu:
        def __init__(self):
            self.ph = "ChampSelect"
            self.session = _session()
            self.last_error = ""

        def phase(self):
            return self.ph

        def champ_select_session(self):
            return self.session

    fg = winapi.WindowInfo(hwnd=1, title="League of Legends", pid=1, exe="LeagueClientUx.exe",
                           rect=(0, 0, 1600, 900), client_rect=(0, 0, 1600, 900))
    monkeypatch.setattr(winapi, "foreground_window", lambda: fg)
    monkeypatch.setattr(winapi, "is_iconic", lambda hwnd: False)
    states: list[dict] = []
    w = HelperWorker(store, {"draft": {}}, emit=states.append, console=False)
    w._lcu = FakeLcu()
    win = DraftWindow({})
    w._select_tick()
    d1 = states[-1]["draft"]
    assert d1["session"] == 1
    win.apply_state(states[-1])
    _app().processEvents()
    assert win.visible_now
    _click_hit(win, "close")
    assert not win.visible_now
    # 同一轮内刷新数据：session 不变，浮窗保持关闭
    w._lcu.session = {"localPlayerCellId": 2,
                      "myTeam": [{"cellId": 1, "championId": 901}, {"cellId": 2, "championId": 223}],
                      "benchChampions": [{"championId": 10}]}
    w._select_polled = 0.0
    w._select_tick()
    assert states[-1]["draft"]["session"] == 1
    win.apply_state(states[-1])
    assert not win.visible_now
    # 离开选人（对局开始）再进入 → 新轮次 session=2，浮窗自动恢复
    w._lcu.ph = "InProgress"
    w._select_polled = 0.0
    w._select_tick()
    w._lcu.ph = "ChampSelect"
    w._select_polled = 0.0
    w._select_tick()
    d2 = states[-1]["draft"]
    assert d2["session"] == 2 and d2 is not d1
    win.apply_state(states[-1])
    _app().processEvents()
    assert win.visible_now
    win.close_for_session()
    win.close()
