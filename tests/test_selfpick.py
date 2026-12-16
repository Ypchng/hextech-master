"""本人已选海克斯（点击推断 / 接口窄信号）→ 核心玩法 / 后续海克斯与出装 / 出装方向测试。"""
from __future__ import annotations

from types import SimpleNamespace

from aramhelper import coreplan, gameinfo, knowledge, liveclient, rating, selfpick, winapi
from aramhelper.app import HelperWorker
from aramhelper.liveclient import GameSnapshot, Player


def _yi_snap(with_signal: bool = False) -> GameSnapshot:
    spells = {
        "summonerSpellOne": {"displayName": "闪现", "rawDisplayName": "GeneratedTip_SummonerSpell_SummonerFlash_DisplayName"},
        "summonerSpellTwo": {"displayName": "标记", "rawDisplayName": "GeneratedTip_SummonerSpell_SummonerMark_DisplayName"},
    }
    if with_signal:
        spells["summonerSpellTwo"] = {"displayName": "标记",
                                      "rawDisplayName": "Augment_ARAM_MysticPunch_Pick"}
    raw = {
        "activePlayer": {"summonerName": "我#1", "riotId": "我#1", "level": 9, "currentGold": 900.0,
                         "championStats": {"currentHealth": 800.0, "maxHealth": 1400.0,
                                           "attackDamage": 120.0, "attackSpeed": 1.1},
                         "abilities": {"Q": {"displayName": "阿尔法突袭", "abilityLevel": 5}}},
        "allPlayers": [
            {"championName": "易", "rawChampionName": "game_character_displayname_MasterYi",
             "team": "CHAOS", "level": 9, "isDead": False, "respawnTimer": 0.0,
             "summonerName": "我#1", "riotId": "我#1", "items": [],
             "scores": {"kills": 4, "deaths": 1, "assists": 2, "creepScore": 12},
             "summonerSpells": spells},
            {"championName": "皮城女警", "rawChampionName": "game_character_displayname_Caitlyn",
             "team": "ORDER", "level": 8, "isDead": False, "respawnTimer": 0.0,
             "summonerName": "敌人#2", "riotId": "敌人#2", "items": [],
             "scores": {"kills": 1, "deaths": 2, "assists": 0, "creepScore": 40},
             "summonerSpells": {"summonerSpellOne": {"displayName": "闪现"},
                                "summonerSpellTwo": {"displayName": "标记"}}},
        ],
        "events": {"Events": []},
        "gameData": {"gameMode": "KIWI", "gameTime": 300.0, "mapName": "Map12", "mapNumber": 12},
    }
    return liveclient.parse(raw)


# ------------------------------------------------------------------ 点击推断
def test_click_pick_tracker_maps_click_to_card():
    state = {"click": False, "pos": (0, 0)}

    def probe():
        return state["click"], state["pos"]

    tr = selfpick.ClickPickTracker(timeout=5.0, probe=probe)
    client = (100, 200, 1920, 1080)     # 客户区屏幕坐标 left, top, w, h

    def card(aid, bx, by=300, bw=160, bh=30):
        return SimpleNamespace(aug_id=aid, bbox=(bx, by, bw, bh))

    matches = [card(1041, 500), card(2005, 880), card(2107, 1260)]
    off = (0, 0, 1920, 1080)
    tr.set_offer(matches, off, client, now=10.0)
    assert tr.has_offer

    # 没点击 → 不产出；点第二张卡（屏幕坐标 = client 偏移 + 卡位）
    assert tr.poll(now=10.5) is None
    state.update(click=True, pos=(100 + 880 + 80, 200 + 300 + 15))
    assert tr.poll(now=11.0) == 2005
    assert not tr.has_offer

    # 点refresh区（卡面下方）→ 不算选卡，卡位保留
    state.update(click=False)
    assert tr.set_offer(matches, off, client, now=12.0) is None
    state.update(click=True, pos=(100 + 960, 200 + 900))
    assert tr.poll(now=12.5) is None
    assert tr.has_offer

    # 卡面区域横向中点：点两张卡之间的分界左侧仍算左卡
    state.update(click=True, pos=(100 + 500 + 80 + 90, 200 + 320))
    assert tr.poll(now=13.0) == 1041

    # 超时未刷新 → 作废
    state.update(click=False)
    tr.set_offer(matches, off, client, now=20.0)
    state.update(click=True, pos=(100 + 1260 + 80, 200 + 330))
    assert tr.poll(now=30.0) is None
    assert not tr.has_offer


