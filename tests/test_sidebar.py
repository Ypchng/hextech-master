"""流派侧边栏 / 一句话爽点 / 开箱自检 / 首次引导 / OCR 语言兜底 测试。"""
from __future__ import annotations

import copy
import os
import sys
import time
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

from aramhelper import champguide, combos, knowledge, ocr, preflight, winapi  # noqa: E402
from aramhelper.app import HelperWorker  # noqa: E402
from aramhelper.config import load_config  # noqa: E402

_APP = None


def _app() -> QApplication:
    global _APP
    app = QApplication.instance()
    if app is None:
        app = QApplication(["aram-helper-test-sidebar"])
        app.setStyle("Fusion")
    _APP = app
    return app


# ---------------------------------------------------------------- 数据模型
def test_sidebar_model_tahm_basic(store):
    kb = knowledge.get_kb()
    d = champguide.build_sidebar(store, {"archetypes": {"max": 3}}, 223, [], kb=kb)
    assert d["champion"] == "塔姆" and d["title"] == "河流之王"
    assert d["archs"] and d["archs"][0]["rank"] == 1 and d["archs"][0]["tag"] == "主流"
    assert d["archs"][0]["core"] == ["心之钢", "狂徒铠甲"]
    assert "轻灵之靴" in d["archs"][0]["next"]
    assert d["augments"] and d["augments"][0]["name"] == "小蜜蜂！！！"
    assert d["augments"][0]["lift_txt"].startswith("+")
    assert d["hype"] and d["hype_sub"]
    assert "心之钢" in d["hype"]
    assert d["picks"] == []
    assert champguide.build_sidebar(store, {}, None) is None
    assert champguide.build_sidebar(store, {}, 999999) is None


def test_sidebar_model_yi_combo_hype_and_next(store):
    kb = knowledge.get_kb()
    cid = store.match_champion("易")
    d = champguide.build_sidebar(store, {}, cid, [], kb=kb)
    # 专属联动台词优先
    assert d["hype"] == "无敌斩准备就绪！"
    assert "秘术冲拳" in d["hype_sub"] and "虚幻武器" in d["hype_sub"]
    assert d["combo"] and d["combo"]["title"] == "无限技能循环" and d["combo"]["owned"] is False
    # 已选 秘术冲拳 + 虚幻武器 → 已成型；下一步优先推荐特殊联动搭档（踢踏舞/全自动叠移速）
    d2 = champguide.build_sidebar(store, {}, cid, [1058, 1029], kb=kb)
    assert d2["combo"]["owned"] is True
    assert [p["name"] for p in d2["picks"]] == ["秘术冲拳", "虚幻武器"]
    nxt = d2["next"]
    assert nxt and nxt[0]["special"] and "全自动叠移速" in nxt[0]["combo_title"]


def test_sidebar_model_kaisa_typhoon_duality(store):
    cid = store.match_champion("卡莎")
    d = champguide.build_sidebar(store, {}, cid, [1087])
    # 已拿台风 → 下一步重点提示 物法皆修（双倍双修）
    assert d["next"] and d["next"][0]["name"] == "物法皆修"
    assert d["next"][0]["special"] and d["next"][0]["combo_title"] == "双倍双修"
    assert d["picks"] == [{"id": 1087, "name": "台风", "rarity": "kSilver"}]
    # 推荐海克斯星标联动
    assert any(a["star"] for a in d["augments"])


def test_play_hype_non_combo_champion(store):
    cid = store.match_champion("塔姆")
    hype, sub = champguide.play_hype(store, cid)
    assert "心之钢" in hype and "核心 心之钢 + 狂徒铠甲" in sub


# ------------------------------------------------------------ worker 下发
def _win(tmp_rect=(0, 0, 1920, 1080)):
    return winapi.WindowInfo(1, "League of Legends", 1, "league of legends.exe", tmp_rect, tmp_rect)


