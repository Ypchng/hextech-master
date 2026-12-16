"""海克斯知识库：无效/避坑提醒（bugs.json）+ 核心玩法（cores.json）+ 属性标签（tags.json）。

bugs/cores 由 scripts/build_knowledge.py 从 scripts/knowledge_source.py 编译而来；
tags 由 scripts/build_tags.py 生成（攻速/暴击/技能急速/治疗护盾……17 类属性）。
全部是只读 JSON，运行时不联网。

severity:
  invalid  明确不生效 / 几乎 0 收益 / 负收益（评分会降权，卡面标 ⚠ 无效）
  caution  部分技能不触发、机制注意、版本波动（卡面标 ⚠ 注意）
  synergy  正向特殊联动（卡面标 ★ 绝配 / 核心）
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .paths import DATA_DIR, USER_DATA_DIR, find_data

SEVERITY_ORDER = {"invalid": 0, "caution": 1, "synergy": 2}
SEVERITY_TAG = {"invalid": "无效", "caution": "注意", "synergy": "绝配"}

DEFAULTS = {
    "card_notes": True,        # 三选一卡面显示 ⚠无效 / ★绝配 提醒
    "penalize_invalid": True,  # 无效海克斯在评分里降权（避免把它推荐成 #1）
    "invalid_penalty": 0.06,   # 明确无效：评分 -6%
    "caution_penalty": 0.015,  # 注意项：评分 -1.5%
}


@dataclass(frozen=True)
class Issue:
    id: str
    augments: tuple[int, ...]
    champions: tuple[int, ...]
    severity: str
    short: str
    title: str
    detail: str
    source: str = ""
    date: str = ""
    augment_names: tuple[str, ...] = ()
    champion_names: tuple[str, ...] = ()

    @property
    def is_global(self) -> bool:
        return not self.champions


@dataclass(frozen=True)
class CoreEntry:
    champion: int
    champion_name: str
    why: str = ""
    items: tuple[str, ...] = ()
    followups: tuple[str, ...] = ()
    tip: str = ""


@dataclass(frozen=True)
class Core:
    augment: int
    augment_name: str
    title: str
    tagline: str = ""
    summary: str = ""
    champions: tuple[CoreEntry, ...] = field(default_factory=tuple)


class KnowledgeBase:
    def __init__(self) -> None:
        self.issues: list[Issue] = []
        self.cores: list[Core] = []
        self.updated = ""
        self.disclaimer = ""
        self._by_aug: dict[int, list[Issue]] = {}
        self._by_champ: dict[int, list[Issue]] = {}
        self._pair: dict[tuple[int, int], list[Issue]] = {}
        self._core_by_aug: dict[int, Core] = {}
        self._core_by_pair: dict[tuple[int, int], Core] = {}
        self._core_by_champ: dict[int, list[tuple[Core, CoreEntry]]] = {}
        self.aug_tags_defs: list[dict] = []
        self.aug_tags: dict[int, tuple[str, ...]] = {}
        self.tags_updated = ""
        self._tag_order: list[str] = []
        self._tag_names: dict[str, str] = {}

    # ------------------------------------------------------------------ load
    @classmethod
    def load(cls, data_dir: Path | None = None) -> "KnowledgeBase":
        kb = cls()
        if data_dir is not None:
            bugs_path = Path(data_dir) / "knowledge" / "bugs.json"
            cores_path = Path(data_dir) / "knowledge" / "cores.json"
            tags_path = Path(data_dir) / "knowledge" / "tags.json"
        else:
            bugs_path = find_data("knowledge", "bugs.json")
            cores_path = find_data("knowledge", "cores.json")
            tags_path = find_data("knowledge", "tags.json")
        try:
            raw = json.loads(bugs_path.read_text(encoding="utf-8"))
        except Exception:
            raw = {}
        kb.updated = str(raw.get("updated") or "")
        kb.disclaimer = str(raw.get("disclaimer") or "")
        for it in raw.get("issues") or []:
            try:
                issue = Issue(
                    id=str(it.get("id") or ""),
                    augments=tuple(int(x) for x in it.get("augments") or []),
                    champions=tuple(int(x) for x in it.get("champions") or []),
                    severity=str(it.get("severity") or "caution"),
                    short=str(it.get("short") or ""),
                    title=str(it.get("title") or ""),
                    detail=str(it.get("detail") or ""),
                    source=str(it.get("source") or ""),
                    date=str(it.get("date") or ""),
                    augment_names=tuple(str(x) for x in it.get("augment_names") or []),
                    champion_names=tuple(str(x) for x in it.get("champion_names") or []),
                )
            except Exception:
                continue
            kb.issues.append(issue)
            for aid in issue.augments:
                kb._by_aug.setdefault(aid, []).append(issue)
                if issue.champions:
                    for cid in issue.champions:
                        kb._pair.setdefault((cid, aid), []).append(issue)
            for cid in issue.champions:
                kb._by_champ.setdefault(cid, []).append(issue)
        for lst in kb._pair.values():
            lst.sort(key=lambda x: (SEVERITY_ORDER.get(x.severity, 9), x.id))
        for lst in kb._by_champ.values():
            lst.sort(key=lambda x: (SEVERITY_ORDER.get(x.severity, 9), x.id))

        try:
            traw = json.loads(tags_path.read_text(encoding="utf-8"))
        except Exception:
            traw = {}
        for td in traw.get("tags") or []:
            if not isinstance(td, dict) or not td.get("key"):
                continue
            key = str(td["key"])
            kb.aug_tags_defs.append({"key": key, "name": str(td.get("name") or key),
                                     "desc": str(td.get("desc") or "")})
        kb._tag_order = [t["key"] for t in kb.aug_tags_defs]
        kb._tag_names = {t["key"]: t["name"] for t in kb.aug_tags_defs}
        kb.tags_updated = str(traw.get("updated") or "")
        _torder = {k: i for i, k in enumerate(kb._tag_order)}
        for aid_s, keys in (traw.get("by_augment") or {}).items():
            try:
                aid = int(aid_s)
            except Exception:
                continue
            clean = sorted({str(k) for k in (keys or []) if str(k) in _torder},
                           key=lambda k: _torder[k])
            kb.aug_tags[aid] = tuple(clean)

        try:
            craw = json.loads(cores_path.read_text(encoding="utf-8"))
        except Exception:
            craw = {}
        for c in craw.get("cores") or []:
            try:
                aid = int(c.get("augment") or 0)
                entries = tuple(
                    CoreEntry(
                        champion=int(e.get("champion") or 0),
                        champion_name=str(e.get("champion_name") or ""),
                        why=str(e.get("why") or ""),
                        items=tuple(str(x) for x in e.get("items") or []),
                        followups=tuple(str(x) for x in e.get("followups") or []),
                        tip=str(e.get("tip") or ""),
                    )
                    for e in c.get("champions") or []
                )
                core = Core(
                    augment=aid,
                    augment_name=str(c.get("augment_name") or ""),
                    title=str(c.get("title") or ""),
                    tagline=str(c.get("tagline") or ""),
                    summary=str(c.get("summary") or ""),
                    champions=entries,
                )
            except Exception:
                continue
            kb.cores.append(core)
            kb._core_by_aug[aid] = core
            for e in core.champions:
                kb._core_by_pair[(e.champion, aid)] = core
                kb._core_by_champ.setdefault(e.champion, []).append((core, e))
        for lst in kb._core_by_champ.values():
            lst.sort(key=lambda ce: (-len(ce[1].items), ce[1].champion))
        return kb

    # ---------------------------------------------------------------- queries
    def issues_for_augment(self, aug_id: int, champion_id: int | None = None) -> list[Issue]:
        """某个海克斯的全部条目；给了 champion_id 时把该英雄专属排前面。"""
        lst = list(self._by_aug.get(int(aug_id), []))
        if champion_id is not None:
            cid = int(champion_id)
            lst.sort(key=lambda x: (0 if cid in x.champions else 1,
                                    SEVERITY_ORDER.get(x.severity, 9), x.id))
        else:
            lst.sort(key=lambda x: (0 if x.champions else 1,
                                    SEVERITY_ORDER.get(x.severity, 9), x.id))
        return lst

    def issues_for_champion(self, champion_id: int, include_global: bool = False) -> list[Issue]:
        lst = list(self._by_champ.get(int(champion_id), []))
        if include_global:
            lst += [i for i in self.issues if i.is_global and i.id not in {x.id for x in lst}]
        lst.sort(key=lambda x: (SEVERITY_ORDER.get(x.severity, 9), x.id))
        return lst

    def issues_for_pair(self, champion_id: int | None, aug_id: int) -> list[Issue]:
        out = list(self._pair.get((int(champion_id), int(aug_id)), [])) if champion_id else []
        out += [i for i in self._by_aug.get(int(aug_id), []) if i.is_global and i not in out]
        out.sort(key=lambda x: (SEVERITY_ORDER.get(x.severity, 9), x.id))
        return out

    def card_note(self, champion_id: int | None, aug_id: int) -> dict | None:
        """三选一卡面上要显示的那一条提醒（英雄专属优先于通用）。"""
        if not champion_id:
            return None
        pair = self._pair.get((int(champion_id), int(aug_id))) or []
        if pair:
            x = pair[0]
            return {"severity": x.severity, "short": x.short or x.title, "title": x.title,
                    "detail": x.detail, "source": x.source, "date": x.date, "issue_id": x.id}
        core = self._core_by_pair.get((int(champion_id), int(aug_id)))
        if core:
            e = next((e for e in core.champions if e.champion == int(champion_id)), None)
            short = "核心玩法" + (f"：{core.augment_name}" if len(core.augment_name) <= 6 else "")
            return {"severity": "synergy", "short": core.title or short, "title": core.title,
                    "detail": (e.why if e else "") or core.summary, "source": "核心玩法整理",
                    "date": self.updated, "issue_id": f"core-{core.augment}"}
        return None

    def penalty(self, champion_id: int | None, aug_id: int, cfg: dict | None = None) -> float:
        """评分降权：只对英雄专属条目的 invalid/caution 生效（通用说明不扣分）。"""
        if not champion_id:
            return 0.0
        kcfg = _cfg(cfg)
        if not kcfg["penalize_invalid"]:
            return 0.0
        pair = self._pair.get((int(champion_id), int(aug_id))) or []
        if not pair:
            return 0.0
        sev = pair[0].severity
        if sev == "invalid":
            return float(kcfg["invalid_penalty"])
        if sev == "caution":
            return float(kcfg["caution_penalty"])
        return 0.0

    # ------------------------------------------------------------------ cores
    def core_for(self, champion_id: int | None, aug_id: int) -> tuple[Core, CoreEntry] | None:
        if not champion_id:
            return None
        core = self._core_by_pair.get((int(champion_id), int(aug_id)))
        if core is None:
            return None
        entry = next((e for e in core.champions if e.champion == int(champion_id)), None)
        return (core, entry) if entry else None

    def cores_for_champion(self, champion_id: int) -> list[tuple[Core, CoreEntry]]:
        return list(self._core_by_champ.get(int(champion_id), []))

    def core_by_augment(self, aug_id: int) -> Core | None:
        return self._core_by_aug.get(int(aug_id))

    # ------------------------------------------------------------------ tags
    def tag_defs(self) -> list[dict]:
        """属性标签定义（有序）：[{key, name, desc}, ...]。"""
        return list(self.aug_tags_defs)

    def tag_keys(self) -> list[str]:
        return list(self._tag_order)

    def tag_name(self, key: str) -> str:
        return self._tag_names.get(key, key)

    def tags_for_augment(self, aug_id: int) -> tuple[str, ...]:
        return self.aug_tags.get(int(aug_id), ())

    def tag_names_for_augment(self, aug_id: int) -> tuple[str, ...]:
        return tuple(self.tag_name(k) for k in self.tags_for_augment(aug_id))

    def augments_with_tags(self, keys, match_all: bool = True) -> set[int]:
        """有这些标签的海克斯 id 集合；match_all=True 为同时满足（交集）。"""
        want = {str(k) for k in (keys or ())}
        if not want:
            return set(self.aug_tags)
        out: set[int] = set()
        for aid, tags in self.aug_tags.items():
            s = set(tags)
            if (want <= s) if match_all else bool(want & s):
                out.add(aid)
        return out


def _cfg(cfg: dict | None) -> dict:
    out = dict(DEFAULTS)
    if isinstance(cfg, dict):
        out.update({k: v for k, v in (cfg.get("knowledge") or {}).items() if v is not None})
    return out


_KB: KnowledgeBase | None = None


def get_kb() -> KnowledgeBase:
    global _KB
    if _KB is None:
        _KB = KnowledgeBase.load()
    return _KB


def reset_cache() -> None:
    global _KB
    _KB = None
