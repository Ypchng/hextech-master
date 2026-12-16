from aramhelper import chat
from aramhelper.liveclient import GameSnapshot, Player


def _players(n=10, local_team="ORDER"):
    champs = ["Swain", "Garen", "Lux", "Jinx", "Thresh", "Ahri", "Yasuo", "Ezreal", "Nautilus", "Darius"]
    out = []
    for i, c in enumerate(champs[:n]):
        team = local_team if i < 5 else "CHAOS"
        out.append(Player(summoner_name=f"玩家{i}", riot_id=f"玩家{i}#1234", champion_name=c,
                          team=team, is_local=(i == 0)))
    return GameSnapshot(players=out, local=out[0] if out else None, game_time=30.0, game_mode="ARAM")


def test_parse_pick_line_cn():
    p = chat.parse_pick_line("04:49 本人 (诺克萨斯统领) 已选择了沃格勒特的巫师帽.")
    assert p is not None
    assert p.time == "04:49"
    assert p.name == "本人"
    assert p.champion == "诺克萨斯统领"
    assert p.augment_text == "沃格勒特的巫师帽"

    # 全角括号 + 全角句号 + 无时间
    p2 = chat.parse_pick_line("玩家A（卡莎）已选择了珠光护手。")
    assert p2 and p2.name == "玩家A" and p2.champion == "卡莎" and p2.augment_text == "珠光护手"

    # 名字里带空格（英文名），OCR 常带空格
    p3 = chat.parse_pick_line("John Smith (Lux) selected Prismatic Barrier")
    assert p3 is not None


def test_parse_rejects_normal_chat():
    assert chat.parse_pick_line("[队伍] 玩家3: 别送") is None
    assert chat.parse_pick_line("玩家1 已阵亡") is None


def test_attribution(store):
    snap = _players()
    refs = chat.player_refs(store, snap)

    # 1) 精确名字
    r = chat.attribute("玩家5", "斯维因", refs, store)     # 名字是敌方，括号英雄写成自己的（测试名字优先/冲突）
    assert r is not None and r.key == "玩家5"

    # 2) 名字 OCR 有错，但括号里的英雄称号唯一
    r2 = chat.attribute("玩家乙", "诺克萨斯统领", refs, store)
    assert r2 is not None and r2.key == "玩家0"

    # 3) 同英雄对手（两边都是斯维因）时，靠名字区分
    snap2 = _players()
    snap2.players[5].champion_name = "Swain"
    refs2 = chat.player_refs(store, snap2)
    r3 = chat.attribute("玩家5", "诺克萨斯统领", refs2, store)
    assert r3 is not None and r3.key == "玩家5"
    # 名字完全无法识别 + 同英雄 → 不猜（返回 None）
    assert chat.attribute("???", "诺克萨斯统领", refs2, store) is None


def test_tracker_dedupe_and_self_picks(store):
    snap = _players()
    refs = chat.player_refs(store, snap)
    t = chat.ChatTracker()

    line = "玩家0 (诺克萨斯统领) 已选择了物法皆修."
    evs = t.process([line], refs, store)
    assert len(evs) == 1 and evs[0].aug_id == 1054 and evs[0].is_local
    # 同一行再次出现不重复记
    assert t.process([line], refs, store) == []
    assert t.self_picks == [1054]

    enemy_line = "玩家5 (诺克萨斯统领) 已选择了珠光护手."
    evs2 = t.process([enemy_line], refs, store)
    assert len(evs2) == 1 and evs2[0].player.team == "CHAOS" and evs2[0].aug_id is not None
    assert t.self_picks == [1054]
