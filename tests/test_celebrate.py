"""神卡高光时刻：分级判定 / 联动进度 / 本局高光汇总 / 提示音 / 浮窗与侧边栏渲染 / 撤回。"""
from __future__ import annotations

import copy
import os
import time
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from aramhelper import celebrate, champguide, knowledge  # noqa: E402
from aramhelper.config import load_config  # noqa: E402

_APP = None


def _app():
    global _APP
    app = _app_instance()
    _APP = app
    return app


def _app_instance():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    if app is None:
        app = QApplication(["aram-helper-test-celebrate"])
        app.setStyle("Fusion")
    return app


def _cfg() -> dict:
    return copy.deepcopy(load_config())


def _snap(cname: str = "易"):
    return SimpleNamespace(local=SimpleNamespace(champion_name=cname, team="ORDER"))


# ------------------------------------------------------------------ 分级判定
def test_classify_t2_destined_example(store):
    kb = knowledge.get_kb()
    cid = store.match_champion("阿狸")
    cel = celebrate.classify_pick(store, kb, cid, 1388, cfg=_cfg())
    assert cel is not None
    assert cel["tier"] == 2 and cel["kind"] == "destined"
    assert cel["eyebrow"] == "命定 · 神卡" and cel["headline"] == "无限循环往复"
    assert "阿狸" in cel["sub"] and "本命 +" in cel["sub"] and "适配 95" in cel["sub"]
    assert cel["praise"] and cel["duration"] == pytest.approx(celebrate.T2_DURATION)
    assert cel["sound"] == "t2"


def test_classify_t3_ultra_core_double_combo(store):
    kb = knowledge.get_kb()
    cfg = _cfg()
    # 超级神卡：fit ≥ 98 且 lift ≥ +6%
    asc = store.match_champion("艾希")
    cel = celebrate.classify_pick(store, kb, asc, 2087, cfg=cfg)
    assert cel and cel["tier"] == 3 and cel["kind"] == "ultra"
    assert cel["eyebrow"] == "封神时刻 · 天选之子"
    assert cel["duration"] == pytest.approx(celebrate.T3_DURATION) and cel["sound"] == "t3"
    # 核心玩法成型（剑圣 秘术冲拳）
    yi = store.match_champion("易")
    c1 = celebrate.classify_pick(store, kb, yi, 1058, cfg=cfg)
    assert c1 and c1["tier"] == 3 and c1["kind"] == "core"
    assert c1["eyebrow"] == "封神时刻 · 核心玩法"
    assert c1["progress"] and c1["progress"]["title"] == "无限技能循环"
    assert c1["progress"]["have"] == 1 and c1["progress"]["missing"] == ["虚幻武器"]
    # 特殊联动凑齐（秘术冲拳 + 虚幻武器）
    c2 = celebrate.classify_pick(store, kb, yi, 1029, picks_before=[1058], cfg=cfg)
    assert c2 and c2["tier"] == 3 and c2["kind"] == "combo"
    assert c2["eyebrow"] == "封神时刻 · 特殊联动"
    assert c2["headline"] == "无限技能循环" and "秘术冲拳 + 虚幻武器" in c2["sub"]
    assert c2["praise"] == "无敌斩准备就绪！"
    assert c2["progress"]["complete"] is True and c2["progress"]["filled"] == 1.0
    # 本局第 2 张命定神卡 → 梅开二度
    ali = store.match_champion("阿狸")
    assert celebrate.classify_pick(store, kb, ali, 1388, cfg=cfg)["tier"] == 2
    d = celebrate.classify_pick(store, kb, ali, 1030, picks_before=[1388], cfg=cfg)
    assert d and d["tier"] == 3 and d["kind"] == "double"
    assert d["eyebrow"] == "封神时刻 · 梅开二度" and "第 2 张神卡" in d["sub"]


def test_classify_quiet_for_ordinary_and_switch(store):
    kb = knowledge.get_kb()
    cfg = _cfg()
    kaisa = store.match_champion("卡莎")
    # 不是本命（lift 为负）→ 安静
    assert celebrate.classify_pick(store, kb, kaisa, 1087, cfg=cfg) is None
    # 开关关闭 → 不出高光
    cfg["celebration"]["enabled"] = False
    assert celebrate.classify_pick(store, kb, store.match_champion("易"), 1058, cfg=cfg) is None
    # 阈值调高 → 原 T2 不再触发
    cfg2 = _cfg()
    cfg2["celebration"]["t2_fit"] = 99.9
    assert celebrate.classify_pick(store, kb, store.match_champion("阿狸"), 1388, cfg=cfg2) is None


