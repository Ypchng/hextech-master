"""v1.4.1 回归：选卡提示恢复旧版语义色（不受皮肤影响）+ 小蜜蜂/虚幻武器联动 + 选卡点击诊断。"""
from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from aramhelper import celebrate, combos, knowledge, overlay, selfpick, theme, winapi  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
_APP = None


def _app():
    global _APP
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    if app is None:
        app = QApplication(["aram-helper-test-v141"])
        app.setStyle("Fusion")
    _APP = app
    return app


# ------------------------------------------------------------------ 卡面配色
def test_badge_colors_restored_semantic():
    best = overlay._BADGE_COLORS["best"][0]
    second = overlay._BADGE_COLORS["second"][0]
    low = overlay._BADGE_COLORS["low"][0]
    assert best[1] > best[0] + 60 and best[1] > best[2] + 40     # 推荐 = 绿
    assert max(second[:3]) - min(second[:3]) <= 16                # 一般 = 灰
    assert low[0] > low[1] + 60 and low[0] > low[2] + 60          # 偏弱 = 红
    syn = overlay._NOTE_COLORS["synergy"]
    assert syn[3][1] > syn[3][0] and syn[3][1] > syn[3][2]        # 绝配 = 青绿


def test_overlay_badge_colors_stay_fixed_under_lol_theme():
    """LOL 皮肤下卡面徽章仍是 绿/灰/红（不再被主题映射成金色/深蓝）。"""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPixmap

    app = _app()
    app.processEvents()
    theme.set_current("lol")
    try:
        win = overlay.OverlayWindow({})
        W, H = 900, 420
        state = {
            "visible": True,
            "badges": [
                {"cx": 160, "top": 150, "text": "#1 推荐 +6.2%", "kind": "best"},
                {"cx": 450, "top": 150, "text": "#2 +1.5%", "kind": "second"},
                {"cx": 740, "top": 150, "text": "#3 -5.0%", "kind": "low"},
            ],
            "toast": None,
        }
        win._state = state
        win._dpr = 1.0
        win._geom = (0, 0, W, H)
        win.resize(W, H)
        pix = QPixmap(W, H)
        pix.fill(Qt.GlobalColor.transparent)
        win.render(pix)
        img = pix.toImage()
        want = {"best": (24, 148, 88), "second": (38, 42, 52), "low": (150, 48, 48)}
        got = {k: 0 for k in want}
        for yy in range(0, H, 1):
            for xx in range(0, W, 1):
                c = img.pixelColor(xx, yy)
                if c.alpha() < 200:
                    continue
                rgb = (c.red(), c.green(), c.blue())
                for k, t in want.items():
                    if all(abs(a - b) <= 3 for a, b in zip(rgb, t)):
                        got[k] += 1
        for k in want:
            assert got[k] > 20, f"LOL 皮肤下 {k} 徽章应保持固定语义色 {want[k]}，实际命中 {got[k]} 像素"
        win.deleteLater()
    finally:
        theme.set_current("aurora")


# ------------------------------------------------------------------ 联动 & 高光
def test_honey_ethereal_combo_and_kaisa_highlights(store):
    assert len(combos._runtime(store)) == len(combos.COMBOS) >= 9
    d = combos.combo_by_pair(store, 3086, 1029, "卡莎")
    assert d is not None and d["id"] == "honey-ethereal"
    assert d["title"] == "蜂巢双效" and d["champ_hype"] is True and "电浆" in d["hype"]
    other = combos.combo_by_pair(store, 1029, 3086, "塔姆")
    assert other["id"] == "honey-ethereal" and other["champ_hype"] is False
    assert any(c["id"] == "honey-ethereal" for c in combos.active(store, [3086, 1029], "卡莎"))

    kb = knowledge.get_kb()
    cid = store.match_champion("卡莎")
    # 卡莎拿到小蜜蜂：核心玩法 T3 高光
    cel1 = celebrate.classify_pick(store, kb, cid, 3086, picks_before=[])
    assert cel1 and cel1["tier"] == 3 and cel1["kind"] == "core" and cel1["headline"] == "小蜜蜂核心"
    # 先小蜜蜂、后虚幻武器：凑齐「蜂巢双效」=> T3 联动高光
    cel2 = celebrate.classify_pick(store, kb, cid, 1029, picks_before=[3086])
    assert cel2 and cel2["tier"] == 3 and cel2["kind"] == "combo"
    assert cel2["combo"]["id"] == "honey-ethereal" and "蜂巢" in cel2["headline"]


# ------------------------------------------------------------------ 选卡点击诊断
def test_click_counter_and_diagnostics():
    seq = {"st": 0x8001}

    def key_state():
        st = seq["st"]
        seq["st"] = 0
        return st

    cw = winapi.ClickWatcher(interval=0.005, key_state=key_state, cursor=lambda: (100, 200))
    cw._sample(1.0)
    assert cw.total == 1 and cw.drain() == [(1.0, 100.0, 200.0)]
    cw._sample(2.0)
    assert cw.total == 1                       # 无按键不增长，drain 不清累计

    class _W:
        total = 3
        alive = True

        def drain(self):
            return []

    tr = selfpick.ClickPickTracker(watcher=_W())
    tr.poll(now=10.0)
    txt = tr.describe()
    assert "监听累计 3 次" in txt
    assert isinstance(winapi.is_admin(), bool)


def test_frozen_boot_requests_admin():
    src = (ROOT / "main.py").read_text(encoding="utf-8")
    assert "relaunch_as_admin" in src and "--smoke" in src and "--no-elevate" in src
    assert winapi.relaunch_as_admin([]) is False   # 非打包模式绝不弹 UAC
