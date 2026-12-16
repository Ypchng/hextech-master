"""出装建议：来自 arammeta 的英雄详情（核心装 / 后续装 / 鞋子），按已购装备过滤。"""
from __future__ import annotations

from dataclasses import dataclass, field

from .data import DataStore, to_simplified
from .paths import fmt_pct


@dataclass
class BuildAdvice:
    core_names: list[str] = field(default_factory=list)
    boots_name: str | None = None
    boots_lift: float | None = None
    next_items: list[tuple[str, float | None]] = field(default_factory=list)
    enemy_note: str = ""
    group_name: str = ""
    group_pick: float = 0.0
    group_wr: float = 0.0

    def panel_lines(self) -> list[str]:
        out: list[str] = []
        if self.group_name:
            stats = f"（选{self.group_pick * 100:.0f}% 胜{self.group_wr * 100:.1f}%）" if self.group_pick else ""
            out.append(f"流派：{self.group_name}{stats}")
        if self.core_names:
            out.append("核心：" + " + ".join(self.core_names))
        if self.next_items:
            parts = [f"{n} {fmt_pct(l)}" if l is not None else n for n, l in self.next_items[:3]]
            out.append("下一件：" + "  ".join(parts))
        if self.boots_name:
            b = self.boots_name + (f" {fmt_pct(self.boots_lift)}" if self.boots_lift is not None else "")
            out.append("鞋子：" + b)
        if self.enemy_note:
            out.append(self.enemy_note)
        return out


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


def advise_build(store: DataStore, champion_id: int, owned_ids,
                 enemy_champion_ids=(), cfg: dict | None = None) -> BuildAdvice | None:
    if not champion_id:
        return None
    detail = store.champion_detail(champion_id)
    if not detail:
        return None
    owned = {int(x) for x in (owned_ids or []) if int(x) > 0}

    groups = (detail.get("itemClusters") or {}).get("groups") or []
    groups = [g for g in groups if isinstance(g, dict) and g.get("core")]
    if not groups:
        return None
    # 默认取最多人用的核心流派（样本太小的不看）
    pickable = [g for g in groups if int(g.get("g") or 0) >= 2000] or groups
    group = sorted(pickable, key=lambda g: float(g.get("pick") or 0.0), reverse=True)[0]

    core_ids = [_item_id(x) for x in group.get("core") or []]
    core_ids = [i for i in core_ids if i]
    tail_ids = [_item_id(x) for x in group.get("tail") or []]
    tail_ids = [i for i in tail_ids if i]
    boots_id = _item_id(group.get("completionBoot"))
    options = sorted(
        [o for o in (group.get("options") or []) if isinstance(o, dict) and int(o.get("g") or 0) >= 300],
        key=lambda o: float(o.get("lift") or 0.0), reverse=True,
    )

    lift_by_id: dict[int, float] = {}

    def _put(i: int, v) -> None:
        if i and v is not None:
            try:
                lift_by_id.setdefault(i, float(v))
            except Exception:
                pass

    for o in group.get("options") or []:
        if isinstance(o, dict):
            _put(_item_id(o), o.get("lift"))
    for e in ((detail.get("singleItems") or {}).get("top") or []):
        _put(_item_id((e.get("items") or [{}])[0]), e.get("lift"))
    for e in ((detail.get("boots") or {}).get("top") or []):
        _put(_item_id(e), e.get("lift"))

    # 候选下一件：缺的核心 → 流派 tail → 流派可选 → 单件榜
    ordered: list[int] = []
    core_missing = [i for i in core_ids if i not in owned]
    core_missing.sort(key=lambda i: lift_by_id.get(i, -9.0), reverse=True)
    for i in core_missing:
        ordered.append(i)
    for i in tail_ids:
        if i not in owned:
            ordered.append(i)
    for o in options:
        i = _item_id(o)
        if i and i not in owned:
            ordered.append(i)
    for e in ((detail.get("singleItems") or {}).get("top") or []):
        i = _item_id((e.get("items") or [{}])[0])
        if i and i not in owned:
            ordered.append(i)

    boots_ids = {_item_id(e) for e in ((detail.get("boots") or {}).get("top") or [])}
    if boots_id:
        boots_ids.add(boots_id)

    seen: set[int] = set()
    next_items: list[tuple[str, float | None]] = []
    for i in ordered:
        if i in seen or i in owned or i in boots_ids:
            continue
        if store.item_gold(i) < 2000:      # 只要成装，不收散件
            continue
        seen.add(i)
        next_items.append((store.item_name(i), lift_by_id.get(i)))
        if len(next_items) >= 3:
            break

    # 鞋子
    boots_choice: tuple[int, float | None] | None = None
    for e in ((detail.get("boots") or {}).get("top") or []):
        i = _item_id(e)
        if i and i not in owned:
            boots_choice = (i, lift_by_id.get(i))
            break
    if boots_choice is None and boots_id and boots_id not in owned:
        boots_choice = (boots_id, lift_by_id.get(boots_id))

    # 敌方伤害构成
    enemy_note = ""
    phys = magic = true = 0.0
    for cid in enemy_champion_ids or ():
        comp = (store.champion(cid).comp if store.champion(cid) else {}) or {}
        try:
            phys += float(comp.get("phys") or 0.0)
            magic += float(comp.get("magic") or 0.0)
            true += float(comp.get("true") or 0.0)
        except Exception:
            continue
    total = phys + magic + true
    if total > 0:
        ps = phys / total
        if ps >= 0.6:
            enemy_note = f"敌方偏物理（{ps * 100:.0f}%）：护甲优先"
        elif ps <= 0.4:
            enemy_note = f"敌方偏法系（{(1 - ps) * 100:.0f}%）：魔抗优先"
        else:
            enemy_note = f"敌方混合伤害（物理 {ps * 100:.0f}%）"

    return BuildAdvice(
        core_names=[store.item_name(i) for i in core_ids],
        boots_name=store.item_name(boots_choice[0]) if boots_choice else None,
        boots_lift=boots_choice[1] if boots_choice else None,
        next_items=next_items,
        enemy_note=enemy_note,
        group_name=to_simplified(str(group.get("name_zh") or group.get("name_en") or "")),
        group_pick=float(group.get("pick") or 0.0),
        group_wr=float(group.get("wr") or 0.0),
    )
