"""项目路径常量与常用工具。

打包成 PyInstaller 单文件 exe 后：
- RESOURCE_DIR = 解包临时目录（只读资源：assets、内置 data）
- ROOT = exe 所在目录（快捷方式工作目录等）
- APP_HOME = %APPDATA%/AramHelper（config.json / logs / 可更新的 data 写在这里，保持 exe 目录干净）
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

_IS_FROZEN = bool(getattr(sys, "frozen", False))

if _IS_FROZEN:
    ROOT = Path(sys.executable).resolve().parent
    RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", str(ROOT)))
    _appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    APP_HOME = Path(_appdata) / "AramHelper"
else:
    RESOURCE_DIR = Path(__file__).resolve().parent.parent
    ROOT = RESOURCE_DIR
    APP_HOME = RESOURCE_DIR

# 内置只读数据（随程序/随 exe 分发）
DATA_DIR = RESOURCE_DIR / "data"
# 可写数据目录（开发时就是 data/；exe 模式是 %APPDATA%/AramHelper/data）
USER_DATA_DIR = (APP_HOME / "data") if _IS_FROZEN else DATA_DIR
LOG_DIR = APP_HOME / "logs"
PROBE_DIR = LOG_DIR / "probe"
CONFIG_FILE = APP_HOME / "config.json"
ASSETS_DIR = RESOURCE_DIR / "assets"

DATA_URLS = {
    "tier_list": "https://arammeta.com/api/tier-list.json",
    "augment_stats": "https://arammeta.com/api/champions/augment-stats.json",
    "cdragon_augments": (
        "https://raw.communitydragon.org/latest/plugins/rcp-be-lol-game-data/"
        "global/zh_cn/v1/cherry-augments.json"
    ),
    "ddragon_champion": "https://ddragon.leagueoflegends.com/cdn/{version}/data/zh_CN/champion.json",
    "ddragon_item": "https://ddragon.leagueoflegends.com/cdn/{version}/data/zh_CN/item.json",
    "champion_detail": "https://arammeta.com/api/champions/{champion_id}.json",
}


def is_frozen() -> bool:
    return _IS_FROZEN


def find_data(*parts: str) -> Path:
    """优先取用户可写目录（exe 模式 %APPDATA% 里更新过的版本），否则回退到内置资源。"""
    rel = Path(*parts)
    user = USER_DATA_DIR / rel
    if user.exists():
        return user
    return DATA_DIR / rel


def ensure_dirs() -> None:
    for p in (DATA_DIR / "arammeta", USER_DATA_DIR / "arammeta", USER_DATA_DIR / "cdragon",
              USER_DATA_DIR / "ddragon", USER_DATA_DIR / "cache" / "champions",
              DATA_DIR / "cache" / "champions", LOG_DIR, PROBE_DIR, APP_HOME):
        try:
            p.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass


def now_str() -> str:
    return time.strftime("%H:%M:%S")


def fmt_pct(x: float | None, signed: bool = True) -> str:
    """0.0459 -> '+4.6%'."""
    if x is None:
        return "—"
    return f"{x * 100:+.1f}%" if signed else f"{x * 100:.1f}%"
