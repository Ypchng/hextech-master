"""主页面（headless / offscreen）测试：页面构建、导航、筛选、设置保存。"""
from __future__ import annotations

from types import SimpleNamespace

import copy
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from aramhelper import home as home_mod  # noqa: E402
from aramhelper import winapi  # noqa: E402
from aramhelper.config import load_config  # noqa: E402

_APP = None


def _app() -> QApplication:
    global _APP
    app = QApplication.instance()
    if app is None:
        app = QApplication(["aram-helper-test-home"])
        app.setStyle("Fusion")
    _APP = app
    return app


@pytest.fixture()
def win(store, monkeypatch):
    _app()
    monkeypatch.setattr(winapi, "acquire_mutex", lambda name: True)
    cfg = copy.deepcopy(load_config())
    cfg.setdefault("home", {})["auto_start"] = False
    w = home_mod.HomeWindow(store, cfg)
    w.resize(1220, 780)
    yield w
    try:
        w.stop_assistant()
        w.close()
    except Exception:
        pass


def test_home_pages_and_navigation(win, store):
    assert win.stack.count() == 5
    assert (win.idx_home, win.idx_live, win.idx_augs, win.idx_champs, win.idx_settings) == (0, 1, 2, 3, 4)
    assert isinstance(win.page_live, home_mod.LivePage)
    assert win.assistant_running() is False

    win.goto_page(win.idx_augs)
    assert win.stack.currentIndex() == win.idx_augs and win.nav_btns[win.idx_augs].isChecked()

    bees = next(a for a in store.augments.values() if "小蜜蜂" in a.name)
    win.goto_augment(bees.id)
    row = win.page_augs.list.currentRow()
    assert row >= 0 and win.page_augs._rows[row] == bees.id
    assert win.page_augs._host is not None

    # 稀有度筛选
    win.page_augs.set_filter("kPrismatic")
    assert win.page_augs._rows
    assert all(store.augment(aid).rarity == "kPrismatic" for aid in win.page_augs._rows)
    win.page_augs.set_filter("")
    win.page_augs.search.setText("小蜜蜂")
    assert any("小蜜蜂" in store.augment(aid).name for aid in win.page_augs._rows)
    assert all("小蜜蜂" in store.augment(aid).name or "小蜜蜂" in store.augment(aid).desc
               for aid in win.page_augs._rows)
    win.goto_augment(bees.id)  # 跳转时自动清空筛选与搜索
    assert win.page_augs.search.text() == ""
    assert win.page_augs._rows[win.page_augs.list.currentRow()] == bees.id

    kaisa = store.match_champion("卡莎")
    win.goto_champion(kaisa)
    assert win.stack.currentIndex() == win.idx_champs
    assert win.page_champs._rows[win.page_champs.list.currentRow()] == kaisa
    assert win.page_champs._host is not None
    # 搜索：中文名 / 英文名 / 无结果
    win.page_champs.search.setText("塔姆")
    assert win.page_champs._rows == [223]
    win.page_champs.search.setText("Jarvan")
    assert 59 in win.page_champs._rows
    win.page_champs.search.setText("不存在的人")
    assert win.page_champs._rows == []

    # 无数据英雄不应崩溃
    win.page_champs.show_champion(999999)
    win.page_augs.show_augment(999999)


