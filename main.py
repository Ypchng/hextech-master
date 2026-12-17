"""exe 入口：无参数默认打开主页面，其余参数透传给命令行（如 `home`、`app`、`fetch-data`、`draft`）。"""
from __future__ import annotations

import os
import sys


def _ensure_stdio() -> None:
    """--windowed 打包后没有控制台，sys.stdout/stderr 可能是 None，替换为空设备避免 print 报错。"""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


def main() -> int:
    _ensure_stdio()
    # 打包版自动请求管理员（UAC）：国服 LOL 是管理员进程，普通权限读不到游戏内左键，
    # 选卡识别/高光提示会失效。--smoke 自检与 --no-elevate 跳过提权；用户拒绝 UAC 时继续普通运行。
    if getattr(sys, "frozen", False):
        raw_args = sys.argv[1:]
        if "--smoke" not in raw_args and "--no-elevate" not in raw_args:
            try:
                from aramhelper import winapi
                if not winapi.is_admin() and winapi.relaunch_as_admin(raw_args):
                    return 0
            except Exception:
                pass
    from aramhelper.cli import main as cli_main
    args = sys.argv[1:]
    if not args:
        args = ["home"]
    return cli_main(args)


if __name__ == "__main__":
    sys.exit(main())
