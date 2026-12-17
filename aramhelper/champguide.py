"""对局内「流派侧边栏」数据 + 一句话玩法爽点（hype）。

侧边栏是常驻游戏内右侧的可折叠浮窗：收起时只露一个小标签，点开后显示
本局英雄的流派推荐出装（核心 → 下一件/后续/鞋）、推荐海克斯（本命 lift + 流派契合 + 特殊联动）、
已选/下一步与出装方向，以及一句让人上头的玩法爽点（有专属联动台词时优先用，如剑圣「无敌斩准备就绪！」）。

灵活推荐（2026-12-17 增强）：
- 出装随你实际已出的装备变：标出已出的核心 ✓、把缺的核心/流派可选件排到「下一件/后续」，
  并自动切到与你当前装备最契合的流派（current）；敌方阵容偏物理/偏法系时给对应防御提示。
- 海克斯不只是按本命 lift 排：叠加「当前流派需要的属性标签」「已选核心玩法后续搭档」
  「已选海克斯能凑成的特殊联动」「补足还没拿过的属性维度」；并给一行搭配思路。
"""
from __future__ import annotations

from . import archetypes as arch_mod
from . import build as build_mod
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

# 流派名 / 装备名关键词 → (风格名, 需要的海克斯属性标签)
# 顺序即优先级：先认暴击/攻速与混伤，再坦克、法系，最后刺客爆发与移速（「AP爆发」应归法系而不是物理刺客）
_STYLE_RULES: tuple[tuple[tuple[str, ...], str, tuple[str, ...]], ...] = (
    (("暴击", "射手", "神射", "攻速", "普攻", "双刀", "箭矢", "ADC", "狙"),
     "暴击/攻速流", ("crit", "atkspd", "onhit", "physical")),
    (("混伤", "双修", "命中", "特效", "台风"),
     "混伤特效流", ("onhit", "atkspd", "physical", "magic")),
    (("治疗", "护盾", "辅助", "奶", "保护"),
     "治疗辅助流", ("heal", "haste")),
    (("坦克", "肉", "防", "心之钢", "抗", "坦", "血"),
     "坦克前排流", ("tank", "heal", "cc")),
    (("法", "巫", "术", "AP", "技", "冷却"),
     "法系技能流", ("magic", "haste", "skill", "ult")),
    (("刺客", "爆发", "秒杀"),
     "爆发刺杀流", ("physical", "pen", "crit", "skill")),
    (("移速", "游走", "支援"),
     "移速支援流", ("ms", "haste")),
)

# Data Dragon 装备 tags → 海克斯标签
_ITEM_TAG_MAP = {
    "CriticalStrike": "crit", "AttackSpeed": "atkspd", "SpellDamage": "magic",
    "Health": "tank", "Armor": "tank", "SpellBlock": "tank",
    "Mana": "haste", "AbilityHaste": "haste", "CooldownReduction": "haste",
    "LifeSteal": "heal", "OnHit": "onhit", "NonbootsMovement": "ms",
    "Boots": "ms", "Damage": "physical", "Slow": "cc",
}

# 英雄定位（Data Dragon tags）兜底 → 需要的海克斯属性标签
_ROLE_TAGS = {
    "Marksman": ("crit", "atkspd", "physical", "onhit"),
    "Mage": ("magic", "haste", "skill"),
    "Tank": ("tank", "heal", "cc"),
    "Assassin": ("physical", "pen", "crit"),
    "Fighter": ("physical", "onhit", "tank"),
    "Support": ("heal", "haste"),
}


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


def _keyword_style(text: str) -> tuple[str, tuple[str, ...]]:
    joined = str(text or "")
    for keys, lb, tg in _STYLE_RULES:
        if any(k in joined for k in keys):
            return lb, tg
    return "", ()


def _item_tag_map(store: DataStore) -> dict[str, set[str]]:
    """装备名 -> 属性标签集合（来自 Data Dragon 装备 tags，如 无尽之刃 -> crit/physical）。"""
    out: dict[str, set[str]] = {}
    try:
        for it in (store.items or {}).values():
            if not isinstance(it, dict):
                continue
            nm = str(it.get("name") or "")
            if not nm:
                continue
            s = set()
            for t in it.get("tags") or ():
                mapped = _ITEM_TAG_MAP.get(str(t))
                if mapped:
                    s.add(mapped)
            if s:
                out[nm] = s
    except Exception:
        pass
    return out


