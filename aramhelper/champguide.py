"""对局内「流派侧边栏」数据 + 一句话玩法爽点（hype）。

侧边栏是常驻游戏内右侧的可折叠浮窗：收起时只露一个小标签，点开后显示
本局英雄的流派推荐出装（核心 → 后续/鞋）、推荐海克斯（本命 lift）、已选/下一步，
以及一句让人上头的玩法爽点（有专属联动台词时优先用，如剑圣「无敌斩准备就绪！」）。
"""
from __future__ import annotations

from . import archetypes as arch_mod
from . import combos as combos_mod
from . import coreplan, knowledge
from .data import DataStore
from .paths import fmt_pct

# 无专属联动的英雄：按流派名/核心装生成一句玩法爽点
_HYPE_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("心之钢",), "「{item}」叠起来血条比泉水还厚，一夫当关！"),
    (("坦克",), "又肉又有控，顶在最前面谁来都打不动！"),
    (("法坦", "混伤", "双修"), "又肉又疼，贴脸滚键盘都能赢！"),
    (("暴击", "射手", "攻速", "神射"), "「{item}」成型后箭雨糊脸，脆皮两下蒸发！"),
    (("刺客", "爆发"), "找准角度一套带走，对面后排瑟瑟发抖！"),
    (("法", "技能", "巫"), "法强拉满、技能连发，一套直接清屏！"),
    (("治疗", "护盾", "奶"), "奶量护盾拉满，队友想死都难！"),
    (("普攻", "特效"), "普攻特效叠满，站撸谁也不虚！"),
)


def _pick_phrase(arch_name: str, core: list[str]) -> str:
    text = str(arch_name or "")
    item = str(core[0]) if core else "核心装"
    for keys, tpl in _HYPE_RULES:
        if any(k in text for k in keys) or (keys == ("心之钢",) and item == "心之钢"):
            return tpl.format(item=item)
    return "拿到核心海克斯就起飞，伤害直接拉满！"


def play_hype(store: DataStore, champion_id: int | None, archs=None,
              picks=(), combo: dict | None = None) -> tuple[str, str]:
    """返回（一句话爽点, 副标题）。优先专属联动台词，其次按流派/核心装生成。"""
    ch = store.champion(champion_id) if champion_id else None
    cname = ch.name if ch is not None else None
    if combo is None and cname:
        owned = set()
        for x in picks or ():
            try:
                owned.add(int(x))
            except Exception:
                continue
        candidates = [c for c in combos_mod.all_combos(store, cname) if set(c["ids"]) <= owned]
        if not candidates:
            candidates = [c for c in combos_mod.all_combos(store, cname) if c.get("champ_hype")]
        if candidates:
            combo = candidates[0]
    if combo:
        hype = str(combo.get("hype") or combo.get("title") or "")
        names = combo.get("names") or []
        title = combo.get("title") or ""
        sub = f"{' + '.join(str(n) for n in names)} → {title}" if names else title
        return hype, sub
    arch = archs[0] if archs else None
    if arch is None and champion_id:
        try:
            loaded = arch_mod.list_archetypes(store, champion_id, None, fetch=False)
            arch = loaded[0] if loaded else None
        except Exception:
            arch = None
    if arch is not None:
        core = list(getattr(arch, "core", None) or [])
        hype = _pick_phrase(getattr(arch, "name", ""), core)
        core_txt = " + ".join(core) if core else "按下方出装"
        return hype, f"{arch.name} · 核心 {core_txt}"
    return "跟着推荐拿，成型就乱杀！", "对局中自动更新推荐"


