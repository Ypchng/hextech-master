"""自动更新（GitHub Releases）测试：版本比较 / 多源清单 / 节流与忽略 / 下载校验 / 自替换脚本 / 界面接入。"""
from __future__ import annotations

import copy
import hashlib
import json
import threading
import time

import pytest
import requests

from aramhelper import updater

APP_VERSION = updater.current_version()


def _manifest(**kw) -> dict:
    base = {
        "version": "1.1.0",
        "url": f"https://github.com/{updater.REPO}/releases/download/v1.1.0/{updater.ASSET_NAME}",
        "sha256": "a" * 64,
        "notes": "新增内容",
        "published_at": "2026-12-20T00:00:00Z",
        "min_version": None,
        "size": 75_000_000,
        "html_url": f"{updater.RELEASES_URL}/tag/v1.1.0",
    }
    base.update(kw)
    return base


def _result(manifest: dict | None = None, **kw) -> dict:
    man = updater._normalize_manifest(manifest or _manifest())
    base = {
        "ok": True, "error": "", "current": APP_VERSION, "latest": man["version"],
        "available": True, "forced": False, "ignored": False, "manifest": man,
        "checked_at": 1_700_000_000.0, "cached": False,
    }
    base.update(kw)
    return base


# ---------------------------------------------------------------- 版本比较
def test_parse_version_and_compare():
    assert updater.parse_version("v1.2.3") == (1, 2, 3)
    assert updater.parse_version(" 1.10.0 ") == (1, 10, 0)
    assert updater.parse_version("1.1.0-beta") is None
    assert updater.parse_version("1.1.0+build5") is None
    assert updater.parse_version("abc") is None
    assert updater.parse_version(None) is None
    assert updater.is_newer("1.1.0", "1.0.0") is True
    assert updater.is_newer("v1.10.0", "1.9.9") is True     # 数值比较而非字符串
    assert updater.is_newer("1.0.0", "1.0.0") is False
    assert updater.is_newer("1.0", "1.0.0") is False
    assert updater.is_newer("1.0.0", "1.0.1") is False
    assert updater.is_newer("1.1.0-beta", "1.0.0") is False


def test_normalize_manifest_rules():
    m = updater._normalize_manifest(_manifest(version="v1.2.0", notes=["第一条", "第二条"],
                                              size="1234", min_version="v1.1.0"))
    assert m["version"] == "1.2.0" and m["min_version"] == "1.1.0"
    assert m["notes"] == "第一条\n第二条" and m["size"] == 1234
    # 非 https / 非可信域名 / 非法版本 / 非法 sha → 拒绝
    for bad in (
        _manifest(url="http://github.com/x/y.exe"),
        _manifest(url="https://evil.example.com/y.exe"),
        _manifest(version="not-a-version"),
        _manifest(sha256="abc123"),
    ):
        with pytest.raises(updater.UpdateError):
            updater._normalize_manifest(bad)
    m2 = updater._normalize_manifest(_manifest(html_url="https://evil.example.com/x"))
    assert m2["html_url"] == updater.RELEASES_URL


# ---------------------------------------------------------------- 清单拉取
def test_fetch_manifest_falls_back_across_mirrors(monkeypatch):
    seen: list[str] = []

    def fake_get(url, timeout=None):
        seen.append(url)
        if len(seen) == 1:
            raise requests.Timeout("jsdelivr blocked")
        if url == updater.MANIFEST_URLS[1]:
            return _manifest(version="1.2.0")
        raise AssertionError("second mirror should succeed")

    monkeypatch.setattr(updater, "_http_get_json", fake_get)
    m = updater.fetch_manifest()
    assert m["version"] == "1.2.0"
    assert seen == list(updater.MANIFEST_URLS[:2])


