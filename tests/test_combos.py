"""特殊联动（combos）+ 核心玩法特殊提醒 + 评分加分 + 实时视图 + 简体兜底 测试。"""
from __future__ import annotations

from aramhelper import combos, coreplan, gameinfo, knowledge, liveclient, rating
from aramhelper.data import to_simplified


def test_combos_resolve_and_typhoon_duality(store):
    assert len(combos._runtime(store)) == len(combos.COMBOS) >= 8
    # 台风 + 物法皆修：机制上双倍叠层（额外导弹同样附加命中效果）
    d = combos.combo_by_pair(store, 1087, 1054)
    assert d is not None and d["id"] == "typhoon-duality"
    assert "双倍" in d["detail"] or "翻倍" in d["detail"]
    assert d["title"] == "双倍双修" and d["hype"]
    # 顺序无关
    assert combos.combo_by_pair(store, 1054, 1087)["id"] == "typhoon-duality"
    assert combos.combo_by_pair(store, 1087, 1087) is None

    # 已选物法皆修 → 搭档里能刷出台风
    ps = combos.partners(store, 1054)
    assert any(p["partner_id"] == 1087 and p["id"] == "typhoon-duality" for p in ps)
    # 已拥有台风后不再推荐
    ps2 = combos.partners(store, 1054, owned_ids=[1087])
    assert all(p["partner_id"] != 1087 for p in ps2)
    # 图鉴详情反向也能看到搭档
    ws = combos.combos_with(store, 1087)
    assert {w["partner_id"] for w in ws} >= {1054, 1058, 1074}

    # 已拥有集合 → 成型联动
    act = combos.active(store, [1087, 1054])
    assert [a["id"] for a in act] == ["typhoon-duality"]
    assert "双修" in combos.explain_hype(act[0])


def test_combos_champion_hype(store):
    yi = store.champion(store.match_champion("易"))
    fiora = store.champion(store.match_champion("菲奥娜"))
    d_yi = combos.combo_by_pair(store, 1058, 1029, yi.name)
    d_fio = combos.combo_by_pair(store, 1058, 1029, fiora.name)
    assert d_yi["hype"] == "无敌斩准备就绪！" and d_yi["champ_hype"] is True
    assert d_fio["hype"] == "天外飞仙准备就绪！" and d_fio["champ_hype"] is True
    # 无专属台词的英雄回落到通用 hype
    other = combos.combo_by_pair(store, 1058, 1029, "塔姆")
    assert other["hype"] == combos.COMBOS[0].hype and other["champ_hype"] is False

    # 流派页「特殊联动」：本英雄可刷（能解析到的专属台词）
    all_yi = combos.all_combos(store, yi.name)
    assert any(c["id"] == "ethereal-punch" and c["hype"] == "无敌斩准备就绪！" for c in all_yi)
    # 物法皆修的英雄专属（贾克斯）
    jax = store.champion(store.match_champion("贾克斯"))
    td = combos.combo_by_pair(store, 1087, 1054, jax.name)
    assert td["champ_hype"] is True and "灯" in td["hype"]


def test_coreplan_prefers_special_combos(store):
    kb = knowledge.get_kb()
    yi = store.match_champion("易")
    # 只选了虚幻武器：next 里秘术冲拳作为特殊联动（special=True）且带高燃台词
    plan = coreplan.build_plan(store, kb, yi, [1029])
    assert plan is not None
    sp = [n for n in plan["next"] if n.get("special")]
    assert sp and sp[0]["id"] == 1058
    assert sp[0]["combo_title"] == "无限技能循环"
    assert "无敌斩准备就绪" in sp[0]["why"]
    txt = coreplan.format_plan_text(plan)
    assert "特殊联动" in txt

    # 没有知识库核心条目、但选齐了联动 → special_only 计划
    cid = store.match_champion("塔姆")
    plan2 = coreplan.build_plan(store, kb, cid, [1087, 1054])
    if plan2 is not None and plan2.get("special_only"):
        assert "双倍双修" in plan2["title"]
        assert "台风过境" in plan2["why"]
        assert "特殊联动" in coreplan.format_plan_text(plan2)
    # 只选了台风（未成型）：仍给出「再拿搭档就能成型」的特殊联动计划
    p_one = coreplan.build_plan(store, kb, cid, [1087])
    assert p_one and p_one.get("special_only")
    assert "双倍双修" in p_one["title"] or "双倍刷 CD" in p_one["title"]
    assert any(n["name"] == "物法皆修" for n in p_one["next"])
    # 无核心条目、也无联动搭档 → None
    assert coreplan.build_plan(store, kb, cid, [1001]) is None

    got = coreplan.check_combos(store, [1087, 1054], "塔姆")
    assert [g["id"] for g in got] == ["typhoon-duality"]


def test_rating_special_combo_bonus(store):
    yi = store.match_champion("易")
    cards = [1058, 1002, 1098]
    base = rating.rate_cards(store, yi, 1, cards)
    after = rating.rate_cards(store, yi, 1, cards, picked_ids=[1029])
    b = {r.aug.id: r for r in base.ratings}
    a = {r.aug.id: r for r in after.ratings}
    # 已选虚幻武器，卡面出现秘术冲拳 → 特殊联动加分 + 高燃提示
    assert a[1058].combo and a[1058].combo["id"] == "ethereal-punch"
    assert a[1058].score > b[1058].score
    assert a[1058].note_kind == "synergy"
    line = rating.format_card_line(a[1058])
    assert "★特殊联动" in line and "无限技能循环" in line and "无敌斩准备就绪" in line


def test_gameinfo_live_view_active_combo(store):
    raw = {
        "activePlayer": {"summonerName": "我#1", "riotId": "我#1", "level": 3, "currentGold": 100.0,
                         "championStats": {"currentHealth": 800.0, "maxHealth": 880.0},
                         "abilities": {}},
        "allPlayers": [{"championName": "河流之王", "rawChampionName": "game_character_displayname_TahmKench",
                        "team": "CHAOS", "level": 3, "summonerName": "我#1", "riotId": "我#1",
                        "items": [], "scores": {}, "summonerSpells": {}}],
        "events": [], "gameData": {"gameMode": "KIWI", "gameTime": 60.0, "mapName": "Map12"},
    }
    snap = liveclient.parse(raw)
    view = gameinfo.build_live_view(
        store, snap, picked=[{"aug_id": 1087, "source": "click"}, {"aug_id": 1054, "source": "click"}])
    assert [c["id"] for c in view.combos] == ["typhoon-duality"]
    txt = gameinfo.format_view_text(view)
    assert "已成型特殊联动" in txt and "双倍双修" in txt


def test_to_simplified_fallback_without_zhconv(monkeypatch):
    from aramhelper import data as data_mod
    assert to_simplified("混傷暴擊盧登的回聲 遠程 劍聖") == "混伤暴击卢登的回声 远程 剑圣"
    # 模拟冻结环境 zhconv 不可用（此前会静默返回繁体）
    monkeypatch.setattr(data_mod, "_ZHCONV_OK", False)
    s = to_simplified("颱風 物法皆修 虛擬武器 祕術衝拳 劍聖 菲奧娜 裝備 勝率 選擇 終極 閃現 衝鋒 點擊 總覽")
    assert "傷" not in s and "擊" not in s and "盧" not in s and "風" not in s
    assert "台风" in s and "剑圣" in s and "菲奥娜" in s and "点击" in s and "总览" in s
    # 兜底只转换繁体字，简体与英文保持原样
    assert to_simplified("海克斯大乱斗 KIWI 1058") == "海克斯大乱斗 KIWI 1058"
