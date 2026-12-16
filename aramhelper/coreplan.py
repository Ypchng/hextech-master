"""本人已选海克斯 → 核心玩法（后续海克斯 / 出装方向 / 要点）+ 已知强组合预警规则。

数据来源：
- 核心玩法：data/knowledge/cores.json（由 scripts/build_knowledge.py 编译自 knowledge_source.py）
- 后续海克斯的「本英雄能否刷到」：AramMeta 英雄详情 poolAugments（synergy.can_roll）
- 特殊联动/强组合：来自 combos.py（海克斯描述里的命中效果/双倍叠层等机制，附一句话高燃提示）

说明（实测 2026-12-16 国服）：
- Live Client API 不返回已选海克斯，聊天也没有「已选择了XX」广播；
  本人已选只能靠「三选一界面 OCR + 鼠标点击位置」推断（见 selfpick.py），
  或接口 summonerSpells 里残留的 Augment_ARAM_xxx 窄信号。
- 敌方已选海克斯目前没有任何可靠本地来源，因此敌方组合预警只在真有信号时触发
  （例如聊天/接口出现敌方海克斯时），规则本身在这里。
"""
from __future__ import annotations

from . import combos as combos_mod
from . import knowledge as kb_mod
from . import synergy as synergy_mod
from .data import DataStore

# 兼容旧引用：特殊联动规则统一在 combos.py（含台风+物法皆修/双刀流叠层、秘术冲拳+虚幻武器等）
COMBO_RULES = combos_mod.COMBOS

DEFAULT_CORE_BONUS = 0.03   # 三选一里出现「核心搭档」时的评分加成
MIN_CHAMP_AUG_GAMES = 300   # 本英雄海克斯榜最低样本


def _norm_picks(picks) -> list[dict]:
    out: list[dict] = []
    seen: set[int] = set()
    for p in picks or ():
        if isinstance(p, dict):
            try:
                aid = int(p.get("aug_id") or p.get("id") or 0)
            except Exception:
                continue
            src = str(p.get("source") or "")
        else:
            try:
                aid = int(p)
            except Exception:
                continue
            src = ""
        if aid <= 0 or aid in seen:
            continue
        seen.add(aid)
        out.append({"aug_id": aid, "source": src})
    return out


def _fmt_row(store: DataStore, aid: int, *, why: str, can_roll: bool | None,
             row: dict | None, core_next: bool) -> dict | None:
    aug = store.augment(aid)
    if aug is None:
        return None
    return {
        "id": aid, "name": aug.name, "rarity": aug.rarity,
        "lift": float(row["lift"]) if row else None,
        "fit": row.get("fit") if row else None,
        "g": int(row["g"]) if row else 0,
        "can_roll": can_roll, "core_next": core_next, "why": why,
    }


def _special_nexts(store: DataStore, syn, champion_id: int | None, ids: list[int],
                   cname: str) -> list[dict]:
    """已选海克斯还能凑成的特殊联动搭档（如已拿物法皆修 → 台风「双倍双修」）。"""
    owned = set(ids)
    seen: set[int] = set()
    out: list[dict] = []
    for pid in reversed(ids):                       # 最近拿到的优先
        for d in combos_mod.partners(store, pid, owned, cname):
            other = int(d["partner_id"])
            if other in owned or other in seen:
                continue
            can = syn.can_roll(champion_id, other) if champion_id else None
            if can is False:
                continue
            row = syn.row(champion_id, other) if champion_id else None
            hype = str(d.get("hype") or "")
            why = f"特殊联动·{d['title']}（{d['short']}）：{hype}"
            item = _fmt_row(store, other, why=why, can_roll=can, row=row, core_next=True)
            if item is None:
                continue
            with_aug = store.augment(pid)
            item.update({
                "special": True, "combo_id": d["id"], "combo_title": d["title"],
                "combo_short": d["short"], "combo_detail": d["detail"],
                "combo_hype": hype, "combo_with": with_aug.name if with_aug else "",
            })
            seen.add(other)
            out.append(item)
    return out


