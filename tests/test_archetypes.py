"""英雄流派（出装/玩法分组，来自 itemClusters.groups）测试。"""
from __future__ import annotations

import time

from aramhelper import archetypes, build, winapi
from aramhelper.app import HelperWorker


def test_list_archetypes_tahm(store):
    archs = archetypes.list_archetypes(store, 223, {})
    assert len(archs) == 3
    assert archs[0].name == "混伤命中 / 坦克"
    assert archs[0].tag == "主流" and archs[0].strong
    # 按选取率降序
    picks = [a.pick for a in archs]
    assert picks == sorted(picks, reverse=True)
    assert archs[0].core == ["心之钢", "狂徒铠甲"]
    assert archs[0].continuation[:2] == ["黄昏与黎明", "裂隙制造者"]
    assert archs[0].boots == "轻灵之靴"
    # 第三套「坦克 / 心之钢」lift 明显为负 → 偏弱
    assert archs[2].tag == "偏弱" and archs[2].lift < -0.02
    assert all(a.wr > 0.4 and a.games > 1000 for a in archs)


def test_list_archetypes_limits_and_empty(store):
    one = archetypes.list_archetypes(store, 223, {"archetypes": {"max": 1}})
    assert len(one) == 1
    assert archetypes.list_archetypes(store, 0, {}) == []
    assert archetypes.list_archetypes(store, 999999, {}, fetch=False) == []


def test_overlay_state_and_build_panel(store):
    st = archetypes.overlay_state(store, 223, {})
    assert st is not None
    assert "塔姆" in st["title"] and "AramMeta" in st["footer"]
    assert len(st["rows"]) == 3
    r0 = st["rows"][0]
    assert r0["rank"] == 1 and r0["tag"] == "主流" and r0["weak"] is False
    assert r0["stats"] == "选67% · 胜55.1%"
    assert r0["core"] == "核心 心之钢 + 狂徒铠甲"
    assert r0["next"].startswith("后续 黄昏与黎明")
    assert st["rows"][2]["weak"] is True

    # 阵亡出装面板也带当前主流流派
    adv = build.advise_build(store, 223, owned_ids=[], enemy_champion_ids=[], cfg={})
    assert adv is not None
    lines = adv.panel_lines()
    assert lines[0].startswith("流派：混伤命中 / 坦克")
    assert "选67%" in lines[0]


def test_overlay_style_and_structured_rows(store):
    st = archetypes.overlay_state(store, 223, {})
    assert st["style"] == "hextech" and st["champion"] == "塔姆"
    st2 = archetypes.overlay_state(store, 223, {"archetypes": {"style": "glass"}})
    assert st2["style"] == "glass"
    st3 = archetypes.overlay_state(store, 223, {"archetypes": {"style": "nonsense"}})
    assert st3["style"] == "hextech"          # 非法值回退默认
    r0 = st2["rows"][0]
    assert r0["pick"] > 0.5 and 0.5 < r0["wr"] < 0.6
    assert r0["core_items"] == ["心之钢", "狂徒铠甲"]
    assert r0["next_items"][-1] == "轻灵之靴" and r0["boots"] == "轻灵之靴"
    # 没有结构化字段的旧数据也能兜底解析（overlay 里的绘图取值函数）
    from aramhelper import overlay
    assert overlay._arch_core_items({"core": "核心 A + B"}) == ["A", "B"]
    assert overlay._arch_next_items({"next": "后续 X → Y"}) == ["X", "Y"]


def _render_archetypes_png(store, style, out_path, W=1706, H=960):
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtWidgets import QApplication

    from aramhelper.overlay import OverlayWindow

    app = QApplication.instance()
    if app is None:
        app = QApplication(["aram-helper-test"])
        _render_archetypes_png._app = app     # 保活，避免 QApplication 被回收
    win = OverlayWindow({"archetypes": {"style": style}})
    img = QImage(W, H, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    st = archetypes.overlay_state(store, 223, {"archetypes": {"style": style}})
    win._paint_archetypes(p, W, H, st)
    p.end()
    assert img.save(str(out_path))
    return W, H


def test_archetype_styles_render_left_safe_area(store, tmp_path):
    """三种流派皮肤都能离屏画出内容，且面板留在左侧安全区（不挡中间三张卡）。"""
    from PIL import Image

    for style in ("hextech", "glass", "hud"):
        out = tmp_path / f"arch_{style}.png"
        W, H = _render_archetypes_png(store, style, out)
        im = Image.open(out).convert("RGBA")
        bbox = im.getchannel("A").getbbox()
        assert bbox is not None, style
        left, top, right, bottom = bbox
        assert left <= 20 and top <= 120, (style, bbox)
        assert right <= int(W * 0.235), (style, bbox)       # 卡面从 ~0.24W 开始
        assert bottom <= int(H * 0.50), (style, bbox)
        assert right - left >= 300, (style, bbox)


def test_worker_archetypes_only_while_cards_visible(store):
    w = HelperWorker(store, {"archetypes": {"max": 3}}, emit=lambda _s: None, console=False)
    st = w._archetype_state(223)
    assert st is not None and len(st["rows"]) == 3
    # 同一英雄同一局只解析/打印一次（返回同一对象）
    assert w._archetype_state(223) is st

    emitted: list[dict] = []
    w.emit = emitted.append
    win = winapi.WindowInfo(1, "League of Legends", 1, "league of legends.exe",
                           (0, 0, 1920, 1080), (0, 0, 1920, 1080))
    w._arch_current = st
    w._cards_seen_at = time.time()
    w._emit_visible(win, time.time())
    assert emitted[-1]["archetypes"] is st

    # 卡面消失（超 3 秒）→ 流派面板不再下发
    w._cards_seen_at = time.time() - 10
    w._emit_visible(win, time.time())
    assert emitted[-1]["archetypes"] is None
