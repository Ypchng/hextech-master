"""神卡高光时刻：三选一拿到「命定神卡 / 封神时刻」的奖励分级、本局高光汇总与短音效。

分级（全部来自真实数据，宁缺毋滥；阈值可在 config.json 的 celebration 里改）：

- T2 命定 · 神卡：本命适配 fit ≥ 95 且本命收益 lift ≥ +4.0%（样本 ≥ 300 局），
  或命中该英雄的知识库「核心玩法」条目且 fit ≥ 85 / lift ≥ +2.0%。
  约每 20~40 次选卡出现 1 次。
- T3 封神时刻（在 T2 之上再满足其一）：
  * 凑齐特殊联动（如 台风 + 物法皆修 = 双倍双修）；
  * 命中并成型核心玩法（如 剑圣 秘术冲拳 / 卡莎 小蜜蜂）；
  * 超级神卡：fit ≥ 98 且 lift ≥ +6.0%（天选之子）；
  * 本局第 2 张命定神卡（梅开二度）。
  目标约 5~8% 的对局出现 1 次。

高光只给「超出预期」的牌：普通卡与一般好卡保持安静，才有反差。
音效由 winsound 播放内置合成的短 WAV（不依赖外部素材），可单独关闭。
"""
from __future__ import annotations

import io
import math
import os
import random
import struct
import tempfile
import wave

from . import combos as combos_mod
from . import coreplan
from .paths import fmt_pct

DEFAULTS = {
    "enabled": True,
    "sound": True,
    "min_games": 300,
    "t2_fit": 95.0,       # T2 适配度百分位
    "t2_lift": 0.04,      # T2 本命 lift（+4.0%）
    "core_fit": 85.0,     # 核心玩法条目放宽后的 fit 下限
    "core_lift": 0.02,    # 核心玩法条目放宽后的 lift 下限
    "t3_fit": 98.0,       # 超级神卡（T3）适配度
    "t3_lift": 0.06,      # 超级神卡（T3）本命 lift（+6.0%）
}

T2_DURATION = 1.30
T3_DURATION = 1.65

_PRAISE_T2 = (
    "这一手，天都在帮你！",
    "本命牌到手，这把稳了！",
    "你的本命，就该这么拿！",
)
_PRAISE_ULTRA = (
    "这种神仙牌，闭眼拿就完事！",
    "天选之子就是你！",
)
_PRAISE_DOUBLE = (
    "梅开二度！这把的手感挡不住！",
)
_PRAISE_CORE = (
    "核心玩法成型，照着思路拿牌！",
)


def _conf(cfg: dict | None) -> dict:
    out = dict(DEFAULTS)
    if isinstance(cfg, dict):
        c = cfg.get("celebration")
        if isinstance(c, dict):
            for k, v in c.items():
                if k in out and v is not None:
                    out[k] = v
    return out


def _norm_ids(picks) -> list[int]:
    out: list[int] = []
    for p in picks or ():
        try:
            aid = int(p.get("aug_id") if isinstance(p, dict) else p)
        except Exception:
            continue
        if aid > 0 and aid not in out:
            out.append(aid)
    return out


def _row(store, syn, cid: int | None, aid: int) -> dict | None:
    if syn is None or not cid:
        return None
    try:
        return syn.row(int(cid), int(aid))
    except Exception:
        return None


def _lift_fit(store, syn, cid: int | None, aid: int) -> tuple[float | None, float | None, int]:
    row = _row(store, syn, cid, aid)
    if row:
        try:
            lift = float(row.get("lift") or 0.0)
        except Exception:
            lift = None
        fit = row.get("fit")
        try:
            g = int(row.get("g") or 0)
        except Exception:
            g = 0
        return lift, (float(fit) if fit is not None else None), g
    aug = store.augment(aid)
    return (float(aug.lift) if aug is not None and aug.lift is not None else None), None, 0


def _is_core_hit(kb, cid: int | None, aid: int) -> bool:
    if kb is None or not cid:
        return False
    try:
        return kb.core_for(int(cid), int(aid)) is not None
    except Exception:
        return False