def test_style_preview_and_settings_save(win, monkeypatch, tmp_path):
    pm = home_mod.render_style_pixmap(win.store, "glass", 120, 110)
    assert not pm.isNull() and 100 <= pm.width() <= 120 and pm.height() == 110

    win.goto_page(win.idx_settings)
    s = win.page_settings
    assert s._cur_style == "hextech"
    assert win.cfg["archetypes"]["style"] == "hextech"
    win.page_settings._pick_style("hud")
    assert s.style_cards["hud"].property("selected") == "true"
    assert s.style_cards["hextech"].property("selected") == "false"

    saved = {}
    monkeypatch.setattr(home_mod, "save_config", lambda cfg, path=None: saved.setdefault("cfg", cfg) is not None)
    s.cb_notes.setChecked(False)
    s.cb_penalty.setChecked(True)
    s.cb_overlay.setChecked(True)
    s.cb_celebration.setChecked(True)
    s.cb_celebration_sound.setChecked(False)
    s.sp_toast.setValue(9)
    s.sp_arch.setValue(2)
    s.sp_reroll.setValue(-2.0)
    s.apply_settings()

    assert saved and "cfg" in saved
    assert win.cfg["archetypes"]["style"] == "hud"
    assert win.cfg["archetypes"]["max"] == 2
    assert win.cfg["knowledge"]["card_notes"] is False
    assert win.cfg["overlay"]["toast_seconds"] == 9
    assert win.cfg["celebration"]["enabled"] is True
    assert win.cfg["celebration"]["sound"] is False
    assert s.cb_celebration.toolTip() and s.cb_celebration_sound.toolTip()
    assert win.cfg["thresholds"]["reroll_if_best_below"] == pytest.approx(-0.02)
    assert "已保存" in s.save_hint.text()

    # 关闭浮窗开关后 on_settings_changed 会强制隐藏浮窗
    s.cb_overlay.setChecked(False)
    s.apply_settings()
    assert win.cfg["overlay"]["enabled"] is False
    # 重新载入控件值应反映配置
    s.load_values()
    assert s.cb_overlay.isChecked() is False and s.sp_toast.value() == 9
    assert s.cb_celebration.isChecked() is True and s.cb_celebration_sound.isChecked() is False


def test_config_roundtrip(tmp_path):
    cfg = copy.deepcopy(load_config(tmp_path / "config.json"))
    assert "knowledge" in cfg and cfg["knowledge"]["invalid_penalty"] == 0.06
    cfg["archetypes"]["style"] = "glass"
    p = tmp_path / "config.json"
    from aramhelper.config import save_config
    assert save_config(cfg, p) is True
    cfg2 = load_config(p)
    assert cfg2["archetypes"]["style"] == "glass"
    assert cfg2["knowledge"]["card_notes"] is True


def _live_sample():
    """最小对局样本（字段形态与国服真实采集一致）。"""
    def player(name, champ, raw_champ, team, level, items, spells, kda=(1, 2, 3), cs=21, dead=False, respawn=0.0):
        return {
            "championName": champ, "rawChampionName": f"game_character_displayname_{raw_champ}",
            "team": team, "level": level, "isDead": dead, "respawnTimer": respawn,
            "summonerName": f"{name}#88888", "riotId": f"{name}#88888",
            "items": items,
            "scores": {"kills": kda[0], "deaths": kda[1], "assists": kda[2], "creepScore": cs, "wardScore": 0.0},
            "summonerSpells": {
                "summonerSpellOne": {"displayName": spells[0]},
                "summonerSpellTwo": {"displayName": spells[1]},
            },
            "runes": None,
        }

    def item(iid, name, slot, consumable=False, count=1):
        return {"itemID": iid, "displayName": name, "count": count, "slot": slot, "consumable": consumable}

    return {
        "activePlayer": {
            "summonerName": "我#88888", "riotId": "我#88888", "riotIdGameName": "我",
            "level": 3, "currentGold": 1400.0,
            "championStats": {
                "currentHealth": 500.0, "maxHealth": 880.0, "resourceValue": 200.0, "resourceMax": 399.0,
                "resourceType": "MANA", "attackDamage": 61.0, "abilityPower": 15.0, "armor": 61.0,
                "magicResist": 50.0, "attackSpeed": 0.68, "abilityHaste": 20.0, "critChance": 0.25,
                "critDamage": 200.0, "moveSpeed": 335.0, "attackRange": 175.0, "omnivamp": 0.0,
                "healthRegenRate": 1.5, "tenacity": 5.0, "healShieldPower": 0.0,
            },
            "abilities": {
                "Q": {"displayName": "巨舌鞭笞", "abilityLevel": 3},
                "W": {"displayName": "深渊潜航", "abilityLevel": 1},
                "E": {"displayName": "厚实表皮", "abilityLevel": 0},
                "R": {"displayName": "大快朵颐", "abilityLevel": 0},
                "Passive": {"displayName": "培养品味"},
            },
            "fullRunes": {},
        },
        "allPlayers": [
            player("我", "河流之王", "TahmKench", "CHAOS", 3,
                   [item(1011, "巨人腰带", 0), item(220013, "魄罗佳肴", 6, True)], ["闪现", "标记"],
                   kda=(2, 1, 4), cs=21),
            player("队友", "仙灵女巫", "Lulu", "CHAOS", 3,
                   [item(3070, "女神之泪", 0)], ["闪现", "幽灵疾步"], kda=(0, 0, 5), cs=4, dead=True, respawn=7.0),
            player("敌人", "皮城女警", "Caitlyn", "ORDER", 4,
                   [item(1038, "暴风大剑", 0), item(2003, "生命药水", 1, True, 2)], ["闪现", "标记"],
                   kda=(1, 0, 1), cs=30),
        ],
        "events": {"Events": [
            {"EventID": 0, "EventName": "GameStart", "EventTime": 0.0},
            {"EventID": 1, "EventName": "ChampionKill", "EventTime": 65.0, "KillerName": "我",
             "VictimName": "敌人", "Assists": ["队友"]},
            {"EventID": 2, "EventName": "TurretKilled", "EventTime": 130.0, "KillerName": "队友"},
            {"EventID": 3, "EventName": "DragonKill", "EventTime": 190.0, "KillerName": "敌人",
             "DragonType": "Fire", "Stolen": False},
        ]},
        "gameData": {"gameMode": "KIWI", "gameTime": 205.0, "mapName": "Map12", "mapNumber": 12},
    }


