# -*- coding: utf-8 -*-
"""v1.4.2 回归测试：
1) 更新后重启不再弹「Failed to load Python DLL」——run_installer / 安装脚本清掉 PyInstaller 的
   `_PYI_*` / `_MEIPASS*` 环境变量，防止新 exe 复用旧进程已删除的 `_MEI...` 解压目录；
2) 升级后不再继续提示「发现新版本 v旧版（当前 v旧版）」——缓存 last_result 按当前真实版本重算，
   缓存写的 current 与当前版本不一致时重新联网核对；界面层也按 APP_VERSION 兜底重算；
3) 陈旧更新（目标版本不新于当前）点「立即更新」会被拦截并触发重新检查，不重复下载覆盖。
"""
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from aramhelper import __version__ as APP_VERSION
from aramhelper import home as home_mod
from aramhelper import updater
from aramhelper.home import HomeWindow, SettingsPage


def _manifest(version="1.4.0", *, min_version=None):
    return {
        "version": version,
        "url": f"https://github.com/Ypchng/hextech-master/releases/download/v{version}/HextechMaster.exe",
        "sha256": "a" * 64,
        "notes": "",
        "published_at": "2026-12-17T17:27:15Z",
        "min_version": min_version,
        "size": 1024,
        "html_url": f"https://github.com/Ypchng/hextech-master/releases/tag/v{version}",
    }


# ---------------------------------------------------------------- 缓存按版本重算
def test_cached_result_rescored_after_upgrade(monkeypatch, tmp_path):
    state_file = tmp_path / "update_state.json"
    monkeypatch.setattr(updater, "STATE_FILE", state_file)
    calls: list[int] = []
    current_remote = {"version": "1.4.0"}

    def fake_fetch():
        calls.append(1)
        return updater._normalize_manifest(_manifest(current_remote["version"]))

    monkeypatch.setattr(updater, "fetch_manifest", fake_fetch)

    # 旧版本 1.3.0 检查：发现 1.4.0
    r1 = updater.check_for_update(current="1.3.0", now=1000.0)
    assert r1["ok"] and r1["available"] and r1["current"] == "1.3.0" and r1["latest"] == "1.4.0"
    assert r1["cached"] is False and len(calls) == 1

    # 同为 1.3.0、24h 内 → 命中缓存
    r2 = updater.check_for_update(current="1.3.0", now=1000.0 + 3600.0)
    assert r2["cached"] is True and r2["available"] is True and len(calls) == 1

    # 升级到 1.4.0 后重启：缓存写的是 current=1.3.0 → 不信任缓存，重新联网核对
    r3 = updater.check_for_update(current="1.4.0", now=1000.0 + 3700.0)
    assert len(calls) == 2 and r3["cached"] is False
    assert r3["current"] == "1.4.0" and r3["latest"] == "1.4.0"
    assert r3["available"] is False
    st = updater.load_state()
    assert st["last_result"]["current"] == "1.4.0"
    assert st["last_result"]["available"] is False

    # 之后同一版本 24h 内直接复用重算后的缓存（已是 1.4.0，不再提示 1.4.0 更新）
    r4 = updater.check_for_update(current="1.4.0", now=1000.0 + 3800.0)
    assert len(calls) == 2 and r4["cached"] is True and r4["available"] is False

    # 远端出了更新的 1.4.2 → 1.4.0 能发现
    current_remote["version"] = "1.4.2"
    r5 = updater.check_for_update(current="1.4.0", now=1000.0 + 30 * 3600.0)
    assert r5["available"] is True and r5["latest"] == "1.4.2" and r5["current"] == "1.4.0"


def test_rescore_ignored_and_forced():
    man = _manifest("2.0.0", min_version="2.0.0")
    base = {"ok": True, "latest": "v2.0.0", "manifest": man, "available": True, "current": "1.0.0"}
    # 已装到 2.0.0：不再是待更新
    out = updater._rescore(base, "2.0.0", {})
    assert out["available"] is False and out["forced"] is False and out["ignored"] is False
    assert out["current"] == "2.0.0" and out["latest"] == "2.0.0"
    # 1.0.0 + min_version 强制：即使忽略过也 forced
    out = updater._rescore(base, "1.0.0", {"ignored_version": "2.0.0"})
    assert out["available"] is True and out["forced"] is True and out["ignored"] is False
    # 普通版本被忽略
    man2 = _manifest("2.0.0")
    out = updater._rescore({**base, "manifest": man2}, "1.0.0", {"ignored_version": "2.0.0"})
    assert out["available"] is True and out["forced"] is False and out["ignored"] is True
    # 失败结果保持不可用
    out = updater._rescore({"ok": False, "error": "x", "latest": "", "manifest": None}, "1.0.0", {})
    assert out["available"] is False


# ---------------------------------------------------------------- 更新器启动环境
def test_clean_child_env_strips_pyinstaller_vars():
    env = {
        "PATH": "C:/Windows",
        "_PYI_APPLICATION_HOME_DIR": "C:/Users/x/AppData/Local/Temp/_MEI000043002",
        "_PYI_PARENT_PROCESS_LEVEL": "1",
        "_PYI_ARCHIVE_FILE": "C:/x/海克斯大乱斗助手.exe",
        "_MEIPASS2": "C:/Users/x/AppData/Local/Temp/_MEI000043002",
        "_MEIPASS": "C:/Users/x/AppData/Local/Temp/_MEI000043002",
        "_pyi_lower": "x",
        "ARAM_KEEP": "1",
    }
    out = updater._clean_child_env(env)
    assert out == {"PATH": "C:/Windows", "ARAM_KEEP": "1"}
    # 不修改传入的 env
    assert "_PYI_APPLICATION_HOME_DIR" in env