def test_fetch_manifest_api_fallback(monkeypatch):
    api_url = updater.API_LATEST
    asset_url = f"https://github.com/{updater.REPO}/releases/download/v1.3.0/update.json"

    def fake_get(url, timeout=None):
        if url in updater.MANIFEST_URLS:
            raise requests.ConnectionError("mirror down")
        if url == api_url:
            return {
                "tag_name": "v1.3.0",
                "assets": [
                    {"name": "HextechMaster.exe",
                     "browser_download_url": f"https://github.com/{updater.REPO}/releases/download/v1.3.0/HextechMaster.exe",
                     "size": 100},
                    {"name": "update.json", "browser_download_url": asset_url},
                ],
            }
        if url == asset_url:
            return _manifest(version="1.3.0")
        raise AssertionError(url)

    monkeypatch.setattr(updater, "_http_get_json", fake_get)
    assert updater.fetch_manifest()["version"] == "1.3.0"

    # API 没有 update.json 附件时，用 tag + exe 附件兜底（sha256 留空 → 只能打开页面手动下）
    def fake_get2(url, timeout=None):
        if url in updater.MANIFEST_URLS or url == asset_url:
            raise requests.ConnectionError("down")
        if url == api_url:
            return {"tag_name": "v1.4.0", "body": "修复", "published_at": "2026-12-21T00:00:00Z",
                    "html_url": f"{updater.RELEASES_URL}/tag/v1.4.0",
                    "assets": [{"name": "HextechMaster.exe",
                                "browser_download_url": f"https://github.com/{updater.REPO}/releases/download/v1.4.0/HextechMaster.exe",
                                "size": 10}]}
        raise AssertionError(url)

    monkeypatch.setattr(updater, "_http_get_json", fake_get2)
    m2 = updater.fetch_manifest()
    assert m2["version"] == "1.4.0" and m2["sha256"] == "" and m2["notes"] == "修复"

    monkeypatch.setattr(updater, "_http_get_json", lambda url, timeout=None: (_ for _ in ()).throw(requests.ConnectionError("x")))
    with pytest.raises(updater.UpdateError) as ei:
        updater.fetch_manifest()
    assert "无法获取更新信息" in str(ei.value)


def test_http_fetch_uses_system_proxy_with_direct_fallback(monkeypatch):
    calls: list = []

    class _Resp:
        def __init__(self, data):
            self._data = data

        def raise_for_status(self):
            return None

        def json(self):
            return self._data

    sys_px = {"http": "http://127.0.0.1:7897", "https": "http://127.0.0.1:7897"}
    monkeypatch.setattr(updater, "_proxies", lambda: dict(sys_px))

    # 系统代理连不通（代理软件没开）→ 回退直连再试一次
    def fake_get(url, timeout=None, headers=None, proxies=None):
        calls.append(proxies)
        if proxies:
            raise requests.ConnectionError("proxy down")
        return _Resp({"version": "1.2.1", "url": "https://github.com/x/y.exe"})

    monkeypatch.setattr(updater.requests, "get", fake_get)
    assert updater._http_get_json(updater.MANIFEST_URLS[0])["version"] == "1.2.1"
    assert calls == [sys_px, None]

    # 系统代理可用时一次成功，不直连
    calls.clear()

    def fake_get_ok(url, timeout=None, headers=None, proxies=None):
        calls.append(proxies)
        return _Resp({"version": "1.2.1", "url": "https://github.com/x/y.exe"})

    monkeypatch.setattr(updater.requests, "get", fake_get_ok)
    assert updater._http_get_json(updater.MANIFEST_URLS[0])["version"] == "1.2.1"
    assert calls == [sys_px]


def test_proxies_reads_system_settings(monkeypatch):
    import urllib.request

    monkeypatch.setattr(urllib.request, "getproxies",
                        lambda: {"http": "http://127.0.0.1:7897", "https": "http://127.0.0.1:7897",
                                 "ftp": "http://127.0.0.1:7897", "no": ""})
    assert updater._proxies() == {"http": "http://127.0.0.1:7897", "https": "http://127.0.0.1:7897"}

    monkeypatch.setattr(urllib.request, "getproxies", lambda: {})
    assert updater._proxies() == {}

    def boom():
        raise OSError("registry unavailable")

    monkeypatch.setattr(urllib.request, "getproxies", boom)
    assert updater._proxies() == {}


# ---------------------------------------------------------------- 节流 / 忽略 / 强制
def test_check_update_throttle_ignore_and_force(monkeypatch, tmp_path):
    state_file = tmp_path / "update_state.json"
    monkeypatch.setattr(updater, "STATE_FILE", state_file)
    calls: list[int] = []
    manifests = [_manifest(version="1.1.0")]

    def fake_fetch():
        calls.append(1)
        return updater._normalize_manifest(manifests[0])

    monkeypatch.setattr(updater, "fetch_manifest", fake_fetch)

    r1 = updater.check_for_update(current="1.0.0", now=1000.0)
    assert r1["ok"] and r1["available"] and not r1["forced"] and not r1["cached"]
    assert r1["latest"] == "1.1.0"
    # 24h 内再次检查 → 缓存，不再联网
    r2 = updater.check_for_update(current="1.0.0", now=1000.0 + 3600.0)
    assert r2["cached"] is True and len(calls) == 1
    # 超过 24h → 重新联网
    r3 = updater.check_for_update(current="1.0.0", now=1000.0 + 25 * 3600.0)
    assert r3["cached"] is False and len(calls) == 2
    # force=True 无视节流
    r4 = updater.check_for_update(force=True, current="1.0.0", now=1000.0 + 26 * 3600.0)
    assert len(calls) == 3 and r4["available"]

    # 忽略 1.1.0 后：该版本不再提示，但下次出新版仍提示
    updater.ignore_version("v1.1.0")
    r5 = updater.check_for_update(force=True, current="1.0.0", now=1000.0 + 27 * 3600.0)
    assert r5["available"] and r5["ignored"] and updater.is_ignored(r5)
    manifests[0] = _manifest(version="1.2.0")
    r6 = updater.check_for_update(force=True, current="1.0.0", now=1000.0 + 28 * 3600.0)
    assert r6["latest"] == "1.2.0" and not r6["ignored"] and not updater.is_ignored(r6)

    # min_version 强制更新：用户忽略也无效
    updater.ignore_version("1.3.0")
    manifests[0] = _manifest(version="1.3.0", min_version="1.3.0")
    r7 = updater.check_for_update(force=True, current="1.0.0", now=1000.0 + 29 * 3600.0)
    assert r7["forced"] and r7["ignored"] is False and updater.is_ignored(r7) is False

    # 失败不写 last_check（下次立即重试），返回 ok=False
    def boom():
        raise updater.UpdateError("无法获取更新信息（github.com: Timeout）")

    monkeypatch.setattr(updater, "fetch_manifest", boom)
    r8 = updater.check_for_update(current="1.0.0", now=1000.0 + 60 * 3600.0)
    assert r8["ok"] is False and "无法获取更新信息" in r8["error"] and not r8["available"]
    st = json.loads(state_file.read_text(encoding="utf-8"))
    assert st["last_check"] < 1000.0 + 60 * 3600.0  # 仍是上一次成功时间
    assert st["last_attempt"] == 1000.0 + 60 * 3600.0