def test_live_page_show_snapshot_and_empty(win, store):
    from aramhelper import liveclient

    snap = liveclient.parse(_live_sample())
    win.goto_page(win.idx_live)
    assert win.stack.currentIndex() == win.idx_live
    page = win.page_live
    page.show_snapshot(snap)
    view = page._view
    assert view is not None and view.available
    assert view.mode == "海克斯大乱斗" and view.time_text == "03:25"
    assert view.me is not None and view.me.name == "塔姆" and view.me.level == 3
    assert view.health == 500.0 and view.max_health == 880.0
    assert [p.name for p in view.allies] == ["塔姆", "璐璐"]
    assert [p.name for p in view.enemies] == ["凯特琳"]
    assert view.allies[1].is_dead and view.allies[1].respawn == 7.0
    texts = [lab.text() for lab in page._host.findChildren(home_mod.QLabel)]
    joined = "\n".join(texts)
    assert "我" in texts and "塔姆" in joined and "500 / 880（57%）" in joined
    assert "巨人腰带" in joined and "暴风之剑" in joined       # 双方装备都显示
    assert "魄罗佳肴" not in joined and "生命药水" not in joined  # 消耗品不进装备栏
    assert any("闪现 / 标记" in t for t in texts)
    assert any("击杀 敌人" in t or "我 击杀 敌人" in t for t in texts)
    assert "皮城女警" not in joined or "凯特琳" in joined
    assert any("阵亡 · 复活 7s" in t for t in texts)

    # 没有对局时回到说明页
    page.show_snapshot(None)
    assert page._view is None
    texts2 = [lab.text() for lab in page._host.findChildren(home_mod.QLabel)]
    joined2 = "\n".join(texts2)
    assert "未检测到进行中的对局" in joined2
    assert "官方本地接口只提供 activePlayer" in joined2


def test_augment_tag_filters(win, store):
    kb = win.kb
    win.goto_page(win.idx_augs)
    p = win.page_augs
    assert len(p.tag_btns) == len(kb.tag_defs()) == 17
    p.search.clear()
    p.set_filter("")
    p.clear_tags()
    total = len(store.augments)
    assert len(p._rows) == total

    # 单个标签（攻速）
    p.set_tags(["atkspd"])
    assert p._rows and len(p._rows) < total
    assert all("atkspd" in kb.tags_for_augment(aid) for aid in p._rows)
    assert "攻速" in p.tag_hint.text()

    # 多选 = 交集（同时满足）
    p.set_tags(["atkspd", "crit"])
    assert p._rows and all({"atkspd", "crit"} <= set(kb.tags_for_augment(aid)) for aid in p._rows)
    assert len(p._rows) < len(kb.augments_with_tags(["atkspd"]))

    # 标签 + 稀有度
    p.set_tags(["haste"])
    p.set_filter("kPrismatic")
    assert p._rows
    assert all(store.augment(aid).rarity == "kPrismatic" and "haste" in kb.tags_for_augment(aid)
               for aid in p._rows)
    # 搜索标签名（技能急速）
    p.set_filter("")
    p.search.setText("技能急速")
    assert p._rows and all("haste" in kb.tags_for_augment(aid) for aid in p._rows)

    # 无结果时给出提示且不崩溃
    p.search.clear()
    p.set_tags(["atkspd", "random"])
    assert p._rows == [] and p.list.count() == 1
    p.clear_tags()
    assert p._rows and len(p._rows) == total
    assert p.tag_hint.text().startswith("多选")

    # 详情页展示属性标签 chips
    p.goto_augment(next(a.id for a in store.augments.values() if a.name == "虚幻武器"))
    assert not p.selected_tags()
    texts = [lab.text() for lab in p._host.findChildren(home_mod.QLabel)]
    assert "属性标签" in texts and "普攻/射程" in texts and "技能/触发" in texts