def _tier_bits(store, syn, kb, cid: int | None, aid: int, conf: dict) -> dict:
    """单项判定：本命数据是否达到 T2 / 超级神卡 / 核心玩法放宽线。"""
    lift, fit, g = _lift_fit(store, syn, cid, aid)
    min_g = int(conf.get("min_games", 300) or 300)
    base_t2 = bool(lift is not None and fit is not None and g >= min_g
                   and fit >= float(conf["t2_fit"]) and lift >= float(conf["t2_lift"]))
    ultra = bool(base_t2 and fit >= float(conf["t3_fit"]) and lift >= float(conf["t3_lift"]))
    core_hit = _is_core_hit(kb, cid, aid)
    core_good = bool(core_hit and lift is not None and fit is not None
                     and fit >= float(conf["core_fit"]) and lift >= float(conf["core_lift"]))
    return {"lift": lift, "fit": fit, "g": g, "base_t2": base_t2, "ultra": ultra,
            "core_hit": core_hit, "core_good": core_good, "t2": bool(base_t2 or core_good)}


def _combo_row(store, combo: dict, pick_set: set[int]) -> dict:
    ids: list[int] = []
    for x in combo.get("ids") or ():
        try:
            iid = int(x)
        except Exception:
            continue
        if iid > 0 and iid not in ids:
            ids.append(iid)
    names: list[str] = []
    for iid in ids:
        aug = store.augment(iid)
        names.append(aug.name if aug is not None else str(iid))
    have = sum(1 for iid in ids if iid in pick_set)
    need = max(1, len(ids))
    missing = [names[i] for i, iid in enumerate(ids) if iid not in pick_set]
    return {
        "id": str(combo.get("id") or ""),
        "title": str(combo.get("title") or ""),
        "short": str(combo.get("short") or ""),
        "names": names,
        "ids": ids,
        "have": have,
        "need": need,
        "filled": round(min(1.0, have / float(need)), 2),
        "complete": have >= need,
        "missing": missing,
        "hype": str(combo.get("hype") or combo.get("base_hype") or ""),
        "boost": float(combo.get("boost") or 0.0),
    }


def combo_progress(store, champion_id: int | None, picks, limit: int = 2) -> list[dict]:
    """当前已选能看到的特殊联动进度（含已成型与 1/2 差一张），完整优先、进度高优先。"""
    pick_set = set(_norm_ids(picks))
    if not pick_set or not champion_id:
        return []
    cname = ""
    try:
        ch = store.champion(int(champion_id))
        cname = ch.name if ch is not None else ""
    except Exception:
        cname = ""
    try:
        allc = combos_mod.all_combos(store, cname or None)
    except Exception:
        allc = []
    rows: list[dict] = []
    for c in allc:
        ids = [int(x) for x in (c.get("ids") or ()) if str(x).isdigit()]
        if not any(i in pick_set for i in ids):
            continue
        rows.append(_combo_row(store, c, pick_set))
    rows.sort(key=lambda r: (not r["complete"], -int(r["have"]), -float(r.get("boost") or 0)))
    return rows[:max(1, int(limit))]


def _new_combos(store, champion_id: int | None, picks_before: list[int], aug_id: int) -> list[dict]:
    if not champion_id:
        return []
    try:
        ch = store.champion(int(champion_id))
        cname = ch.name if ch is not None else None
    except Exception:
        cname = None
    after = set(picks_before) | {int(aug_id)}
    before = set(picks_before)
    try:
        active = combos_mod.active(store, list(after), cname)
    except Exception:
        return []
    out: list[dict] = []
    for c in active:
        ids = {int(x) for x in (c.get("ids") or ()) if str(x).isdigit()}
        if int(aug_id) in ids and not ids <= before:
            out.append(c)
    out.sort(key=lambda c: -float(c.get("boost") or 0))
    return out


def _pick_phrase(seq, seed: int) -> str:
    return seq[int(seed) % len(seq)] if seq else ""


