"""对局实时信息（Live Client Data 解析 / 视图模型 / CLI 兜底）测试。"""
from __future__ import annotations

import types

from aramhelper import gameinfo, liveclient
from aramhelper.data import DataStore


def _raw():
    return {
        "activePlayer": {
            "summonerName": "我#88888", "riotId": "我#88888", "level": 6, "currentGold": 777.5,
            "championStats": {
                "currentHealth": 320.0, "maxHealth": 1000.0, "resourceValue": 100.0, "resourceMax": 400.0,
                "resourceType": "MANA", "attackDamage": 80.0, "abilityPower": 30.0, "armor": 55.0,
                "magicResist": 40.0, "attackSpeed": 1.25, "abilityHaste": 35.0, "critChance": 0.5,
                "critDamage": 200.0, "moveSpeed": 360.0, "attackRange": 550.0, "omnivamp": 0.1,
                "healthRegenRate": 1.5, "tenacity": 5.0, "healShieldPower": 0.0,
            },
            "abilities": {
                "Q": {"displayName": "技能Q", "abilityLevel": 3},
                "W": {"displayName": "技能W", "abilityLevel": 1},
                "E": {"displayName": "技能E", "abilityLevel": 1},
                "R": {"displayName": "技能R", "abilityLevel": 1},
                "Passive": {"displayName": "被动"},
            },
            "fullRunes": {},
        },
        "allPlayers": [
            {
                "championName": "河流之王", "rawChampionName": "game_character_displayname_TahmKench",
                "team": "CHAOS", "level": 6, "isDead": False, "respawnTimer": 0.0,
                "summonerName": "我#88888", "riotId": "我#88888",
                "items": [
                    {"itemID": 1011, "displayName": "巨人腰带", "count": 1, "slot": 0, "consumable": False},
                    {"itemID": 220013, "displayName": "魄罗佳肴", "count": 1, "slot": 6, "consumable": True},
                ],
                "scores": {"kills": 3, "deaths": 1, "assists": 5, "creepScore": 40, "wardScore": 0.0},
                "summonerSpells": {
                    "summonerSpellOne": {"displayName": "闪现"},
                    "summonerSpellTwo": {"displayName": "标记"},
                },
                "runes": None,
            },
            {
                "championName": "仙灵女巫", "rawChampionName": "game_character_displayname_Lulu",
                "team": "CHAOS", "level": 5, "isDead": True, "respawnTimer": 12.0,
                "summonerName": "队友#12345", "riotId": "队友#12345",
                "items": [{"itemID": 2003, "displayName": "生命药水", "count": 2, "slot": 0, "consumable": True}],
                "scores": {"kills": 0, "deaths": 2, "assists": 7, "creepScore": 3},
                "summonerSpells": {
                    "summonerSpellOne": {"displayName": "Flash"},
                    "summonerSpellTwo": {"displayName": "Exhaust"},
                },
            },
            {
                "championName": "皮城女警", "rawChampionName": "game_character_displayname_Caitlyn",
                "team": "ORDER", "level": 7, "isDead": False, "respawnTimer": 0.0,
                "summonerName": "敌人#99999", "riotId": "敌人#99999",
                "items": [{"itemID": 1038, "displayName": "暴风大剑", "count": 1, "slot": 0, "consumable": False}],
                "scores": {"kills": 2, "deaths": 3, "assists": 1, "creepScore": 52},
                "summonerSpells": {
                    "summonerSpellOne": {"displayName": "闪现"},
                    "summonerSpellTwo": {"displayName": "标记"},
                },
            },
            # 敌方 2 号：中文称号不在本机数据里的极端情况（用英文别名兜底）
            {
                "championName": "未知英雄", "rawChampionName": "game_character_displayname_Jinx",
                "team": "ORDER", "level": 4, "isDead": False, "respawnTimer": 0.0,
                "summonerName": "敌人二#77777", "riotId": "敌人二#77777",
                "items": [], "scores": {"kills": 0, "deaths": 0, "assists": 0, "creepScore": 8},
                "summonerSpells": {},
            },
        ],
        "events": {"Events": [
            {"EventName": "GameStart", "EventTime": 0.0},
            {"EventName": "ChampionKill", "EventTime": 61.0, "KillerName": "我", "VictimName": "敌人",
             "Assists": ["队友"]},
            {"EventName": "DragonKill", "EventTime": 120.0, "KillerName": "敌人", "DragonType": "Fire"},
            {"EventName": "Ace", "EventTime": 121.0, "AcingTeam": "CHAOS"},
            {"EventName": "BaronKill", "EventTime": 122.0, "KillerName": "敌人", "Stolen": True},
            {"EventName": "InhibKilled", "EventTime": 123.0},
            {"EventName": "MysteryEvent", "EventTime": 124.0},
        ]},
        "gameData": {"gameMode": "KIWI", "gameTime": 125.5, "mapName": "Map12", "mapNumber": 12},
    }