# ------------------------------------------------------------------ 联动进度 / 汇总
def test_combo_progress_partial_and_complete(store):
    yi = store.match_champion("易")
    rows = celebrate.combo_progress(store, yi, [1058], limit=3)
    assert rows and rows[0]["title"] == "无限技能循环"
    assert rows[0]["have"] == 1 and rows[0]["need"] == 2 and rows[0]["complete"] is False
    assert rows[0]["missing"] == ["虚幻武器"] and rows[0]["filled"] == pytest.approx(0.5)
    rows2 = celebrate.combo_progress(store, yi, [1058, 1029], limit=3)
    assert rows2[0]["complete"] is True and rows2[0]["have"] == 2
    assert celebrate.combo_progress(store, yi, [], limit=3) == []


def test_run_summary_titles_and_luck(store):
    kb = knowledge.get_kb()
    cfg = _cfg()
    yi = store.match_champion("易")
    s = celebrate.run_summary(store, kb, yi, [1058, 1029], cfg=cfg)
    assert s["t3"] == 2 and s["t2"] == 0
    assert s["title"] == "欧皇附体"
    assert len(s["highlights"]) == 2
    assert s["highlights"][0]["kind"] == "core" and s["highlights"][1]["kind"] == "combo"
    assert s["luck_txt"].startswith("+") and s["luck"] > 0
    assert s["combos"] and s["combos"][0]["complete"] is True
    # 无高光：仍然给出真实欧气与「稳扎稳打」
    ks = store.match_champion("卡莎")
    s0 = celebrate.run_summary(store, kb, ks, [1087], cfg=cfg)
    assert s0["t2"] == 0 and s0["t3"] == 0 and s0["title"] == "稳扎稳打"
    assert s0["luck_txt"].startswith("-")
    # 联动成型但无高光阈值（仅进度合计）→ 联动大师
    d = champguide.build_sidebar(store, cfg, ks, [1087, 1054], kb=kb)
    assert d["run_summary"]["title"] == "联动大师"
    # 只有 T2 → 命定之人
    ali = store.match_champion("阿狸")
    s2 = celebrate.run_summary(store, kb, ali, [1388], cfg=cfg)
    assert s2["t2"] == 1 and s2["t3"] == 0 and s2["title"] == "命定之人"
    # 空已选
    empty = celebrate.run_summary(store, kb, yi, [], cfg=cfg)
    assert empty["title"] == "" and empty["highlights"] == []
    # 关闭开关后不再统计高光，但欧气仍真实
    cfg["celebration"]["enabled"] = False
    off = celebrate.run_summary(store, kb, yi, [1058, 1029], cfg=cfg)
    assert off["t3"] == 0 and off["t2"] == 0
    assert off["title"] == "联动大师"      # 关闭高光开关不抹掉真实联动进度，但不再计神卡


def test_sidebar_payload_includes_run_summary(store):
    yi = store.match_champion("易")
    d = champguide.build_sidebar(store, {}, yi, [1058, 1029])
    assert d["run_summary"]["t3"] == 2 and d["run_summary"]["title"] == "欧皇附体"
    d0 = champguide.build_sidebar(store, {}, yi, [])
    assert d0["run_summary"] == {}