def test_click_tracker_needs_two_cards_and_handles_single():
    state = {"click": True, "pos": (500, 420)}

    def probe():
        c = state["click"]
        state["click"] = False
        return c, state["pos"]

    tr = selfpick.ClickPickTracker(probe=probe)
    one = [SimpleNamespace(aug_id=1029, bbox=(400, 300, 200, 30))]
    # 单卡时半宽按客户区 15% 切；点击落在卡上 → 建立卡位时回查直接命中
    assert tr.set_offer(one, (0, 0, 1920, 1080), (0, 0, 1920, 1080), now=1.0) == 1029
    assert not tr.has_offer
    state["click"] = False
    tr.set_offer([], (0, 0, 1920, 1080), (0, 0, 1920, 1080), now=2.0)
    assert not tr.has_offer


class _FakeWatcher:
    def __init__(self):
        self.events: list[tuple[float, float, float]] = []

    def push(self, t, x, y):
        self.events.append((float(t), float(x), float(y)))

    def drain(self):
        out, self.events = self.events, []
        return out


def _cards3():
    def card(aid, bx, by=300, bw=160, bh=30):
        return SimpleNamespace(aug_id=aid, bbox=(bx, by, bw, bh))
    return [card(1041, 500), card(2005, 880), card(2107, 1260)]


def test_click_before_offer_matched_retroactively():
    """OCR 还没跑完玩家就点了卡（真实对局里最常见的时机）：不能丢。"""
    state = {"click": True, "pos": (1060, 515)}     # 第二张卡（100+880+80, 200+300+15）

    def probe():
        c = state["click"]
        state["click"] = False
        return c, state["pos"]

    tr = selfpick.ClickPickTracker(probe=probe)
    client = (100, 200, 1920, 1080)
    off = (0, 0, 1920, 1080)
    # 卡位还没有：poll 只把点击收进 pending
    assert tr.poll(now=1.0) is None and not tr.has_offer
    state["pos"] = (1500, 900)                      # 点完卡玩家把鼠标移走了
    # 3 秒后 OCR 才认出卡面：按「按下瞬间」的位置回查 → 命中第二张
    assert tr.set_offer(_cards3(), off, client, now=4.0) == 2005
    assert not tr.has_offer


def test_watcher_click_uses_press_position_and_time():
    w = _FakeWatcher()
    tr = selfpick.ClickPickTracker(watcher=w)
    client = (100, 200, 1920, 1080)
    off = (0, 0, 1920, 1080)
    w.push(1.2, 1440, 515)                          # 按下第三张卡（cx=100+1260+80=1440）
    assert tr.set_offer(_cards3(), off, client, now=4.0) == 2107
    # 卡位建立之后的点击：按按下瞬间的位置匹配，之后鼠标移走也不影响
    assert tr.set_offer(_cards3(), off, client, now=10.0) is None
    w.push(10.8, 680, 515)                          # 第一张卡
    assert tr.poll(now=14.0) == 1041


def test_offer_window_expiry_and_stale_clicks_pruned():
    w = _FakeWatcher()
    tr = selfpick.ClickPickTracker(watcher=w)
    client = (100, 200, 1920, 1080)
    off = (0, 0, 1920, 1080)
    w.push(1.0, 680, 515)                           # 很早以前的点击
    # 20 秒后才建立卡位：pre_window=9 → 1.0 早于时间窗，不算
    assert tr.set_offer(_cards3(), off, client, now=20.0) is None
    assert tr.has_offer
    # 建立 6 秒后（超过 timeout）才点卡：卡位已作废，不算
    w.push(26.5, 680, 515)
    assert tr.poll(now=27.0) is None
    assert not tr.has_offer