def test_worker_emits_sidebar_and_caches(store):
    w = HelperWorker(store, {"overlay": {"sidebar": True}, "archetypes": {"max": 3}},
                     emit=lambda _s: None, console=False)
    emitted: list[dict] = []
    w.emit = emitted.append
    w._current_cid = store.match_champion("易")
    w._emit_visible(_win(), time.time())
    sb1 = emitted[-1]["sidebar"]
    assert sb1 and sb1["champion"] == "易" and sb1["hype"] == "无敌斩准备就绪！"
    # 英雄与已选都没变 → 复用缓存对象
    w._emit_visible(_win(), time.time())
    assert emitted[-1]["sidebar"] is sb1
    # 已选变化 → 重新生成
    w._self_picks.extend([1058, 1029])
    w._emit_visible(_win(), time.time())
    sb2 = emitted[-1]["sidebar"]
    assert sb2 is not sb1 and sb2["combo"]["owned"] is True
    assert w._sidebar_payload() is sb2
    # 设置里关掉侧边栏 → 不下发
    w.cfg["overlay"]["sidebar"] = False
    w._emit_visible(_win(), time.time())
    assert emitted[-1]["sidebar"] is None


# ---------------------------------------------------------- 侧边栏窗口交互
def _cfg(expanded: bool = False):
    cfg = copy.deepcopy(load_config())
    cfg.setdefault("overlay", {})["enabled"] = True
    cfg["overlay"]["sidebar"] = True
    cfg["overlay"]["sidebar_expanded"] = expanded
    return cfg


def test_sidebar_window_toggle_persist_and_click(store):
    _app()
    from aramhelper.sidebar import SidebarWindow

    persisted: list[bool] = []
    cfg = _cfg(False)
    sb = SidebarWindow(cfg, on_persist=persisted.append)
    payload = champguide.build_sidebar(store, cfg, store.match_champion("易"), [1058, 1029])
    sb.apply_state({"visible": True, "rect": (0, 0, 1920, 1080), "sidebar": payload})
    _app().processEvents()
    assert sb._shown and not sb.expanded
    assert sb.width() == SidebarWindow.COLLAPSED_W
    assert sb.x() == 1920 - 44 - 10 and sb.y() == int(1080 * 0.13)
    sb.grab()  # 触发 paintEvent 建立点击热区
    assert sb._hits and sb._hits[-1][1] == "toggle"

    # 点收起的竖条 → 展开，并写入配置 + 回调持久化
    QTest.mouseClick(sb, Qt.MouseButton.LeftButton, pos=QPoint(20, 60))
    _app().processEvents()
    assert sb.expanded and persisted == [True]
    assert cfg["overlay"]["sidebar_expanded"] is True
    assert sb.width() == SidebarWindow.EXPANDED_W
    assert sb.height() == sb._expanded_height()
    assert sb.x() == 1920 - SidebarWindow.EXPANDED_W - 10

    # 展开态：切流派标签
    sb.grab()
    arch_hits = [h for h in sb._hits if h[1] == "arch"]
    assert len(arch_hits) >= 2
    QTest.mouseClick(sb, Qt.MouseButton.LeftButton, pos=arch_hits[1][0].center().toPoint())
    _app().processEvents()
    assert sb._arch_idx == 1

    # 点「收起 ›」→ 折叠回去
    sb.grab()
    tg = next(h for h in sb._hits if h[1] == "toggle")[0]
    QTest.mouseClick(sb, Qt.MouseButton.LeftButton, pos=tg.center().toPoint())
    _app().processEvents()
    assert not sb.expanded and persisted == [True, False]
    assert cfg["overlay"]["sidebar_expanded"] is False
    assert sb.width() == SidebarWindow.COLLAPSED_W

    # 游戏后台/浮窗关闭 → 自动隐藏
    sb.apply_state({"visible": False})
    assert sb._shown is False
    # 侧边栏开关关掉 → 即使收到状态也不显示
    cfg["overlay"]["sidebar"] = False
    sb.apply_state({"visible": True, "rect": (0, 0, 1920, 1080), "sidebar": payload})
    assert sb._shown is False