def _style_profile(store: DataStore, arch, owned_ids: list[int], champ=None,
                   kb=None, item_tag_by_name: dict | None = None) -> tuple[str, list[str]]:
    """按当前流派名/核心装 + 已出装备 + 英雄定位推出「该优先拿哪些属性标签」。

    返回 (风格名, 标签 key 列表按优先级)。流派核心装和你已出装备对应的标签排前面
    （例如实际出了暴击装就先推暴击/攻速类海克斯），推荐会跟着出装走而不是死板一套。
    """
    text_parts: list[str] = []
    if arch is not None:
        text_parts += [str(getattr(arch, "name", "") or "")]
        text_parts += [str(x) for x in (getattr(arch, "core", None) or [])]
        text_parts += [str(x) for x in (getattr(arch, "continuation", None) or [])]
    label, tags = _keyword_style(" ".join(text_parts))
    desired: list[str] = list(tags)
    if not desired and champ is not None:
        for role in getattr(champ, "tags", ()) or ():
            for t in _ROLE_TAGS.get(str(role), ()):
                if t not in desired:
                    desired.append(t)
    # 流派核心装 / 后续装 + 已出装备的属性标签优先（保序去重）
    if item_tag_by_name is None:
        item_tag_by_name = _item_tag_map(store)
    arch_item_tags: list[str] = []
    if arch is not None:
        names = (list(getattr(arch, "core", None) or [])
                 + list(getattr(arch, "continuation", None) or [])
                 + [n for n, _l in (getattr(arch, "options", None) or [])])
        for nm in names[:6]:
            for t in item_tag_by_name.get(str(nm), ()):
                if t not in arch_item_tags:
                    arch_item_tags.append(t)
    item_tags: list[str] = []
    for iid in owned_ids or ():
        for tg in store.item_tags(int(iid)):
            mapped = _ITEM_TAG_MAP.get(str(tg))
            if mapped and mapped not in item_tags:
                item_tags.append(mapped)
    desired = item_tags + arch_item_tags + [t for t in desired if t not in item_tags and t not in arch_item_tags]
    valid = set(kb.tag_keys()) if kb is not None else set()
    if valid:
        desired = [t for t in desired if t in valid]
    out: list[str] = []
    for t in desired:
        if t not in out:
            out.append(t)
    return label, out


