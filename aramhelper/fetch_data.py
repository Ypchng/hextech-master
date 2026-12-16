"""数据下载：arammeta 聚合统计 + CommunityDragon 简体海克斯名 + Data Dragon 英雄/装备。

用法：python -m aramhelper.cli fetch-data [--force]
说明：个人自用，保持轻量访问；每个版本更新一次即可。数据：AramMeta（arammeta.com）。
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import requests

from .paths import DATA_URLS, USER_DATA_DIR, ensure_dirs

UA = {"User-Agent": "aram-helper-local/0.1 (personal use)"}


def _get_json(url: str, timeout: float = 40.0):
    r = requests.get(url, timeout=timeout, headers=UA)
    r.raise_for_status()
    return r.json()


def _save(path: Path, obj) -> None:
    ensure_dirs()
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def _meta_path() -> Path:
    return USER_DATA_DIR / "meta.json"


def _read_meta() -> dict:
    try:
        return json.loads(_meta_path().read_text(encoding="utf-8"))
    except Exception:
        return {}


def fetch_all(force: bool = False, log=print) -> bool:
    ensure_dirs()
    tier_path = USER_DATA_DIR / "arammeta" / "tier-list.json"
    stats_path = USER_DATA_DIR / "arammeta" / "augment-stats.json"
    cd_path = USER_DATA_DIR / "cdragon" / "cherry-augments-zh_cn.json"
    champs_path = USER_DATA_DIR / "ddragon" / "champions-zh_cn.json"
    items_path = USER_DATA_DIR / "ddragon" / "items-zh_cn.json"
    meta = _read_meta()
    ok = True

    # 1) arammeta 总表（约 1.1MB）
    tier = None
    if force or not tier_path.exists():
        try:
            log("下载 arammeta tier-list.json ...")
            tier = _get_json(DATA_URLS["tier_list"])
            _save(tier_path, tier)
        except Exception as exc:
            log(f"[warn] arammeta 下载失败：{exc}")
            ok = False
    if tier is None and tier_path.exists():
        tier = json.loads(tier_path.read_text(encoding="utf-8"))
    if not isinstance(tier, dict):
        log("没有可用的 tier-list.json，退出。")
        return False

    patch = str(tier.get("patch_prefix") or "")
    ddv = str(tier.get("ddv") or "")
    if not ddv:
        try:
            versions = _get_json("https://ddragon.leagueoflegends.com/api/versions.json")
            ddv = next((v for v in versions if str(v).startswith(patch + ".")), versions[0])
        except Exception as exc:
            log(f"[warn] 无法确定 Data Dragon 版本：{exc}")
            ddv = meta.get("ddv", "")

    # 1.5) arammeta 海克斯×英雄 全矩阵（约 9MB，用于适配度挖掘）
    need_stats = force or not stats_path.exists() or meta.get("stats_patch") != patch
    if need_stats:
        try:
            log("下载 arammeta augment-stats.json（约 9MB）...")
            _save(stats_path, _get_json(DATA_URLS["augment_stats"], timeout=90.0))
        except Exception as exc:
            log(f"[warn] augment-stats 下载失败：{exc}")
            ok = False

    # 2) CommunityDragon 简体海克斯名
    if force or not cd_path.exists():
        try:
            log("下载 CommunityDragon 海克斯简中名 ...")
            _save(cd_path, _get_json(DATA_URLS["cdragon_augments"]))
        except Exception as exc:
            log(f"[warn] CommunityDragon 下载失败：{exc}")
            ok = False

    # 3) Data Dragon 英雄 / 装备（版本变化或缺失时）
    need_dd = force or meta.get("ddv") != ddv or not champs_path.exists() or not items_path.exists()
    if need_dd and ddv:
        try:
            log(f"下载 Data Dragon {ddv} 英雄 / 装备简中数据 ...")
            _save(champs_path, _get_json(DATA_URLS["ddragon_champion"].format(version=ddv)))
            _save(items_path, _get_json(DATA_URLS["ddragon_item"].format(version=ddv)))
        except Exception as exc:
            log(f"[warn] Data Dragon 下载失败：{exc}")
            ok = False

    meta = {"patch": patch, "ddv": ddv, "detail_version": tier.get("detailVersion"),
            "stats_patch": patch if stats_path.exists() else meta.get("stats_patch", ""),
            "fetched_at": time.strftime("%Y-%m-%d %H:%M:%S")}
    _save(_meta_path(), meta)

    # 汇总
    try:
        cd_n = len(json.loads(cd_path.read_text(encoding="utf-8")))
    except Exception:
        cd_n = 0
    log(f"数据就绪：版本 {patch}（DDragon {ddv}）| 海克斯 {len(tier.get('augs') or {})}（简中名 {cd_n} 条库）"
        f" | 英雄 {len(tier.get('champs') or {})} | 数据：AramMeta（arammeta.com）")
    return ok
