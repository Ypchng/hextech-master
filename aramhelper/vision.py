"""卡面识别：对搜索区域做 OCR，把文本行模糊匹配到海克斯。

实测（2026-12-16 国服 16.24，2560x1440）：
- 只截卡牌标题带（y 0.15~0.55）时，三张卡名几乎必中（score=1.0）；
  区域放大到含下方 tooltip / 聊天框后，Windows OCR 反而经常漏卡名。
- 三张卡牌标题在同一水平线上（y 相差 < 20px）；聊天框里出现的海克斯名
  （例如「已质变：伤不过三」）是单行，用同行聚类 + 噪声词过滤可以挡掉。
"""
from __future__ import annotations

from dataclasses import dataclass

from .data import DataStore
from .ocr import OcrLine, recognize

# 聊天/系统消息行，即使里面出现海克斯名也不参与卡面匹配
_CHAT_HINTS = (
    "选择", "质变", "击杀", "终结", "拿到了", "购买了", "存活", "悬赏",
    "投降", "警告", "WeGame", "[队伍]", "队伍]",
)


@dataclass
class CardMatch:
    aug_id: int
    raw_text: str
    bbox: tuple[float, float, float, float]   # 相对所传图片（即抓取区域）的像素坐标
    score: float


def _row_groups(matches: list[CardMatch], tol: float) -> list[list[CardMatch]]:
    """按 bbox 的竖直中心聚类（卡面三张标题同行）。"""
    groups: list[list[CardMatch]] = []
    for m in sorted(matches, key=lambda x: x.bbox[1] + x.bbox[3] / 2.0):
        cy = m.bbox[1] + m.bbox[3] / 2.0
        for g in groups:
            gy = sum(x.bbox[1] + x.bbox[3] / 2.0 for x in g) / len(g)
            if abs(cy - gy) <= tol:
                g.append(m)
                break
        else:
            groups.append([m])
    return groups


def find_cards(img, store: DataStore, lang: str = "zh-Hans", upscale: float = 2.0,
               min_score: float = 0.72) -> tuple[list[CardMatch], list[OcrLine]]:
    """返回 (匹配到的海克斯, 全部 OCR 行)。区域里至少出现 2 个才应当视为三选一界面。

    只返回同一水平行里的匹配（取命中最多/分最高的一行），避免把聊天框里
    偶然出现的单个海克斯名当成卡牌。
    """
    lines = recognize(img, lang=lang, upscale=upscale)
    best: dict[int, CardMatch] = {}
    for ln in lines:
        t = ln.text
        if not t or len(t) > 26:
            continue
        if any(k in t for k in _CHAT_HINTS):
            continue
        aid, score = store.match_augment(t)
        if aid is None or score < min_score:
            continue
        cur = best.get(aid)
        if cur is None or score > cur.score:
            best[aid] = CardMatch(aug_id=aid, raw_text=t, bbox=ln.bbox, score=score)

    matches = list(best.values())
    if len(matches) <= 1:
        return sorted(matches, key=lambda m: (m.bbox[0], m.bbox[1])), lines

    # 卡名文字高度约 26px（upscale 已在 recognize 内还原），行容差取 24px
    h = max(m.bbox[3] for m in matches if m.bbox[3] > 0) if any(m.bbox[3] > 0 for m in matches) else 26.0
    tol = max(14.0, h * 0.9)
    groups = _row_groups(matches, tol)
    groups.sort(key=lambda g: (len(g), sum(x.score for x in g), -min(x.bbox[1] for x in g)), reverse=True)
    chosen = sorted(groups[0], key=lambda m: (m.bbox[0], m.bbox[1]))
    return chosen, lines
