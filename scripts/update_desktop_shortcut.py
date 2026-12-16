"""把桌面「海克斯大乱斗助手」快捷方式指向打包好的 exe（dist/海克斯大乱斗助手.exe）。

用法：.venv/Scripts/python.exe scripts/update_desktop_shortcut.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from aramhelper import shortcut  # noqa: E402


def main() -> int:
    name = sys.argv[1] if len(sys.argv) > 1 else shortcut.DEFAULT_NAME
    exe = ROOT / "dist" / "海克斯大乱斗助手.exe"
    if not exe.exists():
        print("exe 不存在，请先运行 scripts/build_exe.py：", exe)
        return 1
    desk = shortcut.desktop_dir()
    if desk is None:
        print("找不到桌面目录")
        return 1
    lnk = desk / f"{name}.lnk"
    ok, msg = shortcut.create_shortcut(
        lnk, "", target=str(exe), workdir=exe.parent, icon=exe,
        description="英雄联盟海克斯大乱斗本地助手（主页面：助手启停 / 海克斯图鉴 / 英雄流派）",
    )
    if ok:
        print("桌面图标已指向 exe:", msg)
        return 0
    print("更新失败:", msg)
    return 1


if __name__ == "__main__":
    sys.exit(main())
