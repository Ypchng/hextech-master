"""生成海克斯属性标签 data/knowledge/tags.json。

口径：参考 AramMeta 的 cats（ad/ap/cd/crit/tank/support/gold…）与游戏内描述，
归纳成玩家找海克斯时常用的 17 个属性标签（攻速、暴击、技能急速、治疗护盾…）。
规则按描述关键词自动打标，易误判的条目用 OVERRIDES 人工校正；改词条后重跑即可。

用法: python scripts/build_tags.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from aramhelper.data import DataStore  # noqa: E402

UPDATED = "2026-12-16"

TAGS: list[dict] = [
    {"key": "atkspd", "name": "攻速", "desc": "提升攻速，或根据跑速/物攻获得攻速"},
    {"key": "crit", "name": "暴击", "desc": "暴击率/暴击伤害，或让技能、治疗、持续伤害可以暴击"},
    {"key": "physical", "name": "物理输出", "desc": "攻击力、物理伤害、护甲穿透、物理致命"},
    {"key": "magic", "name": "法术输出", "desc": "法术强度、魔法伤害、法术穿透、法术致命"},
    {"key": "haste", "name": "技能急速", "desc": "技能急速/冷却缩减、技能重置、大招加速、道具加速"},
    {"key": "tank", "name": "生命/防御", "desc": "最大生命、双抗、体型、减伤/无敌、护盾等生存属性"},
    {"key": "heal", "name": "治疗/护盾", "desc": "治疗、护盾、生命回复、吸血等回复与护盾效果"},
    {"key": "ms", "name": "移速", "desc": "跑速加成或围绕移速触发收益"},
    {"key": "onhit", "name": "普攻/射程", "desc": "普攻特效、命中效果、攻击距离、狙击/瞄准镜"},
    {"key": "skill", "name": "技能/触发", "desc": "围绕技能施放/命中/持续期间、自动触发效果、召唤物"},
    {"key": "ult", "name": "大招", "desc": "施放大招触发、大招加速/重置/刷新（含禁用大招）"},
    {"key": "summoner", "name": "召唤/符文", "desc": "获得或强化召唤师技能（雪球/闪现等）、关键符文"},
    {"key": "econ", "name": "经济/装备", "desc": "金币、装备升级、传说道具、铁砧等资源"},
    {"key": "quest", "name": "任务/成长", "desc": "任务奖励、永久叠层/永久成长"},
    {"key": "pen", "name": "真伤/穿透", "desc": "真实伤害、百分比/已损失生命伤害、处决、穿透、削防"},
    {"key": "cc", "name": "控制", "desc": "缓速、击飞、禁锢、嘲讽、恐惧、束缚、眩晕、魅惑、击退、变形"},
    {"key": "random", "name": "随机/质变", "desc": "随机海克斯/铁砧/质变/龙魂/潘多拉"},
]
TAG_ORDER = {t["key"]: i for i, t in enumerate(TAGS)}

# 关键词规则容易误判的条目：人工指定（值为标签 key，按 TAGS 顺序写出）
OVERRIDES: dict[str, list[str]] = {
    "虚幻武器": ["onhit", "skill"],                 # 冷却时间是每个目标的触发间隔，不是减 CD
    "易损": ["crit", "skill"],                      # 道具/持续伤害可暴击
    "强力护盾": ["haste", "tank", "heal"],           # 得护盾加适性之力，不是直接物攻/法强
    "注魔": ["crit", "magic", "onhit"],
    "灵巧": ["atkspd"],
    "狂热者": ["atkspd", "crit"],
    "踢踏舞": ["atkspd", "ms", "onhit"],
    "罪恶快感": ["atkspd", "ms"],
    "纯粹主义者 - 术师": ["atkspd", "haste"],
    "孤勇者": ["atkspd", "tank"],
    "灵魂乐流": ["atkspd", "skill"],
    "屹立不倒": ["atkspd", "heal", "tank"],
    "不祥契约": ["magic", "ms", "heal", "skill"],
    "死亡之环": ["magic", "heal"],
    "水果化": ["magic", "heal"],
    "史莱姆时间": ["magic", "heal", "skill"],
    "升级：无尽之刃": ["crit", "econ", "physical"],
    "大法师": ["haste", "skill"],                   # “随机技能”是机制描述，不是随机类
    "鲨鱼诱饵": ["skill"],
}


def classify(aug) -> set[str]:
    d = aug.desc or ""
    cats = set(aug.cats or ())
    t: set[str] = set()

    if "攻速" in d or "攻击速度" in d:
        t.add("atkspd")
    if "暴击" in d:
        t.add("crit")
    if "ad" in cats or any(k in d for k in (
            "物攻", "物理伤害", "物理穿透", "物理致命", "护甲穿透", "物理吸血")):
        t.add("physical")
    if "ap" in cats or any(k in d for k in (
            "魔攻", "魔法伤害", "法术强度", "魔法穿透", "法术穿透")):
        t.add("magic")
    if "cd" in cats or any(k in d for k in (
            "技能加速", "技能急速", "冷却时间", "冷却缩减", "道具加速")):
        t.add("haste")
    if any(k in d for k in (
            "生命", "物防", "魔防", "护甲", "韧性", "体型", "伤害减免", "减伤", "无敌", "护盾")):
        t.add("tank")
    if any(k in d for k in ("治疗", "护盾", "生命回复", "回复", "吸血")):
        t.add("heal")
    if any(k in d for k in ("跑速", "移速", "移动速度")):
        t.add("ms")
    if any(k in d for k in (
            "普攻", "命中效果", "箭矢", "攻击距离", "瞄准镜", "射程", "狙击")):
        t.add("onhit")
    if any(k in d for k in (
            "对应技能", "技能命中", "施放技能", "技能伤害", "技能造成", "施放“",
            "施放大绝", "持续期间", "自动施放", "自动使用", "回城", "士兵", "召唤物", "炮击")):
        t.add("skill")
    if "大绝" in d:
        t.add("ult")
    if any(k in d for k in ("召唤师技能", "雪球", "闪现", "关键符文", "符文")):
        t.add("summoner")
    if any(k in d for k in (
            "金钱", "金币", "铁砧", "升级：", "装备", "道具", "传说道具")) or aug.name.startswith("升级："):
        t.add("econ")
    if any(k in d for k in ("任务", "永久", "堆层", "叠层", "层数")):
        t.add("quest")
    if any(k in d for k in ("真实伤害", "穿透", "已损失生命", "处决", "削弱")):
        t.add("pen")
    if any(k in d for k in (
            "缓速", "击飞", "禁锢", "嘲讽", "恐惧", "束缚", "眩晕", "魅惑", "击退", "变形", "定身")):
        t.add("cc")
    if any(k in d for k in ("随机", "质变", "潘朵拉", "龙魂", "铁砧")):
        t.add("random")
    return t


def main() -> int:
    store = DataStore().load()
    by_name = {a.name: a for a in store.augments.values()}
    errors: list[str] = []

    for nm, keys in OVERRIDES.items():
        if nm not in by_name:
            errors.append(f"OVERRIDES 里未知海克斯名: {nm}")
        for k in keys:
            if k not in TAG_ORDER:
                errors.append(f"OVERRIDES {nm} 未知标签: {k}")
    if errors:
        print("\n".join(errors))
        return 1

    by_aug: dict[str, list[str]] = {}
    untagged: list[str] = []
    for a in sorted(store.augments.values(), key=lambda x: x.id):
        keys = OVERRIDES.get(a.name)
        if keys is None:
            keys = sorted(classify(a), key=lambda k: TAG_ORDER[k])
        # 去重并按 TAGS 顺序稳定输出
        keys = sorted({k for k in keys if k in TAG_ORDER}, key=lambda k: TAG_ORDER[k])
        if not keys:
            untagged.append(f"{a.id} {a.name}")
        by_aug[str(a.id)] = keys

    out = {
        "updated": UPDATED,
        "source": "按海克斯描述关键词 + AramMeta cats 自动归纳，再人工校正易误判条目",
        "tags": TAGS,
        "by_augment": by_aug,
    }
    path = ROOT / "data" / "knowledge" / "tags.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    counts = {k: 0 for k in TAG_ORDER}
    for keys in by_aug.values():
        for k in keys:
            counts[k] += 1
    print(f"tags -> {path}  augments={len(by_aug)} untagged={len(untagged)}")
    if untagged:
        print("未打标:", untagged)
    print("  " + "  ".join(f"{t['name']}({t['key']})={counts[t['key']]}" for t in TAGS))
    return 0 if not untagged else 1


if __name__ == "__main__":
    sys.exit(main())