def test_run_installer_cleans_env_for_powershell(monkeypatch, tmp_path):
    monkeypatch.setenv("_PYI_APPLICATION_HOME_DIR", "C:/Temp/_MEI000043002")
    monkeypatch.setenv("_PYI_PARENT_PROCESS_LEVEL", "1")
    monkeypatch.setenv("_PYI_ARCHIVE_FILE", "C:/x/HextechMaster.exe")
    monkeypatch.setenv("_MEIPASS2", "C:/Temp/_MEI000043002")
    monkeypatch.setenv("ARAM_KEEP_ME", "yes")
    captured = {}

    class _FakePopen:
        def __init__(self, args, **kwargs):
            captured["args"] = args
            captured["kwargs"] = kwargs

    monkeypatch.setattr(updater.subprocess, "Popen", _FakePopen)
    script = tmp_path / "apply_update_1.ps1"
    script.write_text("x", encoding="utf-8")
    updater.run_installer(script)
    assert captured["args"][0] == "powershell" and str(script) in captured["args"]
    env = captured["kwargs"]["env"]
    for bad in ("_PYI_APPLICATION_HOME_DIR", "_PYI_PARENT_PROCESS_LEVEL", "_PYI_ARCHIVE_FILE", "_MEIPASS2"):
        assert bad not in env
    assert env.get("ARAM_KEEP_ME") == "yes"


def test_installer_script_strips_pyi_env_before_launch():
    text = updater.build_installer_script("C:/new.exe", "C:/old.exe", 4321)
    assert "_PYI_" in text and "_MEIPASS" in text
    assert "Remove-Item -LiteralPath ('Env:' + $_.Name)" in text
    assert text.index("Remove-Item -LiteralPath ('Env:' + $_.Name)") < text.index("Start-Process -FilePath $dst")
    assert "Copy-Item -LiteralPath $src -Destination $dst -Force" in text
    assert "Get-Process -Id $pidToWait" in text


# ---------------------------------------------------------------- 界面兜底
class _Log:
    def __init__(self):
        self.texts: list[str] = []

    def setText(self, t):
        self.texts.append(str(t))


class _Btn:
    def __init__(self):
        self.enabled = None

    def setEnabled(self, v):
        self.enabled = bool(v)


class _PageHome:
    def __init__(self):
        self.hidden = 0
        self.shown: list[dict] = []

    def hide_update(self):
        self.hidden += 1

    def show_update(self, res):
        self.shown.append(res)


def _fake_home():
    return SimpleNamespace(
        _update_checking=True,
        _update_downloading=False,
        _update_result=None,
        _tray=None,
        page_home=_PageHome(),
        page_settings=SimpleNamespace(btn_check_update=_Btn(), ver_log=_Log()),
        checked_auto=[],
    )


def _checked(res, manual=False):
    fake = _fake_home()
    HomeWindow._on_update_checked(fake, res, manual)
    return fake


def test_ui_hides_stale_update_when_already_on_that_version():
    res = {
        "ok": True, "current": "1.3.0", "latest": APP_VERSION, "available": True,
        "forced": False, "ignored": False,
        "manifest": _manifest(APP_VERSION), "checked_at": time.time(),
    }
    fake = _checked(res)
    assert fake.page_home.hidden == 1 and fake.page_home.shown == []
    assert fake._update_result["available"] is False
    assert fake._update_result["current"] == APP_VERSION
    assert fake.page_settings.ver_log.texts
    assert f"已是最新版本 v{APP_VERSION}" in fake.page_settings.ver_log.texts[-1]


def test_ui_still_shows_genuinely_newer_version():
    res = {
        "ok": True, "current": "1.3.0", "latest": "99.0.0", "available": True,
        "forced": False, "ignored": False,
        "manifest": _manifest("99.0.0"), "checked_at": time.time(),
    }
    fake = _checked(res)
    assert fake.page_home.hidden == 0 and len(fake.page_home.shown) == 1
    assert fake.page_home.shown[0]["latest"] == "99.0.0"
    assert "发现新版本 v99.0.0" in fake.page_settings.ver_log.texts[-1]


def test_update_now_blocks_stale_target_and_rechecks():
    fake = _fake_home()
    recheck = []
    fake._update_result = {
        "ok": True, "current": "1.3.0", "latest": APP_VERSION, "available": True,
        "manifest": _manifest(APP_VERSION), "checked_at": time.time(),
    }
    fake.start_update_check = lambda manual=False: recheck.append(bool(manual))
    HomeWindow.update_now(fake)
    assert recheck == [True]
    assert fake._update_downloading is False
    assert fake._update_result is None
    assert fake.page_home.hidden == 1


def test_refresh_version_info_recomputes_with_current_version(monkeypatch):
    monkeypatch.setattr(updater, "load_state", lambda path=None: {
        "last_check": time.time(),
        "last_result": {"available": True, "latest": APP_VERSION, "current": "1.3.0"},
    })
    fake = SimpleNamespace(ver_info=_Log(), ver_log=_Log())
    SettingsPage._refresh_version_info(fake)
    assert "已是最新" in fake.ver_log.texts[-1]

    monkeypatch.setattr(updater, "load_state", lambda path=None: {
        "last_check": time.time(),
        "last_result": {"available": True, "latest": "99.0.0", "current": APP_VERSION},
    })
    fake2 = SimpleNamespace(ver_info=_Log(), ver_log=_Log())
    SettingsPage._refresh_version_info(fake2)
    assert "发现新版本 v99.0.0" in fake2.ver_log.texts[-1]