def test_click_watcher_records_one_event_per_press():
    seq = {"st": 0x8000, "pos": (321, 654)}

    def key_state():
        st = seq["st"]
        if st & 0x0001:                     # 模拟 GetAsyncKeyState 的「自上次以来」位读后清零
            seq["st"] = st & ~0x0001
        return st

    cw = winapi.ClickWatcher(interval=0.005, key_state=key_state, cursor=lambda: seq["pos"])
    seq["st"] = 0x8001                      # 按下沿（自上次调用以来按过 + 当前按下）
    cw._sample(1.0)
    assert cw.drain() == [(1.0, 321.0, 654.0)]
    seq["st"] = 0x8000                              # 按住不放：不重复记
    cw._sample(1.02)
    assert cw.drain() == []
    seq["st"] = 0x0000                              # 松开
    cw._sample(1.05)
    assert cw.drain() == []
    seq.update(st=0x8001, pos=(10, 20))             # 第二次按下 → 记新的按下瞬间位置
    cw._sample(1.5)
    assert cw.drain() == [(1.5, 10.0, 20.0)]
    seq["st"] = 0x0000
    cw._sample(1.55)
    seq["st"] = 0x0001                              # 极短点击（按下+松开都发生在两次采样之间）
    cw._sample(2.0)
    assert cw.drain() == [(2.0, 10.0, 20.0)]
    cw._sample(2.02)                                # 同一次按压不会记两次
    assert cw.drain() == []
    assert cw.press_count() == 0


def test_api_signal_parsing():
    snap = _yi_snap(with_signal=True)
    assert snap.local.augment_keys == ("MysticPunch",)
    assert snap.players[1].augment_keys == ()
    # 退役的旧字段不误伤
    assert liveclient._parse_augment_keys({"summonerSpellOne": {"rawDisplayName": "GeneratedTip_x"}}) == ()
    assert liveclient._parse_augment_keys(None) == ()


# ------------------------------------------------------------------ 核心玩法
def test_core_plan_for_yi_mystic_punch(store):
    cid = store.match_champion("易")
    plan = coreplan.build_plan(store, knowledge.get_kb(), cid, [{"aug_id": 1058, "source": "click"}])
    assert plan is not None and plan["augment"] == "秘术冲拳"
    names = plan["next_names"]
    assert "虚幻武器" in names and names[0] == "虚幻武器"
    wu = next(x for x in plan["next"] if x["name"] == "虚幻武器")
    assert wu["core_next"] is True and wu["can_roll"] is True
    assert plan["items"] and any("鬼索" in x or "破败" in x for x in plan["items"])
    assert plan["generic"] is False
    # 已选过的不再出现在后续推荐里
    plan2 = coreplan.build_plan(store, knowledge.get_kb(), cid, [1058, 1029])
    assert all(x["id"] != 1029 for x in plan2["next"])
    assert any(c["title"] == "无限技能循环" for c in plan2["combos"])
    assert "后续优先" in coreplan.format_plan_text(plan)


def test_core_plan_generic_and_missing(store):
    kb = knowledge.get_kb()
    # 选一个不在任何核心条目的普通海克斯 → None
    assert coreplan.build_plan(store, kb, store.match_champion("易"), [1001]) is None
    # 核心条目存在但不属于该英雄 → 通用建议（generic=True）
    plan = coreplan.build_plan(store, kb, store.match_champion("皮城女警"), [1058])
    assert plan is not None and plan["generic"] is True
    assert plan["next"]


def test_combo_rules(store):
    combos = coreplan.check_combos(store, [1058, 1029])
    c = next(x for x in combos if set(x["names"]) == {"秘术冲拳", "虚幻武器"})
    assert "抱团" in c["warn"] or "无限" in c["title"]
    assert coreplan.check_combos(store, [1058]) == []
    tap, _ = store.match_augment("踢踏舞")
    assert coreplan.check_combos(store, [1029, tap])     # 虚幻武器 + 踢踏舞
    assert coreplan.check_combos(store, []) == []


def test_champion_augments_for_champion(store):
    cid = store.match_champion("塔姆")
    rows = coreplan.champion_augments(store, cid, [1029], limit=6)
    assert rows and len(rows) <= 6
    assert all(r["can_roll"] is not False for r in rows)
    lifts = [r["lift"] for r in rows]
    assert lifts == sorted(lifts, reverse=True)
    assert rows[0]["name"] == "小蜜蜂！！！" and rows[0]["owned"] is False
    assert any(r["owned"] for r in rows) if any(r["id"] == 1029 for r in rows) else True
    # 池子可刷标记来自 poolAugments
    assert all(isinstance(r["can_roll"], bool) for r in rows)


