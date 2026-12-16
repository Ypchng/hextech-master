"""开箱自检：别的玩家拿到 exe 第一次打开时，确认「不用试玩校准、不用跑探针」也能直接用。

逐项检查：内置数据是否完整（海克斯/英雄/流派详情缓存/图标/原画/知识库）、
Windows 中文 OCR 是否就绪（含语言标签兜底）、助手是否已在后台运行、
浮窗/侧边栏开关、游戏是否在运行。结果给首页的首次使用引导卡展示。
"""
from __future__ import annotations

from . import ocr
from .paths import DATA_DIR, find_data


def _check(key: str, title: str, ok: bool, level: str, detail: str) -> dict:
    return {"key": key, "title": title, "ok": bool(ok), "level": level, "detail": str(detail)}


def _count_ext(folder: str, pattern: str) -> int:
    """统计内置资源文件数：用户可写目录为空（exe 首次运行 ensure_dirs 建了空目录）时回退到包内 data。"""
    try:
        n = len(list(find_data(folder).glob(pattern)))
        if n == 0:
            alt = DATA_DIR / folder
            if alt.exists() and alt != find_data(folder):
                n = len(list(alt.glob(pattern)))
        return n
    except Exception:
        return 0


def check_data(store, kb=None) -> dict:
    """内置数据完整性（随 exe 打包，解压即用）。"""
    augs = len(getattr(store, "augments", {}) or {})
    champs = len(getattr(store, "champions", {}) or {})
    details = _count_ext("cache/champions", "*.json")
    icons = _count_ext("augment_icons", "*.png")
    splash = _count_ext("champions_splash", "*.jpg")
    kb_n = len(getattr(kb, "issues", []) or []) if kb is not None else 0
    cores = len(getattr(kb, "cores", {}) or {}) if kb is not None else 0
    ok = augs > 0 and champs > 0 and details > 0 and icons > 0
    if ok:
        detail = (f"AramMeta {getattr(store, 'patch', '') or '—'} · 海克斯 {augs} · 英雄 {champs} · "
                  f"流派详情 {details} · 图标 {icons} · 原画 {splash} · 知识库 {kb_n} 条/{cores} 玩法")
        if kb is not None and kb_n == 0:
            ok, level = False, "warn"
            detail += "（知识库缺失）"
        else:
            level = "ok"
    else:
        level = "error"
        detail = (f"内置数据不完整：海克斯 {augs} / 英雄 {champs} / 流派详情 {details} / 图标 {icons}。"
                  "请点「设置 → 联网更新数据」后重启助手")
    return _check("data", "内置数据", ok, level, detail)


def check_ocr(cfg: dict | None = None) -> dict:
    lang = str(((cfg or {}).get("ocr") or {}).get("lang") or "zh-Hans")
    ok, info = ocr.self_check(lang)
    if ok:
        extra = "" if info == lang else f"（系统语言标签 {info}，已自动适配）"
        return _check("ocr", "屏幕文字识别 OCR", True, "ok",
                      f"Windows 自带中文 OCR 已就绪{extra}，无需安装模型")
    return _check("ocr", "屏幕文字识别 OCR", False, "error",
                  f"{info}。修复：Windows 设置 → 时间和语言 → 语言和区域 → 中文(简体) 选项 → "
                  "添加「光学字符识别」，装好后重开助手即可")


def check_overlay(cfg: dict) -> dict:
    ov = cfg.get("overlay") or {}
    if not bool(ov.get("enabled", True)):
        return _check("overlay", "屏幕浮窗", False, "warn",
                      "浮窗已在设置里关闭：助手仍会后台记录，但游戏内不显示评分/流派/侧边栏")
    sidebar = bool(ov.get("sidebar", True))
    return _check("overlay", "屏幕浮窗与流派侧边栏", True, "ok",
                  "已启用：三选一评分徽章 + 左侧流派面板 + 右侧可折叠流派侧边栏"
                  + ("" if sidebar else "（侧边栏开关已关）"))


def check_assistant(running: bool, mutex_ok: bool = True) -> dict:
    if running:
        return _check("assistant", "后台助手", True, "ok",
                      "已自动在后台运行，游戏一开就会自动识别，不用手动点启动")
    if not mutex_ok:
        return _check("assistant", "后台助手", True, "ok", "已有另一个助手实例在运行，无需重复启动")
    return _check("assistant", "后台助手", False, "warn",
                  "尚未运行：点首页「启动助手」；若启动后立刻又停，多半是安全软件拦截，选「允许运行」")


def check_game(league_running: bool) -> dict:
    if league_running:
        return _check("game", "英雄联盟 / 对局", True, "ok",
                      "检测到游戏进程：进选人或对局后浮窗会自动出现")
    return _check("game", "英雄联盟 / 对局", True, "info",
                  "游戏未运行（正常）：直接开游戏进对局即可，助手会自动识别，不需要先试玩一把校准")
    # 提示：无边框/窗口化


def display_tip() -> dict:
    return _check("display", "游戏显示模式", True, "info",
                  "游戏请设为「无边框」或「窗口化」：独占全屏下浮窗盖不上去、也截不到屏幕")


def run_checks(store, cfg: dict, kb=None, *, running: bool = False, mutex_ok: bool = True,
               league_running: bool = False) -> list[dict]:
    """返回首页首次引导卡/自检面板展示的全部检查项。"""
    checks = [
        check_data(store, kb),
        check_ocr(cfg),
        check_assistant(running, mutex_ok),
        check_overlay(cfg),
        check_game(league_running),
        display_tip(),
    ]
    return checks


def has_error(checks: list[dict]) -> bool:
    return any(c.get("level") == "error" for c in checks or [])


def summary_line(checks: list[dict]) -> str:
    bad = [c for c in checks or [] if c.get("level") in ("error", "warn")]
    if not bad:
        return "开箱自检全部通过 · 直接进游戏就能用"
    return f"自检 {len(bad)} 项需注意：" + "、".join(str(c.get("title")) for c in bad)