def test_champion_role_filters(win, store):
    win.goto_page(win.idx_champs)
    p = win.page_champs
    zyra = store.match_champion("婕拉")
    assert zyra is not None and set(store.champion(zyra).tags) == {"Mage", "Support"}

    # 法师 / 辅助单独筛选都要包含婕拉（多重属性兼顾）
    p.set_roles(["Mage"])
    assert zyra in p._rows
    assert all("Mage" in store.champion(cid).tags for cid in p._rows)
    assert "法师" in p.role_hint.text()
    p.set_roles(["Support"])
    assert zyra in p._rows
    assert all("Support" in store.champion(cid).tags for cid in p._rows)

    # 多选 = 并集（任一匹配）
    p.set_roles(["Mage", "Support"])
    assert zyra in p._rows
    assert all({"Mage", "Support"} & set(store.champion(cid).tags) for cid in p._rows)
    assert len(p._rows) > len([c for c in store.champions.values() if "Mage" in c.tags])

    # 列表行里显示定位（婕拉行含 法师/辅助）
    rows_text = []
    for i in range(p.list.count()):
        w = p.list.itemWidget(p.list.item(i))
        rows_text.append(" ".join(lab.text() for lab in w.findChildren(home_mod.QLabel)))
    assert any("婕拉" in t and "法师/辅助" in t for t in rows_text)

    # 详情：定位 chips（法师 + 辅助）+ 远程
    p.goto_champion(zyra)
    assert p._roles == set() and p.role_all_btn.isChecked()
    assert p._rows[p.list.currentRow()] == zyra
    texts = [lab.text() for lab in p._host.findChildren(home_mod.QLabel)]
    assert "法师" in texts and "辅助" in texts and "远程" in texts
    assert "攻击距离 575" in texts

    # 攻击距离筛选
    p.set_range("melee")
    assert p._rows and all(0 < store.champion(cid).attack_range <= 300 for cid in p._rows)
    assert zyra not in p._rows
    p.set_range("ranged")
    assert zyra in p._rows and all(store.champion(cid).attack_range > 300 for cid in p._rows)
    # 定位 + 搜索
    p.set_range("")
    p.set_roles(["Support"])
    p.search.setText("婕拉")
    assert p._rows == [zyra]
    # 清空定位
    p.search.clear()
    p.clear_roles()
    assert len(p._rows) == len(store.champions)


def test_live_page_renders_picks_and_champ_pool(win, store):
    from aramhelper import home as home_mod, liveclient
    snap = liveclient.parse(_live_sample())
    win.worker = SimpleNamespace(self_pick_records=lambda: [
        {"aug_id": 1029, "source": "click", "at": 0.0},
    ])
    try:
        win.goto_page(win.idx_live)
        page = win.page_live
        page.show_snapshot(snap)
        joined = "\n".join(lab.text() for lab in page._host.findChildren(home_mod.QLabel))
        joined += "\n" + "\n".join(btn.text() for btn in page._host.findChildren(home_mod.QPushButton))
        assert "本局海克斯 · 已选与核心玩法" in joined
        assert "虚幻武器 · 三选一点击" in joined
        # 已选标签是可点击移除的按钮（识别错了点 ✕）
        pick_btn = next(b for b in page._host.findChildren(home_mod.QPushButton) if "虚幻武器" in b.text())
        assert "移除" in pick_btn.text() and "移除" in pick_btn.toolTip()
        assert "核心玩法：" in joined and "后续优先（拿到就选" in joined and "出装方向：" in joined
        assert "秘术冲拳" in joined and "本英雄池可刷" in joined
        assert "可刷海克斯 & 强势流派" in joined and "强势流派（出装 / 玩法）" in joined
        assert page._view.core_plan is not None
    finally:
        win.worker = None
    # 没有已选记录时给出说明
    win.goto_page(win.idx_live)
    win.page_live.show_snapshot(snap)
    joined2 = "\n".join(lab.text() for lab in win.page_live._host.findChildren(home_mod.QLabel))
    assert "尚未记录到本人已选海克斯" in joined2