# ------------------------------------------------------------------ 评分加成
def test_rate_cards_core_next_boost(store):
    cid = store.match_champion("易")
    cards = [1029, 1002, 1098]
    base = rating.rate_cards(store, cid, 1, cards)
    after = rating.rate_cards(store, cid, 1, cards, picked_ids=[1058])
    b = {r.aug.id: r for r in base.ratings}
    a = {r.aug.id: r for r in after.ratings}
    assert a[1029].core_next is True and b[1029].core_next is False
    assert a[1029].score > b[1029].score
    assert after.ratings[0].aug.id == 1029
    assert a[1029].core_next and a[1029].note_kind == "synergy"
    assert "核心玩法后续搭档" in rating.format_card_line(a[1029])


# ------------------------------------------------------------------ worker
def test_worker_records_click_picks_and_core_toast(store):
    w = HelperWorker(store, {"thresholds": {"reroll_if_best_below": -0.01}, "overlay": {"toast_seconds": 5},
                             "ocr": {}}, console=False)
    snap = _yi_snap()
    w._record_pick(1058, "click", snap)
    assert w._self_picks == [1058]
    assert w.self_pick_records()[0]["source"] == "click"
    assert w._toast and w._toast["kind"] == "core"
    assert "秘术冲拳" in w._toast["text"] and "虚幻武器" in w._toast["text"]
    # 重复记录不叠加
    w._record_pick(1058, "click", snap)
    assert w._self_picks == [1058]
    # 拿到第二件 → 组合成型提示
    w._record_pick(1029, "click", snap)
    assert "组合成型" in w._toast["text"] and w._toast["kind"] == "combo"
    assert "无敌斩准备就绪" in w._toast["text"]   # 剑圣专属高燃提示

    # 卡面：虚幻武器拿到「核心玩法搭档」提醒
    from aramhelper import vision
    ms = [vision.CardMatch(aug_id=1029, raw_text="虚幻武器", bbox=(100, 300, 160, 30), score=1.0),
          vision.CardMatch(aug_id=1002, raw_text="尖端发明家", bbox=(800, 300, 160, 30), score=1.0)]
    w._update_cards(ms, (0, 0, 1920, 1080), snap)
    b = next(x for x in w._cards_badges if x["aug_id"] == 1029)
    assert b["warn_kind"] == "synergy" and b["warn"]


def test_worker_records_click_made_before_ocr_offer(store):
    """真实对局里最常见的顺序：卡面出现 → 玩家点卡 → OCR 几秒后才认出卡面。"""
    w = HelperWorker(store, {"thresholds": {}, "overlay": {"toast_seconds": 5}, "ocr": {}}, console=False)
    fw = _FakeWatcher()
    w._click_tracker = selfpick.ClickPickTracker(watcher=fw, clock=lambda: 103.0)
    snap = _yi_snap()
    fw.push(100.0, 1060, 515)                   # 点了第二张卡（cx=100+880+80=1060, cy=200+300+15=515）
    assert w._click_tracker.poll(now=100.4) is None      # 卡位还没建：点击留在 pending 不能丢
    client = (100, 200, 1920, 1080)
    cards = [SimpleNamespace(aug_id=1041, bbox=(500, 300, 160, 30)),
             SimpleNamespace(aug_id=1029, bbox=(880, 300, 160, 30)),
             SimpleNamespace(aug_id=2107, bbox=(1260, 300, 160, 30))]
    w._track_card_offer(cards, (0, 0, 1920, 1080), client, snap)    # 3 秒后 OCR 才认出卡面 → 回查命中
    assert w._self_picks == [1029]
    assert w._pick_log[-1]["source"] == "click"
    assert w._toast and "虚幻武器" in w._toast["text"]