def build_sidebar(store: DataStore, cfg: dict | None, champion_id: int | None,
                  picks=(), archs=None, kb=None, owned_items=(), enemy_ids=()) -> dict | None:
    """生成侧边栏展示数据；无英雄返回 None。

    picks: 已选海克斯 id 或带 aug_id 的 dict；
    owned_items: 本人已购装备 id（可选，用于动态出装/海克斯契合）；
    enemy_ids: 敌方英雄 id（可选，用于敌方伤害构成提示）。
    """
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
    owned_set = set(pick_ids)

    owned_ids: list[int] = []
    for x in owned_items or ():
        try:
            iid = int(x.get("item_id") if isinstance(x, dict) else x)
        except Exception:
            continue
        if iid > 0 and store.item(iid) is not None and iid not in owned_ids:
            owned_ids.append(iid)
    owned_names = {store.item_name(i) for i in owned_ids}

    if kb is None:
        try:
            kb = knowledge.get_kb()
        except Exception:
            kb = None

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
    active = [c for c in rollable_combos if set(c["ids"]) <= owned_set]
    primary_combo = active[0] if active else next(
        (c for c in rollable_combos if c.get("champ_hype")), None)

    # 已选 → 核心玩法后续优先（含特殊联动搭档）
    plan = None
    if pick_ids:
        try:
            plan = coreplan.build_plan(store, kb, champion_id, pick_ids, cfg)
        except Exception:
            plan = None
    plan_next_ids = set()
    if plan:
        for n in plan.get("next") or []:
            if n.get("core_next") and n.get("id"):
                plan_next_ids.add(int(n["id"]))

    # ---------------- 流派：随已出装备 / 已选海克斯动态排版、标进度、给下一件
    item_tag_by_name = _item_tag_map(store)
    pick_tag_set: set[str] = set()
    if kb is not None:
        for pid in pick_ids:
            pick_tag_set |= set(kb.tags_for_augment(pid))
    arch_rows: list[dict] = []
    tag_fits: list[int] = []
    best_idx, best_fit = 0, 0.0
    for i, a in enumerate(archs or []):
        core = list(getattr(a, "core", None) or [])
        cont = list(getattr(a, "continuation", None) or [])
        opts = [str(n) for n, _l in (getattr(a, "options", None) or []) if str(n)]
        boots = str(getattr(a, "boots", "") or "")
        core_owned = [n for n in core if n in owned_names]
        other_owned = [n for n in (cont + opts + ([boots] if boots else []))
                       if n and n in owned_names and n not in core]
        # 流派契合：已出核心 ×2 / 已出流派其他件 ×1 / 已选海克斯标签契合 / 核心件标签与已选海克斯重合
        arch_tags: set[str] = set(_keyword_style(a.name)[1])
        core_item_tags: set[str] = set()
        for nm in core:
            core_item_tags |= item_tag_by_name.get(nm, set())
        for nm in cont + opts:
            arch_tags |= item_tag_by_name.get(nm, set())
        arch_tags |= core_item_tags
        tag_fit = len(arch_tags & pick_tag_set)
        core_tag_fit = len(core_item_tags & pick_tag_set)
        tag_fits.append(tag_fit)
        fit = (2.0 * len(core_owned) + 1.0 * len(other_owned)
               + min(2, tag_fit) * 1.0 + min(2, core_tag_fit) * 0.5)
        if fit > best_fit:
            best_fit, best_idx = fit, i
        core_rem = [n for n in core if n not in owned_names]
        cont_rem = [n for n in cont if n not in owned_names]
        opt_rem = [n for n in opts if n not in owned_names and n not in cont and n not in core]
        boots_rem = boots if (boots and boots not in owned_names) else ""
        tail: list[str] = []
        # 有核心已出：先排缺的核心 → 后续前两件 → 备选可选件一件 → 鞋；没出核心就按后续走
        seq = ((core_rem if core_owned else []) + cont_rem[:2] + opt_rem[:1]
               + ([boots_rem] if boots_rem else []))
        for n in seq:
            if n and n not in tail:
                tail.append(n)
        hint = ""
        if core and len(core_owned) == len(core):
            hint = "核心已成型"
        elif core_owned:
            hint = f"已出核心 {len(core_owned)}/{len(core)}"
        elif other_owned:
            hint = f"已出 {len(other_owned)} 件流派装"
        arch_rows.append({
            "rank": int(getattr(a, "rank", i + 1)),
            "name": a.name,
            "tag": a.tag,
            "weak": bool(a.lift < -0.02),
            "stats": f"选 {a.pick * 100:.0f}% · 胜 {a.wr * 100:.1f}%",
            "core": core,
            "core_view": [{"name": n, "owned": n in owned_names} for n in core],
            # 兼容旧字段（无装备时与原来一致：后续前两件 + 鞋）
            "next": cont[:2] + ([boots] if boots else []),
            "next_view": tail[:5],
            "next_label": "下一件" if core_owned else "后续",
            "hint": hint,
            "hype": _pick_phrase(a.name, core),
        })
    current = best_idx if best_fit >= 2.0 else 0
    if current >= len(arch_rows):
        current = 0
    if arch_rows and not arch_rows[current].get("hint") and current < len(tag_fits) \
            and tag_fits[current] >= 2:
        arch_rows[current]["hint"] = "契合已选海克斯"
    cur_arch = archs[current] if (archs and current < len(archs)) else None

    style_label, desired_tags = _style_profile(store, cur_arch, owned_ids, ch, kb,
                                               item_tag_by_name=item_tag_by_name)

    # ---------------- 推荐海克斯：本命 lift + 流派标签契合 + 核心搭档 + 特殊联动 + 补维度
    owned_tags: set[str] = set()
    if kb is not None:
        for pid in pick_ids:
            owned_tags |= set(kb.tags_for_augment(pid))
    combo_by_aug: dict[int, str] = {}
    for c in rollable_combos:
        for aid in c["ids"]:
            combo_by_aug.setdefault(int(aid), str(c.get("title") or ""))

    raw_rows: list[dict] = []
    try:
        if syn is not None:
            raw_rows = [r for r in syn.rows(champion_id) if int(r.get("g") or 0) >= 300]
    except Exception:
        raw_rows = []
    recs: list[dict] = []
    for r in raw_rows:
        aid = int(r["id"])
        try:
            if syn is not None and syn.can_roll(champion_id, aid) is False:
                continue
        except Exception:
            pass
        base = float(r.get("lift") or 0.0)
        tags = set(kb.tags_for_augment(aid)) if kb is not None else set()
        score = base
        reasons: list[str] = []
        if aid in plan_next_ids and aid not in owned_set:
            score += 0.03
            reasons.append("核心搭档")
        if aid not in owned_set:
            cbest = None
            for pid in pick_ids:
                try:
                    c = combos_mod.combo_by_pair(store, pid, aid, ch.name)
                except Exception:
                    c = None
                if c and (cbest is None or float(c.get("boost") or 0) > float(cbest.get("boost") or 0)):
                    cbest = c
            if cbest is not None:
                score += float(cbest.get("boost") or 0.04)
                reasons.append(f"联动·{cbest.get('title')}")
        fit_tags = [t for t in desired_tags if t in tags]
        if fit_tags and kb is not None:
            score += min(0.03, 0.009 * len(fit_tags))
            reasons.append("契合" + "/".join(kb.tag_name(t) for t in fit_tags[:2]))
        if owned_tags and tags:
            new_tags = [t for t in desired_tags if t in tags and t not in owned_tags]
            if new_tags and kb is not None and len(reasons) < 3:
                score += 0.004
                reasons.append("补" + kb.tag_name(new_tags[0]))
            elif not new_tags:
                score -= 0.004          # 已选里同维度很多，避免全押一条线
        recs.append({
            "id": aid, "name": r["name"], "rarity": r.get("rarity") or "",
            "lift": r.get("lift"),
            "lift_txt": fmt_pct(r.get("lift")) if r.get("lift") is not None else "",
            "owned": aid in owned_set,
            "star": combo_by_aug.get(aid, ""),
            "score": round(score, 4),
            "why": " · ".join(reasons[:3]),
            "tags": ([kb.tag_name(t) for t in kb.tags_for_augment(aid)][:4] if kb is not None else []),
        })
    recs.sort(key=lambda x: (not x["owned"],
                             -float(x["score"]),
                             -(float(x["lift"]) if x["lift"] is not None else -9.0)))
    recs = recs[:5]

    # ---------------- 搭配思路（一行）：可凑联动 + 优先属性
    combo_hint = ""
    partial = [c for c in rollable_combos
               if 0 < len(set(c["ids"]) & owned_set) < len(c["ids"])]
    if partial:
        c = partial[0]
        missing = next((nm for aid, nm in zip(c["ids"], c["names"]) if aid not in owned_set), "")
        combo_hint = f"可凑 {c.get('title')}（拿 {missing}）"
    elif rollable_combos and not active:
        c = rollable_combos[0]
        names = c.get("names") or ["", ""]
        combo_hint = f"可凑 {c.get('title')}（{names[0]}+{names[1]}）"
    advice_parts: list[str] = []
    if combo_hint:
        advice_parts.append(combo_hint)
    if desired_tags and kb is not None:
        advice_parts.append("优先 " + " / ".join(kb.tag_name(t) for t in desired_tags[:3]))
    advice = " · ".join(advice_parts)

    # ---------------- 已选 → 下一步（最多展示 2 条）与出装方向
    next_rows: list[dict] = []
    if plan:
        for n in (plan.get("next") or [])[:4]:
            next_rows.append({
                "name": n.get("name") or "", "rarity": n.get("rarity") or "",
                "special": bool(n.get("special")), "combo_title": n.get("combo_title") or "",
                "combo_short": n.get("combo_short") or "", "combo_hype": n.get("combo_hype") or "",
                "why": n.get("why") or "",
            })
    if not next_rows:
        for r in recs:
            if not r["owned"]:
                next_rows.append({"name": r["name"], "rarity": r["rarity"], "special": bool(r["star"]),
                                  "combo_title": r["star"], "combo_short": "", "combo_hype": "",
                                  "why": r.get("why") or ""})
            if len(next_rows) >= 3:
                break
    plan_items = [str(x) for x in ((plan or {}).get("items") or []) if str(x)][:3]

    # ---------------- 敌方伤害构成（阵亡/需要防御装时更有用）
    enemy_note = ""
    if enemy_ids:
        try:
            adv = build_mod.advise_build(store, champion_id, owned_ids, list(enemy_ids), cfg)
            if adv is not None:
                enemy_note = adv.enemy_note or ""
        except Exception:
            enemy_note = ""

    hype, hype_sub = play_hype(store, champion_id, archs=archs, picks=pick_ids, combo=primary_combo)

    pick_rows = []
    for aid in pick_ids:
        a = store.augment(aid)
        if a is not None:
            pick_rows.append({"id": aid, "name": a.name, "rarity": a.rarity})

    summary: dict = {}
    if pick_ids:
        try:
            from . import celebrate
            summary = celebrate.run_summary(store, kb, champion_id, pick_ids, cfg, syn=syn)
        except Exception:
            summary = {}

    return {
        "champion": ch.name,
        "title": ch.title,
        "hype": hype,
        "hype_sub": hype_sub,
        "archs": arch_rows,
        "current": current,
        "style": style_label,
        "advice": advice,
        "enemy_note": enemy_note,
        "augments": recs,
        "next": next_rows,
        "plan_items": plan_items,
        "picks": pick_rows,
        "run_summary": summary,
        "combo": ({
            "title": primary_combo.get("title") or "",
            "names": list(primary_combo.get("names") or []),
            "hype": primary_combo.get("hype") or "",
            "owned": bool(active),
        } if primary_combo else None),
        "footer": f"AramMeta {store.patch or '—'} · 游戏内自动更新",
    }
