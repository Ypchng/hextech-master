"""选人阶段组合推荐：英雄 + 本命海克斯三档 + 核心两件 + 队友搭配 → 粗估胜率排序。

数据全部来自 tier-list（173 英雄，样本 1.7 万~20 万局），不再额外发请求：
- 英雄强度：AramMeta 该英雄在海克斯大乱斗的整体胜率 / 样本数
- 海克斯上限：三个稀有度（棱彩/黄金/白银）各取该英雄收益最高的第 1 名，
  lift 按 g/(g+aug_shrink_games) 收缩（小样本往 0 拉）后相加
- 核心两件：destinyItem.items 里「胜率正贡献 × 选取率」最高的两件成装（排除鞋与 <2000 的散件）
- 队友搭配：pairs 里与该队友英雄的胜率协同 lift（样本 >= pair_min_games）

粗估胜率 = 基础胜率 + ceiling_weight × 海克斯上限 + pair_weight × 队友搭配
权重是「折价」而不是精确预测：lift 是条件统计（选择偏差），且拿到最优海克斯不等于必选/必赢。
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from .data import Augment, DataStore
from .paths import LOG_DIR, fmt_pct

RARITY_ORDER = ("kPrismatic", "kGold", "kSilver")
RARITY_CN = {"kPrismatic": "棱彩", "kGold": "黄金", "kSilver": "白银"}

DEFAULTS: dict = {
    "ceiling_weight": 0.25,     # 海克斯上限折算权重
    "aug_shrink_games": 500.0,  # lift 收缩常数：g/(g+500)
    "min_aug_games": 500,       # 单档首选样本低于此值时仍在无合格项时按第 1 名兜底
    "pair_weight": 0.5,         # 队友搭配 lift 折算权重
    "pair_min_games": 1000,     # 队友搭配最少共同样本
    "min_champ_games": 1000,    # 英雄进入排行的最少样本
    "core_items": 2,            # 核心装数量
    "min_item_pick": 0.08,      # 核心装最低选取率
    "overlay_rows": 5,          # 浮窗里最多显示几个候选
}


def _cfg(cfg: dict | None) -> dict:
    out = dict(DEFAULTS)
    if isinstance(cfg, dict):
        out.update({k: v for k, v in (cfg.get("draft") or {}).items() if v is not None})
    return out


@dataclass
class AugSlot:
    rarity: str
    aug: Augment
    lift: float
    games: int
    pick: float
    shrunk: float


@dataclass
class ItemSlot:
    id: int
    name: str
    lift: float
    pick: float


@dataclass
class Synergy:
    champ_id: int
    name: str
    lift: float
    games: int
    z: float


@dataclass
class Combo:
    champion_id: int
    name: str
    base_wr: float
    games: int
    wr_rank: int = 0           # 全英雄基础胜率排名（1 最高）
    wr_total: int = 0
    slots: list[AugSlot] = field(default_factory=list)
    items: list[ItemSlot] = field(default_factory=list)
    synergy: list[Synergy] = field(default_factory=list)
    ceiling: float = 0.0       # 三档海克斯收缩后上限之和
    pair_bonus: float = 0.0    # 队友搭配折算加分
    score: float = 0.0         # 粗估胜率
    rank: int = 0              # 本次候选里的排名（1 起）


# ------------------------------------------------------------------ helpers
def _wr_board(store: DataStore) -> tuple[dict[int, int], int]:
    """全英雄按基础胜率排名（缓存到 store 上，只算一次）。"""
    cached = getattr(store, "_draft_wr_board", None)
    if cached is not None:
        return cached
    rows: list[tuple[float, int]] = []
    for sid, c in (store.am_champs or {}).items():
        try:
            cid = int(sid)
            wr = float(c.get("wr") or 0.0)
            g = int(c.get("g") or 0)
        except Exception:
            continue
        if wr > 0 and g >= int(DEFAULTS["min_champ_games"]):
            rows.append((wr, cid))
    rows.sort(reverse=True)
    rank_map = {cid: i + 1 for i, (_wr, cid) in enumerate(rows)}
    board = (rank_map, len(rows))
    try:
        store._draft_wr_board = board  # type: ignore[attr-defined]
    except Exception:
        pass
    return board


def _champ_display(store: DataStore, cid: int) -> str:
    ch = store.champion(cid)
    if ch is not None and ch.name:
        return ch.name
    ac = (store.am_champs or {}).get(str(cid)) or {}
    return str(ac.get("name_zh") or ac.get("name") or f"#{cid}")


def _aug_slot(store: DataStore, top_list: list, rarity: str, dcfg: dict) -> AugSlot | None:
    if not top_list:
        return None
    min_g = int(dcfg["min_aug_games"])
    chosen = None
    for it in top_list:
        try:
            if int(it.get("g") or 0) >= min_g and store.augment(int(it.get("id"))) is not None:
                chosen = it
                break
        except Exception:
            continue
    if chosen is None:
        chosen = top_list[0]
    try:
        aug = store.augment(int(chosen.get("id")))
        if aug is None:
            return None
        lift = float(chosen.get("lift") or 0.0)
        games = int(chosen.get("g") or 0)
        pick = float(chosen.get("pick") or 0.0)
    except Exception:
        return None
    shrunk = lift * games / (games + float(dcfg["aug_shrink_games"])) if games > 0 else 0.0
    return AugSlot(rarity=rarity, aug=aug, lift=lift, games=games, pick=pick, shrunk=shrunk)


def _core_items(store: DataStore, ac: dict, dcfg: dict) -> list[ItemSlot]:
    """从 destinyItem.items 选核心成装：胜率正贡献 × 选取率，逐步放宽兜底。"""
    n = int(dcfg["core_items"])
    raw = [it for it in ((ac.get("destinyItem") or {}).get("items") or []) if isinstance(it, dict)]
    cands: list[ItemSlot] = []
    for it in raw:
        try:
            iid = int(it.get("id"))
            pick = float(it.get("pick") or 0.0)
            lift = float(it.get("lift") or 0.0)
        except Exception:
            continue
        info = store.item(iid)
        if not info:
            continue
        if any("Boot" in str(t) for t in (info.get("tags") or [])):
            continue
        if store.item_gold(iid) < 2000:
            continue
        cands.append(ItemSlot(id=iid, name=store.item_name(iid), lift=lift, pick=pick))

    def _pick(items: list[ItemSlot], k: int) -> list[ItemSlot]:
        items = sorted(items, key=lambda s: (s.lift * s.pick, s.pick), reverse=True)
        return items[:k]

    min_pick = float(dcfg["min_item_pick"])
    good = [s for s in cands if s.lift > 0 and s.pick >= min_pick]
    out = _pick(good, n)
    if len(out) < n:
        # 放宽选取率门槛（保留正贡献）
        looser = _pick([s for s in cands if s.lift > 0 and s not in out], n - len(out))
        out.extend(looser)
    if len(out) < n:
        # 最后兜底：选率最高的成装（可能是负贡献，只为了不空着）
        rest = _pick([s for s in cands if s not in out], n - len(out))
        out.extend(rest)
    return out


def _synergy(store: DataStore, ac: dict, team_ids: list[int], cid: int, dcfg: dict) -> tuple[list[Synergy], float]:
    ts = {int(t) for t in team_ids if int(t) and int(t) != cid}
    out: list[Synergy] = []
    bonus = 0.0
    if not ts:
        return out, bonus
    min_g = int(dcfg["pair_min_games"])
    w = float(dcfg["pair_weight"])
    for p in ac.get("pairs") or []:
        try:
            pid = int(p.get("id"))
            g = int(p.get("g") or 0)
            lift = float(p.get("lift") or 0.0)
            z = float(p.get("z") or 0.0)
        except Exception:
            continue
        if pid not in ts or g < min_g or lift <= 0 or z < 2.0:
            continue
        out.append(Synergy(champ_id=pid, name=_champ_display(store, pid), lift=lift, games=g, z=z))
        bonus += w * lift
    out.sort(key=lambda s: (s.lift, s.games), reverse=True)
    return out, bonus


# ------------------------------------------------------------------- build
def build_combo(store: DataStore, champion_id: int, team_ids: list[int] | None = None,
                cfg: dict | None = None) -> Combo | None:
    dcfg = _cfg(cfg)
    cid = int(champion_id)
    ac = (store.am_champs or {}).get(str(cid))
    if not isinstance(ac, dict):
        return None
    try:
        base_wr = float(ac.get("wr") or 0.0)
        games = int(ac.get("g") or 0)
    except Exception:
        return None
    if base_wr <= 0 or games < int(dcfg["min_champ_games"]):
        return None

    rank_map, total = _wr_board(store)
    slots: list[AugSlot] = []
    top = ac.get("top") or {}
    for rarity in RARITY_ORDER:
        s = _aug_slot(store, top.get(rarity) or [], rarity, dcfg)
        if s is not None:
            slots.append(s)
    ceiling = sum(s.shrunk for s in slots)
    items = _core_items(store, ac, dcfg)
    synergy, pair_bonus = _synergy(store, ac, list(team_ids or []), cid, dcfg)
    score = base_wr + float(dcfg["ceiling_weight"]) * ceiling + pair_bonus
    return Combo(
        champion_id=cid, name=_champ_display(store, cid), base_wr=base_wr, games=games,
        wr_rank=rank_map.get(cid, 0), wr_total=total, slots=slots, items=items,
        synergy=synergy, ceiling=ceiling, pair_bonus=pair_bonus, score=score,
    )


def rank_combos(store: DataStore, champion_ids: list[int], team_ids: list[int] | None = None,
                cfg: dict | None = None) -> list[Combo]:
    seen: set[int] = set()
    combos: list[Combo] = []
    for cid in champion_ids or []:
        try:
            cid = int(cid)
        except Exception:
            continue
        if cid <= 0 or cid in seen:
            continue
        seen.add(cid)
        c = build_combo(store, cid, team_ids=team_ids, cfg=cfg)
        if c is not None:
            combos.append(c)
    combos.sort(key=lambda c: (-c.score, -c.base_wr, c.name))
    for i, c in enumerate(combos, start=1):
        c.rank = i
    return combos


def top_combos(store: DataStore, n: int = 15, team_ids: list[int] | None = None,
               cfg: dict | None = None) -> list[Combo]:
    ids: list[int] = []
    for sid in (store.am_champs or {}):
        try:
            ids.append(int(sid))
        except Exception:
            continue
    combos = rank_combos(store, ids, team_ids=team_ids, cfg=cfg)
    return combos[: max(1, int(n))]


# --------------------------------------------------------------- formatting
def combo_lines(c: Combo, local_id: int | None = None) -> list[str]:
    mark = "  【当前】" if local_id and int(local_id) == c.champion_id else ""
    rk = f"全英雄 #{c.wr_rank}/{c.wr_total}，{c.games} 局" if c.wr_rank else f"{c.games} 局"
    head = f"#{c.rank} {c.name}{mark}  {c.base_wr * 100:.1f}% → 粗估 {c.score * 100:.1f}%（{rk}）"
    aug_txt = " | ".join(
        f"{RARITY_CN.get(s.rarity, s.rarity)} {s.aug.name} {fmt_pct(s.lift)}（{s.games}局）"
        for s in c.slots
    ) or "无可用海克斯样本"
    out = [head, f"    海克斯套餐: {aug_txt}"]
    if c.items:
        it_txt = " + ".join(
            f"{it.name} {fmt_pct(it.lift)}（pick {it.pick * 100:.0f}%）" for it in c.items
        )
        out.append(f"    核心两件: {it_txt}")
    else:
        out.append("    核心两件: 暂无足够出装样本")
    if c.synergy:
        syn_txt = "、".join(
            f"{s.name} {fmt_pct(s.lift)}（z {s.z:.1f}，{s.games}局）" for s in c.synergy[:3]
        )
        out.append(f"    队友搭配: {syn_txt}")
    return out


def overlay_rows(combos: list[Combo], local_id: int | None = None, cfg: dict | None = None,
                 limit: int | None = None) -> list[dict]:
    """组合 → 浮窗行数据（limit=None 时按配置 overlay_rows 截断；str 字段供旧绘制/日志，
    slots/core/base_txt/est_txt/synergy_items 供可交互推荐浮窗使用）。"""
    dcfg = _cfg(cfg)
    n = int(dcfg["overlay_rows"]) if limit is None else max(1, int(limit))
    rows: list[dict] = []
    for c in combos[:n]:
        augs = " · ".join(
            f"{RARITY_CN.get(s.rarity, s.rarity)} {s.aug.name} {fmt_pct(s.lift)}" for s in c.slots
        )
        items = ("核心 " + " + ".join(it.name for it in c.items)) if c.items else "核心装 样本不足"
        syn = ""
        if c.synergy:
            syn = "搭配 " + "、".join(f"{s.name} {fmt_pct(s.lift)}" for s in c.synergy[:2])
        rows.append({
            "id": c.champion_id,
            "rank": c.rank,
            "name": c.name,
            "score": f"{c.base_wr * 100:.1f}% → {c.score * 100:.1f}%",
            "base_txt": f"{c.base_wr * 100:.1f}%",
            "est_txt": f"{c.score * 100:.1f}%",
            "augs": augs,
            "items": items,
            "synergy": syn,
            "slots": [
                {"rarity": s.rarity, "rarity_cn": RARITY_CN.get(s.rarity, s.rarity),
                 "name": s.aug.name, "lift": fmt_pct(s.lift)}
                for s in c.slots
            ],
            "core": [it.name for it in c.items],
            "synergy_items": [{"name": s.name, "lift": fmt_pct(s.lift)} for s in c.synergy[:2]],
            "is_local": bool(local_id and int(local_id) == c.champion_id),
        })
    return rows


def overlay_state(store: DataStore, state, cfg: dict | None = None) -> dict | None:
    """从 lcu.SelectState 生成浮窗用的 draft 状态（不可用返回 None）。"""
    if state is None:
        return None
    combos = rank_combos(store, list(state.candidates), list(state.team_ids), cfg)
    if not combos:
        return None
    dcfg = _cfg(cfg)
    patch = store.patch or ""
    rows = overlay_rows(combos, local_id=state.local_champion_id, cfg=cfg)
    heroes = overlay_rows(combos, local_id=state.local_champion_id, cfg=cfg, limit=len(combos))
    shown = f"，显示前 {len(rows)}" if len(rows) < len(combos) else ""
    footer = (f"粗估 = 英雄胜率 + {dcfg['ceiling_weight'] * 100:.0f}%×三档海克斯上限"
              f" + {dcfg['pair_weight'] * 100:.0f}%×队友搭配 · AramMeta {patch} · 非精确预测")
    return {
        "title": f"选人组合推荐 · 海克斯大乱斗 {patch} · 可选 {len(combos)} 个英雄{shown}",
        "rows": rows,
        "heroes": heroes,
        "local_id": state.local_champion_id,
        "total": len(combos),
        "footer": footer,
    }


def save_select_debug(session: dict | None, state) -> Path:
    """把选人 session 的关键字段存一份到 logs/draft/，用于实测校准字段名。"""
    out_dir = LOG_DIR / "draft"
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    sess = session if isinstance(session, dict) else {}
    brief = {
        "ts": ts,
        "keys": sorted(sess.keys()) if sess else [],
        "localPlayerCellId": sess.get("localPlayerCellId"),
        "myTeam": [
            {k: m.get(k) for k in ("cellId", "championId", "championPickIntent", "assignedPosition", "selectedSkinId")}
            for m in (sess.get("myTeam") or []) if isinstance(m, dict)
        ],
        "benchChampions": sess.get("benchChampions"),
        "actions": [
            [{k: a.get(k) for k in ("actorCellId", "type", "championId", "completed", "isAllyAction")}
             for a in grp if isinstance(a, dict)]
            for grp in (sess.get("actions") or []) if isinstance(grp, list)
        ],
        "parsed": {
            "local_champion_id": getattr(state, "local_champion_id", None),
            "bench_ids": list(getattr(state, "bench_ids", []) or []),
            "team_ids": list(getattr(state, "team_ids", []) or []),
            "candidates": list(getattr(state, "candidates", []) or []),
        },
    }
    path = out_dir / f"select_{ts}.json"
    path.write_text(json.dumps(brief, ensure_ascii=False, indent=2), encoding="utf-8")
    return path