def build_plan(store: DataStore, kb, champion_id: int | None, picks,
               cfg: dict | None = None) -> dict | None:
    """根据已选海克斯生成核心玩法：后续优先海克斯 + 出装方向 + 要点。

    picks: 已选海克斯 id 列表，或 [{"aug_id":..,"source":..}, ...]。
    没有命中核心玩法条目、也没有特殊联动搭档时返回 None。
    已选海克斯命中特殊联动（如 秘术冲拳+虚幻武器、台风+物法皆修）时：
    - next 里优先列出联动搭档（special=True，带 combo_title / combo_hype）；
    - 即使该海克斯没有知识库核心条目，也会返回「特殊联动」计划（special_only=True）。
    """
    recs = _norm_picks(picks)
    ids = [r["aug_id"] for r in recs]
    picked_set = set(ids)
    if not ids:
        return None
    if kb is None:
        kb = kb_mod.get_kb()

    ch = store.champion(champion_id) if champion_id else None
    cname = ch.name if ch is not None else ""
    syn = synergy_mod.get_synergy(store)
    special = _special_nexts(store, syn, champion_id, ids, cname)
    combos_now = check_combos(store, ids, cname)

    core = None
    entry = None
    core_aug = 0
    for aid in reversed(ids):
        hit = kb.core_for(champion_id, aid) if champion_id else None
        if hit:
            core, entry = hit
            core_aug = aid
            break
        c = kb.core_by_augment(aid)
        if c is not None and core is None:
            core, entry, core_aug = c, None, aid

    if core is None:
        if not special and not combos_now:
            return None
        base = next((p for p in reversed(ids) if store.augment(p) is not None), ids[-1])
        base_aug = store.augment(base)
        if combos_now:
            # 已凑齐联动：标题/台词优先用已成型的那一条（如 台风+物法皆修 → 双倍双修）
            cb = combos_now[0]
            title = f"特殊联动 · {cb.get('title')}"
            tagline = str(cb.get("detail") or "")
            why = str(cb.get("hype") or "")
            tip = ("再拿到联动搭档还能继续叠收益。" if special else "组合已成型：按这套联动打法直接开爽！")
        else:
            first = special[0]
            title = f"特殊联动 · {first.get('combo_title')}"
            tagline = str(first.get("combo_detail") or "")
            why = str(first.get("combo_hype") or "")
            tip = "再拿到联动搭档就能成型，凑齐后按提示爽玩。"
        return {
            "augment_id": base,
            "augment": base_aug.name if base_aug else "",
            "title": title,
            "tagline": tagline,
            "summary": "",
            "why": why,
            "items": [],
            "tip": tip,
            "next": special,
            "more": [],
            "next_names": [n["name"] for n in special],
            "generic": True,
            "special_only": True,
            "champion": cname,
            "combos": combos_now,
        }

    generic = entry is None
    followups: list[str] = list(entry.followups) if (entry is not None and entry.followups) else []
    if not followups:
        for ce in core.champions:
            if ce.followups:
                followups = list(ce.followups)
                break

    nexts: list[dict] = []
    seen: set[int] = set()
    for item in special:                             # 特殊联动搭档排最前
        if item["id"] in picked_set or item["id"] in seen:
            continue
        seen.add(item["id"])
        nexts.append(item)
    for nm in followups:
        aid, score = store.match_augment(nm)
        if not aid or score < 0.8 or aid in picked_set or aid in seen:
            continue
        row = syn.row(champion_id, aid) if champion_id else None
        can = syn.can_roll(champion_id, aid) if champion_id else None
        item = _fmt_row(store, aid, why="核心搭档（后续优先拿）", can_roll=can, row=row, core_next=True)
        if item is None:
            continue
        seen.add(aid)
        nexts.append(item)

    more: list[dict] = []
    if champion_id:
        rows = [r for r in syn.rows(champion_id) if r["g"] >= MIN_CHAMP_AUG_GAMES and r["lift"] > 0]
        for r in rows:
            if r["id"] in picked_set or r["id"] in seen:
                continue
            can = syn.can_roll(champion_id, r["id"])
            if can is False:
                continue
            item = _fmt_row(store, r["id"], why="本英雄高适配", can_roll=can, row=r, core_next=False)
            if item is None:
                continue
            more.append(item)
            if len(more) >= 4:
                break

    return {
        "augment_id": core_aug,
        "augment": core.augment_name,
        "title": core.title,
        "tagline": core.tagline,
        "summary": core.summary,
        "why": entry.why if entry is not None else "",
        "items": list(entry.items) if entry is not None else [],
        "tip": entry.tip if entry is not None else "",
        "next": nexts,
        "more": more,
        "next_names": [n["name"] for n in nexts],
        "generic": generic,
        "special_only": False,
        "champion": cname,
        "combos": combos_now,
    }


