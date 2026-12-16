"""数据层：海克斯（国服简体名 + 台服/英文别名）、英雄、装备、胜率统计。

数据来源（均为公开聚合统计，仅供本机自用）：
- arammeta.com  https://github.com/Lanternko/arammeta  (数据：AramMeta)
- CommunityDragon  cherries-augments zh_cn（海克斯简体中文名）
- Riot Data Dragon（英雄、装备简体中文名）
"""
from __future__ import annotations

import difflib
import functools
import html
import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import requests

from .ocr import normalize_text
from .paths import DATA_DIR, DATA_URLS, USER_DATA_DIR, ensure_dirs, find_data

UA = {"User-Agent": "aram-helper-local/0.1 (personal use)"}

# Live Client API / 其它来源里可能出现的英雄英文名别名（norm 后）
CHAMP_ALIASES = {
    "wukong": "monkeyking",
    "renata": "renataglasc",
    "nunuandwillump": "nunu",
}


class DataMissing(RuntimeError):
    pass


@dataclass(frozen=True)
class Augment:
    id: int
    name: str            # 国服简体名（优先 CommunityDragon zh_cn）
    name_tw: str         # 台服译名（arammeta）
    name_en: str
    rarity: str          # kSilver / kGold / kPrismatic
    desc: str
    cats: tuple[str, ...]
    wr: float            # 全局胜率（0..1）
    lift: float          # 相对期望的胜率提升（小数，0.045=+4.5%）
    games: int
    pick: float
    key: str = ""        # CommunityDragon augmentNameId（如 ARAM_MysticPunch），接口窄信号回查用


@dataclass(frozen=True)
class Champion:
    id: int
    name: str            # 国服英雄名，例如 斯维因
    title: str           # 称号，例如 诺克萨斯统领
    name_tw: str
    name_en: str
    alias: str           # Data Dragon id，例如 Swain
    tags: tuple[str, ...]
    base_wr: float
    base_games: int
    comp: dict = field(default_factory=dict)
    attack_range: int = 0   # Data Dragon stats.attackrange（≤300 近战 / >300 远程）


_ZHCONV_OK = True


def _zhconv_convert(s: str) -> str | None:
    """优先 zhconv 词级转换；失败（如冻结环境缺 zhcdict.json）返回 None 走兜底表。"""
    global _ZHCONV_OK
    if not _ZHCONV_OK:
        return None
    try:
        import zhconv
        return zhconv.convert(s, "zh-cn")
    except Exception:
        _ZHCONV_OK = False
        return None


def to_simplified(s: str) -> str:
    """繁体 → 简体。zhconv 不可用时退回内置逐字对照表，保证界面不泄漏繁体。"""
    if not s:
        return ""
    out = _zhconv_convert(s)
    if out is not None:
        return out
    from .t2s_fallback import fallback_to_simplified
    return fallback_to_simplified(s)


def _raw_key(s: str) -> str:
    """NFKC + 去空白 + 小写（保留标点，用于区分 '罪恶快感' 与 '罪恶快感！'）。"""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s or "")).lower()


@dataclass(frozen=True)
class DataStats:
    champions: int = 0
    augments: int = 0
    items: int = 0


