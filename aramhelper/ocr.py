"""OCR 封装：默认用 Windows 自带 OCR（winocr / WinRT），离线、无额外模型。

文本规范化：
- norm_text(): 用于把 OCR 文本、海克斯名、英雄名对齐成可比较的 key
  （NFKC 全角转半角、去空白、去标点、英文小写）。
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

_PUNCT = re.compile(r"[\s\.。,，、·:：;；'\"“”‘’!！?？\-—_/\\|()（）\[\]【】《》<>+~`@#$%^&*]+")


class OcrError(RuntimeError):
    pass


@dataclass(frozen=True)
class OcrLine:
    text: str                                   # 去掉字间空格后的文本（展示/匹配用）
    raw: str                                    # OCR 原始文本
    bbox: tuple[float, float, float, float]     # x, y, w, h（相对传入图片，已还原缩放）


def normalize_text(s: str) -> str:
    if not s:
        return ""
    s = unicodedata.normalize("NFKC", s)
    s = _PUNCT.sub("", s)
    return s.lower()


def clean_ocr_text(s: str) -> str:
    """OCR 对中文会在字间插空格：'珠 光 护 手' -> '珠光护手'。"""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s or ""))


def normalize_loose(s: str) -> str:
    """只做 NFKC + 小写，不删内部字符（用于实体提取后的宽松比较）。"""
    return unicodedata.normalize("NFKC", s or "").lower()


# 语言包兜底顺序：部分机器只有 zh-Hans-CN / zh-CN，不一定认 zh-Hans 这个标签；
# 认出来一次后记住可用的那个，避免每次都试错。
_LANG_FALLBACKS: dict[str, tuple[str, ...]] = {
    "zh-Hans": ("zh-Hans", "zh-Hans-CN", "zh-CN"),
    "zh-Hans-CN": ("zh-Hans-CN", "zh-Hans", "zh-CN"),
    "zh-CN": ("zh-CN", "zh-Hans", "zh-Hans-CN"),
}
_LANG_OK: dict[str, str] = {}


def _candidate_langs(lang: str) -> tuple[str, ...]:
    key = str(lang or "zh-Hans")
    ok = _LANG_OK.get(key)
    if ok:
        return (ok,) + tuple(x for x in _LANG_FALLBACKS.get(key, (key,)) if x != ok)
    out: list[str] = [key]
    for c in _LANG_FALLBACKS.get(key, (key,)):
        if c not in out:
            out.append(c)
    return tuple(out)


def self_check(lang: str = "zh-Hans") -> tuple[bool, str]:
    """开箱自检：当前系统 OCR 引擎能否识别中文（返回 可用? / 实际使用的语言或原因）。"""
    try:
        import winocr  # type: ignore  # noqa: F401
    except Exception as exc:
        return False, f"缺少 Windows OCR 组件（{exc}）"
    from PIL import Image

    probe = Image.new("RGB", (64, 24), (255, 255, 255))
    errs: list[str] = []
    for cand in _candidate_langs(lang):
        try:
            winocr.recognize_pil_sync(probe, lang=cand)
            _LANG_OK[lang] = cand
            return True, cand
        except Exception as exc:
            errs.append(f"{cand}: {str(exc)[:60]}")
    return False, "系统未安装中文 OCR 语言包（" + "；".join(errs[:2]) + "）"


def recognize(img, lang: str = "zh-Hans", upscale: float = 1.0) -> list[OcrLine]:
    """对 PIL.Image 做 OCR，返回按行结果（bbox 为原图坐标）。"""
    if img is None:
        return []
    try:
        import winocr  # type: ignore
    except Exception as exc:  # pragma: no cover - 依赖缺失
        raise OcrError(
            "Windows OCR 不可用（缺 winocr）。请先运行 setup.bat，或 pip install winocr"
        ) from exc

    src = img.convert("RGB")
    factor = float(upscale) if upscale and upscale > 0 else 1.0
    if abs(factor - 1.0) > 1e-6:
        from PIL import Image

        src = src.resize(
            (max(1, int(src.width * factor)), max(1, int(src.height * factor))),
            Image.Resampling.LANCZOS,
        )
    res = None
    first_exc: Exception | None = None
    for cand in _candidate_langs(lang):
        try:
            res = winocr.recognize_pil_sync(src, lang=cand)
            _LANG_OK[lang] = cand
            break
        except Exception as exc:  # pragma: no cover - 运行时依赖
            if first_exc is None:
                first_exc = exc
            continue
    if res is None:
        raise OcrError(
            f"Windows OCR 调用失败（lang={lang}）：{first_exc}。"
            "请到「Windows 设置 → 时间和语言 → 语言和区域」给中文(简体)添加「光学字符识别」语言功能"
        ) from first_exc

    lines: list[OcrLine] = []
    for ln in res.get("lines", []) if isinstance(res, dict) else []:
        raw = ln.get("text", "") or ""
        words = ln.get("words") or []
        xs: list[float] = []
        ys: list[float] = []
        x2s: list[float] = []
        y2s: list[float] = []
        for w in words:
            r = w.get("bounding_rect") if isinstance(w, dict) else None
            if not r:
                continue
            x, y = float(r.get("x", 0)), float(r.get("y", 0))
            ww, hh = float(r.get("width", 0)), float(r.get("height", 0))
            xs.append(x)
            ys.append(y)
            x2s.append(x + ww)
            y2s.append(y + hh)
        if xs:
            bbox = (
                min(xs) / factor,
                min(ys) / factor,
                (max(x2s) - min(xs)) / factor,
                (max(y2s) - min(ys)) / factor,
            )
        else:
            bbox = (0.0, 0.0, 0.0, 0.0)
        text = clean_ocr_text(raw)
        if text:
            lines.append(OcrLine(text=text, raw=raw, bbox=bbox))
    return lines
