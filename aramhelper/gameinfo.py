"""对局实时视图模型：把 Live Client Data 快照 + 本地数据翻译成界面/命令行可直接显示的结构。

能力与口径（以真实对局采集为准，见 liveclient.py 顶部说明）：
- 本人：实时生命/法力、全部战斗属性、金币、技能与技能等级、装备、KDA、召唤师技能；
- 我方队友 / 敌方：英雄、等级、装备、召唤师技能、KDA/补刀、阵亡与复活倒计时、定位；
- 非本人玩家的实时血量/法力、符文、技能冷却：官方本地接口不提供（不读内存、不截屏猜）。
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import archetypes as arch_mod
from . import coreplan, knowledge, selfpick
from .data import DataStore
from .liveclient import GameSnapshot, Player
from .paths import fmt_pct

RARITY_ZH = {"kSilver": "白银", "kGold": "黄金", "kPrismatic": "棱彩"}

MODE_NAMES = {
    "KIWI": "海克斯大乱斗",
    "ARAM": "极地大乱斗",
    "CLASSIC": "召唤师峡谷",
    "PRACTICETOOL": "训练模式",
    "TUTORIAL": "新手教学",
    "URF": "无限火力",
    "ARURF": "无限乱斗",
    "ONEFORALL": "克隆大作战",
    "NEXUSBLITZ": "极限闪击",
}
RESOURCE_NAMES = {
    "MANA": "法力", "ENERGY": "能量", "FURY": "怒气", "RAGE": "怒气",
    "HEAT": "热量", "NONE": "", "": "",
}
SPELL_NAMES_EN = {
    "Flash": "闪现", "Ignite": "引燃", "Exhaust": "虚弱", "Heal": "治疗术",
    "Ghost": "幽灵疾步", "Teleport": "传送", "Smite": "惩戒", "Barrier": "屏障",
    "Cleanse": "净化", "Mark": "标记", "Snowball": "标记", "Clarity": "清晰术",
}
ROLE_ZH = {
    "Tank": "坦克", "Fighter": "战士", "Assassin": "刺客",
    "Mage": "法师", "Marksman": "射手", "Support": "辅助",
}
ROLE_ORDER = ("Tank", "Fighter", "Assassin", "Mage", "Marksman", "Support")
DRAGON_ZH = {
    "Fire": "炼狱", "Water": "海洋", "Earth": "山脉", "Air": "云端",
    "Chemtech": "炼金", "Hextech": "海克斯", "Elder": "远古",
}
NO_LIVE_MSG = "未检测到进行中的对局（进入游戏后自动显示；官方本地只读接口 127.0.0.1:2999）"


def fmt_clock(sec: float) -> str:
    try:
        s = max(0, int(sec))
    except Exception:
        s = 0
    return f"{s // 60:02d}:{s % 60:02d}"


def _num(d: dict, key: str, default: float = 0.0) -> float:
    try:
        v = d.get(key)
        return float(v) if v is not None else default
    except Exception:
        return default


def _pct_text(v: float) -> str:
    """兼容接口里 0~1 小数与百分数两种口径（如 tenacity 实测给 5.0 = 5%）。"""
    if v <= 0:
        return "0%"
    return f"{v * 100:.0f}%" if v <= 1.0 else f"{v:.0f}%"


def _mode_name(raw: str) -> str:
    k = (raw or "").strip().upper()
    return MODE_NAMES.get(k) or raw or "对局"


def _spell_name(s: str) -> str:
    s = (s or "").strip()
    if not s:
        return ""
    if s in SPELL_NAMES_EN:
        return SPELL_NAMES_EN[s]
    # 有些接口给 rawDisplayName（含空格/下划线）或英文带空格
    low = s.lower().replace("_", " ")
    for en, zh in SPELL_NAMES_EN.items():
        if en.lower() == low or low.endswith(en.lower()):
            return zh
    return s


@dataclass(frozen=True)
class LiveItem:
    item_id: int
    name: str
    count: int = 1


@dataclass
class LivePlayer:
    key: str
    name: str                    # 英雄中文名
    champion_id: int | None
    player_name: str             # 召唤师名（含 #tag）
    level: int
    is_local: bool
    is_dead: bool
    respawn: float
    items: list[LiveItem] = field(default_factory=list)
    spells: list[str] = field(default_factory=list)
    kills: int = 0
    deaths: int = 0
    assists: int = 0
    cs: int = 0
    roles: tuple[str, ...] = ()
    api_champion_name: str = ""

    @property
    def kda(self) -> str:
        return f"{self.kills}/{self.deaths}/{self.assists}"


@dataclass
class LiveView:
    available: bool = False
    message: str = ""
    mode: str = ""
    mode_raw: str = ""
    map_name: str = ""
    game_time: float = 0.0
    time_text: str = "00:00"
    me: LivePlayer | None = None
    allies: list[LivePlayer] = field(default_factory=list)
    enemies: list[LivePlayer] = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    stat_rows: list[tuple[str, str]] = field(default_factory=list)
    health: float = 0.0
    max_health: float = 0.0
    resource: float = 0.0
    max_resource: float = 0.0
    resource_type: str = ""
    resource_label: str = ""
    abilities: list[tuple[str, str, int]] = field(default_factory=list)
    gold: float = 0.0
    events: list[tuple[str, str]] = field(default_factory=list)
    # ---- 海克斯：本人已选（多为点击推断，如实标注来源）/ 核心玩法 / 本英雄适配
    augments: list[dict] = field(default_factory=list)        # [{id,name,rarity,source,source_label}]
    core_plan: dict | None = None                             # coreplan.build_plan 结果
    combos: list[dict] = field(default_factory=list)          # 本人已选里已凑成的强组合
    champ_augments: list[dict] = field(default_factory=list)  # 本英雄可刷/高适配海克斯
    archetypes: list[dict] = field(default_factory=list)      # 本英雄流派

    @property
    def health_pct(self) -> float:
        return max(0.0, min(1.0, self.health / self.max_health)) if self.max_health > 0 else 0.0

    @property
    def resource_pct(self) -> float:
        return max(0.0, min(1.0, self.resource / self.max_resource)) if self.max_resource > 0 else 0.0


def empty_live_view(message: str = NO_LIVE_MSG) -> LiveView:
    return LiveView(available=False, message=message)


def _resolve_champion(store: DataStore, p: Player):
    cands: list[str] = []
    if p.champion_alias:
        cands.append(p.champion_alias)
    if p.champion_name:
        cands.append(p.champion_name)
    extra = (p.raw or {}).get("rawChampionName") if isinstance(p.raw, dict) else ""
    if extra:
        cands.append(str(extra))
    for c in cands:
        cid = store.match_champion(c)
        if cid:
            return cid, store.champion(cid)
    return None, None


def _convert_player(store: DataStore, p: Player, idx: int = 0) -> LivePlayer:
    cid, ch = _resolve_champion(store, p)
    name = ch.name if ch is not None else (p.champion_name or "未知英雄")
    roles: list[str] = []
    if ch is not None:
        tags = set(ch.tags or ())
        for t in ROLE_ORDER:
            if t in tags:
                roles.append(ROLE_ZH[t])
        for t in tags:
            if t not in ROLE_ZH:
                roles.append(str(t))

    # 装备：优先用带栏位的信息（排除魄罗佳肴等消耗品 / 饰品位），否则退回 item id 列表
    items: list[LiveItem] = []
    slots = [sl for sl in (p.item_slots or ()) if not sl.consumable and 0 <= sl.slot <= 5 and sl.count > 0]
    if slots:
        for sl in slots:
            it = store.item(sl.item_id)
            iname = str((it or {}).get("name") or sl.name or f"#{sl.item_id}")
            items.append(LiveItem(sl.item_id, iname, sl.count))
    elif not p.item_slots:
        for iid in p.items or []:
            it = store.item(iid)
            iname = str((it or {}).get("name") or f"#{iid}")
            items.append(LiveItem(int(iid), iname, 1))

    spells = [s for s in (_spell_name(x) for x in (p.summoner_spells or ())) if s]
    key = f"{p.team or '?'}:{p.summoner_name or p.riot_id or idx}"
    return LivePlayer(
        key=key, name=name, champion_id=cid,
        player_name=p.summoner_name or p.riot_id or "",
        level=int(p.level or 1), is_local=bool(p.is_local),
        is_dead=bool(p.is_dead), respawn=float(p.respawn_timer or 0.0),
        items=items, spells=spells,
        kills=int(p.kills), deaths=int(p.deaths), assists=int(p.assists),
        cs=int(p.creep_score), roles=tuple(roles),
        api_champion_name=p.champion_name or "",
    )


def _ability_rows(snap: GameSnapshot) -> list[tuple[str, str, int]]:
    out: list[tuple[str, str, int]] = []
    ab = snap.active_abilities or {}
    if not isinstance(ab, dict):
        return out
    for slot in ("Q", "W", "E", "R"):
        d = ab.get(slot)
        if not isinstance(d, dict):
            continue
        nm = str(d.get("displayName") or "").strip()
        try:
            lv = int(d.get("abilityLevel") or 0)
        except Exception:
            lv = 0
        if nm or lv:
            out.append((slot, nm or slot, lv))
    pas = ab.get("Passive")
    if isinstance(pas, dict) and str(pas.get("displayName") or "").strip():
        out.append(("被动", str(pas.get("displayName")).strip(), -1))
    return out


def describe_event(ev: dict, local_team: str = "") -> tuple[float, str] | None:
    """把一条官方事件翻成一句话；不展示 GameStart 与未知事件。"""
    if not isinstance(ev, dict):
        return None
    name = str(ev.get("EventName") or "")
    try:
        t = float(ev.get("EventTime") or 0.0)
    except Exception:
        t = 0.0
    killer = str(ev.get("KillerName") or "").strip()
    victim = str(ev.get("VictimName") or "").strip()
    assists = [str(x).strip() for x in (ev.get("Assists") or []) if str(x).strip()]
    if name == "ChampionKill":
        if not killer and not victim:
            return None
        txt = f"{killer or '？'} 击杀 {victim or '？'}"
        if assists:
            tail = "、".join(assists[:4]) + ("…" if len(assists) > 4 else "")
            txt += f"（助攻：{tail}）"
        return t, txt
    if name == "Ace":
        team = str(ev.get("AcingTeam") or "")
        if local_team and team:
            return t, "我方团灭对手" if team == local_team else "敌方团灭我方"
        return t, "团灭"
    if name == "FirstBlood":
        return t, "第一滴血"
    if name == "TurretKilled":
        return t, (f"{killer} 推掉防御塔" if killer else "防御塔被摧毁")
    if name == "InhibKilled":
        return t, "水晶被摧毁"
    if name == "InhibRespawningSoon":
        return t, "水晶即将重生"
    if name == "InhibRespawned":
        return t, "水晶已重生"
    if name == "DragonKill":
        dt = DRAGON_ZH.get(str(ev.get("DragonType") or ""), "")
        label = "远古巨龙" if dt == "远古" else (f"{dt}龙" if dt else "巨龙")
        verb = "抢下" if ev.get("Stolen") else "击杀"
        return t, f"{killer or '？'} {verb}{label}"
    if name == "BaronKill":
        verb = "抢下" if ev.get("Stolen") else "击杀"
        return t, f"{killer or '？'} {verb}纳什男爵"
    if name == "HeraldKill":
        return t, f"{killer or '？'} 击杀峡谷先锋"
    if name == "GameEnd":
        return t, "对局结束"
    return None


def describe_events(events, local_team: str = "", limit: int = 8) -> list[tuple[str, str]]:
    rows: list[tuple[float, str]] = []
    for ev in events or []:
        r = describe_event(ev, local_team)
        if r is not None:
            rows.append(r)
    rows.sort(key=lambda x: x[0], reverse=True)
    return [(fmt_clock(t), txt) for t, txt in rows[:limit]]


def _pick_records(store: DataStore, snap: GameSnapshot, picked) -> list[dict]:
    """本人已选海克斯记录；picked 为空/未给时退回接口窄信号（通常也没有）。"""
    recs: list[dict] = []
    seen: set[int] = set()
    src_items = []
    for p in picked or ():
        if isinstance(p, dict):
            try:
                aid = int(p.get("aug_id") or p.get("id") or 0)
            except Exception:
                continue
            src_items.append((aid, str(p.get("source") or "")))
        else:
            try:
                src_items.append((int(p), ""))
            except Exception:
                continue
    if not src_items and snap.local is not None:
        src_items = [(aid, "api") for aid in selfpick.api_pick_ids(store, snap.local.augment_keys)]
    for aid, src in src_items:
        if aid <= 0 or aid in seen:
            continue
        aug = store.augment(aid)
        if aug is None:
            continue
        seen.add(aid)
        recs.append({"id": aid, "name": aug.name, "rarity": aug.rarity,
                     "source": src, "source_label": selfpick.source_label(src)})
    return recs


def build_live_view(store: DataStore, snap: GameSnapshot | None,
                    picked=None, cfg: dict | None = None) -> LiveView:
    if snap is None:
        return empty_live_view()
    converted = [_convert_player(store, p, i) for i, p in enumerate(snap.players)]

    local_idx = next((i for i, p in enumerate(snap.players) if p.is_local), None)
    me = converted[local_idx] if local_idx is not None else None
    allies: list[LivePlayer] = []
    enemies: list[LivePlayer] = []
    local_team = ""
    if local_idx is not None and snap.local is not None:
        local_team = snap.local.team
        for i, p in enumerate(snap.players):
            (allies if p.team == local_team else enemies).append(converted[i])
        allies.sort(key=lambda x: (not x.is_local,))
    if me is not None and snap.active_level:
        me.level = int(snap.active_level)

    stats = dict(snap.active_stats or {})
    rows: list[tuple[str, str]] = []
    if stats:
        rows = [
            ("攻击力", f"{_num(stats, 'attackDamage'):.0f}"),
            ("法术强度", f"{_num(stats, 'abilityPower'):.0f}"),
            ("护甲", f"{_num(stats, 'armor'):.0f}"),
            ("魔法抗性", f"{_num(stats, 'magicResist'):.0f}"),
            ("攻击速度", f"{_num(stats, 'attackSpeed'):.2f}"),
            ("技能急速", f"{_num(stats, 'abilityHaste'):.0f}"),
            ("暴击率", f"{_num(stats, 'critChance') * 100:.0f}%"),
            ("暴击伤害", f"{_num(stats, 'critDamage'):.0f}%"),
            ("移动速度", f"{_num(stats, 'moveSpeed'):.0f}"),
            ("攻击距离", f"{_num(stats, 'attackRange'):.0f}"),
            ("全能吸血", _pct_text(_num(stats, "omnivamp"))),
            ("生命回复/5秒", f"{_num(stats, 'healthRegenRate'):.1f}"),
            ("韧性", _pct_text(_num(stats, "tenacity"))),
            ("护盾/治疗强度", _pct_text(_num(stats, "healShieldPower"))),
        ]

    rtype = str(stats.get("resourceType") or "").strip().upper()
    rlabel = RESOURCE_NAMES.get(rtype, rtype)
    health = _num(stats, "currentHealth")
    max_health = _num(stats, "maxHealth")
    resource = _num(stats, "resourceValue")
    max_resource = _num(stats, "resourceMax")

    # ---- 海克斯：本人已选 / 核心玩法 / 本英雄可刷海克斯与流派（任何一步失败不影响主视图）
    augments = _pick_records(store, snap, picked)
    picked_ids = [a["id"] for a in augments]
    core_plan = None
    combos: list[dict] = []
    champ_augs: list[dict] = []
    arch_rows: list[dict] = []
    cid = me.champion_id if me is not None else None
    try:
        ch = store.champion(cid) if cid else None
        combos = coreplan.check_combos(store, picked_ids, ch.name if ch is not None else None)
    except Exception:
        combos = []
    if cid:
        try:
            kb = knowledge.get_kb()
            core_plan = coreplan.build_plan(store, kb, cid, augments)
            champ_augs = coreplan.champion_augments(store, cid, picked_ids)
        except Exception:
            core_plan, champ_augs = None, []
        try:
            for a in arch_mod.list_archetypes(store, cid, cfg, fetch=False):
                arch_rows.append({
                    "rank": a.rank, "name": a.name, "tag": a.tag, "strong": a.lift >= 0,
                    "pick": a.pick, "wr": a.wr, "lift": a.lift, "games": a.games,
                    "core": list(a.core),
                    "next": list(a.continuation[:2]) + ([a.boots] if a.boots else []),
                })
        except Exception:
            arch_rows = []

    return LiveView(
        available=True,
        mode=_mode_name(snap.game_mode),
        mode_raw=snap.game_mode or "",
        map_name=snap.map_name or "",
        game_time=float(snap.game_time or 0.0),
        time_text=fmt_clock(snap.game_time or 0.0),
        me=me, allies=allies, enemies=enemies,
        stats=stats, stat_rows=rows,
        health=health, max_health=max_health,
        resource=resource, max_resource=max_resource,
        resource_type=rtype, resource_label=rlabel,
        abilities=_ability_rows(snap),
        gold=float(snap.active_gold or 0.0),
        events=describe_events(snap.events, local_team),
        augments=augments, core_plan=core_plan, combos=combos,
        champ_augments=champ_augs, archetypes=arch_rows,
    )


def _player_dict(p: LivePlayer) -> dict:
    return {
        "name": p.name, "champion_id": p.champion_id, "player": p.player_name,
        "level": p.level, "is_local": p.is_local, "is_dead": p.is_dead,
        "respawn": p.respawn, "kda": p.kda, "cs": p.cs,
        "items": [{"id": i.item_id, "name": i.name, "count": i.count} for i in p.items],
        "spells": list(p.spells), "roles": list(p.roles),
    }


def view_to_dict(view: LiveView) -> dict:
    return {
        "available": view.available, "message": view.message,
        "mode": view.mode, "mode_raw": view.mode_raw, "map": view.map_name,
        "game_time": view.game_time, "time": view.time_text,
        "me": _player_dict(view.me) if view.me is not None else None,
        "allies": [_player_dict(p) for p in view.allies],
        "enemies": [_player_dict(p) for p in view.enemies],
        "self_stats": {
            "health": view.health, "max_health": view.max_health,
            "resource": view.resource, "max_resource": view.max_resource,
            "resource_label": view.resource_label, "gold": view.gold,
            "rows": [list(r) for r in view.stat_rows], "stats": view.stats,
        },
        "abilities": [list(a) for a in view.abilities],
        "events": [list(e) for e in view.events],
        "augments": [dict(a) for a in view.augments],
        "core_plan": view.core_plan,
        "combos": [dict(c) for c in view.combos],
        "champ_augments": [dict(a) for a in view.champ_augments],
        "archetypes": [dict(a) for a in view.archetypes],
    }


def _team_line(p: LivePlayer) -> str:
    who = "[我] " if p.is_local else ""
    roles = "/".join(p.roles)
    role_txt = f"({roles})" if roles else ""
    dead = f" · 阵亡 复活{p.respawn:.0f}s" if p.is_dead else ""
    items = "、".join(f"{i.name}×{i.count}" if i.count > 1 else i.name for i in p.items) or "无装备"
    spells = " / ".join(p.spells) or "—"
    return (f"  {who}{p.name}{role_txt} Lv.{p.level}  KDA {p.kda}  补刀 {p.cs}{dead}\n"
            f"      装备：{items}    召唤师技能：{spells}")


def format_view_text(view: LiveView) -> str:
    """命令行 / 日志用的纯文本摘要。"""
    if not view.available:
        return view.message
    lines: list[str] = []
    map_txt = f" · {view.map_name}" if view.map_name else ""
    lines.append(f"== {view.mode}（{view.mode_raw or '—'}{map_txt}） 对局时间 {view.time_text} ==")
    me = view.me
    if me is not None:
        lines.append(f"[我] {me.name} Lv.{me.level}  KDA {me.kda}  补刀 {me.cs}  金币 {view.gold:.0f}")
        if view.max_health > 0:
            res = ""
            if view.resource_label and view.max_resource > 0:
                res = f" · {view.resource_label} {view.resource:.0f}/{view.max_resource:.0f}"
            lines.append(f"  生命 {view.health:.0f}/{view.max_health:.0f} ({view.health_pct * 100:.0f}%){res}")
        if view.stat_rows:
            lines.append("  " + " · ".join(f"{k} {v}" for k, v in view.stat_rows))
        if view.abilities:
            ab = "  ".join(f"{slot} {name}" + (f" Lv{lv}" if lv >= 0 else "")
                           for slot, name, lv in view.abilities)
            lines.append("  技能：" + ab)
        if me.items:
            items = " / ".join(f"{i.name}×{i.count}" if i.count > 1 else i.name for i in me.items)
        else:
            items = "无装备"
        lines.append("  装备：" + items)
        if me.spells:
            lines.append("  召唤师技能：" + " / ".join(me.spells))
    else:
        lines.append("[我] 未识别到本人玩家（Riot ID 未匹配）")

    # ---- 本人已选海克斯 / 核心玩法（来源如实标注）
    if view.augments:
        txt = "、".join(f"{a['name']}（{RARITY_ZH.get(a.get('rarity'), '')}·{a.get('source_label') or '未知'}）"
                       for a in view.augments)
        lines.append("[我的海克斯] " + txt)
    if view.core_plan:
        lines.append("  " + coreplan.format_plan_text(view.core_plan))
    if view.combos:
        lines.append("  已成型特殊联动：" + "；".join(
            f"{c.get('hype') or c.get('title')}（{' + '.join(c.get('names') or [])} → {c.get('title')}）"
            for c in view.combos))

    # ---- 本英雄可刷 / 高适配海克斯与流派
    if view.champ_augments:
        parts = []
        for x in view.champ_augments:
            seg = f"{x['name']}（{RARITY_ZH.get(x.get('rarity'), '')} {fmt_pct(x.get('lift') or 0.0)}"
            if x.get("owned"):
                seg += "·已选"
            elif x.get("can_roll"):
                seg += "·可刷"
            seg += "）"
            parts.append(seg)
        lines.append(f"[本英雄适配海克斯] {me.name if me is not None else ''} 按本英雄胜率提升排序：")
        lines.append("  " + " · ".join(parts))
    if view.archetypes:
        lines.append("[本英雄流派]")
        for a in view.archetypes:
            seg = (f"  #{a['rank']} {a['name']}（{a['tag']}） 选{a['pick'] * 100:.0f}% "
                   f"胜{a['wr'] * 100:.1f}% {fmt_pct(a['lift'])}")
            if a.get("core"):
                seg += "  核心 " + "+".join(a["core"])
            if a.get("next"):
                seg += " → " + "→".join(a["next"])
            lines.append(seg)

    lines.append(f"[我方] {len(view.allies)} 人")
    if view.allies:
        lines.extend(_team_line(p) for p in view.allies)
    else:
        lines.append("  —")
    lines.append(f"[敌方] {len(view.enemies)} 人")
    if view.enemies:
        lines.extend(_team_line(p) for p in view.enemies)
    else:
        lines.append("  —")
    if view.events:
        lines.append("[对局动态]")
        lines.extend(f"  {t}  {txt}" for t, txt in view.events)
    lines.append("说明：实时血量/法力仅本人有（官方本地接口）；双方可获取装备/等级/召唤师技能/"
                 "KDA/阵亡与复活倒计时（对应记分板公开信息）。已选海克斯官方接口与聊天均不提供，"
                 "本人多为三选一点击推断（界面如实标注来源），敌方无法获取。")
    return "\n".join(lines)