def check_combos(store: DataStore, aug_ids, champion_name: str | None = None) -> list[dict]:
    """已出现的海克斯里是否凑成了特殊联动/强组合（顺序无关）。

    返回项含 title / names / ids / detail / warn(=detail) / hype / short / boost / tag。
    """
    return combos_mod.active(store, aug_ids, champion_name)


def champion_augments(store: DataStore, champion_id: int | None, picked_ids=(),
                      limit: int = 8, min_games: int = MIN_CHAMP_AUG_GAMES) -> list[dict]:
    """该英雄当前能刷到 / 高适配的海克斯（按本英雄胜率提升 lift 降序）。

    can_roll: True=本英雄池子可刷；False=当前池子不在列表（已剔除）；
    None=缺少该英雄 poolAugments 数据（无法确认，保留展示）。
    """
    if not champion_id:
        return []
    picked = set()
    for x in picked_ids or ():
        try:
            picked.add(int(x.get("aug_id") if isinstance(x, dict) else x))
        except Exception:
            continue
    syn = synergy_mod.get_synergy(store)
    rows = [r for r in syn.rows(champion_id) if r["g"] >= min_games]
    rows.sort(key=lambda r: (r["lift"], r["g"]), reverse=True)
    out: list[dict] = []
    for r in rows:
        can = syn.can_roll(champion_id, r["id"])
        if can is False:
            continue
        fold = _fmt_row(store, r["id"], why="", can_roll=can, row=r, core_next=False)
        if fold is None:
            continue
        fold["owned"] = r["id"] in picked
        out.append(fold)
        if len(out) >= max(1, int(limit)):
            break
    return out


def format_plan_text(plan: dict | None) -> str:
    """命令行/日志用的单段文字。"""
    if not plan:
        return ""
    if plan.get("special_only"):
        parts = [f"特殊联动：{plan.get('title') or ''}".replace("特殊联动：特殊联动 · ", "特殊联动 · ")]
    else:
        parts = [f"核心玩法：{plan.get('title') or plan.get('augment')}（{plan.get('augment')}）"]
    nxt = plan.get("next") or []
    if nxt:
        def _nx(x):
            if x.get("special"):
                return f"{x['name']}（特殊联动·{x.get('combo_title') or ''}）"
            return f"{x['name']}" + ("（池可刷）" if x.get("can_roll") else "")
        parts.append("后续优先：" + "、".join(_nx(x) for x in nxt))
    for c in plan.get("combos") or []:
        parts.append("已成型联动：" + combos_mod.explain_hype(c))
    if plan.get("items"):
        parts.append("出装方向：" + " / ".join(plan["items"]))
    if plan.get("tip"):
        parts.append("要点：" + str(plan["tip"]))
    if plan.get("generic") and not plan.get("special_only"):
        parts.append("（该英雄不在专属适配表，以上为通用机制与搭档）")
    return " | ".join(parts)
