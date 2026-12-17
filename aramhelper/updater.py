"""开源版自动更新（GitHub Releases）。

- 更新清单 `update.json` 由 Release 工作流生成：放到 Release 附件 + 仓库 main 分支
- 多源探测（任一成功即可）：
    1. https://github.com/<repo>/releases/latest/download/update.json
    2. https://cdn.jsdelivr.net/gh/<repo>@main/update.json
    3. https://raw.githubusercontent.com/<repo>/main/update.json
    4. GitHub API /releases/latest（读取 update.json 附件，或仅拼出下载地址）
- 检查节流（默认 24h，失败不节流）、忽略版本、强制更新（min_version）
- 下载必须 https + 可信域名 + SHA256 校验；下载后在退出时用 PowerShell 脚本自替换并重启
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

import requests

from . import __version__
from .paths import APP_HOME

REPO = "Ypchng/hextech-master"
RELEASES_URL = f"https://github.com/{REPO}/releases"
REPO_URL = f"https://github.com/{REPO}"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
MANIFEST_URLS = (
    f"https://github.com/{REPO}/releases/latest/download/update.json",
    f"https://cdn.jsdelivr.net/gh/{REPO}@main/update.json",
    f"https://raw.githubusercontent.com/{REPO}/main/update.json",
)
ALLOWED_HOSTS = frozenset({
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
    "raw.githubusercontent.com",
    "cdn.jsdelivr.net",
})
ASSET_NAME = "HextechMaster.exe"
DEFAULT_INTERVAL_HOURS = 24.0
STATE_FILE = APP_HOME / "update_state.json"
UPDATE_DIR = APP_HOME / "updates"
_TIMEOUT = (2.5, 5.5)      # (连接, 读取) 秒；启动时后台线程检查，不能拖慢界面
_UA = f"HextechMaster/{__version__} (+{REPO_URL})"


class UpdateError(RuntimeError):
    """更新流程中的可读错误（展示给用户）。"""


# ------------------------------------------------------------------ version
def parse_version(raw) -> tuple[int, ...] | None:
    """解析 `1.2.3` / `v1.2.3`；预发布（含 - / +）返回 None（正式渠道不推预发布）。"""
    if not isinstance(raw, str):
        return None
    s = raw.strip()
    if s[:1] in ("v", "V"):
        s = s[1:]
    if not s or "-" in s or "+" in s:
        return None
    parts = s.split(".")
    if any((not p.isdigit()) for p in parts):
        return None
    return tuple(int(p) for p in parts)


def is_newer(remote, current) -> bool:
    """remote 版本是否比 current 新（缺位补 0 比较）。任一不可解析返回 False。"""
    a = parse_version(remote)
    b = parse_version(current)
    if a is None or b is None:
        return False
    n = max(len(a), len(b))
    return a + (0,) * (n - len(a)) > b + (0,) * (n - len(b))


def current_version() -> str:
    return str(__version__)


def _valid_https(url) -> bool:
    try:
        u = urlparse(str(url or "").strip())
    except Exception:
        return False
    return u.scheme == "https" and (u.hostname or "").lower() in ALLOWED_HOSTS


def _normalize_manifest(data) -> dict:
    if not isinstance(data, dict):
        raise UpdateError("更新清单格式错误")
    version = str(data.get("version") or "").strip().lstrip("vV")
    if parse_version(version) is None:
        raise UpdateError(f"更新清单版本号无效：{version!r}")
    url = str(data.get("url") or "").strip()
    if not _valid_https(url):
        raise UpdateError("更新清单下载地址不受信任")
    sha = str(data.get("sha256") or "").strip().lower()
    if sha and (len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha)):
        raise UpdateError("更新清单 SHA256 格式无效")
    min_v = str(data.get("min_version") or "").strip().lstrip("vV") or None
    if min_v is not None and parse_version(min_v) is None:
        min_v = None
    notes = data.get("notes")
    if isinstance(notes, list):
        notes = "\n".join(str(x) for x in notes)
    html = str(data.get("html_url") or RELEASES_URL).strip()
    if not _valid_https(html):
        html = RELEASES_URL
    try:
        size = int(data.get("size") or 0)
    except Exception:
        size = 0
    return {
        "version": version,
        "url": url,
        "sha256": sha,
        "notes": str(notes or "").strip(),
        "published_at": str(data.get("published_at") or "").strip(),
        "min_version": min_v,
        "size": max(0, size),
        "html_url": html,
    }


# ------------------------------------------------------------------ fetch
def _proxies() -> dict:
    """系统代理：优先环境变量（HTTP(S)_PROXY），Windows 下回退读系统代理设置。

    requests 默认只认环境变量；打包后的 exe 从桌面启动通常没有代理环境变量，
    会直连 GitHub / CDN（常被重置），表现为「检查更新失败：四个源全部 error」。
    """
    try:
        import urllib.request
        raw = urllib.request.getproxies()
    except Exception:
        return {}
    if not isinstance(raw, dict):
        return {}
    return {k: str(v) for k, v in raw.items() if k in ("http", "https") and v}


def _http_get_json(url: str, timeout=_TIMEOUT):
    headers = {"Accept": "application/json", "User-Agent": _UA}
    proxies = _proxies()
    if proxies:
        try:
            r = requests.get(url, timeout=timeout, headers=headers, proxies=proxies)
            r.raise_for_status()
            return r.json()
        except Exception:
            pass  # 系统代理不可用（如代理软件没开）时回退直连再试一次
    r = requests.get(url, timeout=timeout, headers=headers)
    r.raise_for_status()
    return r.json()


def fetch_manifest(timeout=_TIMEOUT) -> dict:
    """按镜像顺序拉取更新清单，全部失败抛 UpdateError（错误里只带域名和异常类型，不刷屏）。"""
    errs: list[str] = []
    for url in MANIFEST_URLS:
        try:
            return _normalize_manifest(_http_get_json(url, timeout))
        except Exception as exc:
            errs.append(f"{urlparse(url).hostname}: {type(exc).__name__}")
    try:
        rel = _http_get_json(API_LATEST, timeout)
        assets = rel.get("assets") if isinstance(rel, dict) else None
        if isinstance(assets, list):
            for asset in assets:
                if (isinstance(asset, dict)
                        and str(asset.get("name") or "").lower() == "update.json"
                        and _valid_https(asset.get("browser_download_url"))):
                    return _normalize_manifest(_http_get_json(asset["browser_download_url"], timeout))
            exe = next((a for a in assets
                        if isinstance(a, dict) and _valid_https(a.get("browser_download_url"))
                        and str(a.get("name") or "").lower().endswith(".exe")), None)
            if isinstance(rel, dict) and exe is not None and parse_version(str(rel.get("tag_name") or "")):
                return _normalize_manifest({
                    "version": rel.get("tag_name"),
                    "url": exe.get("browser_download_url"),
                    "sha256": "",
                    "notes": rel.get("body") or "",
                    "published_at": rel.get("published_at") or "",
                    "html_url": rel.get("html_url") or RELEASES_URL,
                    "size": exe.get("size") or 0,
                })
        errs.append("api.github.com: 未找到可用附件")
    except Exception as exc:
        errs.append(f"api.github.com: {type(exc).__name__}")
    raise UpdateError("无法获取更新信息（" + "；".join(errs[:4]) + "）")


# ------------------------------------------------------------------ state
def load_state(path=None) -> dict:
    p = Path(path) if path is not None else STATE_FILE
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_state(state: dict, path=None) -> None:
    p = Path(path) if path is not None else STATE_FILE
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception:
        pass


def ignore_version(version: str, path=None) -> dict:
    st = load_state(path)
    st["ignored_version"] = str(version or "").strip().lstrip("vV")
    save_state(st, path)
    return st


def is_ignored(result: dict | None, state: dict | None = None) -> bool:
    """该版本是否被用户忽略（min_version 强制更新时忽略无效）。"""
    if not isinstance(result, dict) or not result.get("available"):
        return False
    if result.get("forced"):
        return False
    st = load_state() if state is None else state
    return str(st.get("ignored_version") or "") == str(result.get("latest") or "")


def _is_forced(manifest: dict, current: str) -> bool:
    mv = manifest.get("min_version")
    return bool(mv) and is_newer(mv, current)


def _rescore(res: dict, cur: str, state: dict | None = None) -> dict:
    """按「当前实际版本 cur」重算更新结果的 available / forced / ignored / current。

    缓存 last_result 是升级前旧版本（如 current=1.3.0）写的；直接沿用会让
    已经装好的新 exe 继续提示「发现新版本 v1.4.0（当前 v1.3.0）」。所有返回给
    界面的结果都应经过这里，按真实当前版本重新判定。
    """
    out = dict(res or {})
    man = out.get("manifest") if isinstance(out.get("manifest"), dict) else {}
    latest = str(out.get("latest") or man.get("version") or "").strip().lstrip("vV")
    out["latest"] = latest
    out["current"] = cur
    avail = bool(out.get("ok", True)) and bool(latest) and is_newer(latest, cur)
    out["available"] = avail
    out["forced"] = bool(avail and _is_forced(man, cur))
    st = load_state() if state is None else state
    out["ignored"] = bool(avail and not out["forced"]
                          and str(st.get("ignored_version") or "") == latest)
    return out


def check_for_update(*, force: bool = False, current: str | None = None,
                     interval_hours: float = DEFAULT_INTERVAL_HOURS,
                     now: float | None = None) -> dict:
    """检查更新。返回统一结果：
    {ok, current, latest, available, forced, ignored, manifest, checked_at, cached, error}
    - 非 force 且距上次成功检查不足 interval_hours 且缓存是当前版本写的 → 返回缓存结果（不联网）
    - 缓存里记录的 current 与当前版本不一致（升级/换包后）→ 不信任缓存，重新联网核对
    - 检查失败不更新 last_check（下次启动/手动可立即重试），只更新 last_attempt
    """
    cur = current or current_version()
    now_t = float(time.time() if now is None else now)
    st = load_state()
    last = float(st.get("last_check") or 0)
    cached = st.get("last_result") if isinstance(st.get("last_result"), dict) else None
    same_cur = bool(cached) and str(cached.get("current") or "") == cur
    if not force and same_cur and last and (now_t - last) < max(1.0, float(interval_hours)) * 3600.0:
        out = _rescore(cached, cur, st)
        out["cached"] = True
        return out
    try:
        man = fetch_manifest()
    except Exception as exc:
        st["last_attempt"] = now_t
        save_state(st)
        res = {
            "ok": False, "error": str(exc), "current": cur, "latest": "",
            "available": False, "forced": False, "ignored": False,
            "manifest": None, "checked_at": now_t, "cached": False,
        }
        return res
    res = _rescore({
        "ok": True, "error": "", "latest": man["version"], "manifest": man,
        "checked_at": now_t,
    }, cur, st)
    res["cached"] = False
    st["last_check"] = now_t
    st["last_attempt"] = now_t
    st["last_result"] = {k: v for k, v in res.items() if k != "cached"}
    save_state(st)
    return res


# ------------------------------------------------------------------ download
def _safe_name(text: str) -> str:
    return re.sub(r"[^0-9A-Za-z._-]+", "_", str(text or ""))[:40] or "new"


def download_update(manifest: dict, *, dest_dir=None, progress: Callable[[int, int], None] | None = None,
                    timeout=(5, 25)) -> Path:
    """下载新版 exe 到本地并校验 SHA256；不匹配或清单缺校验值直接抛 UpdateError。"""
    url = str((manifest or {}).get("url") or "").strip()
    if not _valid_https(url):
        raise UpdateError("更新下载地址不受信任，已中止")
    sha = str((manifest or {}).get("sha256") or "").strip().lower()
    if len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
        raise UpdateError("更新清单缺少有效的 SHA256 校验值，请前往 Release 页面手动下载")
    dest_dir = Path(dest_dir) if dest_dir else UPDATE_DIR
    dest_dir.mkdir(parents=True, exist_ok=True)
    final = dest_dir / f"HextechMaster-{_safe_name(manifest.get('version'))}.exe"
    part = final.with_suffix(".exe.part")
    try:
        part.unlink(missing_ok=True)
    except Exception:
        pass
    h = hashlib.sha256()
    done = 0
    try:
        with requests.get(url, stream=True, timeout=timeout, headers={"User-Agent": _UA},
                          proxies=_proxies() or None) as r:
            r.raise_for_status()
            try:
                total = int(r.headers.get("Content-Length") or 0)
            except Exception:
                total = 0
            with open(part, "wb") as f:
                for chunk in r.iter_content(65536):
                    if not chunk:
                        continue
                    f.write(chunk)
                    h.update(chunk)
                    done += len(chunk)
                    if progress is not None:
                        try:
                            progress(done, total)
                        except Exception:
                            pass
    except UpdateError:
        raise
    except Exception as exc:
        try:
            part.unlink(missing_ok=True)
        except Exception:
            pass
        raise UpdateError(f"下载更新失败：{type(exc).__name__}: {exc}") from exc
    if h.hexdigest() != sha:
        try:
            part.unlink(missing_ok=True)
        except Exception:
            pass
        raise UpdateError("下载文件 SHA256 校验失败，已丢弃（请稍后重试或手动下载）")
    try:
        final.unlink(missing_ok=True)
    except Exception:
        pass
    part.replace(final)
    return final


# ------------------------------------------------------------------ install
_PYI_ENV_PREFIX = "_PYI_"
_PYI_ENV_KEYS = frozenset({"_MEIPASS", "_MEIPASS2"})


def _clean_child_env(env=None) -> dict:
    """复制环境变量并移除 PyInstaller onefile 注入的 `_PYI_*` / `_MEIPASS*`。

    更新器是从 frozen 进程里起 PowerShell 的，默认会继承 `_PYI_APPLICATION_HOME_DIR`
    等变量；被它启动的新 exe 会误以为解压目录还是旧进程的 `_MEI...`，不再自行解压。
    旧进程退出清理掉 `_MEI...` 后，新进程加载 python3xx.dll 失败：
    「Failed to load Python DLL ...\\_MEI...\\python312.dll」。必须清掉。
    """
    src = dict(os.environ if env is None else env)
    for k in list(src):
        ku = str(k).upper()
        if ku.startswith(_PYI_ENV_PREFIX) or ku in _PYI_ENV_KEYS:
            src.pop(k, None)
    return src


def _ps_quote(path) -> str:
    return str(Path(path)).replace("'", "''")


def build_installer_script(new_exe, target_exe, pid: int) -> str:
    """生成退出后自替换脚本：等旧进程退出 → 覆盖原 exe（失败重试）→ 启动 → 清理。"""
    src = _ps_quote(new_exe)
    dst = _ps_quote(target_exe)
    return (
        "$ErrorActionPreference = 'SilentlyContinue'\n"
        f"$pidToWait = {int(pid)}\n"
        f"$src = '{src}'\n"
        f"$dst = '{dst}'\n"
        "# 清掉 PyInstaller onefile 的 _PYI_* / _MEIPASS* 环境变量：\n"
        "# 继承旧进程的解压目录会让新 exe 不自己解压，旧目录被清理后报 python312.dll 找不到\n"
        "Get-ChildItem Env: | Where-Object { $_.Name -match '^(_PYI_|_MEIPASS)' } | "
        "ForEach-Object { Remove-Item -LiteralPath ('Env:' + $_.Name) -ErrorAction SilentlyContinue }\n"
        "# 等旧进程完全退出（最多 30 秒），否则 exe 仍被占用无法覆盖\n"
        "for ($i = 0; $i -lt 60; $i++) {\n"
        "    if (-not (Get-Process -Id $pidToWait -ErrorAction SilentlyContinue)) { break }\n"
        "    Start-Sleep -Milliseconds 500\n"
        "}\n"
        "# 覆盖原 exe：文件锁释放可能稍慢，最多重试 30 秒；失败则保留旧版并重新打开\n"
        "for ($i = 0; $i -lt 60; $i++) {\n"
        "    try {\n"
        "        Copy-Item -LiteralPath $src -Destination $dst -Force -ErrorAction Stop\n"
        "        break\n"
        "    } catch { Start-Sleep -Milliseconds 500 }\n"
        "}\n"
        "Start-Process -FilePath $dst\n"
        "Remove-Item -LiteralPath $src -Force -ErrorAction SilentlyContinue\n"
        "Remove-Item -LiteralPath $MyInvocation.MyCommand.Path -Force -ErrorAction SilentlyContinue\n"
    )


def schedule_install(new_exe, target_exe=None, pid: int | None = None, *, script_dir=None) -> Path:
    """把下载好的新 exe 排进「退出后替换」队列，返回 PowerShell 脚本路径。"""
    new_p = Path(new_exe)
    if not new_p.exists():
        raise UpdateError("已下载的更新文件不存在")
    if target_exe is not None:
        target = Path(target_exe)
    elif getattr(sys, "frozen", False):
        target = Path(sys.executable)
    else:
        raise UpdateError("开发模式下不会替换程序文件，更新包已下载到：" + str(new_p))
    d = Path(script_dir) if script_dir else UPDATE_DIR
    d.mkdir(parents=True, exist_ok=True)
    pid_v = int(os.getpid() if pid is None else pid)
    script = d / f"apply_update_{pid_v}.ps1"
    script.write_text(build_installer_script(new_p, target, pid_v), encoding="utf-8-sig")
    return script


def run_installer(script: Path) -> None:
    """脱离当前进程启动替换脚本（无窗口），随后调用方应立即退出程序。"""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
         "-File", str(script)],
        creationflags=flags, close_fds=True, env=_clean_child_env(),
    )


def size_mb(manifest: dict | None) -> str:
    try:
        n = int((manifest or {}).get("size") or 0)
    except Exception:
        n = 0
    return f"{n / 1024 / 1024:.1f} MB" if n > 0 else ""
