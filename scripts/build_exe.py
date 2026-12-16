"""打包单文件 exe（PyInstaller）：dist/海克斯大乱斗助手.exe

用法：.venv/Scripts/python.exe scripts/build_exe.py [--skip-smoke]
打包内容：PySide6 主页面/浮窗、OCR（winocr/WinRT）、requests/mss/Pillow/psutil/zhconv，
以及 assets 与内置 data（AramMeta 统计、海克斯/英雄/装备名、英雄详情缓存、知识库）。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 英文系统区域（如 GitHub Actions windows-latest）控制台默认 cp1252，脚本里的中文日志会让
# print / PyInstaller 抛 UnicodeEncodeError；统一把标准输出切到 UTF-8 并传给子进程。
for _stream in (sys.stdout, sys.stderr):
    try:
        if _stream is not None and hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# CI / 非中文系统区域可用 ARAM_BUILD_NAME 指定 ASCII 输出名；本地保持中文默认名
NAME = os.environ.get("ARAM_BUILD_NAME") or "海克斯大乱斗助手"
DIST = ROOT / "dist"
BUILD = ROOT / "build"
EXE = DIST / f"{NAME}.exe"


def _add(src: Path) -> list[str]:
    return ["--add-data", f"{src};{src.relative_to(ROOT).as_posix()}"]


def _zhconv_dict() -> Path | None:
    """定位 zhconv 的繁简词典 zhcdict.json（本地 venv / CI 全局 site-packages 均可）。"""
    cands: list[Path] = []
    try:
        import zhconv as _zh

        cands.append(Path(_zh.__file__).resolve().parent / "zhcdict.json")
    except Exception:
        pass
    cands += [
        ROOT / ".venv" / "Lib" / "site-packages" / "zhconv" / "zhcdict.json",
        Path(sys.prefix) / "Lib" / "site-packages" / "zhconv" / "zhcdict.json",
    ]
    for c in cands:
        if c.exists():
            return c
    return None


def build() -> int:
    ico = ROOT / "assets" / "aramhelper.ico"
    if ico.exists():
        pass
    else:
        print("缺少 assets/aramhelper.ico，先运行 scripts/make_icon.py")
        return 1
    dirs = [
        ROOT / "assets" / "aramhelper.ico",
        ROOT / "assets" / "aramhelper.png",
        ROOT / "data" / "arammeta",
        ROOT / "data" / "cdragon",
        ROOT / "data" / "ddragon",
        ROOT / "data" / "knowledge",
        ROOT / "data" / "augment_icons",
        ROOT / "data" / "champions_splash",
        ROOT / "data" / "cache" / "champions",
        ROOT / "data" / "meta.json",
    ]
    # 兼容单文件 add-data 需要"源;目标目录"；单文件放到 data/ 等对应目录
    args: list[str] = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onefile", "--windowed",
        "--name", NAME,
        "--icon", str(ico),
        "--distpath", str(DIST),
        "--workpath", str(BUILD / "work"),
        "--specpath", str(BUILD),
        "--exclude-module", "tkinter",
        "--exclude-module", "pytest",
        "--collect-all", "winrt",
        "--collect-all", "winocr",
        "--collect-all", "zhconv",
    ]
    # zhconv 的繁简词典 zhcdict.json 是包内数据文件，显式打入防止冻结环境缺数据退回繁体
    zh_dict = _zhconv_dict()
    if zh_dict is not None:
        args += ["--add-data", f"{zh_dict};zhconv"]
    else:
        print("警告：未找到 zhconv/zhcdict.json，冻结后由内置 t2s_fallback.py 兜底繁简转换")
    for src in dirs:
        rel = src.relative_to(ROOT).as_posix()
        if src.is_dir():
            args += ["--add-data", f"{src};{rel}"]
        else:
            parent = src.parent.relative_to(ROOT).as_posix()
            args += ["--add-data", f"{src};{parent}"]
    args.append(str(ROOT / "main.py"))

    print("打包开始（单文件 + 无控制台窗口）…")
    t0 = time.time()
    env = os.environ.copy()
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    cp = subprocess.run(args, cwd=str(ROOT), env=env)
    if cp.returncode != 0:
        print("PyInstaller 打包失败，返回码", cp.returncode)
        return cp.returncode
    if not EXE.exists():
        print("打包后没找到 exe:", EXE)
        return 1
    size_mb = EXE.stat().st_size / 1024 / 1024
    print(f"打包完成：{EXE}（{size_mb:.1f} MB，用时 {time.time() - t0:.0f}s）")
    return 0


def smoke() -> int:
    """启动打包好的 exe 做自检：主页面渲染截图 + OCR 可用 + 数据加载。"""
    if not EXE.exists():
        print("exe 不存在:", EXE)
        return 1
    out_dir = ROOT / "logs" / "draft"
    out_dir.mkdir(parents=True, exist_ok=True)
    png = out_dir / "exe_smoke.png"
    txt = png.with_suffix(".txt")
    for f in (png, txt):
        try:
            f.unlink()
        except Exception:
            pass
    # 用干净的 %APPDATA% 环境变量避免污染真实配置/或留给真实配置
    env = os.environ.copy()
    env.pop("QT_QPA_PLATFORM", None)
    t0 = time.time()
    cp = subprocess.run([str(EXE), "home", "--smoke", str(png)], env=env, timeout=180)
    print(f"exe 退出码 {cp.returncode}，用时 {time.time() - t0:.1f}s")
    if not png.exists():
        print("自检失败：没有生成主页面截图", png)
        return 1
    info = txt.read_text(encoding="utf-8") if txt.exists() else ""
    print("自检输出：\n" + info)
    ok = all(
        k in info
        for k in ("gui_ok", "ocr_ok", "frozen=True", "kb=76", "tags=239", "live_page_ok", "live_pick_ok",
                  "simp_ok", "icons=239", "splash=173", "preflight_ok", "sidebar_ok", "upd_ok")
    )
    print("自检结果：" + ("通过 ✓" if ok else "失败 ✗"))
    return 0 if ok else 1


def main() -> int:
    argv = sys.argv[1:]
    if "--smoke-only" not in argv:
        rc = build()
        if rc != 0:
            return rc
    if "--skip-smoke" in argv:
        return 0
    return smoke()


if __name__ == "__main__":
    sys.exit(main())
