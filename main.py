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
    from aramhelper.cli import main as cli_main
    args = sys.argv[1:]
    if not args:
        args = ["home"]
    return cli_main(args)


if __name__ == "__main__":
    sys.exit(main())