# ------------------------------------------------------------------ 提示音
def test_wav_synthesis_format_and_play_switch(monkeypatch):
    wav2 = celebrate.build_wav(2)
    wav3 = celebrate.build_wav(3)
    assert wav2[:4] == b"RIFF" and wav2[8:12] == b"WAVE"
    assert wav3[:4] == b"RIFF" and 20000 < len(wav2) < len(wav3) < 60000
    import io
    import wave
    with wave.open(io.BytesIO(wav3), "rb") as w:
        assert w.getnchannels() == 1 and w.getsampwidth() == 2 and w.getframerate() == 22050
        frames = w.readframes(w.getnframes())
    # 不是静音：存在明显振幅
    import struct
    vals = struct.unpack(f"<{len(frames) // 2}h", frames)
    assert max(abs(v) for v in vals) > 5000
    # 关闭开关 → 不播放
    assert celebrate.play_cue(3, enabled=False) is False
    # 强制允许 offscreen 并替换播放器，验证 WAV 缓存落盘 + 按档位选择
    monkeypatch.setattr(celebrate, "_ALLOW_OFFSCREEN", True)
    played: list[str] = []
    monkeypatch.setattr(celebrate, "_play_file", lambda path: (played.append(path) or True))
    assert celebrate.play_cue(2, enabled=True) is True
    assert celebrate.play_cue(3, enabled=True) is True
    assert played and played[0].endswith("tier2.wav") and played[1].endswith("tier3.wav")
    assert all(os.path.exists(p) and os.path.getsize(p) > 10000 for p in played)
    assert celebrate.play_cue(2, enabled=False) is False


# ------------------------------------------------------------------ worker 接入
def test_worker_celebration_emit_sound_and_remove(store, monkeypatch):
    from aramhelper import winapi
    from aramhelper.app import HelperWorker

    calls: list[tuple] = []
    monkeypatch.setattr(celebrate, "play_cue", lambda tier=2, enabled=True: (calls.append((tier, enabled)) or True))
    cfg = {"overlay": {"enabled": True, "sidebar": False, "toast_seconds": 5}, "ocr": {}}
    w = HelperWorker(store, cfg, console=False)
    snap = _snap("易")
    w._record_pick(1058, "click", snap)
    assert w._celebration is not None
    cel = w._celebration
    assert cel["tier"] == 3 and cel["kind"] == "core" and cel["aug_id"] == 1058
    assert cel["start"] <= time.time() <= cel["until"]
    assert calls == [(3, True)]

    emitted: list[dict] = []
    w.emit = emitted.append
    win = winapi.WindowInfo(1, "League of Legends", 1, "league of legends.exe", (0, 0, 1920, 1080), (0, 0, 1920, 1080))
    w._emit_visible(win, time.time())
    st = emitted[-1]
    assert st["celebration"] and st["celebration"]["aug_id"] == 1058
    # 过期后 state 不再带 celebration
    w._emit_visible(win, cel["until"] + 0.1)
    assert emitted[-1]["celebration"] is None and w._celebration is None

    # 提示音开关独立：sound=False 时不播放
    calls.clear()
    w._record_pick(1029, "click", snap)
    assert w._celebration and w._celebration["kind"] == "combo"
    assert calls == [(3, True)]
    w._celebration = None
    calls.clear()
    cfg["celebration"] = {"sound": False}
    w2 = HelperWorker(store, copy.deepcopy(cfg), console=False)
    w2._record_pick(1058, "click", snap)
    assert w2._celebration is not None and calls == []

    # 手动移除已选 → 高光随之撤回、侧边栏缓存失效
    w3 = HelperWorker(store, {"overlay": {"enabled": True, "sidebar": True, "toast_seconds": 5},
                              "archetypes": {"max": 3}}, console=False)
    w3._current_cid = store.match_champion("易")
    w3._record_pick(1058, "click", snap)
    assert w3._celebration is not None
    assert w3._sidebar_payload()["run_summary"]["t3"] == 1
    assert w3.remove_pick(1058) is True
    assert w3._celebration is None
    assert w3._sidebar_payload()["run_summary"] == {}
    # 新开一局重置
    w._celebration = {"aug_id": 1}
    w._reset_game()
    assert w._celebration is None


# ------------------------------------------------------------------ 离屏渲染
def _celebration_payload(store, tier_cname: str = "易", picks=(1058, 1029), aid: int = 1029) -> dict:
    kb = knowledge.get_kb()
    cid = store.match_champion(tier_cname)
    before = [x for x in picks if x != aid]
    cel = celebrate.classify_pick(store, kb, cid, aid, picks_before=before, cfg=_cfg())
    assert cel is not None
    cel = dict(cel)
    cel["start"] = 100.0
    cel["until"] = 100.0 + float(cel["duration"])
    cel["center"] = {"cx": 860.0, "top": 360.0, "w": 200.0, "h": 120.0}
    return cel


