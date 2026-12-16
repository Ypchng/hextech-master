"""聊天广播解析：对局聊天会向所有人广播「玩家名 (英雄) 已选择了XX」。

这是官方本地 API 不提供敌方强化时，唯一合规的获取途径（OCR 左下聊天框）。
解析结果按名字 / 英雄归属到玩家（含同英雄对手），并去重。
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass

from .data import DataStore
from .liveclient import GameSnapshot
from .ocr import normalize_text

_RE_ZH = re.compile(
    r"^(?:(?P<time>\d{1,2}:\d{2}))?(?P<name>.+?)\((?P<champ>[^()]{1,14})\)"
    r"(?:已|己|巳)?选择了(?P<aug>.+?)[.。]?$"
)
_RE_ZH_NOCLOSE = re.compile(
    r"^(?:(?P<time>\d{1,2}:\d{2}))?(?P<name>.+?)\((?P<champ>[^()]{1,14}?)"
    r"(?:已|己|巳)?选择了(?P<aug>.+?)[.。]?$"
)
_RE_EN = re.compile(
    r"^(?:(?P<time>\d{1,2}:\d{2}))?(?P<name>.+?)\((?P<champ>[^()]{1,24})\)"
    r"(?:has)?(?:selected|picked|chose)(?P<aug>.+?)[.。]?$",
    re.IGNORECASE,
)


@dataclass
class ParsedPick:
    raw: str
    time: str
    name: str
    champion: str
    augment_text: str


@dataclass
class PlayerRef:
    key: str
    name: str
    champion_id: int | None
    team: str
    is_local: bool
    name_keys: tuple[str, ...]


@dataclass
class PickEvent:
    parsed: ParsedPick
    aug_id: int | None
    player: PlayerRef | None
    raw: str

    @property
    def is_local(self) -> bool:
        return bool(self.player and self.player.is_local)


def _clean(raw: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", raw or ""))


def parse_pick_line(raw: str) -> ParsedPick | None:
    text = _clean(raw)
    if not text:
        return None
    low = text.lower()
    if ("选择了" not in text) and ("selected" not in low) and ("picked" not in low):
        return None
    m = _RE_ZH.match(text) or _RE_ZH_NOCLOSE.match(text) or _RE_EN.match(text)
    if not m:
        return None
    d = m.groupdict()
    return ParsedPick(raw=raw, time=d.get("time") or "", name=d.get("name") or "",
                      champion=d.get("champ") or "", augment_text=d.get("aug") or "")


def player_refs(store: DataStore, snapshot: GameSnapshot) -> list[PlayerRef]:
    refs: list[PlayerRef] = []
    for i, p in enumerate(snapshot.players):
        cid = store.match_champion(p.champion_name)
        keys: list[str] = []
        for k in p.name_keys:
            nk = normalize_text(k)
            if nk and nk not in keys:
                keys.append(nk)
        cname = store.champion(cid).name if cid else (p.champion_name or f"玩家{i}")
        refs.append(PlayerRef(
            key=normalize_text(p.summoner_name) or normalize_text(p.riot_id) or f"p{i}",
            name=cname, champion_id=cid, team=p.team, is_local=p.is_local, name_keys=tuple(keys),
        ))
    return refs


def _name_match(n: str, refs: list[PlayerRef]) -> PlayerRef | None:
    if not n:
        return None
    scored: dict[str, tuple[float, PlayerRef]] = {}
    for r in refs:
        for k in r.name_keys:
            if not k:
                continue
            score = 0.0
            if n == k:
                score = 1.0
            elif len(k) >= 3 and len(n) >= 3 and (k in n or n in k):
                ratio = min(len(k), len(n)) / max(len(k), len(n))
                if ratio >= 0.7:
                    score = 0.55 + 0.4 * ratio
            elif len(n) >= 3 and len(k) >= 3:
                ratio = difflib.SequenceMatcher(None, n, k).ratio()
                if ratio >= 0.82:
                    score = ratio * 0.9
            if score > scored.get(r.key, (0.0, r))[0]:
                scored[r.key] = (score, r)
    if not scored:
        return None
    ranked = sorted(scored.values(), key=lambda x: x[0], reverse=True)
    if len(ranked) == 1 or ranked[0][0] >= ranked[1][0] + 0.08:
        return ranked[0][1]
    # 同分：若名字互为前缀（如两人名字相近），放弃靠名字判断
    return None


def attribute(name: str, champion: str, refs: list[PlayerRef], store: DataStore) -> PlayerRef | None:
    """先按玩家名匹配，再按括号里的英雄称号/名兜底。"""
    n = normalize_text(name)
    by_name = _name_match(n, refs)

    cid = store.match_champion_display(champion) if champion else None
    by_champ = None
    if cid:
        cands = {r.key: r for r in refs if r.champion_id == cid}
        if len(cands) == 1:
            by_champ = next(iter(cands.values()))

    if by_name and by_champ:
        # 两者冲突时：名字可信度低（非精确）就信英雄，否则信名字
        exact = n and n in by_name.name_keys
        return by_name if exact else by_champ
    return by_name or by_champ


class ChatTracker:
    """对 OCR 出的聊天行做解析、归属、去重，并保留本局所有选取记录。"""

    def __init__(self) -> None:
        self._seen_lines: set[str] = set()
        self._seen_picks: set[tuple[str, str]] = set()
        self.picks: list[PickEvent] = []

    def reset(self) -> None:
        self._seen_lines.clear()
        self._seen_picks.clear()
        self.picks.clear()

    def process(self, lines, refs: list[PlayerRef], store: DataStore) -> list[PickEvent]:
        events: list[PickEvent] = []
        for ln in lines or []:
            raw = ln.text if hasattr(ln, "text") else str(ln)
            clean = _clean(raw)
            if not clean or clean in self._seen_lines:
                continue
            parsed = parse_pick_line(raw)
            if parsed is None:
                # 记住疑似选取广播但解析失败的行走，避免每帧重复尝试
                low = clean.lower()
                if "选择了" in clean or "selected" in low or "picked" in low:
                    self._seen_lines.add(clean)
                continue
            self._seen_lines.add(clean)

            aug_id, _score = store.match_augment(parsed.augment_text)
            ref = attribute(parsed.name, parsed.champion, refs, store)
            fp = (ref.key if ref else "?", str(aug_id) if aug_id else normalize_text(parsed.augment_text))
            if fp in self._seen_picks:
                continue
            self._seen_picks.add(fp)
            ev = PickEvent(parsed=parsed, aug_id=aug_id, player=ref, raw=raw)
            events.append(ev)
            self.picks.append(ev)
        return events

    @property
    def self_picks(self) -> list[int]:
        """已记录到的自己选到的海克斯 id（按选择顺序）。"""
        return [e.aug_id for e in self.picks if e.is_local and e.aug_id]

    def strong_count(self, player_key: str) -> int:
        return sum(1 for e in self.picks if e.player and e.player.key == player_key)
