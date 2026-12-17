"""英雄流派（出装/玩法流派）：来自 AramMeta 英雄详情的 itemClusters.groups。

每个英雄详情里 AramMeta 按核心装备把对局聚成 2~4 个流派（如塔姆的
「混伤命中 / 坦克」「法坦 / 混伤命中」「坦克 / 心之钢」），带选取率、胜率、
相对英雄平均的 lift、核心两件与成型顺序（completion）。三选一卡面出现时
在浮窗左侧列出几个流派，回答「这英雄有哪几条路可走」。
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .data import DataStore, to_simplified
from .paths import fmt_pct

DEFAULTS: dict = {
    "max": 3,               # 最多列出几个流派
    "min_group_games": 500, # 流派最低样本（不够则取样本最大的几个）
    "style": "hextech",     # 浮窗流派面板风格：hextech（海克斯切角）/ glass（极光琉璃）/ hud（斜切条）
}
STYLES = ("hextech", "glass", "hud")


def _cfg(cfg: dict | None) -> dict:
    out = dict(DEFAULTS)
    if isinstance(cfg, dict):
        out.update({k: v for k, v in (cfg.get("archetypes") or {}).items() if v is not None})
    return out


@dataclass
class Archetype:
    rank: int
    name: str
    pick: float
    wr: float
    lift: float
    games: int
    core: list[str] = field(default_factory=list)
    continuation: list[str] = field(default_factory=list)
    boots: str = ""
    tag: str = ""
    options: list[tuple[str, float]] = field(default_factory=list)  # 可选成装（名称, 相对平均的 lift）按 lift 降序

    @property
    def strong(self) -> bool:
        return self.lift >= 0.0


def _item_id(x) -> int:
    if isinstance(x, dict):
        try:
            return int(x.get("id") or x.get("itemID") or 0)
        except Exception:
            return 0
    try:
        return int(x)
    except Exception:
        return 0


def _is_boots(store: DataStore, iid: int) -> bool:
    info = store.item(iid) or {}
    return any("Boot" in str(t) for t in (info.get("tags") or []))


def list_archetypes(store: DataStore, champion_id: int, cfg: dict | None = None,
                    fetch: bool = True) -> list[Archetype]:
    """解析英雄的流派列表（按选取率降序），无详情/无分组返回 []。"""
    if not champion_id:
        return []
    detail = store.champion_detail(int(champion_id), fetch=fetch)
    if not detail:
        return []
    acfg = _cfg(cfg)
    groups = [g for g in ((detail.get("itemClusters") or {}).get("groups") or [])
              if isinstance(g, dict) and g.get("core")]
    if not groups:
        return []
    min_g = int(acfg["min_group_games"])
    eligible = [g for g in groups if int(g.get("g") or 0) >= min_g] or groups
    eligible.sort(key=lambda g: (float(g.get("pick") or 0.0), int(g.get("g") or 0)), reverse=True)
    eligible = eligible[: max(1, int(acfg["max"]))]

    out: list[Archetype] = []
    for i, g in enumerate(eligible, start=1):
        name = to_simplified(str(g.get("name_zh") or g.get("name_en") or f"流派{i}")).strip()
        core_ids = [_item_id(x) for x in g.get("core") or []]
        core_ids = [j for j in core_ids if j and store.item(j)]
        core_names = [store.item_name(j) for j in core_ids]

        # 成型顺序：completion 里去掉核心后，先非鞋再鞋；没有 completion 用 quickCore/core 兜底
        comp_ids: list[int] = []
        for src in (g.get("completion"), ((g.get("quickCore") or {}).get("items"))):
            for x in src or []:
                j = _item_id(x)
                if j and j not in comp_ids:
                    comp_ids.append(j)
        if not comp_ids:
            comp_ids = list(core_ids)
        non_boots: list[str] = []
        boots = ""
        for j in comp_ids:
            if j in core_ids:
                continue
            if not store.item(j):
                continue
            nm = store.item_name(j)
            if _is_boots(store, j) or (g.get("completionBoot") and _item_id(g.get("completionBoot")) == j):
                boots = boots or nm
            elif nm not in non_boots and nm not in core_names:
                non_boots.append(nm)
        if not boots:
            bid = _item_id(g.get("completionBoot"))
            if bid and store.item(bid):
                boots = store.item_name(bid)

        # 可选成装（该流派里可替换的装备，按 lift 降序）：用于按你已出的装备动态给「下一件」
        opts: list[tuple[str, float]] = []
        seen_opt: set[str] = set()
        try:
            raw_opts = sorted(
                [o for o in (g.get("options") or []) if isinstance(o, dict)],
                key=lambda o: float(o.get("lift") or 0.0), reverse=True,
            )
        except Exception:
            raw_opts = []
        for o in raw_opts:
            j = _item_id(o)
            if not j or not store.item(j) or j in core_ids or _is_boots(store, j):
                continue
            if store.item_gold(j) < 2000:       # 只要成装
                continue
            nm = store.item_name(j)
            if nm in core_names or nm in seen_opt:
                continue
            seen_opt.add(nm)
            try:
                lift_v = float(o.get("lift") or 0.0)
            except Exception:
                lift_v = 0.0
            opts.append((nm, lift_v))
            if len(opts) >= 6:
                break

        try:
            pick = float(g.get("pick") or 0.0)
            wr = float(g.get("wr") or 0.0)
            lift = float(g.get("lift") or 0.0)
            games = int(g.get("g") or 0)
        except Exception:
            pick, wr, lift, games = 0.0, 0.0, 0.0, 0
        if i == 1:
            tag = "主流"
        elif lift < -0.02:
            tag = "偏弱"
        else:
            tag = "备选"
        out.append(Archetype(
            rank=i, name=name, pick=pick, wr=wr, lift=lift, games=games,
            core=core_names, continuation=non_boots, boots=boots, tag=tag,
            options=opts,
        ))
    return out


def log_line(archs: list[Archetype]) -> str:
    """控制台用的一行摘要。"""
    parts: list[str] = []
    for a in archs:
        seg = f"#{a.rank} {a.name}（{a.tag}）选{a.pick * 100:.0f}%·胜{a.wr * 100:.1f}%({fmt_pct(a.lift)})"
        if a.core:
            seg += " 核心 " + "+".join(a.core)
        tail = list(a.continuation[:2]) + ([a.boots] if a.boots else [])
        if tail:
            seg += " → " + "→".join(tail)
        parts.append(seg)
    return "流派: " + " | ".join(parts)


def overlay_state_from(archs: list[Archetype], store: DataStore, champion_id: int,
                       style: str | None = None) -> dict | None:
    if not archs:
        return None
    ch = store.champion(int(champion_id))
    cname = ch.name if ch is not None and ch.name else f"#{champion_id}"
    rows: list[dict] = []
    for a in archs:
        cont = list(a.continuation[:2]) + ([a.boots] if a.boots else [])
        rows.append({
            "rank": a.rank,
            "name": a.name,
            "tag": a.tag,
            "weak": a.lift < -0.02,
            "pick": a.pick,
            "wr": a.wr,
            "lift": a.lift,
            "games": a.games,
            "stats": f"选{a.pick * 100:.0f}% · 胜{a.wr * 100:.1f}%",
            "core": "核心 " + " + ".join(a.core) if a.core else "核心 样本不足",
            "core_items": list(a.core),
            "next": "后续 " + " → ".join(cont) if cont else "",
            "next_items": cont,
            "boots": a.boots,
        })
    out = {
        "title": f"{cname} · 本局流派（按选取率）",
        "champion": cname,
        "rows": rows,
        "footer": f"AramMeta {store.patch or ''} · 该英雄各流派对局统计，非强制出装".strip(),
    }
    st = str(style or "hextech").strip().lower()
    out["style"] = st if st in STYLES else "hextech"
    return out


def overlay_state(store: DataStore, champion_id: int, cfg: dict | None = None,
                  fetch: bool = True) -> dict | None:
    archs = list_archetypes(store, champion_id, cfg, fetch=fetch)
    style = str(_cfg(cfg).get("style") or "hextech")
    return overlay_state_from(archs, store, champion_id, style=style)