def test_worker_api_signal_and_enemy_combo(store):
    w = HelperWorker(store, {"thresholds": {"enemy_strong_lift": 0.025, "enemy_strong_games": 3000,
                                           "enemy_strong_champ_lift": 0.04},
                             "overlay": {"toast_seconds": 5}, "ocr": {}}, console=False)
    snap = _yi_snap(with_signal=True)
    w._apply_api_signals(snap)
    assert w._self_picks == [1058] and w._pick_log[0]["source"] == "api"

    # 敌方（仅当有信号时）：凑齐 秘术冲拳+虚幻武器 → combo 预警
    enemy = Player(summoner_name="敌方易", riot_id="敌方易#1", champion_name="易", team="ORDER",
                   is_local=False)
    w._note_enemy_pick(enemy, 1058)
    assert w._toast is not None and w._toast["kind"] == "core"
    w._note_enemy_pick(enemy, 1029)
    assert w._toast["kind"] == "combo" and "无限技能循环" in w._toast["text"]
    assert "敌方易" in w._toast["text"]


# ------------------------------------------------------------------ 视图模型
def test_live_view_with_self_picks_and_champ_pool(store):
    snap = _yi_snap()
    view = gameinfo.build_live_view(store, snap, picked=[{"aug_id": 1058, "source": "click"}])
    assert view.augments and view.augments[0]["name"] == "秘术冲拳"
    assert view.augments[0]["source_label"] == "三选一点击"
    assert view.core_plan and view.core_plan["augment"] == "秘术冲拳"
    assert any(x["name"] == "虚幻武器" for x in view.core_plan["next"])
    assert view.champ_augments and view.champ_augments[0]["owned"] is False
    assert view.archetypes and all("core" in a for a in view.archetypes)
    d = gameinfo.view_to_dict(view)
    assert d["augments"][0]["id"] == 1058 and d["core_plan"]["augment"] == "秘术冲拳"
    assert d["champ_augments"] and d["archetypes"]
    txt = gameinfo.format_view_text(view)
    assert "[我的海克斯]" in txt and "秘术冲拳" in txt and "三选一点击" in txt
    assert "核心玩法" in txt and "后续优先" in txt and "虚幻武器" in txt
    assert "[本英雄适配海克斯]" in txt and "[本英雄流派]" in txt

    # 不给 picked 时退回接口窄信号
    v2 = gameinfo.build_live_view(store, _yi_snap(with_signal=True))
    assert v2.augments and v2.augments[0]["name"] == "秘术冲拳"
    assert v2.augments[0]["source_label"] == "接口信号"
    # 什么都没有：字段为空但不崩
    v3 = gameinfo.build_live_view(store, _yi_snap())
    assert v3.augments == [] and v3.core_plan is None and v3.champ_augments
    assert "尚未" not in gameinfo.format_view_text(v3)


# ------------------------------------------------- 误判修正（2026-12-17）
def _slot_cards(ids=(1041, 2005, 2107)):
    xs = (500, 880, 1260)
    return [SimpleNamespace(aug_id=aid, bbox=(x, 300, 160, 30)) for aid, x in zip(ids, xs)]


def test_partial_ocr_unrecognized_slot_is_dead_zone():
    """只认出 2 张卡（中间那张没认出）时，点中间卡不能被算成左右邻卡。"""
    state = {"click": True, "pos": (1060, 515)}      # 中间卡中心（100+880+80, 200+300+15）

    def probe():
        c = state["click"]
        state["click"] = False
        return c, state["pos"]

    tr = selfpick.ClickPickTracker(probe=probe)
    client = (100, 200, 1920, 1080)
    off = (0, 0, 1920, 1080)
    partial = [SimpleNamespace(aug_id=1041, bbox=(500, 300, 160, 30)),
               SimpleNamespace(aug_id=2107, bbox=(1260, 300, 160, 30))]
    assert tr.set_offer(partial, off, client, now=10.0) is None
    assert tr.has_offer
    assert len(tr._offer["cells"]) == 2             # 只有认出的 1 号、3 号卡位有点击格
    assert all(c["slot"] in (0, 2) for c in tr._offer["cells"])
    # 点中间那个没认出的卡位：不算选卡，也不会摊给邻卡
    state.update(click=True, pos=(1060, 515))
    assert tr.poll(now=10.5) is None and tr.has_offer
    # 点认出的左卡：正常记
    state.update(click=True, pos=(100 + 500 + 80, 515))
    assert tr.poll(now=11.0) == 1041