def test_parse_snapshot_fields(store):
    snap = liveclient.parse(_raw())
    assert snap.local is not None and snap.local.summoner_name == "我#88888"
    assert snap.local.is_local and snap.local.champion_name == "河流之王"
    assert snap.local.champion_alias == "TahmKench"
    assert snap.local.kda == "3/1/5" and snap.local.creep_score == 40
    assert snap.local.summoner_spells == ("闪现", "标记")
    assert snap.local.level == 6 and snap.local.team == "CHAOS"
    # 装备栏位：gear + 魄罗佳肴（consumable）
    assert len(snap.local.item_slots) == 2
    assert snap.local.items == [1011, 220013]
    assert snap.local.item_slots[0].name == "巨人腰带" and snap.local.item_slots[1].consumable
    # 双方 10 人结构：allies / enemies 按队伍
    assert len(snap.allies()) == 2 and len(snap.enemies()) == 2
    assert snap.enemies()[0].champion_name == "皮城女警"
    # 本人实时数据
    assert snap.game_mode == "KIWI" and snap.map_name == "Map12" and snap.map_number == 12
    assert snap.game_time == 125.5 and snap.active_gold == 777.5 and snap.active_level == 6
    assert snap.active_stats["currentHealth"] == 320.0
    assert snap.active_stats["resourceType"] == "MANA"
    assert snap.active_abilities["Q"]["abilityLevel"] == 3
    # events 兼容 {"Events": [...]}
    assert len(snap.events) == 7
    # 旧式裸列表也兼容
    raw = _raw()
    raw["events"] = list(raw["events"]["Events"])
    assert len(liveclient.parse(raw).events) == 7


def test_parse_events_and_robustness():
    ev = liveclient._parse_events({"events": [{"EventName": "GameStart"}]})
    assert len(ev) == 1
    assert liveclient._parse_events(None) == []
    # 空/畸形 raw 不崩
    snap = liveclient.parse({})
    assert snap.players == [] and snap.local is None and snap.events == []
    snap2 = liveclient.parse({"allPlayers": [{"championName": "X"}], "events": "bad"})
    assert len(snap2.players) == 1 and snap2.players[0].level == 1 and snap2.events == []


