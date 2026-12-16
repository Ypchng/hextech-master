"""Live Client Data API（127.0.0.1:2999）：对局内的官方本地只读数据。

实测（国服海克斯大乱斗 gameMode=KIWI，2026-12-16）：
- activePlayer：本人实时战斗属性 championStats（当前/最大生命、法力、攻击力、法强、
  护甲、魔抗、攻速、技能急速、暴击、移速……）、金币、技能名称与技能等级。
- allPlayers：双方 10 人的英雄、等级、装备（含名称/数量/栏位）、召唤师技能、
  KDA/补刀、是否阵亡与复活倒计时、队伍。实测敌方装备/等级同样可见（对应记分板公开信息）。
- 限制：非本人玩家没有当前血量/法力（接口只给 activePlayer 的 championStats）；
  该模式下 runes 为 null、fullRunes 为 {}；也没有其他玩家的技能冷却。
- events：击杀/推塔/大小龙等事件（国服为 {"Events": [...]}，部分版本是裸列表）。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

LIVE_URL = "https://127.0.0.1:2999/liveclientdata/allgamedata"


def _norm_name(s: str) -> str:
    s = (s or "").strip().lower()
    return s.split("#", 1)[0].strip()


@dataclass
class ItemSlot:
    item_id: int
    name: str = ""
    count: int = 1
    slot: int = -1
    consumable: bool = False


@dataclass
class Player:
    summoner_name: str
    riot_id: str
    champion_name: str
    team: str
    level: int = 1
    is_dead: bool = False
    respawn_timer: float = 0.0
    items: list[int] = field(default_factory=list)
    is_local: bool = False
    raw: dict = field(default_factory=dict, repr=False)
    champion_alias: str = ""                       # rawChampionName 里的英文名（Caitlyn…）
    item_slots: tuple[ItemSlot, ...] = ()           # 带名称/数量/栏位的装备
    summoner_spells: tuple[str, ...] = ()           # 唤师技能显示名（国服已本地化）
    scores: dict = field(default_factory=dict)      # kills/deaths/assists/creepScore
    position: str = ""
    augment_keys: tuple[str, ...] = ()              # 召唤师技能 rawDisplayName 里残留的 Augment_ARAM_xxx 窄信号

    @property
    def name_keys(self) -> list[str]:
        """聊天里可能出现的名字形态（召唤师名、Riot ID 各段）。"""
        out = []
        for v in (self.summoner_name, self.riot_id, (self.riot_id or "").split("#", 1)[0]):
            v = (v or "").strip()
            if v and v not in out:
                out.append(v)
        return out

    @property
    def display_name(self) -> str:
        return self.summoner_name or self.riot_id or ""

    @property
    def kills(self) -> int:
        return int(self.scores.get("kills") or 0)

    @property
    def deaths(self) -> int:
        return int(self.scores.get("deaths") or 0)

    @property
    def assists(self) -> int:
        return int(self.scores.get("assists") or 0)

    @property
    def creep_score(self) -> int:
        return int(self.scores.get("creepScore") or 0)

    @property
    def kda(self) -> str:
        return f"{self.kills}/{self.deaths}/{self.assists}"


@dataclass
class GameSnapshot:
    players: list[Player]
    local: Player | None
    game_time: float = 0.0
    game_mode: str = ""
    raw: dict = field(default_factory=dict, repr=False)
    map_name: str = ""
    map_number: int = 0
    active_stats: dict = field(default_factory=dict)    # championStats（含 resourceType 等）
    active_abilities: dict = field(default_factory=dict)  # Q/W/E/R/Passive
    active_gold: float = 0.0
    active_level: int = 0
    events: list[dict] = field(default_factory=list)

    def allies(self) -> list[Player]:
        if not self.local:
            return []
        return [p for p in self.players if p.team == self.local.team]

    def enemies(self) -> list[Player]:
        if not self.local:
            return []
        return [p for p in self.players if p.team != self.local.team]

    def player_by_name(self, name: str) -> Player | None:
        n = _norm_name(name)
        for p in self.players:
            if any(_norm_name(k) == n for k in p.name_keys):
                return p
        return None


def _parse_alias(raw_name: str) -> str:
    s = (raw_name or "").strip()
    marker = "displayname_"
    if marker in s:
        s = s.split(marker, 1)[1]
    return s


def _parse_item_slots(raw_items) -> tuple[ItemSlot, ...]:
    out: list[ItemSlot] = []
    for it in raw_items or []:
        if not isinstance(it, dict):
            continue
        try:
            iid = int(it.get("itemID") or it.get("itemId") or 0)
        except Exception:
            iid = 0
        if iid <= 0:
            continue
        try:
            count = int(it.get("count") or 1)
        except Exception:
            count = 1
        try:
            slot = int(it.get("slot")) if it.get("slot") is not None else -1
        except Exception:
            slot = -1
        name = str(it.get("displayName") or it.get("rawDisplayName") or "").strip()
        out.append(ItemSlot(item_id=iid, name=name, count=max(1, count), slot=slot,
                            consumable=bool(it.get("consumable"))))
    return tuple(out)


def _parse_items(raw_items) -> list[int]:
    return [sl.item_id for sl in _parse_item_slots(raw_items)]


_AUG_KEY_RE = re.compile(r"Augment_ARAM_([A-Za-z0-9]+)", re.IGNORECASE)


def _parse_augment_keys(raw) -> tuple[str, ...]:
    """从 summonerSpells.*.rawDisplayName 里提取 Augment_ARAM_<key> 窄信号。

    实测（2026-12-16 国服）通常完全没有该字段；仅当某个海克斯「授予召唤师技能」时
    才可能残留在对应技能位上。有歧义/多命中一律忽略，只当辅助证据，不当唯一依据。
    """
    out: list[str] = []
    if isinstance(raw, dict):
        for key in ("summonerSpellOne", "summonerSpellTwo"):
            sp = raw.get(key)
            if not isinstance(sp, dict):
                continue
            for field_name in ("rawDisplayName", "rawDescription", "displayName"):
                s = str(sp.get(field_name) or "")
                for m in _AUG_KEY_RE.finditer(s):
                    k = m.group(1)
                    if k and k not in out:
                        out.append(k)
    return tuple(out)


def _parse_spells(raw) -> tuple[str, ...]:
    out: list[str] = []
    if isinstance(raw, dict):
        for key in ("summonerSpellOne", "summonerSpellTwo"):
            sp = raw.get(key)
            nm = ""
            if isinstance(sp, dict):
                nm = str(sp.get("displayName") or sp.get("rawDisplayName") or "").strip()
            elif isinstance(sp, str):
                nm = sp.strip()
            if nm:
                out.append(nm)
    return tuple(out)


def _parse_scores(raw) -> dict:
    if not isinstance(raw, dict):
        return {}
    out: dict = {}
    for k in ("kills", "deaths", "assists", "creepScore", "wardScore"):
        v = raw.get(k)
        if v is None:
            continue
        try:
            out[k] = float(v) if k == "wardScore" else int(v)
        except Exception:
            continue
    return out


def _parse_events(raw) -> list[dict]:
    if isinstance(raw, dict):
        raw = raw.get("Events") or raw.get("events") or []
    if not isinstance(raw, list):
        return []
    return [e for e in raw if isinstance(e, dict)]


def parse(raw: dict) -> GameSnapshot:
    raw = raw if isinstance(raw, dict) else {}
    active = raw.get("activePlayer") or {}
    active = active if isinstance(active, dict) else {}

    players: list[Player] = []
    for p in raw.get("allPlayers") or []:
        if not isinstance(p, dict):
            continue
        try:
            level = int(p.get("level") or 1)
        except Exception:
            level = 1
        try:
            respawn = float(p.get("respawnTimer") or 0.0)
        except Exception:
            respawn = 0.0
        slots = _parse_item_slots(p.get("items"))
        players.append(Player(
            summoner_name=str(p.get("summonerName") or p.get("riotIdGameName") or ""),
            riot_id=str(p.get("riotId") or ""),
            champion_name=str(p.get("championName") or p.get("rawChampionName") or ""),
            team=str(p.get("team") or ""),
            level=level,
            is_dead=bool(p.get("isDead") or False),
            respawn_timer=respawn,
            items=[sl.item_id for sl in slots],
            raw=p,
            champion_alias=_parse_alias(str(p.get("rawChampionName") or "")),
            item_slots=slots,
            summoner_spells=_parse_spells(p.get("summonerSpells")),
            scores=_parse_scores(p.get("scores")),
            position=str(p.get("position") or ""),
            augment_keys=_parse_augment_keys(p.get("summonerSpells")),
        ))

    # 本人：优先按召唤师名 / Riot ID；再退回 Riot 游戏名（可能不带 #tag）
    local = None
    names: list[str] = []
    for key in ("summonerName", "riotId", "riotIdGameName"):
        nm = _norm_name(str(active.get(key) or ""))
        if nm and nm not in names:
            names.append(nm)
    if names:
        for p in players:
            keys = [_norm_name(k) for k in p.name_keys]
            if any(n in keys for n in names):
                local = p
                break
    if local is not None:
        local.is_local = True

    gd = raw.get("gameData") or {}
    gd = gd if isinstance(gd, dict) else {}
    try:
        game_time = float(gd.get("gameTime") or 0.0)
    except Exception:
        game_time = 0.0
    try:
        map_number = int(gd.get("mapNumber") or 0)
    except Exception:
        map_number = 0

    st = active.get("championStats")
    active_stats = {str(k): v for k, v in st.items()} if isinstance(st, dict) else {}
    ab = active.get("abilities")
    active_abilities = dict(ab) if isinstance(ab, dict) else {}
    try:
        gold = float(active.get("currentGold") or 0.0)
    except Exception:
        gold = 0.0
    try:
        alevel = int(active.get("level") or 0)
    except Exception:
        alevel = 0

    return GameSnapshot(
        players=players, local=local, game_time=game_time,
        game_mode=str(gd.get("gameMode") or ""), raw=raw,
        map_name=str(gd.get("mapName") or ""), map_number=map_number,
        active_stats=active_stats, active_abilities=active_abilities,
        active_gold=gold, active_level=alevel,
        events=_parse_events(raw.get("events")),
    )


_POOL = None


def _pool():
    """复用 urllib3 连接池：本地 HTTPS 握手每次 40~60ms，复用后 1~3ms（轮询不卡界面）。"""
    global _POOL
    if _POOL is None:
        _POOL = urllib3.PoolManager(cert_reqs="CERT_NONE", maxsize=4)
    return _POOL


def fetch(timeout: float = 1.5) -> GameSnapshot | None:
    """不在对局中 / 客户端没开时返回 None。"""
    try:
        r = _pool().request("GET", LIVE_URL, timeout=urllib3.Timeout(connect=min(0.5, timeout), read=timeout))
        if int(r.status) != 200:
            return None
        raw = json.loads(r.data.decode("utf-8"))
        if not isinstance(raw, dict):
            return None
        return parse(raw)
    except Exception:
        return None
