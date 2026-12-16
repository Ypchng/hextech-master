"""海克斯评分：基于 arammeta 的英雄×强化胜率（含轮次）与全局胜率。"""
from __future__ import annotations

from dataclasses import dataclass, field

from .data import Augment, DataStore
from .paths import fmt_pct

RARITY_CN = {"kSilver": "白银", "kGold": "黄金", "kPrismatic": "棱彩"}
RARITY_SHORT = {"kSilver": "银", "kGold": "金", "kPrismatic": "彩"}

MIN_ROUND_GAMES = 30    # 单轮次样本少于该值时退回该英雄整体数据
MIN_CHAMP_GAMES = 100


def rarity_cn(rarity: str) -> str:
    return RARITY_CN.get(rarity, rarity or "?")


@dataclass
class CardRating:
    aug: Augment
    rank: int = 0
    score: float = 0.0                # 综合评分（小数，0.045 = +4.5%）
    champion_lift: float | None = None
    champion_games: int = 0
    source: str = ""                  # "round" 本命轮次 / "champ" 本命整体 / "" 无本命样本
    global_lift: float = 0.0
    recommended: bool = False
    note: str = ""                    # 知识库提醒（无效/注意/绝配）简短说明
    note_kind: str = ""               # invalid / caution / synergy
    penalty: float = 0.0              # 知识库降权（已从 score 中扣除）
    core_next: bool = False           # 是已选核心玩法的后续优先搭档（评分有加成）
    combo: dict | None = None         # 与已选海克斯组成的特殊联动（含 title/short/hype/boost）


@dataclass
class CardAdvice:
    ratings: list[CardRating] = field(default_factory=list)
    reroll: bool = False
    text: str = ""


def _detail_index(detail: dict | None) -> dict[tuple[int, str], dict]:
    out: dict[tuple[int, str], dict] = {}
    if not detail:
        return out
    for rarity, entries in (detail.get("top") or {}).items():
        for e in entries or []:
            try:
                out[(int(e.get("id")), str(rarity))] = e
            except Exception:
                continue
    return out


def _pick_champion_lift(store: DataStore, champion_id: int | None, entry: dict | None,
                        round_index: int) -> tuple[float | None, int, str]:
    if entry:
        try:
            slots = entry.get("slots") or []
            s = slots[round_index] if 0 <= round_index < len(slots) and isinstance(slots[round_index], dict) else None
            if s and int(s.get("g") or 0) >= MIN_ROUND_GAMES and int(s.get("show", 1) or 0) != 0 \
                    and s.get("lift") is not None:
                return float(s["lift"]), int(s["g"]), "round"
            if int(entry.get("g") or 0) >= MIN_CHAMP_GAMES and entry.get("lift") is not None:
                return float(entry["lift"]), int(entry["g"]), "champ"
        except Exception:
            pass
    return None, 0, ""


def _top3_lift(store: DataStore, champion_id: int | None, aug: Augment) -> tuple[float | None, int]:
    """tier-list 里每个英雄每个稀有度只带前 3 名，用于离线兜底/敌方快速判断。"""
    if not champion_id:
        return None, 0
    c = store.am_champs.get(str(int(champion_id))) or {}
    for e in ((c.get("top") or {}).get(aug.rarity) or []):
        try:
            if int(e.get("id") or 0) == aug.id:
                return float(e.get("lift") or 0.0), int(e.get("g") or 0)
        except Exception:
            continue
    return None, 0


