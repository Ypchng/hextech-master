"""离线演示：不进入游戏也能看到评分、出装、敌方评估的实际输出。"""
from __future__ import annotations

from . import archetypes as arch_mod
from . import build as build_mod
from . import rating
from .data import DataStore
from .paths import fmt_pct

SAMPLE_ENEMIES = [103, 157, 81, 111, 86]   # 阿狸 / 亚索 / 伊泽瑞尔 / 诺提勒斯 / 盖伦


def _resolve_augments(store: DataStore, tokens: list[str]) -> list[int]:
    out: list[int] = []
    for tok in tokens:
        tok = tok.strip()
        if not tok:
            continue
        if tok.isdigit() and store.augment(int(tok)) is not None:
            out.append(int(tok))
            continue
        aid, _ = store.match_augment(tok)
        if aid is not None and aid not in out:
            out.append(aid)
    return out


def run_demo(store: DataStore, cfg: dict, champion: str | None = None,
             augments: str | None = None, round_index: int = 0, picked: str | None = None) -> int:
    print(f"数据：AramMeta 版本 {store.patch}（个人自用，数据来源 https://arammeta.com/）")
    cid: int | None
    if champion is None:
        cid = 10
    elif str(champion).strip().isdigit():
        cid = int(str(champion).strip())
    else:
        cid = store.match_champion(str(champion))
    if cid is None or cid not in store.champions:
        print(f"找不到英雄: {champion}。可以传英雄中文名/称号/英文名，或数字 id（如 10=凯尔，50=斯维因）。")
        return 2
    champ = store.champion(cid)
    detail = store.champion_detail(cid)

    # 选三张演示卡
    card_ids: list[int] = []
    if augments:
        card_ids = _resolve_augments(store, str(augments).replace("，", ",").split(","))
    if not card_ids:
        rarity = "kGold"
        entries = ((detail or {}).get("top") or {}).get(rarity) or []
        if not entries:
            entries = ((store.am_champs.get(str(cid)) or {}).get("top") or {}).get(rarity) or []
        if len(entries) >= 3:
            picks = [entries[0], entries[len(entries) // 2], entries[-1]]
            card_ids = [int(e["id"]) for e in picks if int(e.get("id") or 0) in store.augments]
        if not card_ids:
            pool = [a.id for a in store.augments.values() if a.rarity == rarity]
            card_ids = pool[:3]
    if not card_ids:
        print("没有可用的演示海克斯。")
        return 2

    picked_ids: list[int] = []
    if picked:
        picked_ids = _resolve_augments(store, str(picked).replace("，", ",").split(","))

    picked_names = [store.augment(i).name for i in picked_ids if store.augment(i)]
    print(f"英雄：{champ.name}（{champ.title}，id={cid}）| 第 {round_index + 1}/4 轮 | 已选：{picked_names or '无'}")
    print("-" * 66)
    advice = rating.rate_cards(store, cid, round_index, card_ids, picked_ids=picked_ids, cfg=cfg)
    for r in advice.ratings:
        print("  " + rating.format_card_line(r))
    print("  建议：" + advice.text)
    print("-" * 66)

    # 出装
    adv = build_mod.advise_build(store, cid, owned_ids=[], enemy_champion_ids=SAMPLE_ENEMIES, cfg=cfg)
    if adv:
        print("出装（示例敌方：阿狸/亚索/伊泽瑞尔/诺提勒斯/盖伦）")
        for line in adv.panel_lines():
            print("  " + line)
    else:
        print("出装：暂无该英雄的详细数据（首次运行需要联网下载一次）。")
    archs = arch_mod.list_archetypes(store, cid, cfg)
    if archs:
        print("可走流派（三选一时浮窗左侧会列出）：")
        for a in archs:
            tail = list(a.continuation[:2]) + ([a.boots] if a.boots else [])
            print(f"  #{a.rank} {a.name}（{a.tag}）选{a.pick * 100:.0f}% 胜{a.wr * 100:.1f}% "
                  f"lift {fmt_pct(a.lift)} | 核心 {' + '.join(a.core)}"
                  + (f" → {' → '.join(tail)}" if tail else ""))
    print("-" * 66)

    # 敌方强强化示例：全局 lift 最高且样本足够的海克斯
    strong_pool = sorted(store.augments.values(), key=lambda a: a.lift, reverse=True)
    sample = next((a for a in strong_pool if a.games >= 3000), strong_pool[0] if strong_pool else None)
    if sample:
        info = rating.enemy_pick_info(store, cid, sample.id, cfg)
        if info:
            tag = "强强化⚠" if info["strong"] else "一般"
            print(f"敌方评估示例：{champ.name} 拿到 {sample.name}（{rating.rarity_cn(sample.rarity)}）"
                  f" 全局 {fmt_pct(sample.lift)}（{sample.games} 局）-> {tag}")
    print("-" * 66)
    print("下一步：")
    print("  python -m aramhelper.cli probe --watch   # 进一局游戏，验证聊天广播 / 卡面 OCR / 浮窗基础")
    print("  python -m aramhelper.cli app --console   # 正式对局里先用控制台看识别是否准确")
    print("  python -m aramhelper.cli app             # 启动透明浮窗（无边框/窗口化模式）")
    return 0
