"""桌面图标 / 托盘 / 随游戏启停守护 的测试。"""
from __future__ import annotations

import os
import shutil
import threading
import time

import pytest
from pathlib import Path

from aramhelper import auto as auto_mod
from aramhelper import shortcut, winapi
from aramhelper.paths import ROOT


class FakeProc:
    def __init__(self, rc=None):
        self.rc = rc
        self.terminated = False
        self.killed = False

    def poll(self):
        return self.rc

    def terminate(self):
        self.terminated = True
        self.rc = 0

    def kill(self):
        self.killed = True
        self.rc = 0


def _wait(pred, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.01)
    return pred()


def test_icon_assets_exist():
    ico = ROOT / "assets" / "aramhelper.ico"
    png = ROOT / "assets" / "aramhelper.png"
    assert ico.exists() and ico.stat().st_size > 10_000
    assert png.exists()
    from PIL import Image
    img = Image.open(ico)
    assert img.format == "ICO" and img.size == (256, 256)
    sizes = img.info.get("sizes") or set()
    assert {(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)} <= set(sizes)
    # PNG 预览是 1024 带透明通道
    preview = Image.open(png)
    assert preview.size == (1024, 1024) and preview.mode == "RGBA"


def test_single_instance_mutex():
    name = rf"Local\AramHelperTest_{os.getpid()}"
    assert winapi.acquire_mutex(name) is True
    assert winapi.acquire_mutex(name) is True      # 本进程已持有，直接复用
    # 另起一个模块级状态模拟“别的进程”已创建同名互斥量：直接调 Win32 检查
    import ctypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    ctypes.set_last_error(0)
    h = k32.CreateMutexW(None, False, name)
    assert ctypes.get_last_error() == 183
    k32.CloseHandle(ctypes.c_void_p(h))
    assert winapi.acquire_mutex(r"Local\AramHelperTest_other") is True


def test_auto_waits_for_game_and_cleans_up():
    state = {"running": False}
    spawned: list[FakeProc] = []

    def spawn_fn():
        p = FakeProc()
        spawned.append(p)
        return p

    stop = threading.Event()
    rc: dict = {}
    t = threading.Thread(target=lambda: rc.setdefault("rc", auto_mod.run_auto(
        {}, once=True, poll=0.02,
        running_fn=lambda: state["running"], spawn_fn=spawn_fn,
        stop_evt=stop, use_mutex=False)), daemon=True)
    t.start()
    # 游戏未启动时不该拉起助手
    time.sleep(0.08)
    assert spawned == []
    state["running"] = True
    assert _wait(lambda: len(spawned) == 1)
    assert spawned[0].terminated is False
    # 游戏退出 → 守护收尾并关闭助手；--once 下守护退出
    state["running"] = False
    t.join(3.0)
    assert not t.is_alive()
    assert rc["rc"] == 0
    assert spawned[0].terminated is True
    assert len(spawned) == 1


def test_auto_does_not_respawn_after_user_quit():
    state = {"running": True}
    spawned: list[FakeProc] = []

    def spawn_fn():
        p = FakeProc()
        spawned.append(p)
        return p

    stop = threading.Event()
    t = threading.Thread(target=lambda: auto_mod.run_auto(
        {}, once=True, poll=0.02,
        running_fn=lambda: state["running"], spawn_fn=spawn_fn,
        stop_evt=stop, use_mutex=False), daemon=True)
    t.start()
    assert _wait(lambda: len(spawned) == 1)
    # 模拟用户从托盘退出助手（子进程自行结束），但游戏还开着
    spawned[0].rc = 0
    time.sleep(0.15)
    assert len(spawned) == 1
    assert spawned[0].terminated is False
    # 游戏退出后守护才结束
    state["running"] = False
    t.join(3.0)
    assert not t.is_alive()


def test_shortcut_folders_resolve():
    if os.name != "nt" or shutil.which("powershell") is None:
        pytest.skip("需要 Windows PowerShell")
    assert shortcut.desktop_dir() is not None
    assert shortcut.startup_dir() is not None
    assert shortcut.pythonw_executable().lower().endswith("pythonw.exe")


def _read_lnk(lnk) -> str:
    # WScript.Shell 在非中文系统区域打不开中文路径的 .lnk，先复制成 ASCII 文件名再读
    ascii_lnk = Path(lnk).with_name("shortcut_for_read.lnk")
    shutil.copyfile(lnk, ascii_lnk)
    script = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:AH_LNK);"
              "Write-Output ($s.TargetPath + '|' + $s.Arguments + '|' + $s.WorkingDirectory + '|' + $s.IconLocation)")
    rc, out = shortcut._run_ps(script, {"AH_LNK": str(ascii_lnk)})
    assert rc == 0, out
    return out


def test_create_shortcut_file(tmp_path):
    if os.name != "nt" or shutil.which("powershell") is None:
        pytest.skip("需要 Windows PowerShell")
    lnk = tmp_path / "海克斯 助手.lnk"
    ok, msg = shortcut.create_shortcut(lnk, "-m aramhelper.cli app")
    assert ok, msg
    assert lnk.exists()
    fields = _read_lnk(lnk).splitlines()[0].split("|")
    assert fields[0].lower().endswith("pythonw.exe")
    assert fields[1] == "-m aramhelper.cli app"
    assert fields[2] == str(ROOT)
    assert "aramhelper.ico" in fields[3]


def test_find_helper_processes_returns_list():
    procs = auto_mod.find_helper_processes()
    assert isinstance(procs, list)
    for p in procs:
        assert p["role"] in ("auto", "app")
        assert isinstance(p["pid"], int)