def build_sidebar(store: DataStore, cfg: dict | None, champion_id: int | None,
                  picks=(), archs=None, kb=None) -> dict | None:
    """生成侧边栏展示数据；无英雄返回 None。picks 可传已选海克斯 id 或带 aug_id 的 dict。"""
    if not champion_id:
        return None
    ch = store.champion(champion_id)
    if ch is None:
        return None
    pick_ids: list[int] = []
    for p in picks or ():
        try:
            aid = int(p.get("aug_id") if isinstance(p, dict) else p)
        except Exception:
            continue
        if aid > 0 and store.augment(aid) is not None and aid not in pick_ids:
            pick_ids.append(aid)

    if archs is None:
        try:
            archs = arch_mod.list_archetypes(store, champion_id, cfg, fetch=False)
        except Exception:
            archs = []

    try:
        from .synergy import get_synergy
        syn = get_synergy(store)
    except Exception:
        syn = None

    # 当前英雄可刷到的特殊联动
    rollable_combos: list[dict] = []
    for c in combos_mod.all_combos(store, ch.name):
        ids = list(c.get("ids") or [])
        if len(ids) != 2:
            continue
        ok = True
        if syn is not None:
            for aid in ids:
                try:
                    if syn.can_roll(champion_id, aid) is False:
                        ok = False
                        break
                except Exception:
                    pass
        if ok:
            rollable_combos.append(c)
    owned = set(pick_ids)
    active = [c for c in rollable_combos if set(c["ids"]) <= owned]
    primary_combo = active[0] if active else next(
        (c for c in rollable_combos if c.get("champ_hype")), None)

    # 推荐海克斯（本命 lift 降序，过滤不可刷）
    recs: list[dict] = []
    try:
        rows = coreplan.champion_augments(store, champion_id, picked_ids=pick_ids, limit=6)
    except Exception:
        rows = []
    combo_by_aug: dict[int, str] = {}
    for c in rollable_combos:
        for aid in c["ids"]:
            combo_by_aug.setdefault(int(aid), str(c.get("title") or ""))
    for r in rows:
        aid = int(r["id"])
        recs.append({
            "id": aid, "name": r["name"], "rarity": r.get("rarity") or "",
            "lift": r.get("lift"), "lift_txt": fmt_pct(r.get("lift")) if r.get("lift") is not None else "",
            "owned": aid in owned, "star": combo_by_aug.get(aid, ""),
        })
    recs.sort(key=lambda x: (not x["owned"], -(float(x["lift"]) if x["lift"] is not None else -9)))
    recs = recs[:5]

    # 已选 → 核心玩法后续优先（含特殊联动搭档）
    plan = None
    if pick_ids:
        try:
            plan = coreplan.build_plan(store, kb if kb is not None else knowledge.get_kb(),
                                       champion_id, pick_ids, cfg)
        except Exception:
            plan = None
    next_rows: list[dict] = []
    if plan:
        for n in (plan.get("next") or [])[:4]:
            next_rows.append({
                "name": n.get("name") or "", "rarity": n.get("rarity") or "",
                "special": bool(n.get("special")), "combo_title": n.get("combo_title") or "",
                "combo_short": n.get("combo_short") or "", "combo_hype": n.get("combo_hype") or "",
            })
    if not next_rows:
        for r in recs:
            if not r["owned"]:
                next_rows.append({"name": r["name"], "rarity": r["rarity"], "special": bool(r["star"]),
                                  "combo_title": r["star"], "combo_short": "", "combo_hype": ""})
            if len(next_rows) >= 3:
                break

    hype, hype_sub = play_hype(store, champion_id, archs=archs, picks=pick_ids, combo=primary_combo)

    arch_rows: list[dict] = []
    for i, a in enumerate(archs or []):
        cont = list(getattr(a, "continuation", [])[:2])
        boots = getattr(a, "boots", "")
        nxt = cont + ([boots] if boots else [])
        arch_rows.append({
            "rank": int(getattr(a, "rank", i + 1)),
            "name": a.name,
            "tag": a.tag,
            "weak": bool(a.lift < -0.02),
            "stats": f"选 {a.pick * 100:.0f}% · 胜 {a.wr * 100:.1f}%",
            "core": list(a.core or []),
            "next": nxt,
            "hype": _pick_phrase(a.name, list(a.core or [])),
        })

    pick_rows = []
    for aid in pick_ids:
        a = store.augment(aid)
        if a is not None:
            pick_rows.append({"id": aid, "name": a.name, "rarity": a.rarity})

    return {
        "champion": ch.name,
        "title": ch.title,
        "hype": hype,
        "hype_sub": hype_sub,
        "archs": arch_rows,
        "augments": recs,
        "next": next_rows,
        "picks": pick_rows,
        "combo": ({
            "title": primary_combo.get("title") or "",
            "names": list(primary_combo.get("names") or []),
            "hype": primary_combo.get("hype") or "",
            "owned": bool(active),
        } if primary_combo else None),
        "footer": f"AramMeta {store.patch or '—'} · 游戏内自动更新",
    }