# ---------------------------------------------------------------- 下载与校验
class _FakeResp:
    def __init__(self, data: bytes):
        self._data = data
        self.headers = {"Content-Length": str(len(data))}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def raise_for_status(self):
        return None

    def iter_content(self, n=65536):
        for i in range(0, len(self._data), 8):
            yield self._data[i:i + 8]


def test_download_update_verifies_sha256(monkeypatch, tmp_path):
    data = b"MZ" + b"x" * 5000
    good_sha = hashlib.sha256(data).hexdigest()
    seen: list[tuple[str, bool]] = []

    def fake_get(url, stream=False, timeout=None, headers=None, proxies=None):
        seen.append((url, stream))
        return _FakeResp(data)

    monkeypatch.setattr(updater.requests, "get", fake_get)

    prog: list[tuple[int, int]] = []
    man = _manifest(version="1.1.0", sha256=good_sha)
    path = updater.download_update(man, dest_dir=tmp_path, progress=lambda d, t: prog.append((d, t)))
    assert path.exists() and path.name == "HextechMaster-1.1.0.exe"
    assert path.read_bytes() == data
    assert prog and prog[-1] == (len(data), len(data))
    assert seen and seen[0][1] is True

    # SHA256 不匹配 → 丢弃 .part 并报错
    dest2 = tmp_path / "bad"
    with pytest.raises(updater.UpdateError) as ei:
        updater.download_update(_manifest(sha256="b" * 64), dest_dir=dest2)
    assert "SHA256 校验失败" in str(ei.value)
    assert not any(dest2.glob("*"))

    # 清单缺 SHA256 → 拒绝下载（不发起请求）
    monkeypatch.setattr(updater.requests, "get",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("should not download")))
    with pytest.raises(updater.UpdateError) as ei2:
        updater.download_update(_manifest(sha256=""), dest_dir=dest2)
    assert "SHA256" in str(ei2.value)

    # 不可信域名 → 拒绝
    with pytest.raises(updater.UpdateError):
        updater.download_update(_manifest(url="https://evil.example.com/a.exe"), dest_dir=dest2)


# ---------------------------------------------------------------- 自替换脚本
def test_schedule_install_script_and_escape(tmp_path):
    new_exe = tmp_path / "new.exe"
    new_exe.write_bytes(b"MZnew")
    target = tmp_path / "海克斯 助手's.exe"
    script = updater.schedule_install(new_exe, target, pid=4321, script_dir=tmp_path / "scripts")
    assert script.exists() and script.name == "apply_update_4321.ps1"
    raw = script.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")  # UTF-8 BOM，让 Windows PowerShell 5.1 正确读中文路径
    text = raw.decode("utf-8-sig")
    assert "$pidToWait = 4321" in text
    assert "Get-Process -Id $pidToWait" in text       # 等旧进程退出
    assert "Copy-Item -LiteralPath $src -Destination $dst -Force" in text
    assert "Start-Process -FilePath $dst" in text
    assert "海克斯 助手''s.exe" in text                # 单引号转义，不会截断 PowerShell 字符串
    assert "Remove-Item -LiteralPath $MyInvocation.MyCommand.Path" in text

    # 开发模式（未冻结）且未传 target_exe → 明确报错，不静默替换源码
    with pytest.raises(updater.UpdateError) as ei:
        updater.schedule_install(new_exe, None, pid=1, script_dir=tmp_path / "scripts")
    assert "开发模式" in str(ei.value)