# ---------------------------------------------------------- 开箱自检 / 引导
def test_preflight_checks_and_summary(store, monkeypatch):
    kb = knowledge.get_kb()
    data = preflight.check_data(store, kb)
    assert data["ok"] and data["level"] == "ok"
    assert "海克斯 239" in data["detail"] and "图标 239" in data["detail"]

    monkeypatch.setattr(ocr, "self_check", lambda lang="zh-Hans": (True, "zh-Hans-CN"))
    ok_ocr = preflight.check_ocr({"ocr": {"lang": "zh-Hans"}})
    assert ok_ocr["ok"] and "已自动适配" in ok_ocr["detail"]
    monkeypatch.setattr(ocr, "self_check", lambda lang="zh-Hans": (False, "系统未安装中文 OCR 语言包"))
    bad_ocr = preflight.check_ocr({})
    assert not bad_ocr["ok"] and bad_ocr["level"] == "error" and "光学字符识别" in bad_ocr["detail"]

    checks = preflight.run_checks(store, {"overlay": {"enabled": True, "sidebar": True}},
                                  kb, running=False, mutex_ok=True, league_running=False)
    keys = [c["key"] for c in checks]
    assert keys == ["data", "ocr", "assistant", "overlay", "game", "display"]
    assert preflight.has_error(checks)
    assert "自检 2 项需注意" in preflight.summary_line(checks)
    monkeypatch.setattr(ocr, "self_check", lambda lang="zh-Hans": (True, "zh-Hans"))
    checks2 = preflight.run_checks(store, {"overlay": {"enabled": True, "sidebar": True}},
                                   kb, running=True, mutex_ok=True, league_running=True)
    assert not preflight.has_error(checks2)
    assert preflight.summary_line(checks2).startswith("开箱自检全部通过")


def test_first_run_dialog_and_guided_flag(monkeypatch):
    from aramhelper import home as home_mod
    from aramhelper.data import DataStore

    _app()
    store = DataStore().load()
    monkeypatch.setattr(winapi, "acquire_mutex", lambda name: True)
    monkeypatch.setattr(home_mod, "save_config", lambda cfg, path=None: True)
    monkeypatch.setattr(ocr, "self_check", lambda lang="zh-Hans": (True, "zh-Hans"))
    cfg = copy.deepcopy(load_config())
    cfg.setdefault("home", {})["auto_start"] = False
    cfg["home"]["guided"] = False
    w = home_mod.HomeWindow(store, cfg)
    try:
        # 首页展示首次使用引导条
        w.page_home.refresh_status()
        assert w.page_home.ob_frame.isHidden() is False
        assert "首次使用" in w.page_home.ob_text.text()
        dlg = home_mod.FirstRunDialog(w, w)
        texts = "\n".join(l.text() for l in dlg.findChildren(QLabel))
        assert "开箱即用" in texts and "三步上手" in texts and "开箱自检" in texts
        assert "无需试玩" in texts or "不用试玩" in texts
        assert "内置数据" in texts and "OCR" in texts
        assert "□" not in texts
        # 点「开始使用」→ 写入 guided 标记，首页引导条收起（助手在跑且自检无问题时）
        w.worker = SimpleNamespace(is_alive=lambda: True, stop=lambda: None, join=lambda *_: None)
        dlg.btn_go.click()
        assert w.cfg["home"]["guided"] is True
        w.page_home.refresh_status()
        assert w.page_home.ob_frame.isHidden() is True
        w.worker = None
    finally:
        try:
            w.stop_assistant()
            w.close()
        except Exception:
            pass


def test_ocr_language_fallback(monkeypatch):
    calls: list[str] = []

    def fake_recognize_pil_sync(img, lang="en"):
        calls.append(lang)
        if lang == "zh-Hans":
            raise RuntimeError("no zh-Hans pack")
        return {"lines": []}

    monkeypatch.setitem(sys.modules, "winocr", SimpleNamespace(recognize_pil_sync=fake_recognize_pil_sync))
    monkeypatch.setattr(ocr, "_LANG_OK", {})
    from PIL import Image

    assert ocr.recognize(Image.new("RGB", (32, 16), "white"), lang="zh-Hans", upscale=1.0) == []
    assert ocr._LANG_OK["zh-Hans"] == "zh-Hans-CN"
    # 记住可用标签后不再重复试错
    calls.clear()
    ocr.recognize(Image.new("RGB", (32, 16), "white"), lang="zh-Hans", upscale=1.0)
    assert calls == ["zh-Hans-CN"]
    assert ocr.self_check("zh-Hans") == (True, "zh-Hans-CN")