class DataStore:
    def __init__(self, data_dir: Path | None = None):
        self.data_dir = Path(data_dir) if data_dir else DATA_DIR
        self.patch = ""
        self.detail_version = ""
        self.items: dict = {}
        self.augments: dict[int, Augment] = {}
        self.champions: dict[int, Champion] = {}
        self.am_champs: dict = {}
        self.am_augs: dict = {}
        self.stats = DataStats()
        self.loaded = False
        self._aug_exact_raw: dict[str, list[int]] = {}
        self._aug_norm: dict[str, list[int]] = {}
        self._aug_norm_keys: list[str] = []
        self._aug_by_key: dict[str, int] = {}
        self._champ_index: dict[str, set[int]] = {}
        self._champ_title_index: dict[str, set[int]] = {}
        self._detail_cache: dict[int, dict | None] = {}

    # ------------------------------------------------------------------ load
    def load(self) -> "DataStore":
        if self.loaded:
            return self
        files = {
            "tier": find_data("arammeta", "tier-list.json"),
            "cd": find_data("cdragon", "cherry-augments-zh_cn.json"),
            "champs": find_data("ddragon", "champions-zh_cn.json"),
            "items": find_data("ddragon", "items-zh_cn.json"),
        }
        missing = [str(p) for p in files.values() if not p.exists()]
        if missing:
            raise DataMissing(
                "数据文件缺失：" + ", ".join(missing) + "。请先运行: python -m aramhelper.cli fetch-data"
            )
        tier = json.loads(files["tier"].read_text(encoding="utf-8"))
        cd_raw = json.loads(files["cd"].read_text(encoding="utf-8"))
        dd_champs = json.loads(files["champs"].read_text(encoding="utf-8")).get("data", {})
        dd_items = json.loads(files["items"].read_text(encoding="utf-8")).get("data", {})

        self.patch = str(tier.get("patch_prefix") or "")
        self.detail_version = str(tier.get("detailVersion") or "")
        self.am_champs = tier.get("champs") or {}
        self.am_augs = tier.get("augs") or {}
        self.items = dd_items
        self._load_augments(cd_raw)
        self._load_champions(dd_champs)
        self.stats = DataStats(len(self.champions), len(self.augments), len(self.items))
        self.loaded = True
        return self

    def _load_augments(self, cd_raw: list) -> None:
        cd_by_id: dict[int, dict] = {}
        for a in cd_raw or []:
            try:
                cd_by_id[int(a.get("id"))] = a
            except Exception:
                continue
        for sid, a in self.am_augs.items():
            try:
                aid = int(sid)
            except Exception:
                continue
            c = cd_by_id.get(aid, {})
            name_tw = str(a.get("name_zh") or a.get("name") or "").strip()
            name_cn = str(c.get("nameTRA") or "").strip() or to_simplified(name_tw)
            name_en = str(a.get("name_en") or a.get("name") or "").strip()
            desc_cn = to_simplified(str(a.get("desc_zh") or ""))
            aug = Augment(
                id=aid, name=name_cn, name_tw=name_tw, name_en=name_en,
                rarity=str(a.get("rarity") or ""), desc=desc_cn,
                cats=tuple(a.get("cats") or []),
                wr=float(a.get("wr") or 0.0), lift=float(a.get("lift") or 0.0),
                games=int(a.get("g") or 0), pick=float(a.get("pick") or 0.0),
                key=str(c.get("augmentNameId") or ""),
            )
            self.augments[aid] = aug
            nk_key = re.sub(r"[^a-z0-9]", "", aug.key.lower())
            if nk_key.startswith("aram"):
                nk_key = nk_key[4:]
            if nk_key:
                self._aug_by_key[nk_key] = aid
            for key in {name_cn, name_tw, to_simplified(name_tw), name_en,
                        str(c.get("simpleNameTRA") or "")}:
                if not key:
                    continue
                rk = _raw_key(key)
                if rk and aid not in self._aug_exact_raw.setdefault(rk, []):
                    self._aug_exact_raw[rk].append(aid)
                nk = normalize_text(key)
                if nk and aid not in self._aug_norm.setdefault(nk, []):
                    self._aug_norm[nk].append(aid)
        self._aug_norm_keys = sorted(self._aug_norm.keys())

    def _load_champions(self, dd_champs: dict) -> None:
        for alias, c in (dd_champs or {}).items():
            try:
                cid = int(c.get("key"))
            except Exception:
                continue
            ac = self.am_champs.get(str(cid), {})
            # DDragon zh_CN 的 name 是称号，title 才是英雄名（已实测）
            display_name = str(c.get("title") or c.get("name") or alias)
            title = str(c.get("name") or "")
            name_tw = str(ac.get("name_zh") or ac.get("name") or "")
            name_en = str(ac.get("alias") or alias)
            try:
                attack_range = int(round(float((c.get("stats") or {}).get("attackrange") or 0)))
            except Exception:
                attack_range = 0
            champ = Champion(
                id=cid, name=display_name, title=title, name_tw=name_tw, name_en=name_en,
                alias=str(c.get("id") or alias), tags=tuple(c.get("tags") or []),
                base_wr=float(ac.get("wr") or 0.0), base_games=int(ac.get("g") or 0),
                comp=dict(ac.get("comp") or {}), attack_range=attack_range,
            )
            self.champions[cid] = champ
            title_keys = {display_name, title}
            for key in {alias, str(c.get("id") or ""), display_name, title, name_tw,
                        to_simplified(name_tw), name_en, str(ac.get("name_en") or "")}:
                nk = normalize_text(key)
                if nk:
                    self._champ_index.setdefault(nk, set()).add(cid)
            for key in title_keys:
                nk = normalize_text(key)
                if nk:
                    self._champ_title_index.setdefault(nk, set()).add(cid)

    # -------------------------------------------------------------- aliases
    def add_augment_alias(self, text: str, aug_id: int) -> None:
        try:
            aid = int(aug_id)
        except Exception:
            return
        if aid not in self.augments:
            return
        rk = _raw_key(text)
        nk = normalize_text(text)
        if rk and aid not in self._aug_exact_raw.setdefault(rk, []):
            self._aug_exact_raw[rk].append(aid)
        if nk and aid not in self._aug_norm.setdefault(nk, []):
            self._aug_norm[nk].append(aid)
            if nk not in self._aug_norm_keys:
                self._aug_norm_keys.append(nk)
                self._aug_norm_keys.sort()

    # ------------------------------------------------------------- accessors
    def augment(self, aug_id: int) -> Augment | None:
        return self.augments.get(int(aug_id))

    def augment_by_key(self, key: str) -> Augment | None:
        """按 augmentNameId / 简写键（ARAM_MysticPunch、MysticPunch、mysticpunch）回查海克斯。"""
        k = re.sub(r"[^a-z0-9]", "", str(key or "").lower())
        if k.startswith("aram"):
            k = k[4:]
        if not k:
            return None
        aid = self._aug_by_key.get(k)
        return self.augments.get(aid) if aid is not None else None

    def champion(self, champ_id: int) -> Champion | None:
        return self.champions.get(int(champ_id))

    def match_champion(self, raw: str) -> int | None:
        """把英文名 / 中文名 / 称号映射到英雄数值 id。"""
        n = normalize_text(raw)
        if not n:
            return None
        n = CHAMP_ALIASES.get(n, n)
        ids = self._champ_index.get(n)
        if ids:
            return sorted(ids)[0]
        # 前缀/包含兜底（长名字才用，避免误配）
        hits: set[int] = set()
        if len(n) >= 5:
            for key, v in self._champ_index.items():
                if len(key) >= 5 and (key.startswith(n) or n.startswith(key)):
                    hits |= v
        if len(hits) == 1:
            return next(iter(hits))
        return None

    def match_champion_display(self, raw: str) -> int | None:
        """聊天括号里通常是称号（如 诺克萨斯统领）或英雄名。"""
        n = normalize_text(raw)
        if not n:
            return None
        ids = self._champ_title_index.get(n) or self._champ_index.get(n)
        if ids:
            return sorted(ids)[0]
        return self.match_champion(raw)

    def item(self, item_id: int) -> dict | None:
        return self.items.get(str(int(item_id)))

    def item_name(self, item_id: int) -> str:
        it = self.item(item_id)
        if it and it.get("name"):
            return str(it["name"])
        return f"#{item_id}"

    def item_gold(self, item_id: int) -> int:
        it = self.item(item_id) or {}
        try:
            return int((it.get("gold") or {}).get("total") or 0)
        except Exception:
            return 0

    def item_desc_text(self, item_id: int) -> str:
        it = self.item(item_id) or {}
        d = str(it.get("description") or "")
        d = re.sub(r"<[^>]+>", " ", d)
        return html.unescape(d)

    def item_tags(self, item_id: int) -> tuple[str, ...]:
        it = self.item(item_id) or {}
        return tuple(it.get("tags") or [])

    # ------------------------------------------------------- augment matching
    @functools.lru_cache(maxsize=4096)
    def match_augment(self, text: str) -> tuple[int | None, float]:
        """把 OCR/聊天里的文本匹配到海克斯 id。返回 (id, 置信度 0..1)。"""
        raw = (text or "").strip()
        if not raw:
            return None, 0.0
        rk = _raw_key(raw)
        if rk in self._aug_exact_raw:
            return self._aug_exact_raw[rk][0], 1.0
        n = normalize_text(raw)
        if not n:
            return None, 0.0
        ids = self._aug_norm.get(n)
        if ids:
            return ids[0], 1.0

        best: tuple[float, int, int] | None = None  # (score, keylen, id)
        # 1) 包含关系：4 字以上才允许
        if len(n) >= 4:
            for key, v in self._aug_norm.items():
                if len(key) < 4:
                    continue
                if key in n or n in key:
                    ratio = min(len(key), len(n)) / max(len(key), len(n))
                    if ratio >= 0.75:
                        cand = (ratio, len(key), v[0])
                        if best is None or cand > best:
                            best = cand
        # 2) 模糊匹配（主要针对 4 字以上名字的 1 字 OCR 误差）
        if best is None and 4 <= len(n) <= 24:
            close = difflib.get_close_matches(n, self._aug_norm_keys, n=3, cutoff=0.72)
            for key in close:
                if len(key) < 4:
                    continue
                ratio = difflib.SequenceMatcher(None, n, key).ratio()
                cand = (ratio, len(key), self._aug_norm[key][0])
                if best is None or cand > best:
                    best = cand
        if best and best[0] >= 0.72:
            return best[2], float(best[0])
        return None, 0.0

    # ------------------------------------------------------- champion details
    def champion_detail(self, champion_id: int, fetch: bool = True) -> dict | None:
        """单个英雄的详细统计（arammeta，约 90KB）。首次按需下载并缓存到 data/cache。"""
        cid = int(champion_id)
        if cid in self._detail_cache:
            return self._detail_cache[cid]
        path = self.data_dir / "cache" / "champions" / f"{cid}.json"
        if not path.exists():
            alt = find_data("cache", "champions", f"{cid}.json")
            if alt.exists():
                path = alt
        data = None
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                data = None
        if data is None and fetch:
            try:
                r = requests.get(DATA_URLS["champion_detail"].format(champion_id=cid),
                                 timeout=10, headers=UA)
                if r.status_code == 200 and r.content:
                    data = r.json()
                    ensure_dirs()
                    out = USER_DATA_DIR / "cache" / "champions" / f"{cid}.json"
                    try:
                        out.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                    except Exception:
                        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            except Exception:
                data = None
        self._detail_cache[cid] = data
        return data
