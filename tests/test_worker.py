from aramhelper import chat, vision
from aramhelper.app import HelperWorker
from aramhelper.liveclient import GameSnapshot, Player

CHAMPS = ["Kayle", "Garen", "Lux", "Jinx", "Thresh", "Swain", "Yasuo", "Ezreal", "Nautilus", "Darius"]


def _snap():
    players = []
    for i, c in enumerate(CHAMPS):
        players.append(Player(summoner_name=f"玩家{i}", riot_id=f"玩家{i}#1", champion_name=c,
                              team="ORDER" if i < 5 else "CHAOS", level=7, is_dead=(i == 0),
                              items=[3115] if i == 0 else [], is_local=(i == 0)))
    return GameSnapshot(players=players, local=players[0], game_time=100.0, game_mode="ARAM")


def test_worker_chat_and_cards(store):
    w = HelperWorker(store, {"thresholds": {"reroll_if_best_below": -0.01, "enemy_strong_lift": 0.025,
                                           "enemy_strong_games": 3000, "enemy_strong_champ_lift": 0.04},
                             "overlay": {"toast_seconds": 5}, "ocr": {}}, console=False)
    snap = _snap()
    refs = chat.player_refs(store, snap)
    tracker = chat.ChatTracker()

    # 自己选了物法皆修（盲选识别：按名字 玩家0）
    evs = tracker.process(["玩家0 (正义天使) 已选择了物法皆修."], refs, store)
    assert len(evs) == 1 and evs[0].is_local
    w._handle_events(evs, snap)
    assert w._self_picks == [1054]

    # 敌方（玩家5 = 斯维因）拿到全场最强海克斯 → 触发预警 toast
    strong = max((a for a in store.augments.values() if a.games >= 5000), key=lambda a: a.lift)
    evs2 = tracker.process([f"玩家5 (诺克萨斯统领) 已选择了{strong.name}."], refs, store)
    assert len(evs2) == 1 and evs2[0].player is not None and not evs2[0].player.is_local
    w._handle_events(evs2, snap)
    assert w._toast is not None and "敌方 斯维因" in w._toast["text"]

    # 卡面：三张图片位置 → 生成徽章（round_index 会取已选数量=1）
    matches = [
        vision.CardMatch(aug_id=1029, raw_text="虚幻武器", bbox=(100, 200, 180, 40), score=1.0),
        vision.CardMatch(aug_id=1205, raw_text="物理转魔法", bbox=(700, 200, 220, 40), score=1.0),
        vision.CardMatch(aug_id=2009, raw_text="狂热者", bbox=(1300, 200, 160, 40), score=1.0),
    ]
    w._update_cards(matches, (100, 80, 1800, 1200), snap)
    assert len(w._cards_badges) == 3
    assert any(b["kind"] == "best" and b["text"].startswith("#1") for b in w._cards_badges)
    assert w._cards_badges[0]["cx"] > 0
    assert w._local_champion_id(snap) == 10



def test_worker_offer_round_and_partial_cards(store, monkeypatch):
    """轮次靠三选一出现次数推进（不依赖聊天广播）；只识别到 2 张时仍给建议并标注。"""
    from aramhelper import rating as rating_mod
    from aramhelper import vision

    w = HelperWorker(store, {"thresholds": {"reroll_if_best_below": -0.01}, "overlay": {}, "ocr": {}}, console=False)
    snap = _snap()
    seen = {}
    orig = rating_mod.rate_cards

    def fake(store_, cid, round_index, card_ids, picked_ids=None, cfg=None):
        seen["round"] = round_index
        seen["cards"] = list(card_ids)
        return orig(store_, cid, round_index, card_ids, picked_ids=picked_ids, cfg=cfg)

    monkeypatch.setattr(rating_mod, "rate_cards", fake)
    w._offers_done = 2
    w._offer_active = False
    ms = [
        vision.CardMatch(aug_id=1041, raw_text="歌利亚巨人", bbox=(300, 360, 130, 26), score=1.0),
        vision.CardMatch(aug_id=2005, raw_text="扳机炼狱", bbox=(780, 360, 110, 26), score=1.0),
    ]
    w._update_cards(ms, (435, 216, 1680, 576), snap)
    assert seen["round"] == 2
    assert seen["cards"] == [1041, 2005]
    assert w._offer_active is True
    assert len(w._cards_badges) == 2


def test_worker_champ_select_draft(store, monkeypatch, tmp_path):
    """选人阶段（对局外）：读 LCU 选人 session → 生成组合推荐 → 前台是客户端窗口时发 draft 状态。"""
    from aramhelper import draft as draft_mod
    from aramhelper import winapi

    class FakeLcu:
        def __init__(self):
            self.session = None
            self.last_error = ""

        def phase(self):
            return "ChampSelect"

        def champ_select_session(self):
            return self.session

    fg = winapi.WindowInfo(hwnd=1, title="League of Legends", pid=1, exe="LeagueClientUx.exe",
                           rect=(0, 0, 1600, 900), client_rect=(0, 0, 1600, 900))
    states = []
    monkeypatch.setattr(draft_mod, "LOG_DIR", tmp_path)
    monkeypatch.setattr(winapi, "foreground_window", lambda: fg)
    monkeypatch.setattr(winapi, "is_iconic", lambda hwnd: False)

    fake = FakeLcu()
    fake.session = {"localPlayerCellId": 1,
                    "myTeam": [{"cellId": 1, "championId": 223}],
                    "benchChampions": [{"championId": 10}, {"championId": 22}]}
    w = HelperWorker(store, {"draft": {}}, emit=states.append, console=False)
    w._lcu = fake
    w._select_tick()
    assert states and states[-1]["visible"] is True
    d = states[-1]["draft"]
    assert len(d["rows"]) == 3
    assert d["rows"][0]["name"] == "凯尔" and d["rows"][0]["is_local"] is False
    tahm = next(r for r in d["rows"] if r["name"] == "塔姆")
    assert tahm["is_local"] is True
    assert states[-1]["rect"] == fg.client_rect
    assert any(p.name.startswith("select_") for p in (tmp_path / "draft").iterdir())

    # session 没变：复用同一份推荐对象，不重算
    w._select_tick()
    assert states[-1]["draft"] is d

    # 长凳/英雄变了 → 重算
    fake.session = {"localPlayerCellId": 1,
                    "myTeam": [{"cellId": 1, "championId": 10}],
                    "benchChampions": [{"championId": 157}]}
    w._select_polled = 0.0
    w._select_tick()
    assert states[-1]["draft"] is not d
    assert states[-1]["draft"]["rows"][0]["name"] == "亚索"
    assert states[-1]["draft"]["rows"][0]["is_local"] is False

    # 前台切到别的程序 → 隐藏浮窗
    other = winapi.WindowInfo(hwnd=2, title="x", pid=2, exe="notepad.exe",
                              rect=(0, 0, 10, 10), client_rect=(0, 0, 10, 10))
    monkeypatch.setattr(winapi, "foreground_window", lambda: other)
    w._select_tick()
    assert states[-1] == {"visible": False}
