"""特殊联动（海克斯 × 海克斯）：机制上 1+1>2 的组合 + 一句话高燃提示。

实测/机制来源（国服 16.24 海克斯大乱斗，全部来自海克斯描述本身）：
- 秘术冲拳：「命中效果会缩短技能冷却时间」
- 虚幻武器：「技能会施加命中效果」
- 台风：「普攻会朝额外一名目标射出导弹…并附加命中效果」
- 物法皆修：「普攻可累加魔攻，伤害技能则可增加物攻」
- 双刀流：「普攻会射出一道箭矢，施加命中效果但威力减弱」
- 踢踏舞：「普攻可增加跑速。根据跑速获得攻速」
- 小蜜蜂：「蜂巢会附加命中效果」
- 小蜜蜂 + 虚幻武器：技能命中既触发虚幻武器的命中效果，又丢出蜂巢（蜂巢也带命中效果）

台风 / 双刀流 多出来的那一次「命中效果」（对额外目标/额外箭矢）同样会触发
秘术冲拳减 CD、物法皆修叠层、缩小射线等命中效果 —— 所以它们是最容易被新手
忽略的「双倍收益」联动，在三选一、已选玩法、图鉴详情与实时页里重点标注。

hype 是给玩家的一句话高燃提示（champ_hype 按英雄名覆盖，如剑圣无敌斩、剑姬天外飞仙）。
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .data import DataStore


@dataclass(frozen=True)
class SpecialCombo:
    id: str
    names: tuple[str, str]
    title: str
    short: str
    detail: str
    hype: str
    boost: float = 0.05
    tag: str = "联动"
    champ_hype: dict = field(default_factory=dict)


# boost：三选一里「已选其一，卡面出现另一张」时的评分加成（默认 +5%，可被 config thresholds 覆盖）
COMBOS: tuple[SpecialCombo, ...] = (
    SpecialCombo(
        id="ethereal-punch",
        names=("秘术冲拳", "虚幻武器"),
        title="无限技能循环",
        short="无限技能",
        detail="虚幻武器让技能命中直接施加命中效果，每次命中都触发秘术冲拳减 1.25 秒 CD：技能几乎没有冷却。",
        hype="技能无限连，闭眼乱杀！",
        boost=0.06,
        tag="核心联动",
        champ_hype={
            "易": "无敌斩准备就绪！",
            "菲奥娜": "天外飞仙准备就绪！",
            "亚索": "快乐风男，无限哈撒给！",
            "永恩": "双剑合璧，灵魂无限斩！",
            "赵信": "一点寒芒先到，随后枪出如龙！",
            "赫卡里姆": "无限 Q 铁蹄，踏平一切！",
            "菲兹": "无限 E 小鱼人，跳到你头晕！",
            "卡蜜尔": "无限钩索，天外飞仙！",
            "锐雯": "无限 QA，光速剑舞！",
        },
    ),
    SpecialCombo(
        id="typhoon-duality",
        names=("台风", "物法皆修"),
        title="双倍双修",
        short="叠层翻倍",
        detail="台风的导弹对额外目标也附加命中效果：每次普攻多结算一次物法皆修，物攻/魔攻双成长直接翻倍。",
        hype="台风过境，双修叠满，越打越上头！",
        boost=0.06,
        tag="双倍收益",
        champ_hype={
            "贾克斯": "灯一甩，台风一吹，双修叠满！",
            "沃利贝尔": "风暴降临，双修叠满，雷劈全场！",
            "凯尔": "圣光台风，越打越痛！",
            "卡莎": "台风一吹，电浆双修叠满！",
        },
    ),
    SpecialCombo(
        id="typhoon-punch",
        names=("台风", "秘术冲拳"),
        title="双倍刷 CD",
        short="双倍减CD",
        detail="台风导弹同样附加命中效果：一次普攻对两个目标结算秘术冲拳，技能冷却掉得更快。",
        hype="双倍减 CD，技能根本停不下来！",
        boost=0.05,
        tag="双倍收益",
    ),
    SpecialCombo(
        id="twin-blade-duality",
        names=("双刀流", "物法皆修"),
        title="一箭双修",
        short="双箭叠层",
        detail="双刀流每次普攻多射一箭并施加命中效果：物法皆修一层变两层，双修成长速度翻倍。",
        hype="一箭双修，成长翻倍！",
        boost=0.04,
        tag="双倍收益",
    ),
    SpecialCombo(
        id="twin-blade-punch",
        names=("双刀流", "秘术冲拳"),
        title="双箭刷 CD",
        short="双箭减CD",
        detail="双刀流的额外箭矢也触发命中效果：每次普攻两次触发秘术冲拳减 CD。",
        hype="双箭齐发，技能 CD 直接清空！",
        boost=0.04,
        tag="双倍收益",
    ),
    SpecialCombo(
        id="ethereal-tap",
        names=("虚幻武器", "踢踏舞"),
        title="全自动叠移速",
        short="越跑越快",
        detail="技能命中即可触发攻击特效并叠踢踏舞移速/攻速，持续伤害型英雄会越跑越快。",
        hype="全自动涡轮增压，追着对面跑！",
        boost=0.04,
        tag="核心联动",
        champ_hype={"辛吉德": "开着毒气满地图飙车！", "莉莉娅": "小鹿乱撞，越跑越快！"},
    ),
    SpecialCombo(
        id="honey-punch",
        names=("小蜜蜂！！！", "秘术冲拳"),
        title="蜂巢刷 CD",
        short="蜂巢减CD",
        detail="蜂巢附加命中效果：技能命中触发蜂巢时也会触发秘术冲拳减 CD，技能型英雄多一轮循环。",
        hype="蜂巢一炸，技能又好了！",
        boost=0.04,
        tag="机制联动",
    ),
    SpecialCombo(
        id="honey-ethereal",
        names=("小蜜蜂！！！", "虚幻武器"),
        title="蜂巢双效",
        short="技能双效",
        detail="虚幻武器让技能命中直接施加命中效果，小蜜蜂让技能命中丢出蜂巢（蜂巢爆破同样带命中效果）：一次技能命中同时结算两轮命中效果，卡莎 W 命中更是蜂巢群体挂电浆。",
        hype="技能一放，命中效果炸两轮！",
        boost=0.04,
        tag="机制联动",
        champ_hype={"卡莎": "W 命中蜂巢，虚幻武器双效，电浆瞬满！"},
    ),
    SpecialCombo(
        id="typhoon-shrink",
        names=("台风", "缩小射线"),
        title="范围缩小射线",
        short="群体缩小",
        detail="台风导弹附带命中效果：一次普攻让第二个目标也中缩小射线（降伤+变小）。",
        hype="台风一吹，对面全员缩水！",
        boost=0.03,
        tag="功能联动",
    ),
)

_ZH_NUM = "一二三四五六七八九十"


def _runtime(store: DataStore) -> list[tuple[SpecialCombo, tuple[int, int]]]:
    out: list[tuple[SpecialCombo, tuple[int, int]]] = []
    for cb in COMBOS:
        ids: list[int] = []
        for nm in cb.names:
            try:
                aid, score = store.match_augment(nm)
            except Exception:
                aid, score = None, 0.0
            if not aid or score < 0.8:
                ids = []
                break
            ids.append(int(aid))
        if len(ids) == 2 and ids[0] != ids[1]:
            out.append((cb, (ids[0], ids[1])))
    return out


def _public(cb: SpecialCombo, ids: tuple[int, int], champion_name: str | None = None) -> dict:
    hype = cb.hype
    if champion_name and cb.champ_hype.get(champion_name):
        hype = cb.champ_hype[champion_name]
    return {
        "id": cb.id, "title": cb.title, "short": cb.short, "detail": cb.detail,
        "hype": hype, "base_hype": cb.hype, "champ_hype": (champion_name in cb.champ_hype) if champion_name else False,
        "boost": cb.boost, "tag": cb.tag, "names": list(cb.names), "ids": list(ids),
        "warn": cb.detail,
    }


def all_combos(store: DataStore, champion_name: str | None = None) -> list[dict]:
    return [_public(cb, ids, champion_name) for cb, ids in _runtime(store)]


def combo_by_pair(store: DataStore, a_id: int, b_id: int, champion_name: str | None = None) -> dict | None:
    try:
        a, b = int(a_id), int(b_id)
    except Exception:
        return None
    if a == b:
        return None
    for cb, ids in _runtime(store):
        if set(ids) == {a, b}:
            return _public(cb, ids, champion_name)
    return None


def partners(store: DataStore, aug_id: int, owned_ids=(), champion_name: str | None = None) -> list[dict]:
    """已选 aug_id，还能凑哪些特殊联动（排除已拥有），返回含 partner_id/partner_name 的列表。"""
    try:
        aid = int(aug_id)
    except Exception:
        return []
    owned = set()
    for x in owned_ids or ():
        try:
            owned.add(int(x))
        except Exception:
            continue
    out: list[dict] = []
    for cb, ids in _runtime(store):
        if aid not in ids:
            continue
        other = ids[1] if ids[0] == aid else ids[0]
        if other in owned or other == aid:
            continue
        aug = store.augment(other)
        if aug is None:
            continue
        d = _public(cb, ids, champion_name)
        d.update({"partner_id": other, "partner_name": aug.name, "partner_rarity": aug.rarity})
        out.append(d)
    return out


def combos_with(store: DataStore, aug_id: int, champion_name: str | None = None) -> list[dict]:
    """all combos involving given augment (for 图鉴 detail)."""
    try:
        aid = int(aug_id)
    except Exception:
        return []
    out = []
    for cb, ids in _runtime(store):
        if aid in ids:
            other = ids[1] if ids[0] == aid else ids[0]
            aug = store.augment(other)
            d = _public(cb, ids, champion_name)
            d.update({"partner_id": other, "partner_name": aug.name if aug else f"#{other}",
                      "partner_rarity": aug.rarity if aug else ""})
            out.append(d)
    return out


def active(store: DataStore, ids, champion_name: str | None = None) -> list[dict]:
    """已拥有列表里已凑齐的特殊联动（顺序无关，返 2 张 id 都在的）。"""
    owned = set()
    for x in ids or ():
        try:
            owned.add(int(x))
        except Exception:
            continue
    out: list[dict] = []
    for cb, pair in _runtime(store):
        if pair[0] in owned and pair[1] in owned:
            out.append(_public(cb, pair, champion_name))
    return out


def explain_hype(combo: dict, champion_name: str | None = None) -> str:
    """一句话高燃提示 + 标题：如『天外飞仙准备就绪！（无限技能循环）』。"""
    if not combo:
        return ""
    hype = combo.get("hype") or combo.get("base_hype") or ""
    if champion_name:
        # active()/_public 已按英雄名替换过；这里只兜底未传英雄名的场景
        pass
    title = combo.get("title") or ""
    if hype and title:
        return f"{hype}（{title}）"
    return hype or title