def classify_pick(store, kb, champion_id: int | None, aug_id: int,
                  picks_before=(), cfg: dict | None = None, syn=None) -> dict | None:
    """判断这次选卡是否值得高光；返回庆祝描述（tier 2/3）或 None。"""
    conf = _conf(cfg)
    if not conf.get("enabled", True):
        return None
    try:
        aid = int(aug_id)
        cid = int(champion_id) if champion_id else None
    except Exception:
        return None
    if aid <= 0 or not cid:
        return None
    aug = store.augment(aid)
    ch = store.champion(cid)
    if aug is None or ch is None:
        return None
    if syn is None:
        try:
            from .synergy import get_synergy
            syn = get_synergy(store)
        except Exception:
            syn = None

    before = [x for x in _norm_ids(picks_before) if x != aid]
    bits = _tier_bits(store, syn, kb, cid, aid, conf)
    new_combos = _new_combos(store, cid, before, aid)
    prior_t2 = 0
    for pid in before:
        pb = _tier_bits(store, syn, kb, cid, pid, conf)
        if pb["t2"]:
            prior_t2 += 1

    if new_combos:
        tier, kind = 3, "combo"
    elif bits["core_good"]:
        tier, kind = 3, "core"
    elif bits["ultra"]:
        tier, kind = 3, "ultra"
    elif bits["t2"] and prior_t2 >= 1:
        tier, kind = 3, "double"
    elif bits["t2"]:
        tier, kind = 2, "destined"
    else:
        return None

    lift, fit = bits["lift"], bits["fit"]
    data_sub = f"{ch.name} · 本命 {fmt_pct(lift)}"
    if fit is not None:
        data_sub += f" · 适配 {fit:.0f}"
    combo_payload = None
    progress = None
    if kind == "combo":
        cb = new_combos[0]
        combo_payload = {
            "id": str(cb.get("id") or ""),
            "title": str(cb.get("title") or "特殊联动"),
            "short": str(cb.get("short") or ""),
            "names": [str(x) for x in (cb.get("names") or [])],
            "hype": str(cb.get("hype") or cb.get("base_hype") or ""),
            "detail": str(cb.get("detail") or ""),
        }
        row = _combo_row(store, cb, set(before) | {aid})
        progress = row
        eyebrow = "封神时刻 · 特殊联动"
        headline = combo_payload["title"]
        sub = " + ".join(combo_payload["names"])
        praise = combo_payload["hype"] or "联动成型，直接起飞！"
    elif kind == "core":
        plan = None
        try:
            plan = coreplan.build_plan(store, kb, cid, before + [aid], cfg)
        except Exception:
            plan = None
        title = str((plan or {}).get("title") or (kb.core_for(cid, aid)[0].title if kb else "") or "核心玩法")
        eyebrow = "封神时刻 · 核心玩法"
        headline = title.replace("特殊联动 · ", "")
        sub = f"{aug.name} · {data_sub}"
        tagline = str((plan or {}).get("tagline") or "").strip()
        praise = tagline or _pick_phrase(_PRAISE_CORE, aid)
        if len(praise) > 34:
            praise = praise[:33] + "…"
    elif kind == "ultra":
        eyebrow = "封神时刻 · 天选之子"
        headline = aug.name
        sub = data_sub
        praise = _pick_phrase(_PRAISE_ULTRA, aid)
    elif kind == "double":
        eyebrow = "封神时刻 · 梅开二度"
        headline = "梅开二度"
        sub = f"本局第 {prior_t2 + 1} 张神卡 · {aug.name}"
        praise = _pick_phrase(_PRAISE_DOUBLE, aid)
    else:
        eyebrow = "命定 · 神卡"
        headline = aug.name
        sub = data_sub
        praise = _pick_phrase(_PRAISE_T2, aid)

    if progress is None:
        # 不是联动成型时：若这张牌参与了 1/2 的组合，也把进度条带出来（差一张的钩子）
        for row in combo_progress(store, cid, before + [aid], limit=4):
            if aid in (row.get("ids") or []):
                progress = row
                break

    rarity = str(aug.rarity or "")
    return {
        "tier": int(tier),
        "kind": kind,
        "aug_id": aid,
        "aug_name": aug.name,
        "rarity": rarity,
        "champion_id": cid,
        "champion": ch.name,
        "eyebrow": eyebrow,
        "headline": headline,
        "sub": sub,
        "praise": praise,
        "progress": progress,
        "combo": combo_payload,
        "lift": lift,
        "fit": fit,
        "duration": T3_DURATION if tier >= 3 else T2_DURATION,
        "sound": "t3" if tier >= 3 else "t2",
    }