def _render_cel(store, cel: dict, now: float, W: int = 1706, H: int = 960):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter
    from aramhelper.overlay import OverlayWindow

    _app()
    win = OverlayWindow({"overlay": {}})
    img = QImage(W, H, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    win._paint_celebration(p, float(W), float(H), cel, now)
    p.end()
    return img, win


def _opaque_count(img, amin: int = 1) -> int:
    n = 0
    for y in range(0, img.height(), 6):
        for x in range(0, img.width(), 6):
            if ((img.pixel(x, y) >> 24) & 0xFF) >= amin:
                n += 1
    return n


def test_overlay_celebration_phases_render(store):
    t3 = _celebration_payload(store)
    assert t3["duration"] == pytest.approx(1.65)
    img_hold, _w1 = _render_cel(store, t3, 100.25)
    img_burst, _w2 = _render_cel(store, t3, 100.70)
    img_tail, _w3 = _render_cel(store, t3, 101.35)
    img_after, _w4 = _render_cel(store, t3, 101.80)
    n_hold, n_burst, n_tail = _opaque_count(img_hold), _opaque_count(img_burst), _opaque_count(img_tail)
    s_hold = _opaque_count(img_hold, 80)
    assert n_hold > 0 and n_burst > 0 and n_tail > 0
    assert n_hold > n_burst                # 屏息阶段是整屏轻压暗
    assert s_hold > 0 and _opaque_count(img_burst, 80) > s_hold      # 爆发阶段高亮元素最多
    assert _opaque_count(img_after) == 0          # 结束后不再绘制
    # 爆发帧有金橙色调（红通道明显高于蓝通道）
    gold = 0
    for y in range(0, img_burst.height(), 8):
        for x in range(0, img_burst.width(), 8):
            px = img_burst.pixel(x, y)
            a = (px >> 24) & 0xFF
            r = (px >> 16) & 0xFF
            b = px & 0xFF
            if a > 60 and r > b + 40:
                gold += 1
    assert gold > 30

    # T2 也正常渲染（短一些、更克制）
    t2 = _celebration_payload(store, "阿狸", picks=(1388,), aid=1388)
    assert t2["tier"] == 2 and t2["duration"] == pytest.approx(1.30)
    img2, _ = _render_cel(store, t2, 100.65)
    assert _opaque_count(img2) > 0

    # 无 progress 的高光（超神卡）也能画
    t3b = _celebration_payload(store, "艾希", picks=(2087,), aid=2087)
    img3, _ = _render_cel(store, t3b, 100.70)
    assert _opaque_count(img3) > 0

    # 动画定时器仅在 celebration 有效期间运行
    win = _w2
    now = time.time()
    win._state = {"visible": True, "celebration": {"start": now, "until": now + 1.3}}
    win._sync_anim()
    assert win._anim.isActive()
    win._state = {"visible": True, "celebration": {"start": now - 3.0, "until": now - 1.0}}
    win._sync_anim()
    assert not win._anim.isActive()
    win._state = {"visible": False}
    win._sync_anim()
    assert not win._anim.isActive()


def test_sidebar_renders_highlights_block(store):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter
    from aramhelper.sidebar import SidebarWindow

    _app()
    cfg = _cfg()
    cfg["overlay"]["enabled"] = True
    cfg["overlay"]["sidebar"] = True
    cfg["overlay"]["sidebar_expanded"] = True
    yi = store.match_champion("易")
    payload = champguide.build_sidebar(store, cfg, yi, [1058, 1029])
    payload_empty = champguide.build_sidebar(store, cfg, yi, [])
    sb = SidebarWindow(cfg)
    sb.apply_state({"visible": True, "rect": (0, 0, 1920, 1080), "sidebar": payload})
    _app().processEvents()
    h_with = sb._expanded_height()
    assert sb.height() == h_with
    sb.apply_state({"visible": True, "rect": (0, 0, 1920, 1080), "sidebar": payload_empty})
    _app().processEvents()
    assert sb._expanded_height() < h_with          # 本局高光两行占位
    # 实际渲染不抛异常且画面非空
    sb.apply_state({"visible": True, "rect": (0, 0, 1920, 1080), "sidebar": payload})
    _app().processEvents()
    img = QImage(sb.width(), sb.height(), QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    sb.render(img)
    assert _opaque_count(img) > 100
    sb.apply_state({"visible": False})