def rate_cards(store: DataStore, champion_id: int | None, round_index: int,
               card_ids: list[int], picked_ids: list[int] | None = None,
               cfg: dict | None = None) -> CardAdvice:
    """给本轮三张海克斯打分并给出是否重随的建议。

    round_index: 第几轮选择（0 开始）。开局第一轮=0，之后 7/11/15 级依次 1/2/3。
    """
    th = (cfg or {}).get("thresholds", {})
    reroll_th = float(th.get("reroll_if_best_below", -0.01))
    round_index = max(0, min(int(round_index), 3))

    detail = store.champion_detail(champion_id) if champion_id else None
    idx = _detail_index(detail)

    ratings: list[CardRating] = []
    for aid in card_ids:
        aug = store.augment(aid)
        if aug is None:
            continue
        entry = idx.get((aid, aug.rarity))
        champ_lift, games, source = _pick_champion_lift(store, champion_id, entry, round_index)
        if champ_lift is None:
            champ_lift, games = _top3_lift(store, champion_id, aug)
            source = "champ" if champ_lift is not None else ""
        gl = aug.lift
        score = (0.75 * champ_lift + 0.25 * gl) if champ_lift is not None else gl
        # 知识库：已知对本英雄无效/需注意的海克斯降权，避免把“坑牌”排成 #1
        note = ""
        note_kind = ""
        penalty = 0.0
        try:
            from . import knowledge
            kb = knowledge.get_kb()
            pen = kb.penalty(champion_id, aid, cfg)
            if pen:
                penalty = pen
                score -= pen
            if champion_id:
                cn = kb.card_note(champion_id, aid)
                if cn:
                    note = str(cn.get("short") or "")
                    note_kind = str(cn.get("severity") or "")
        except Exception:
            pass
        # 已选核心玩法 → 后续优先搭档加分（如已选「秘术冲拳」时「虚幻武器」优先）
        core_next = False
        if picked_ids and champion_id:
            try:
                from . import coreplan, knowledge as kb_mod
                plan = coreplan.build_plan(store, kb_mod.get_kb(), champion_id, picked_ids)
                if plan and any(n.get("id") == aid and n.get("core_next")
                                for n in plan.get("next") or []):
                    core_next = True
                    score += float(th.get("core_bonus", coreplan.DEFAULT_CORE_BONUS))
                    if not note:
                        note = f"核心玩法搭档（已选 {plan.get('augment')}）"
                        note_kind = "synergy"
            except Exception:
                pass
        # 特殊联动：已选的海克斯里有一张能和这张卡凑 1+1>2 的组合 → 重点标记 + 加分
        combo_info = None
        if picked_ids and aid:
            try:
                from . import combos as combos_mod
                cname = store.champion(champion_id).name if champion_id and store.champion(champion_id) else ""
                best = None
                for pid in picked_ids:
                    c = combos_mod.combo_by_pair(store, pid, aid, cname)
                    if c and (best is None or c.get("boost", 0) > best.get("boost", 0)):
                        best = c
                combo_info = best
                if combo_info:
                    bonus = float(th.get("combo_bonus", combo_info.get("boost") or 0.04))
                    score += bonus
                    if not note:
                        note = f"特殊联动：{combo_info.get('short') or combo_info.get('title')}"
                        note_kind = "synergy"
            except Exception:
                combo_info = None
        ratings.append(CardRating(aug=aug, score=score, champion_lift=champ_lift,
                                  champion_games=games, source=source, global_lift=gl,
                                  note=note, note_kind=note_kind, penalty=penalty,
                                  core_next=core_next, combo=combo_info))

    ratings.sort(key=lambda r: (r.score, r.champion_games, r.aug.games), reverse=True)
    for i, r in enumerate(ratings, start=1):
        r.rank = i
    if ratings:
        ratings[0].recommended = True

    if not ratings:
        return CardAdvice(reroll=False, text="未识别到有效海克斯卡牌")

    best = ratings[0].score
    reroll = best < reroll_th
    n = len(ratings)
    which = "三张" if n >= 3 else f"这{n}张"
    if reroll:
        text = f"{which}都偏弱（最好也只有 {fmt_pct(best)}），建议重随（同稀有度）"
    else:
        text = f"首选 {ratings[0].aug.name}（{fmt_pct(best)}），不建议重随"
    return CardAdvice(ratings=ratings, reroll=reroll, text=text)


def enemy_pick_info(store: DataStore, champion_id: int | None, aug_id: int,
                    cfg: dict | None = None) -> dict | None:
    """评估敌方某个海克斯：是否属于需要提醒的“强强化”。

    只读已缓存的英雄详情，不在对局中额外发请求。
    """
    th = (cfg or {}).get("thresholds", {})
    aug = store.augment(aug_id)
    if aug is None:
        return None
    strong_lift = float(th.get("enemy_strong_lift", 0.025))
    strong_games = int(th.get("enemy_strong_games", 3000))
    strong_champ = float(th.get("enemy_strong_champ_lift", 0.04))

    champ_lift: float | None = None
    champ_games = 0
    if champion_id:
        detail = store.champion_detail(champion_id, fetch=False)
        entry = _detail_index(detail).get((aug_id, aug.rarity))
        if entry:
            try:
                champ_lift = float(entry.get("lift") or 0.0)
                champ_games = int(entry.get("g") or 0)
            except Exception:
                champ_lift = None
        if champ_lift is None:
            champ_lift, champ_games = _top3_lift(store, champion_id, aug)

    is_strong = ((aug.lift >= strong_lift and aug.games >= strong_games)
                 or (champ_lift is not None and champ_lift >= strong_champ))
    return {"aug": aug, "strong": is_strong, "champ_lift": champ_lift,
            "champ_games": champ_games, "global_lift": aug.lift}


def format_card_line(r: CardRating) -> str:
    parts = [f"#{r.rank}", r.aug.name, f"({rarity_cn(r.aug.rarity)})", fmt_pct(r.score)]
    if r.champion_lift is not None:
        tag = "本命/轮次" if r.source == "round" else "本命"
        parts.append(f"{tag} {fmt_pct(r.champion_lift)}（{r.champion_games}局）")
    else:
        parts.append("无本命样本")
    parts.append(f"全局 {fmt_pct(r.global_lift)}")
    if r.note:
        mark = {"invalid": "无效", "caution": "注意", "synergy": "绝配"}.get(r.note_kind, r.note_kind)
        parts.append(f"[{mark}] {r.note}")
    if r.penalty:
        parts.append(f"知识库降权 -{r.penalty * 100:.1f}%")
    if r.core_next:
        parts.append("★核心玩法后续搭档")
    if r.combo:
        parts.append(f"★特殊联动：{r.combo.get('title')}（+{r.combo.get('boost', 0) * 100:.0f}%）"
                     f"「{r.combo.get('hype') or r.combo.get('base_hype') or ''}」")
    return "  ".join(parts)
