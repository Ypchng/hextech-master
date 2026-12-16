"""海克斯属性标签（data/knowledge/tags.json）完整性 + 示例校验。"""
from __future__ import annotations

from aramhelper import knowledge
from aramhelper.data import DataStore


def _kb(store: DataStore) -> knowledge.KnowledgeBase:
    kb = knowledge.KnowledgeBase.load()
    assert kb.tags_updated
    return kb


def test_tags_complete(store):
    kb = _kb(store)
    defs = kb.tag_defs()
    assert len(defs) == 17
    keys = kb.tag_keys()
    assert len(keys) == len(set(keys))
    assert "atkspd" in keys and "haste" in keys and "crit" in keys and "heal" in keys
    names = [d["name"] for d in defs]
    assert "攻速" in names and "技能急速" in names and "暴击" in names
    assert all(d["desc"] for d in defs)

    # 全部海克斯至少 1 个标签，且标签都在定义内
    assert len(kb.aug_tags) == len(store.augments) == 239
    counts = {k: 0 for k in keys}
    for aid in store.augments:
        tags = kb.tags_for_augment(aid)
        assert tags, f"未打标: {aid}"
        for t in tags:
            assert t in counts
            counts[t] += 1
    assert all(v > 0 for v in counts.values())
    # 每个标签都有一定覆盖量
    assert counts["atkspd"] >= 10 and counts["haste"] >= 20 and counts["crit"] >= 10


def test_tag_examples_and_queries(store):
    kb = _kb(store)
    by_name = {a.name: a.id for a in store.augments.values()}

    # 人工校正过的易误判条目
    assert kb.tags_for_augment(by_name["虚幻武器"]) == ("onhit", "skill")      # 不含 haste
    assert kb.tags_for_augment(by_name["灵巧"]) == ("atkspd",)
    assert set(kb.tags_for_augment(by_name["狂热者"])) == {"atkspd", "crit"}
    assert "haste" not in kb.tags_for_augment(by_name["升级：无尽之刃"])
    assert "crit" in kb.tags_for_augment(by_name["珠光护手"])
    assert "heal" in kb.tags_for_augment(by_name["渴血"])
    assert "ult" in kb.tags_for_augment(by_name["终极刷新"])
    assert "summoner" in kb.tags_for_augment(by_name["史上最大雪球"])
    assert "cc" in kb.tags_for_augment(by_name["冰寒"])
    assert "pen" in kb.tags_for_augment(by_name["穿针引线"])

    # 查询：交集 / 并集
    both = kb.augments_with_tags(["atkspd", "crit"])
    assert by_name["狂热者"] in both and by_name["暴击律动"] in both and by_name["大腕"] in both
    assert by_name["灵巧"] not in both
    any_of = kb.augments_with_tags(["atkspd", "crit"], match_all=False)
    assert any_of == kb.augments_with_tags(["atkspd"]) | kb.augments_with_tags(["crit"])
    assert kb.augments_with_tags([]) == set(kb.aug_tags)
    assert kb.tag_names_for_augment(by_name["虚幻武器"]) == ("普攻/射程", "技能/触发")