# ---------------------------------------------------------------- 界面接入
@pytest.fixture()
def win(store, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QApplication
    from aramhelper import home as home_mod
    from aramhelper import winapi
    from aramhelper.config import load_config

    app = QApplication.instance() or QApplication(["aram-helper-test-update"])
    app.setStyle("Fusion")
    monkeypatch.setattr(updater, "STATE_FILE", tmp_path / "update_state.json")
    monkeypatch.setattr(updater, "UPDATE_DIR", tmp_path / "updates")
    monkeypatch.setattr(winapi, "acquire_mutex", lambda name: True)
    cfg = copy.deepcopy(load_config())
    cfg.setdefault("home", {})["auto_start"] = False
    cfg.setdefault("update", {}).update({"enabled": True, "check_on_start": True, "interval_hours": 24})
    w = home_mod.HomeWindow(store, cfg)
    w.resize(1220, 780)
    yield w
    try:
        w.stop_assistant()
        w.close()
    except Exception:
        pass


def test_update_banner_ignore_and_settings(win):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    win.show()
    app.processEvents()
    res = _result(_manifest(version="1.1.0", notes="台风联动修复"))
    win._on_update_checked(res, False)
    app.processEvents()
    hp = win.page_home
    assert not hp.up_frame.isHidden()
    assert "发现新版本 v1.1.0" in hp.up_text.text() and f"当前 v{APP_VERSION}" in hp.up_text.text()
    # 设置页「关于与更新」
    assert f"v{APP_VERSION}" in win.page_settings.ver_info.text()
    assert f"github.com/{updater.REPO}" in win.page_settings.ver_info.text()
    assert "发现新版本 v1.1.0" in win.page_settings.ver_log.text()

    # 忽略此版本 → 横幅隐藏且写入状态；自动检查不再提示
    hp.btn_up_ignore.click()
    app.processEvents()
    assert hp.up_frame.isHidden()
    assert updater.load_state().get("ignored_version") == "1.1.0"
    win._on_update_checked(copy.deepcopy(res), False)
    assert hp.up_frame.isHidden()

    # 下一个版本 1.2.0 会重新提示
    res2 = _result(_manifest(version="1.2.0"))
    win._on_update_checked(res2, False)
    app.processEvents()
    assert not hp.up_frame.isHidden() and "v1.2.0" in hp.up_text.text()
    # 手动检查已忽略过的版本 → 清掉忽略标记并显示
    win._on_update_checked(copy.deepcopy(res), True)
    assert not hp.up_frame.isHidden()
    assert updater.load_state().get("ignored_version") != "1.1.0"

    # 强制更新不显示「忽略此版本」
    res3 = _result(_manifest(version="1.3.0", min_version="1.3.0"), forced=True, latest="1.3.0")
    win._on_update_checked(res3, False)
    assert "必须更新" in hp.up_text.text() and hp.btn_up_ignore.isHidden()


def test_update_check_runs_in_background(win, monkeypatch):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    calls: list[tuple[str, dict]] = []

    def fake_check(**kw):
        calls.append((threading.current_thread().name, kw))
        return {"ok": True, "error": "", "current": APP_VERSION, "latest": APP_VERSION,
                "available": False, "forced": False, "ignored": False, "manifest": None,
                "checked_at": time.time(), "cached": False}

    monkeypatch.setattr(updater, "check_for_update", fake_check)
    win.start_update_check(manual=False)
    t0 = time.time()
    while win._update_checking and time.time() - t0 < 3.0:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    assert calls and calls[0][0] == "update-check"
    assert calls[0][1].get("force") is False and calls[0][1].get("interval_hours") == 24.0
    assert f"已是最新版本 v{APP_VERSION}" in win.page_settings.ver_log.text()


def test_update_now_downloads_and_respects_no(win, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QApplication, QMessageBox
    from aramhelper import home as home_mod
    app = QApplication.instance()
    monkeypatch.setattr(updater, "download_update",
                        lambda man, progress=None: (progress and progress(50, 100), tmp_path / "new.exe")[1])
    called: list[str] = []
    monkeypatch.setattr(updater, "schedule_install", lambda *a, **k: called.append("schedule") or (_ for _ in ()).throw(AssertionError("不应执行替换")))
    monkeypatch.setattr(home_mod.QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.No)
    win._on_update_checked(_result(_manifest(version="1.1.0")), False)
    win.update_now()
    t0 = time.time()
    while win._update_downloading and time.time() - t0 < 3.0:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    assert not win._update_downloading and called == []
    assert not win.page_home.up_frame.isHidden()          # 选「否」后横幅恢复，可再次更新
    assert win.page_home.btn_up_now.isEnabled()
