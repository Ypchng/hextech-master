"""随游戏启停守护（auto）：静默等待英雄联盟客户端/对局出现 → 启动助手进程 → 游戏全部退出后收尾。

设计目的：
- 桌面图标 / 开机自启只需拉起这个轻量守护（pythonw，无窗口、无托盘）
- 用户从托盘退出助手后，本局不会反复把它拉起来；等下个客户端会话再启动
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from .paths import LOG_DIR, ROOT

log = logging.getLogger("aramhelper.auto")

# 客户端与对局进程（WeGame 启动下也是这些名字）
GAME_PROCESS_NAMES = frozenset({
    "leagueclientux.exe", "leagueclient.exe", "league of legends.exe",
})

_CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
_MUTEX_AUTO = r"Local\AramHelperAuto"


def _setup_auto_log() -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger("aramhelper.auto")
    root.setLevel(logging.INFO)
    if not root.handlers:
        try:
            fh = logging.FileHandler(LOG_DIR / "auto.log", encoding="utf-8")
        except Exception:
            fh = logging.NullHandler()
        fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        root.addHandler(fh)
        root.propagate = False


def _say(msg: str) -> None:
    log.info(msg)
    try:
        if sys.stdout is not None:
            print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)
    except Exception:
        pass


def league_running() -> bool:
    """当前是否有英雄联盟客户端或对局进程在跑。"""
    try:
        import psutil
    except Exception:
        return False
    for p in psutil.process_iter(["name"]):
        try:
            name = (p.info.get("name") or "").lower()
        except Exception:
            continue
        if name in GAME_PROCESS_NAMES:
            return True
    return False


def spawn_app() -> subprocess.Popen:
    """用无控制台的 pythonw 启动助手浮窗/托盘进程。"""
    from .shortcut import pythonw_executable

    cmd = [pythonw_executable(), "-m", "aramhelper.cli", "app"]
    return subprocess.Popen(
        cmd, cwd=str(ROOT),
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=_CREATE_NO_WINDOW,
    )


def _stop_proc(proc, timeout: float = 3.0) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.terminate()
    except Exception:
        pass
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            return
        time.sleep(0.1)
    try:
        if proc.poll() is None:
            proc.kill()
    except Exception:
        pass


def run_auto(cfg: dict | None = None, *, once: bool = False, poll: float | None = None,
             running_fn=None, spawn_fn=None, stop_evt: threading.Event | None = None,
             use_mutex: bool = True) -> int:
    """守护主循环。参数可注入便于测试；默认读真实进程并拉起 app 子进程。"""
    _setup_auto_log()
    cfg = cfg or {}
    try:
        poll_s = float(poll if poll is not None else (cfg.get("auto") or {}).get("poll_seconds", 3.0))
    except Exception:
        poll_s = 3.0
    poll_s = max(0.05, poll_s)
    running_fn = running_fn or league_running
    spawn_fn = spawn_fn or spawn_app

    if use_mutex:
        from .winapi import acquire_mutex
        if not acquire_mutex(_MUTEX_AUTO):
            _say("守护已在运行，跳过重复启动")
            return 0

    stop = stop_evt or threading.Event()
    _say(f"随游戏启停守护已启动（每 {poll_s:g}s 检查一次；游戏启动时自动拉起助手）")
    try:
        while not stop.is_set():
            if not running_fn():
                stop.wait(poll_s)
                continue
            _say("检测到英雄联盟客户端/对局，启动助手")
            proc = spawn_fn()
            user_quit = False
            # 游戏还开着就等子进程；子进程先退出 = 用户从托盘退出，本局不再拉起
            while not stop.is_set() and running_fn():
                if proc.poll() is not None:
                    user_quit = True
                    break
                stop.wait(min(2.0, poll_s))
            if proc.poll() is None:
                _stop_proc(proc)
            if stop.is_set():
                break
            if user_quit:
                _say("助手已由用户退出，本局不再自动启动（等待游戏全部退出）")
                while not stop.is_set() and running_fn():
                    stop.wait(poll_s)
                _say("游戏已关闭")
            else:
                _say("游戏已退出，助手已关闭" + ("（--once 退出守护）" if once else "，继续等待下一次启动"))
            if once:
                break
            stop.wait(poll_s)
    except KeyboardInterrupt:
        _say("守护收到中断，退出")
    finally:
        if not stop.is_set():
            stop.set()
    return 0


def find_helper_processes() -> list[dict]:
    """扫描当前正在运行的助手进程（auto 守护 / app 浮窗）。"""
    out: list[dict] = []
    try:
        import psutil
    except Exception:
        return out
    me = os.getpid()
    ancestors: set[int] = set()
    try:
        for a in psutil.Process(me).parents():
            ancestors.add(a.pid)
    except Exception:
        pass
    raw: list[dict] = []
    for p in psutil.process_iter(["pid", "ppid", "name", "cmdline"]):
        try:
            # 跳过自己、以及拉起自己的 venv 引导父进程（命令行一样，别把自己当成助手）
            if p.pid == me or p.pid in ancestors:
                continue
            cmd = p.info.get("cmdline") or []
            joined = " ".join(cmd).lower()
            if "aramhelper.cli" not in joined:
                continue
            # 找到 aramhelper.cli 后面的子命令
            role = ""
            for i, tok in enumerate(cmd):
                if tok.lower() == "aramhelper.cli" and i + 1 < len(cmd):
                    role = cmd[i + 1].lower()
                    break
            if role not in ("auto", "app"):
                continue
            raw.append({"pid": p.pid, "ppid": p.info.get("ppid"), "role": role, "cmdline": joined})
        except Exception:
            continue
    # venv 的 python.exe 会再拉起基础解释器的子进程（同一条命令行），只保留真正干活的那个
    pids = {r["pid"] for r in raw}
    for r in raw:
        if r.get("ppid") not in pids:
            out.append({"pid": r["pid"], "role": r["role"], "cmdline": r["cmdline"]})
    return out


def stop_all() -> list[dict]:
    """停掉所有助手进程（守护 + 浮窗）。返回被终止的进程列表。"""
    killed: list[dict] = []
    for info in find_helper_processes():
        try:
            import psutil
            p = psutil.Process(info["pid"])
            p.terminate()
            try:
                p.wait(timeout=3)
            except Exception:
                p.kill()
            killed.append(info)
        except Exception:
            continue
    return killed


def cleanup_old_log(days: int = 14) -> None:
    """可选维护：清掉过久的 auto.log 轮转文件（目前只保留单个文件，不实现）。"""
    return None