def test_click_below_cards_reroll_button_ignored():
    """点卡面下方（重随按钮/商店区）不算选卡。"""
    state = {"click": True, "pos": (100 + 960, 200 + 850)}

    def probe():
        c = state["click"]
        state["click"] = False
        return c, state["pos"]

    tr = selfpick.ClickPickTracker(probe=probe)
    assert tr.set_offer(_slot_cards(), (0, 0, 1920, 1080), (100, 200, 1920, 1080), now=10.0) is None
    assert tr.has_offer
    # 同一横向位置但落在卡面内（第二张卡）才命中
    state.update(click=True, pos=(100 + 880 + 80, 200 + 300 + 15))
    assert tr.poll(now=10.5) == 2005


def test_stale_click_before_since_not_counted():
    """worker 传 since=截图前余量：更早的左键（上一轮/走路点击）不再被算到本轮。"""
    w = _FakeWatcher()
    tr = selfpick.ClickPickTracker(watcher=w)
    client = (100, 200, 1920, 1080)
    off = (0, 0, 1920, 1080)
    w.push(5.0, 680, 515)                              # 8 秒截图前的左键
    assert tr.set_offer(_slot_cards(), off, client, now=10.0, since=8.0) is None
    assert tr.has_offer
    w.push(8.6, 680, 515)                              # 截图后的选卡点击
    assert tr.poll(now=9.0) == 1041


def test_resolved_offer_not_rebound_on_fading_ocr_then_clear_rearms():
    """点选后卡面渐隐期间 OCR 再认出同一组卡不重新绑定；卡面消失 clear 后下一轮正常。"""
    w = _FakeWatcher()
    tr = selfpick.ClickPickTracker(watcher=w)
    client = (100, 200, 1920, 1080)
    off = (0, 0, 1920, 1080)
    w.push(8.6, 680, 515)
    assert tr.set_offer(_slot_cards(), off, client, now=9.0, since=7.0) == 1041
    # 0.8 秒后 OCR 又认出同一组卡（渐隐中）→ 不建立新卡位
    assert tr.set_offer(_slot_cards(), off, client, now=9.8, since=7.5) is None
    assert not tr.has_offer
    w.push(10.0, 680, 515)                             # 点选后随手点画面，不能再被记成第二次
    assert tr.poll(now=10.2) is None
    # 卡面消失 → clear 清空缓存点击；下一轮重新出现、新点击正常记录
    tr.clear()
    w.push(12.0, 680, 515)
    assert tr.poll(now=12.1) is None
    assert tr.set_offer(_slot_cards(), off, client, now=12.3, since=11.0) == 1041


def test_clear_discards_pending_clicks():
    w = _FakeWatcher()
    tr = selfpick.ClickPickTracker(watcher=w)
    client = (100, 200, 1920, 1080)
    off = (0, 0, 1920, 1080)
    w.push(9.0, 680, 515)
    assert tr.poll(now=9.1) is None                    # 无卡位，点击暂存
    tr.clear()                                         # 卡面消失/重置
    assert tr.set_offer(_slot_cards(), off, client, now=9.5, since=8.0) is None
    assert tr.has_offer


def test_worker_remove_pick_clears_cache_and_payload(store):
    w = HelperWorker(store, {"thresholds": {}, "overlay": {"toast_seconds": 5}, "ocr": {}}, console=False)
    snap = _yi_snap()
    w._record_pick(1058, "click", snap)
    w._record_pick(1029, "click", snap)
    w._current_cid = store.match_champion("易")
    sb1 = w._sidebar_payload()
    assert sb1 and [p["id"] for p in sb1["picks"]] == [1058, 1029]
    assert w.remove_pick(1058) is True
    assert w._self_picks == [1029]
    assert all(int(x.get("aug_id") or 0) != 1058 for x in w._pick_log)
    sb2 = w._sidebar_payload()
    assert sb2 is not sb1 and [p["id"] for p in sb2["picks"]] == [1029]
    assert w.remove_pick(1058) is False