# ----------------------------------------- 动态出装 / 海克斯搭配建议（2026-12-17）
def test_sidebar_dynamic_build_and_augment_advice(store):
    cid = store.match_champion("卡莎")
    d0 = champguide.build_sidebar(store, {}, cid, [1087])
    # 选了台风 → 自动切到「攻速命中」流派（而不是默认第一个 AP 爆发），并给双修搭配思路
    assert d0["current"] == 2 and d0["archs"][2]["name"].startswith("攻速命中")
    assert d0["style"] == "暴击/攻速流"
    assert "双倍双修" in d0["advice"] and "物法皆修" in d0["advice"]
    assert d0["next"] and d0["next"][0]["name"] == "物法皆修" and d0["next"][0]["special"]
    names = [a["name"] for a in d0["augments"]]
    assert "物法皆修" in names and names.index("物法皆修") < 3      # 联动+核心搭档加分后被提到前面
    wu = next(a for a in d0["augments"] if a["name"] == "物法皆修")
    assert wu["star"] == "双倍双修" and ("联动" in wu["why"] or "核心搭档" in wu["why"])
    assert any("契合" in (a.get("why") or "") for a in d0["augments"])

    # 已出核心装 → 标出 ✓、给「下一件」、敌方偏物理/法系给对应提示
    item_map = {v.get("name"): int(k) for k, v in store.items.items()}
    guinsoo = item_map["鬼索的狂暴之刃"]
    d1 = champguide.build_sidebar(store, {}, cid, [1087], owned_items=[guinsoo],
                                  enemy_ids=[store.match_champion("易"), store.match_champion("皮城女警")])
    a = d1["archs"][d1["current"]]
    assert a["hint"].startswith("已出核心") and any(c["owned"] for c in a["core_view"])
    assert a["next_label"] == "下一件"
    assert a["next_view"][0] not in [c["name"] for c in a["core_view"] if c["owned"]]
    assert d1["enemy_note"] and ("物理" in d1["enemy_note"] or "法系" in d1["enemy_note"])


def test_sidebar_current_reset_vs_user_tab_and_renders(store):
    _app()
    from aramhelper.sidebar import SidebarWindow

    cfg = _cfg(False)
    cfg["overlay"]["sidebar_expanded"] = True
    sb = SidebarWindow(cfg)
    cid = store.match_champion("卡莎")
    d = champguide.build_sidebar(store, cfg, cid, [1087])
    sb.apply_state({"visible": True, "rect": (0, 0, 1920, 1080), "sidebar": d})
    _app().processEvents()
    assert sb._arch_idx == 2 and sb.expanded
    assert sb.height() == sb._expanded_height()
    sb.grab()                                          # 含思路行/核心✓/下一件也能正常画
    # 用户手动切回 #1 后，同一份数据重发不能抢走选择
    tab0 = next(h for h in sb._hits if h[1] == "arch" and h[2] == 0)
    QTest.mouseClick(sb, Qt.MouseButton.LeftButton, pos=tab0[0].center().toPoint())
    _app().processEvents()
    assert sb._arch_idx == 0
    sb.apply_state({"visible": True, "rect": (0, 0, 1920, 1080), "sidebar": d})
    assert sb._arch_idx == 0
    # 数据更新（新 payload 对象）→ 重新跳到推荐流派
    d2 = dict(d)
    sb.apply_state({"visible": True, "rect": (0, 0, 1920, 1080), "sidebar": d2})
    assert sb._arch_idx == d2["current"]
    sb.apply_state({"visible": False})
