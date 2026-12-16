"""选人阶段组合推荐（draft）测试：LCU 选人会话解析、组合评分、浮窗行数据。"""
import math

from aramhelper import draft
from aramhelper import lcu


def _session():
    return {
        "localPlayerCellId": 2,
        "myTeam": [
            {"cellId": 1, "championId": 0, "championPickIntent": 901},
            {"cellId": 2, "championId": 0, "championPickIntent": 223},
            {"cellId": 3, "championId": 21, "championPickIntent": 0},
            {"cellId": 4, "championId": 0, "championPickIntent": 0},
        ],
        "benchChampions": [
            {"championId": 10, "enabled": True},
            {"championId": 22, "enabled": True},
            {"championId": 99, "enabled": False},
            157,
            10,  # 重复
        ],
    }


def test_parse_select_state():
    st = lcu.parse_select_state(_session())
    assert st is not None
    assert st.local_champion_id == 223
    assert st.bench_ids == [10, 22, 157]          # 跳过 enabled=False、去重、兼容 int
    assert st.team_ids == [901, 21]               # 预选/已选都算，自己除外，空位忽略
    assert st.candidates == [223, 10, 22, 157]
    assert st.signature == (223, (10, 22, 157), (21, 901))
    # 空 session / 非 dict
    assert lcu.parse_select_state(None) is None
    assert lcu.parse_select_state({}) is None
    # 没有 myTeam 只有长凳也能用（cellId 缺失时退化）
    st2 = lcu.parse_select_state({"benchChampions": [{"championId": 10}]})
    assert st2 is not None and st2.local_champion_id is None and st2.candidates == [10]


def test_build_combo_tahm_synergy():
    from aramhelper.data import DataStore
    store = DataStore().load()
    c = draft.build_combo(store, 223, team_ids=[901, 21], cfg=None)
    assert c is not None
    assert c.name == store.champion(223).name == "塔姆"
    assert [s.rarity for s in c.slots] == ["kPrismatic", "kGold", "kSilver"]
    assert all(s.aug.name and s.games > 0 for s in c.slots)
    assert math.isclose(c.ceiling, sum(s.shrunk for s in c.slots))
    assert [it.id for it in c.items] == [3084, 3083]      # 心之钢 + 狂徒
    assert {s.champ_id for s in c.synergy} == {901, 21}   # 斯莫德 / 厄运小姐 都是 Tahm 的强搭配
    assert c.pair_bonus > 0
    assert math.isclose(c.score, c.base_wr + 0.25 * c.ceiling + c.pair_bonus)
    # 没有队友时无搭配加成
    c0 = draft.build_combo(store, 223)
    assert c0 is not None and c0.synergy == [] and c0.pair_bonus == 0.0
    assert c0.score < c.score
    # 样本门槛：门槛调高后不参与
    assert draft.build_combo(store, 223, cfg={"draft": {"min_champ_games": 10**9}}) is None


def test_rank_combos_and_item_guard(store):
    combos = draft.rank_combos(store, [223, 10, 22, 81, 22, 99999], team_ids=[901])
    assert [c.rank for c in combos] == list(range(1, len(combos) + 1))
    assert [c.champion_id for c in combos].count(22) == 1
    scores = [c.score for c in combos]
    assert scores == sorted(scores, reverse=True)
    # 艾希（基础胜率垫底）：核心装不能把负贡献的陷阱装推出来
    ashe = next(c for c in combos if c.champion_id == 22)
    assert len(ashe.items) == 2
    assert all(it.lift > 0 and it.pick >= 0.08 for it in ashe.items)
    assert all(it.name not in ("残疫", "帝国指令", "视界专注") for it in ashe.items)
    assert "卢安娜的飓风" in [it.name for it in ashe.items] or "破败王者之刃" in [it.name for it in ashe.items]
    # 全英雄都能构建，三档海克斯都有
    allc = draft.rank_combos(store, [int(k) for k in store.am_champs])
    assert len(allc) == len(store.am_champs) == 173
    for c in allc:
        assert len(c.slots) == 3, c.name
        assert math.isfinite(c.score) and len(c.items) <= 2
    # 没有 destinyItem 的英雄（佛耶戈/洛/约里克）也不炸
    for cid in (234, 497, 83):
        c = draft.build_combo(store, cid)
        assert c is not None and len(c.slots) == 3 and c.items == []


def test_overlay_state_rows(store, tmp_path, monkeypatch):
    st = lcu.parse_select_state(_session())
    cfg = {"draft": {"overlay_rows": 3}}
    ds = draft.overlay_state(store, st, cfg)
    assert ds is not None
    assert len(ds["rows"]) == 3
    assert "可选 4 个英雄" in ds["title"] and "显示前 3" in ds["title"]
    r0 = ds["rows"][0]
    assert set(r0) >= {"rank", "name", "score", "augs", "items", "synergy", "is_local"}
    assert "棱彩" in r0["augs"] and "核心" in r0["items"]
    assert "→" in r0["score"]
    # 当前英雄（塔姆）+ 队友斯莫德/厄运小姐 加成后排第一，带【你】标记
    assert ds["rows"][0]["name"] == "塔姆" and ds["rows"][0]["is_local"] is True
    assert "搭配 斯莫德" in ds["rows"][0]["synergy"]
    # 调试摘要（写到临时目录，不污染 logs）
    monkeypatch.setattr(draft, "LOG_DIR", tmp_path)
    p = draft.save_select_debug(_session(), st)
    assert p.exists() and p.parent == tmp_path / "draft"
    import json
    d = json.loads(p.read_text(encoding="utf-8"))
    assert d["parsed"]["local_champion_id"] == 223
    assert d["parsed"]["bench_ids"] == [10, 22, 157]
    assert d["keys"] and "benchChampions" in d["keys"]
    # 没有候选时返回 None
    st_empty = lcu.SelectState(phase="ChampSelect")
    assert draft.overlay_state(store, st_empty, cfg) is None