# ------------------------------------------------------------------ 新界面：图标 / 原画横幅 / 特殊联动 / 异步刷新
def test_augment_detail_icon_and_special_combos(win, store):
    _app()
    from PySide6.QtWidgets import QLabel, QPushButton
    win.goto_augment(1087)  # 台风
    host = win.page_augs._host
    labels = host.findChildren(QLabel)
    icons = [l for l in labels if l.pixmap() is not None and not l.pixmap().isNull() and l.width() <= 120]
    assert icons, "图鉴详情应显示海克斯符文样式图标"
    joined = "\n".join(l.text() for l in labels)
    assert "符文样式" in joined
    assert "特殊联动（拿到就爽）" in joined
    assert "双倍双修" in joined and "双倍刷 CD" in joined
    assert "台风过境" in joined
    btn = next(b for b in host.findChildren(QPushButton) if "搭配：物法皆修" in b.text())
    btn.click()
    assert win.page_augs._shown_aug == 1054


def test_champion_page_banner_and_special_combos(win, store):
    _app()
    from PySide6.QtWidgets import QLabel
    yi = store.match_champion("易")
    win.goto_champion(yi)
    host = win.page_champs._host
    banners = host.findChildren(home_mod.ChampionBanner)
    assert banners and not banners[0]._pm.isNull(), "英雄流派页应有英雄原画背景横幅"
    joined = "\n".join(l.text() for l in host.findChildren(QLabel))
    assert "易" in joined and "无极剑圣" in joined
    assert "特殊联动（拿到就爽）" in joined
    assert "无限技能循环" in joined and "无敌斩准备就绪" in joined
    assert "本英雄专属" in joined
    assert "全自动叠移速" in joined  # 虚幻武器 + 踢踏舞


def test_live_page_background_poll_keeps_ui_free(win, store, monkeypatch):
    import threading
    import time
    from aramhelper import liveclient
    snap = liveclient.parse(_live_sample())
    seen_threads: list[str] = []

    def fake_fetch(timeout=0.9):
        seen_threads.append(threading.current_thread().name)
        return snap

    monkeypatch.setattr(liveclient, "fetch", fake_fetch)
    win.worker = SimpleNamespace(self_pick_records=lambda: [{"aug_id": 1029, "source": "click", "at": 0.0}])
    try:
        win.show()
        _app().processEvents()
        win.goto_page(win.idx_live)
        page = win.page_live
        t0 = time.time()
        while not page._polled_once and time.time() - t0 < 3.0:
            _app().processEvents()
            time.sleep(0.02)
        page.stop_poller()
        assert page._polled_once, "后台轮询应把快照送回界面线程"
        assert seen_threads and all(t == "live-poller" for t in seen_threads)
        assert page._view is not None and page._view.available
        assert "自动刷新" in page.updated.text()
    finally:
        win.page_live.stop_poller()
        win.worker = None


def test_live_page_rerenders_only_when_data_changes(win, store):
    import copy
    from aramhelper import liveclient
    win.goto_page(win.idx_live)
    page = win.page_live
    page.stop_poller()
    snap = liveclient.parse(_live_sample())
    page.show_snapshot(snap, records=[])
    h1 = page._host
    # 仅游戏时钟推进（每秒都在变）→ 不重建整页，只更新副标题
    raw2 = copy.deepcopy(_live_sample())
    raw2["gameData"]["gameTime"] = 401.0
    page._render_snapshot(liveclient.parse(raw2), [], force=False)
    assert page._host is h1
    assert "对局中" in page.sub.text()
    # 金币变化 → 需要重建
    raw2["activePlayer"]["currentGold"] = 1234.0
    page._render_snapshot(liveclient.parse(raw2), [], force=False)
    assert page._host is not h1
