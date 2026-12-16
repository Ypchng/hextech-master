"""海克斯知识库（无效提醒/核心玩法）与 海克斯×英雄适配度 测试。"""
from __future__ import annotations

import pytest

from aramhelper import knowledge, rating, synergy
from aramhelper.app import HelperWorker
from aramhelper.liveclient import GameSnapshot, Player
from aramhelper.vision import CardMatch


def _aug(store, text: str) -> int:
    for aid, aug in store.augments.items():
        if text in aug.name:
            return aid
    raise AssertionError(f"找不到海克斯: {text}")


def test_kb_invalid_note_and_penalty(store):
    kb = knowledge.get_kb()
    assert len(kb.issues) >= 60
    assert len(kb.cores) >= 4
    jarvan = store.match_champion("嘉文四世")
    fullbody = _aug(store, "全凭身法")
    note = kb.card_note(jarvan, fullbody)
    assert note is not None and note["severity"] == "invalid"
    assert "EQ" in note["short"]
    assert kb.penalty(jarvan, fullbody) == pytest.approx(0.06)
    # 关掉降权后为 0；无英雄时不降权
    assert kb.penalty(jarvan, fullbody, {"knowledge": {"penalize_invalid": False}}) == 0.0
    assert kb.penalty(None, fullbody) == 0.0
    # 没有专属条目的假英雄不返回提醒
    assert kb.card_note(999999, fullbody) is None

    # 通用机制条目：虚幻武器对全体生效（含英雄专属条目）
    ethereal = _aug(store, "虚幻武器")
    gl = [i for i in kb.issues_for_augment(ethereal) if i.is_global]
    assert gl and any("命中" in i.detail or "特效" in i.detail for i in gl)

    # 核心玩法：卡莎 + 小蜜蜂
    kaisa = store.match_champion("卡莎")
    bees = _aug(store, "小蜜蜂")
    n2 = kb.card_note(kaisa, bees)
    assert n2 is not None and n2["severity"] == "synergy"
    cores = kb.cores_for_champion(kaisa)
    assert cores and cores[0][0].augment == bees
    entry = cores[0][1]
    assert entry.items and any("影焰" in x for x in entry.items)
    assert entry.followups and kb.core_for(kaisa, bees) is not None


def test_rating_applies_kb_penalty(store):
    jarvan = store.match_champion("嘉文四世")
    fullbody = _aug(store, "全凭身法")
    ids = [fullbody, 1029, 1205]
    on = rating.rate_cards(store, jarvan, 0, ids, cfg={"knowledge": {"penalize_invalid": True}})
    off = rating.rate_cards(store, jarvan, 0, ids, cfg={"knowledge": {"penalize_invalid": False}})
    r_on = next(r for r in on.ratings if r.aug.id == fullbody)
    r_off = next(r for r in off.ratings if r.aug.id == fullbody)
    assert r_on.penalty == pytest.approx(0.06) and r_off.penalty == 0.0
    assert r_on.score == pytest.approx(r_off.score - 0.06)
    assert r_on.note_kind == "invalid" and "EQ" in r_on.note
    line = rating.format_card_line(r_on)
    assert "[无效]" in line and "知识库降权" in line


def test_worker_badge_carries_warn(store):
    jarvan = store.match_champion("嘉文四世")
    fullbody = _aug(store, "全凭身法")
    players = [
        Player(summoner_name="我", riot_id="我#1", champion_name="JarvanIV", team="ORDER",
               level=7, is_dead=False, items=[], is_local=True),
    ]
    snap = GameSnapshot(players=players, local=players[0], game_time=100.0, game_mode="ARAM")
    w = HelperWorker(store, {"thresholds": {"reroll_if_best_below": -0.01}, "overlay": {}, "ocr": {},
                             "knowledge": {"card_notes": True}}, console=False)
    ms = [
        CardMatch(aug_id=fullbody, raw_text="全凭身法", bbox=(100, 200, 180, 40), score=1.0),
        CardMatch(aug_id=1029, raw_text="虚幻武器", bbox=(700, 200, 220, 40), score=1.0),
        CardMatch(aug_id=1205, raw_text="物理转魔法", bbox=(1300, 200, 160, 40), score=1.0),
    ]
    w._update_cards(ms, (100, 80, 1800, 1200), snap)
    b = next(x for x in w._cards_badges if x["aug_id"] == fullbody)
    assert b.get("warn_kind") == "invalid" and "EQ" in b["warn"]
    # 关掉卡面提醒后不再带 warn
    w2 = HelperWorker(store, {"thresholds": {"reroll_if_best_below": -0.01}, "overlay": {}, "ocr": {},
                              "knowledge": {"card_notes": False}}, console=False)
    w2._update_cards(ms, (100, 80, 1800, 1200), snap)
    assert all("warn" not in x for x in w2._cards_badges)


def test_synergy_mining(store):
    syn = synergy.get_synergy(store)
    assert syn.available is True
    kaisa = store.match_champion("卡莎")
    bees = _aug(store, "小蜜蜂")

    gold = syn.top_for_champion(kaisa, "kGold", n=5)
    assert gold and gold[0]["id"] == bees
    assert gold[0]["lift"] > 0.08
    assert syn.fit(kaisa, bees) >= 95

    outs = syn.outliers(kaisa, n=4)
    assert any(r["id"] == bees for r in outs)

    champs = syn.top_champions(bees, n=8)
    assert any(c["champion"] == kaisa for c in champs)

    assert syn.can_roll(kaisa, bees) in (True, False, None)
    gems = syn.gems(limit=8)
    assert 3 <= len(gems) <= 8
    assert all(g["rarity"] != "kPrismatic" for g in gems)
    # 每行字段完整
    row = syn.row(kaisa, bees)
    assert row and row["global_lift"] == pytest.approx(store.augment(bees).lift)
    # 避开榜按 lift 升序（可能为空但不应报错）
    av = syn.avoid(kaisa, n=3)
    assert all(x["lift"] <= -0.025 for x in av)