def test_build_live_view(store):
    snap = liveclient.parse(_raw())
    view = gameinfo.build_live_view(store, snap)
    assert view.available and view.mode == "海克斯大乱斗" and view.time_text == "02:05"
    assert view.me is not None and view.me.name == "塔姆"
    assert view.me.roles == ("坦克", "辅助")
    assert view.me.items == [gameinfo.LiveItem(1011, "巨人腰带", 1)]     # 消耗品被排除
    assert view.me.spells == ["闪现", "标记"]
    assert view.health == 320.0 and view.max_health == 1000.0
    assert view.health_pct == 0.32
    assert view.resource_label == "法力" and view.resource_pct == 0.25
    assert view.gold == 777.5
    rows = dict(view.stat_rows)
    assert rows["攻击力"] == "80" and rows["技能急速"] == "35" and rows["攻击速度"] == "1.25"
    assert rows["暴击率"] == "50%" and rows["暴击伤害"] == "200%" and rows["攻击距离"] == "550"
    assert rows["全能吸血"] == "10%" and rows["韧性"] == "5%"
    assert ("Q", "技能Q", 3) in view.abilities and ("被动", "被动", -1) in view.abilities

    # 我方：本人排第一；队友阵亡计时；英文召唤师技能被翻译
    assert [p.name for p in view.allies] == ["塔姆", "璐璐"]
    lulu = view.allies[1]
    assert lulu.is_dead and lulu.respawn == 12.0 and lulu.spells == ["闪现", "虚弱"]
    assert lulu.items == []                     # 只有消耗品 → 无装备
    assert lulu.kda == "0/2/7" and lulu.cs == 3
    # 敌方：装备可见；中文称号匹配失败时用 rawChampionName 英文别名兜底
    assert [p.name for p in view.enemies] == ["凯特琳", "金克丝"]
    assert view.enemies[0].items[0].name == "暴风之剑"   # 本地 Data Dragon 中文名
    assert view.enemies[1].champion_id is not None

    # 事件：最新在前；GameStart/未知事件不显示；Ace 按队伍翻译
    joined = " / ".join(txt for _t, txt in view.events)
    assert "我 击杀 敌人（助攻：队友）" in joined
    assert "敌人 击杀炼狱龙" in joined and "我方团灭对手" in joined
    assert "敌人 抢下纳什男爵" in joined and "水晶被摧毁" in joined
    assert "GameStart" not in joined and "MysteryEvent" not in joined
    assert [t for t, _ in view.events] == sorted([t for t, _ in view.events], reverse=True)

    d = gameinfo.view_to_dict(view)
    assert d["available"] is True and d["me"]["name"] == "塔姆"
    assert d["me"]["kda"] == "3/1/5" and len(d["allies"]) == 2 and len(d["enemies"]) == 2
    assert d["self_stats"]["health"] == 320.0 and d["self_stats"]["rows"]

    text = gameinfo.format_view_text(view)
    assert "海克斯大乱斗" in text and "02:05" in text
    assert "生命 320/1000 (32%)" in text and "法力 100/400" in text
    assert "[我方] 2 人" in text and "[敌方] 2 人" in text
    assert "装备：巨人腰带" in text and "召唤师技能：闪现 / 标记" in text
    assert "阵亡 复活12s" in text
    assert "实时血量/法力仅本人有" in text

    # 空/未开局
    empty = gameinfo.build_live_view(store, None)
    assert not empty.available and "未检测到" in gameinfo.format_view_text(empty)
    assert gameinfo.view_to_dict(empty)["available"] is False


def test_fetch_unavailable(monkeypatch):
    def boom(*_a, **_k):
        raise OSError("connection refused")
    monkeypatch.setattr(liveclient, "_pool", lambda: types.SimpleNamespace(request=boom))
    assert liveclient.fetch(timeout=0.2) is None


def test_event_helpers():
    t, txt = gameinfo.describe_event({"EventName": "DragonKill", "EventTime": 30, "KillerName": "A",
                                      "DragonType": "Elder", "Stolen": True})
    assert t == 30.0 and txt == "A 抢下远古巨龙"
    assert gameinfo.describe_event({"EventName": "Ace", "EventTime": 1, "AcingTeam": "ORDER"}, "CHAOS") == (1.0, "敌方团灭我方")
    assert gameinfo.describe_event({"EventName": "GameStart"}) is None
    assert gameinfo.fmt_clock(125.9) == "02:05" and gameinfo.fmt_clock(-3) == "00:00"
