"""海克斯 × 英雄 适配度挖掘（数据来自 AramMeta augment-stats.json 全矩阵）。

口径：
- 原始 lift（英雄本命收益）= 该英雄拿这个海克斯的胜率 − 该英雄整体胜率（AramMeta 条件统计）
- 适配度 fit（0~99）= 该英雄的 lift 在「所有拿过这个海克斯的英雄」里的百分位；
  样本 < min_fit_games 的英雄不参与排名。fit 高说明「这个海克斯特别适合他」，而不是海克斯本身强。
- 超预期 over = 英雄 lift − 海克斯全局 lift；用来找「低档高配」（如黄金的小蜜蜂在卡莎身上 +12%）。
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from .data import DataStore
from .paths import DATA_DIR, find_data

MIN_FIT_GAMES = 200


class SynergyData:
    def __init__(self, store: DataStore, data_dir: Path | None = None):
        self.store = store
        self.data_dir = Path(data_dir) if data_dir is not None else None
        self._stats: dict | None = None
        self._fit_tables: dict[int, dict[int, float]] = {}
        self._rows_cache: dict[int, list[dict]] = {}
        self._row_index: dict[int, dict[int, dict]] = {}

    # ------------------------------------------------------------------ load
    def _ensure(self) -> None:
        if self._stats is not None:
            return
        if self.data_dir is None:
            path = find_data("arammeta", "augment-stats.json")
        else:
            path = Path(self.data_dir) / "arammeta" / "augment-stats.json"
        raw: dict = {}
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            raw = {}
        self._stats = raw if isinstance(raw, dict) else {}

    @property
    def available(self) -> bool:
        self._ensure()
        return bool(self._stats)

    def _fit_table(self, aug_id: int) -> dict[int, float]:
        aid = int(aug_id)
        cached = self._fit_tables.get(aid)
        if cached is not None:
            return cached
        self._ensure()
        vals: list[tuple[float, int]] = []
        for cid_s, by_rar in (self._stats or {}).items():
            try:
                cid = int(cid_s)
            except Exception:
                continue
            for rows in (by_rar or {}).values():
                for r in rows or []:
                    if int(r.get("id") or 0) == aid and int(r.get("g") or 0) >= MIN_FIT_GAMES:
                        vals.append((float(r.get("lift") or 0.0), cid))
        vals.sort(key=lambda x: x[0])
        n = len(vals)
        table: dict[int, float] = {}
        for i, (lift, cid) in enumerate(vals):
            # 相同 lift 取平均名次，避免并列时名次跳变
            lo = i
            while lo > 0 and vals[lo - 1][0] == lift:
                lo -= 1
            hi = i
            while hi + 1 < n and vals[hi + 1][0] == lift:
                hi += 1
            pct = 50.0 if n == 1 else 100.0 * ((lo + hi) / 2.0) / (n - 1)
            table[cid] = round(pct, 1)
        self._fit_tables[aid] = table
        return table

    def fit(self, champion_id: int, aug_id: int) -> float | None:
        return self._fit_table(aug_id).get(int(champion_id))

    # ---------------------------------------------------------------- rows
    def rows(self, champion_id: int) -> list[dict]:
        cid = int(champion_id)
        if cid in self._rows_cache:
            return self._rows_cache[cid]
        self._ensure()
        out: list[dict] = []
        for rar, rows in ((self._stats or {}).get(str(cid)) or {}).items():
            for r in rows or []:
                try:
                    aid = int(r.get("id") or 0)
                except Exception:
                    continue
                aug = self.store.augment(aid)
                if aug is None:
                    continue
                lift = float(r.get("lift") or 0.0)
                row = {
                    "id": aid,
                    "name": aug.name,
                    "rarity": aug.rarity,
                    "g": int(r.get("g") or 0),
                    "wr": float(r.get("wr") or 0.0),
                    "lift": lift,
                    "pick": float(r.get("pick") or 0.0),
                    "fit": self.fit(cid, aid),
                    "global_lift": aug.lift,
                    "global_wr": aug.wr,
                    "over": lift - aug.lift,
                }
                out.append(row)
        out.sort(key=lambda x: x["lift"], reverse=True)
        self._rows_cache[cid] = out
        self._row_index[cid] = {r["id"]: r for r in out}
        return out

    def row(self, champion_id: int, aug_id: int) -> dict | None:
        cid = int(champion_id)
        if cid not in self._row_index:
            self.rows(cid)
        return self._row_index.get(cid, {}).get(int(aug_id))

    def top_for_champion(self, champion_id: int, rarity: str | None = None, n: int = 5,
                         min_games: int = 1000) -> list[dict]:
        rows = self.rows(champion_id)
        out = [r for r in rows if (rarity is None or r["rarity"] == rarity) and r["g"] >= min_games]
        if not out:
            out = [r for r in rows if rarity is None or r["rarity"] == rarity]
        return out[:n]

    def outliers(self, champion_id: int, n: int = 4, min_games: int = 500) -> list[dict]:
        """低档高配：非棱彩且适配度极高的海克斯（如黄金小蜜蜂之于某些法系/特效英雄）。"""
        rows = [r for r in self.rows(champion_id)
                if r["rarity"] != "kPrismatic" and r["g"] >= min_games
                and (r["fit"] or 0) >= 85 and r["lift"] >= 0.02]
        rows.sort(key=lambda r: (r["lift"] * (0.5 + (r["fit"] or 0) / 200.0)), reverse=True)
        return rows[:n]

    def avoid(self, champion_id: int, n: int = 4, min_games: int = 1500) -> list[dict]:
        rows = [r for r in self.rows(champion_id)
                if r["g"] >= min_games and r["lift"] <= -0.025]
        rows.sort(key=lambda r: r["lift"])
        return rows[:n]

    # -------------------------------------------------------- per augment
    def top_champions(self, aug_id: int, n: int = 8, min_games: int = 300,
                      max_games: int | None = None) -> list[dict]:
        aid = int(aug_id)
        self._ensure()
        table = self._fit_table(aid)
        out: list[dict] = []
        for cid_s, by_rar in (self._stats or {}).items():
            try:
                cid = int(cid_s)
            except Exception:
                continue
            for rows in (by_rar or {}).values():
                for r in rows or []:
                    if int(r.get("id") or 0) != aid:
                        continue
                    g = int(r.get("g") or 0)
                    if g < min_games or (max_games is not None and g > max_games):
                        continue
                    ch = self.store.champion(cid)
                    if ch is None:
                        continue
                    lift = float(r.get("lift") or 0.0)
                    out.append({
                        "champion": cid,
                        "name": ch.name,
                        "wr": float(r.get("wr") or 0.0),
                        "lift": lift,
                        "g": g,
                        "pick": float(r.get("pick") or 0.0),
                        "fit": table.get(cid),
                    })
        out.sort(key=lambda x: (x["lift"], x["g"]), reverse=True)
        return out[:n]

    def gems(self, limit: int = 12, min_games: int = 800, min_lift: float = 0.03) -> list[dict]:
        """全局「低档高配」榜：非棱彩海克斯 × 英雄 的适配度顶尖组合。"""
        self._ensure()
        out: list[dict] = []
        for aid, aug in self.store.augments.items():
            if aug.rarity == "kPrismatic":
                continue
            for row in self.top_champions(aid, n=3, min_games=min_games):
                if row["lift"] >= min_lift and (row["fit"] or 0) >= 90:
                    out.append({**row, "augment": aid, "augment_name": aug.name, "rarity": aug.rarity})
        out.sort(key=lambda x: (x["lift"], x["fit"] or 0), reverse=True)
        seen: set[tuple[int, int]] = set()
        uniq: list[dict] = []
        for r in out:
            key = (r["augment"], r["champion"])
            if key in seen:
                continue
            seen.add(key)
            uniq.append(r)
            if len(uniq) >= limit:
                break
        return uniq

    # ------------------------------------------------------ availability
    def can_roll(self, champion_id: int, aug_id: int) -> bool | None:
        """该英雄当前版本池子能不能刷到这个海克斯（来自英雄详情 poolAugments）。"""
        detail = self.store.champion_detail(champion_id, fetch=False)
        pool = (detail or {}).get("poolAugments")
        if not pool:
            return None
        ids = set()
        for p in pool:
            try:
                ids.add(int(p.get("id") or 0))
            except Exception:
                continue
        return int(aug_id) in ids


_INSTANCE: SynergyData | None = None
_INSTANCE_KEY: tuple[int, str] | None = None


def get_synergy(store: DataStore, data_dir: Path | None = None) -> SynergyData:
    global _INSTANCE, _INSTANCE_KEY
    key = (id(store), str(data_dir or DATA_DIR))
    if _INSTANCE is None or _INSTANCE_KEY != key:
        _INSTANCE = SynergyData(store, data_dir)
        _INSTANCE_KEY = key
    return _INSTANCE
