"""桌面快捷方式 / 开机自启（启动文件夹快捷方式）管理。

全部走 Windows 自带 WScript.Shell（PowerShell）创建 .lnk，
路径通过环境变量传入避免中文编码/引号问题。
打包成 exe 后，快捷方式目标自动切换为 exe 本身（默认打开主页面）。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

from .paths import ASSETS_DIR, ROOT

ICON_PATH = ASSETS_DIR / "aramhelper.ico"
DEFAULT_NAME = "海克斯大乱斗助手"
AUTO_SHORTCUT_NAME = "海克斯大乱斗助手（随游戏启动）"
STARTUP_SHORTCUT_NAME = "海克斯大乱斗助手（开机自启）"

_CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def pythonw_executable() -> str:
    """优先返回当前解释器旁边的 pythonw.exe（无控制台窗口），否则退回 sys.executable。"""
    exe = Path(sys.executable)
    cand = exe.with_name("pythonw.exe")
    if cand.exists():
        return str(cand)
    return str(exe)


def launch_command(*cli_args: str) -> tuple[str, str]:
    """返回 (可执行文件, 参数字符串)：exe 模式直接跑 exe，源码模式跑 pythonw -m aramhelper.cli。"""
    if is_frozen():
        return str(Path(sys.executable)), " ".join(cli_args)
    args = " ".join(("-m", "aramhelper.cli", *cli_args))
    return pythonw_executable(), args


def _run_ps(script: str, env_extra: dict[str, str] | None = None) -> tuple[int, str]:
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    try:
        cp = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            env=env, timeout=30, creationflags=_CREATE_NO_WINDOW,
        )
        return cp.returncode, (cp.stdout + cp.stderr).strip()
    except Exception as exc:  # PowerShell 不可用等
        return 1, str(exc)


def _special_folder(kind: str) -> Path | None:
    """kind: 'Desktop' / 'Startup'。用 .NET Environment 取本地化路径（桌面/启动）。"""
    rc, out = _run_ps(f"[Environment]::GetFolderPath('{kind}')")
    if rc != 0:
        return None
    text = out.splitlines()[0].strip() if out else ""
    if not text:
        return None
    return Path(text)


def desktop_dir() -> Path | None:
    p = _special_folder("Desktop")
    if p is not None and p.is_dir():
        return p
    fallback = Path.home() / "Desktop"
    return fallback if fallback.is_dir() else None


def startup_dir() -> Path | None:
    p = _special_folder("Startup")
    if p is not None and p.is_dir():
        return p
    fallback = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    return fallback if fallback.is_dir() else None


def create_shortcut(lnk_path: Path, args: str, *, target: str | None = None,
                    workdir: Path | None = None, icon: Path | None = None,
                    description: str = "") -> tuple[bool, str]:
    """创建 .lnk：目标默认 pythonw + 参数 args（如 '-m aramhelper.cli home'）。"""
    target = target or pythonw_executable()
    workdir = workdir or ROOT
    icon = icon or ICON_PATH
    lnk_path = Path(lnk_path)
    lnk_path.parent.mkdir(parents=True, exist_ok=True)
    # WScript.Shell 的 Save() 会按系统 ANSI 代码页处理路径：在非中文系统区域（如英文 Windows）
    # 直接保存中文文件名会变成 ??? 并失败。先写到系统临时目录里的 ASCII 文件名，再用 Python
    # 的 Unicode 文件 API 移动/重命名到目标位置（也兼容非中文 Windows 用户名/安装路径）。
    tmp = Path(tempfile.gettempdir()) / f"aram_shortcut_{os.getpid()}_{uuid.uuid4().hex[:8]}.lnk"
    script = (
        "$ErrorActionPreference='Stop';"
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:AH_LNK);"
        "$s.TargetPath=$env:AH_TARGET;"
        "$s.Arguments=$env:AH_ARGS;"
        "$s.WorkingDirectory=$env:AH_CWD;"
        "$s.Description=$env:AH_DESC;"
        "if($env:AH_ICON -and (Test-Path $env:AH_ICON)){$s.IconLocation=$env:AH_ICON + ',0'};"
        "$s.Save()"
    )
    env_extra = {
        "AH_LNK": str(tmp),
        "AH_TARGET": str(target),
        "AH_ARGS": args,
        "AH_CWD": str(workdir),
        "AH_DESC": description,
        "AH_ICON": str(icon) if icon else "",
    }
    rc, out = _run_ps(script, env_extra)
    if rc == 0 and tmp.exists():
        try:
            if lnk_path.exists():
                lnk_path.unlink()
            shutil.move(str(tmp), str(lnk_path))
            return True, str(lnk_path)
        except Exception as exc:
            return False, f"快捷方式已生成但移动到目标位置失败：{exc}"
    try:
        tmp.unlink()
    except Exception:
        pass
    return False, out or "未知错误"


def create_desktop_shortcut(name: str = DEFAULT_NAME) -> tuple[bool, str]:
    """桌面图标：双击打开主页面（exe 模式直接启动 exe，源码模式跑 cli home）。"""
    desk = desktop_dir()
    if desk is None:
        return False, "找不到桌面目录"
    lnk = desk / f"{name}.lnk"
    target, args = launch_command("home")
    ok, msg = create_shortcut(
        lnk, args, target=target, icon=ICON_PATH,
        description="英雄联盟海克斯大乱斗本地助手（主页面：助手启停 / 海克斯图鉴 / 英雄流派）",
    )
    return ok, msg


def desktop_shortcut_path(name: str = DEFAULT_NAME) -> Path | None:
    desk = desktop_dir()
    return (desk / f"{name}.lnk") if desk else None


def install_startup_shortcut() -> tuple[bool, str]:
    """开机自启：启动文件夹里放一个跑 auto 的快捷方式（登录用户会话内有效，无需管理员）。"""
    folder = startup_dir()
    if folder is None:
        return False, "找不到启动文件夹"
    lnk = folder / f"{STARTUP_SHORTCUT_NAME}.lnk"
    target, args = launch_command("auto")
    ok, msg = create_shortcut(
        lnk, args, target=target, icon=ICON_PATH,
        description="登录后静默等待英雄联盟启动，并自动开启海克斯大乱斗助手",
    )
    return ok, msg


def remove_startup_shortcut() -> tuple[bool, str]:
    folder = startup_dir()
    if folder is None:
        return False, "找不到启动文件夹"
    lnk = folder / f"{STARTUP_SHORTCUT_NAME}.lnk"
    if lnk.exists():
        try:
            lnk.unlink()
            return True, f"已移除开机自启: {lnk}"
        except Exception as exc:
            return False, f"移除失败: {exc}"
    return True, "未安装开机自启"


def startup_shortcut_installed() -> bool:
    folder = startup_dir()
    return bool(folder and (folder / f"{STARTUP_SHORTCUT_NAME}.lnk").exists())