def run_summary(store, kb, champion_id: int | None, picks, cfg: dict | None = None,
                syn=None) -> dict:
    """本局高光汇总：封神/命定次数、真实本命收益合计、称号、联动进度（给侧边栏常驻显示）。"""
    ids = _norm_ids(picks)
    out = {"t2": 0, "t3": 0, "luck": 0.0, "luck_txt": "+0.0%", "title": "",
           "highlights": [], "combos": []}
    if not ids or not champion_id:
        return out
    try:
        cid = int(champion_id)
    except Exception:
        return out
    ch = store.champion(cid)
    if ch is None:
        return out
    if syn is None:
        try:
            from .synergy import get_synergy
            syn = get_synergy(store)
        except Exception:
            syn = None
    if kb is None:
        try:
            from . import knowledge as kb_mod
            kb = kb_mod.get_kb()
        except Exception:
            kb = None
    try:
        conf = _conf(cfg)
    except Exception:
        conf = dict(DEFAULTS)

    luck = 0.0
    before: list[int] = []
    t2 = t3 = 0
    for aid in ids:
        if conf.get("enabled", True):
            try:
                cel = classify_pick(store, kb, cid, aid, picks_before=before, cfg=cfg, syn=syn)
            except Exception:
                cel = None
            if cel:
                if int(cel["tier"]) >= 3:
                    t3 += 1
                else:
                    t2 += 1
                out["highlights"].append({
                    "aug_id": aid, "name": cel.get("aug_name") or "", "tier": int(cel["tier"]),
                    "kind": cel.get("kind") or "", "eyebrow": cel.get("eyebrow") or "",
                    "headline": cel.get("headline") or "",
                })
        lift, _fit, _g = _lift_fit(store, syn, cid, aid)
        if lift is not None:
            luck += float(lift)
        before.append(aid)
    combos_rows = combo_progress(store, cid, ids, limit=2)
    active = any(r.get("complete") for r in combos_rows)
    if t3 >= 2:
        title = "欧皇附体"
    elif active:
        title = "联动大师"
    elif t3 >= 1:
        title = "天选之子"
    elif t2 >= 1:
        title = "命定之人"
    else:
        title = "稳扎稳打"
    out.update({"t2": t2, "t3": t3, "luck": round(luck, 4), "luck_txt": fmt_pct(luck),
                "title": title, "combos": combos_rows})
    return out


# ------------------------------------------------------------------ sound
_SR = 22050


def _notes_for(tier: int) -> list[tuple[float, float, float]]:
    """(freq Hz, 持续秒, 音量 0..1)；音高上行 + 尾音收束，全部短促不盖游戏音效。"""
    if int(tier) >= 3:
        return [(392.00, 0.085, 0.55), (523.25, 0.085, 0.62), (659.25, 0.09, 0.70),
                (783.99, 0.10, 0.78), (1046.50, 0.34, 0.85)]
    return [(659.25, 0.09, 0.60), (880.00, 0.09, 0.68), (1174.66, 0.24, 0.74)]


def build_wav(tier: int = 2) -> bytes:
    """合成提示音 WAV（16-bit mono 22050Hz）：带泛音/包络的钟琴感三音/五音上行。"""
    notes = _notes_for(tier)
    total = sum(d for _f, d, _a in notes) + 0.06
    n = int(_SR * total)
    buf = [0.0] * n
    pos = 0.0
    for freq, dur, vol in notes:
        start = int(pos * _SR)
        ln = int(dur * _SR)
        for i in range(ln):
            if start + i >= n:
                break
            tt = i / float(_SR)
            # attack 6ms + 指数衰减 + 尾部 25ms 淡出
            atk = min(1.0, tt / 0.006)
            rel = min(1.0, max(0.0, (ln - i) / max(1.0, 0.025 * _SR)))
            env = atk * math.exp(-2.6 * tt / max(dur, 1e-3)) * rel
            ph = 2.0 * math.pi * freq * tt
            s = math.sin(ph) + 0.28 * math.sin(2.0 * ph) * math.exp(-4.0 * tt)
            buf[start + i] += vol * 0.30 * env * s
        pos += dur
    frames = bytearray()
    for v in buf:
        x = max(-1.0, min(1.0, v))
        frames += struct.pack("<h", int(round(x * 32767)))
    bio = io.BytesIO()
    with wave.open(bio, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(_SR)
        w.writeframes(bytes(frames))
    return bio.getvalue()


_WAV_CACHE: dict[int, str] = {}
_ALLOW_OFFSCREEN = False


def _wav_path(tier: int) -> str | None:
    key = 3 if int(tier) >= 3 else 2
    cached = _WAV_CACHE.get(key)
    if cached and os.path.exists(cached):
        return cached
    try:
        folder = os.path.join(tempfile.gettempdir(), "aramhelper_cues")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"tier{key}.wav")
        data = build_wav(key)
        if not os.path.exists(path) or os.path.getsize(path) != len(data):
            with open(path, "wb") as f:
                f.write(data)
        _WAV_CACHE[key] = path
        return path
    except Exception:
        return None


def _play_file(path: str) -> bool:
    try:
        import winsound
        winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        return True
    except Exception:
        return False


def play_cue(tier: int = 2, enabled: bool = True) -> bool:
    """播放神卡提示音（异步、失败静默）。非 Windows / 测试离屏环境默认不发声。"""
    if not enabled:
        return False
    if not _ALLOW_OFFSCREEN and str(os.environ.get("QT_QPA_PLATFORM", "")).lower() == "offscreen":
        return False
    path = _wav_path(tier)
    if not path:
        return False
    return bool(_play_file(path))
