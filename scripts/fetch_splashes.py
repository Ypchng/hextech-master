"""下载英雄原画横幅（CommunityDragon 原画 → 裁切缩放到 data/champions_splash/<alias>.jpg）。

用于「英雄流派」页顶部英雄背景图；运行时只读本地文件，不联网。
用法：.venv/Scripts/python.exe scripts/fetch_splashes.py
"""
from __future__ import annotations

import concurrent.futures as cf
import io
import sys
import time
from pathlib import Path

import requests
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from aramhelper.data import DataStore  # noqa: E402

OUT_DIR = ROOT / "data" / "champions_splash"
BASE = ("https://raw.communitydragon.org/latest/plugins/rcp-be-lol-game-data/global/"
        "default/assets/characters/{folder}/skins/base/images/{prefix}_splash_centered_0.jpg")
BANNER_W, BANNER_H = 880, 320
# 个别英雄在 CommunityDragon 资源目录名与 alias 不同
PATH_ALIAS = {"XinZhao": ("xinzhao", "xinzhaorework")}


def banner_bytes(raw: bytes) -> bytes:
    im = Image.open(io.BytesIO(raw)).convert("RGB")
    w, h = im.size
    target_ratio = BANNER_W / BANNER_H
    if w / h > target_ratio:
        crop_h = h
        crop_w = int(round(h * target_ratio))
    else:
        crop_w = w
        crop_h = int(round(w / target_ratio))
    # 横向居中，纵向偏上（英雄脸部大多在上半区）
    left = (w - crop_w) // 2
    top = int(round((h - crop_h) * 0.22))
    im = im.crop((left, top, left + crop_w, top + crop_h)).resize(
        (BANNER_W, BANNER_H), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=82, optimize=True)
    return buf.getvalue()


def fetch_one(alias: str, session: requests.Session) -> tuple[str, int]:
    dst = OUT_DIR / f"{alias}.jpg"
    if dst.exists() and dst.stat().st_size > 4000:
        return alias, dst.stat().st_size
    folder, prefix = PATH_ALIAS.get(alias, (alias.lower(), alias.lower()))
    url = BASE.format(folder=folder, prefix=prefix)
    try:
        r = session.get(url, timeout=25)
        if r.status_code != 200 or len(r.content) < 4000:
            return alias, 0
        data = banner_bytes(r.content)
        dst.write_bytes(data)
        return alias, len(data)
    except Exception:
        return alias, 0


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    store = DataStore().load()
    aliases = sorted({c.alias for c in store.champions.values() if c.alias})
    ok = 0
    failed: list[str] = []
    t0 = time.time()
    sess = requests.Session()
    with cf.ThreadPoolExecutor(max_workers=8) as ex:
        for alias, size in ex.map(lambda a: fetch_one(a, sess), aliases):
            if size:
                ok += 1
            else:
                failed.append(alias)
    total = sum(p.stat().st_size for p in OUT_DIR.glob("*.jpg"))
    print(f"done: {ok}/{len(aliases)} aliases, {total / 1e6:.1f} MB, {time.time() - t0:.0f}s")
    if failed:
        print("failed:", ", ".join(failed[:30]))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
