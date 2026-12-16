from aramhelper import build, rating


def test_rate_cards_uses_champion_data(store):
    advice = rating.rate_cards(store, 10, 0, [1029, 1205, 2009], cfg={})
    assert len(advice.ratings) == 3
    assert advice.ratings[0].recommended
    assert [r.rank for r in advice.ratings] == [1, 2, 3]
    # 排序单调不增
    scores = [r.score for r in advice.ratings]
    assert scores == sorted(scores, reverse=True)
    assert "首选" in advice.text or "重随" in advice.text
    # 文字行能正常格式化
    assert "全局" in rating.format_card_line(advice.ratings[0])


def test_rate_cards_reroll_advice(store):
    # 挑三张全局最弱的海克斯
    weak = sorted((a for a in store.augments.values() if a.games >= 500), key=lambda a: a.lift)[:3]
    advice = rating.rate_cards(store, 10, 0, [a.id for a in weak], cfg={"thresholds": {"reroll_if_best_below": -0.01}})
    assert advice.reroll is True
    assert "重随" in advice.text


def test_enemy_pick_info(store):
    strong = max((a for a in store.augments.values() if a.games >= 5000), key=lambda a: a.lift)
    info = rating.enemy_pick_info(store, 50, strong.id, cfg={})
    assert info and info["strong"] is True

    weak = min((a for a in store.augments.values() if a.games >= 5000), key=lambda a: a.lift)
    info2 = rating.enemy_pick_info(store, 50, weak.id, cfg={})
    assert info2 and info2["strong"] is False


def test_build_advice(store):
    adv = build.advise_build(store, 10, owned_ids=[], enemy_champion_ids=[103, 157, 81, 111, 86], cfg={})
    assert adv is not None
    assert len(adv.core_names) == 2
    assert all(adv.next_items)
    lines = adv.panel_lines()
    assert any(l.startswith("核心：") for l in lines)
    assert any(l.startswith("下一件：") for l in lines)
    assert "敌方" in adv.enemy_note

    # 已拥有核心第一件后，下一件不应再推荐它
    first_core_id = None
    # 从核心名反查 id
    for iid in (3115, 2510):
        if store.item_name(iid) in adv.core_names:
            first_core_id = iid
            break
    if first_core_id:
        adv2 = build.advise_build(store, 10, owned_ids=[first_core_id],
                                  enemy_champion_ids=[103, 157, 81, 111, 86], cfg={})
        names = [n for n, _ in adv2.next_items]
        assert store.item_name(first_core_id) not in names
