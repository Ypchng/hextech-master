"""Win32 窗口探测（ctypes）与 DPI 感知。"""
from __future__ import annotations

import collections
import ctypes
import os
import sys
import ctypes.wintypes as wt
import threading
import time
from dataclasses import dataclass

GAME_EXE = "league of legends.exe"
CLIENT_EXES = ("leagueclientux.exe", "leagueclient.exe")


def is_admin() -> bool:
    """当前进程是否以管理员（高完整性）身份运行。

    国服 LOL 客户端/游戏以管理员启动；普通权限进程在游戏窗口前台时读不到左键状态
    （UIPI 隔离），三选一点击识别会全部失效，选卡/高光提示也就无从触发。
    """
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin(argv=None) -> bool:
    """通过 UAC 以管理员身份重新启动打包后的 exe；成功返回 True（调用方应立即退出）。"""
    if not getattr(sys, "frozen", False):
        return False
    try:
        params = " ".join('"%s"' % a if (" " in str(a)) else str(a) for a in (argv or []))
        fn = ctypes.windll.shell32.ShellExecuteW
        fn.restype = ctypes.c_void_p
        fn.argtypes = [wt.HWND, wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR, ctypes.c_int]
        ret = fn(None, "runas", sys.executable, params, os.getcwd(), 1)
        return int(ret or 0) > 32
    except Exception:
        return False


def enable_dpi_awareness() -> None:
    """必须在创建任何窗口 / 截屏之前调用一次，保证坐标与物理像素一致。"""
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass


@dataclass
class WindowInfo:
    hwnd: int
    title: str
    pid: int
    exe: str
    rect: tuple[int, int, int, int]          # 窗口外框 left, top, width, height
    client_rect: tuple[int, int, int, int]   # 客户区（游戏画面）屏幕坐标 left, top, width, height

    @property
    def client_size(self) -> tuple[int, int]:
        return self.client_rect[2], self.client_rect[3]


def _process_exe(pid: int) -> str:
    try:
        import psutil
        return psutil.Process(pid).name() or ""
    except Exception:
        return ""


def _window_info(hwnd: int) -> WindowInfo | None:
    user32 = ctypes.windll.user32
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    title = buf.value

    pid = wt.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    exe = _process_exe(pid.value)

    wr = wt.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(wr)):
        return None
    rect = (wr.left, wr.top, wr.right - wr.left, wr.bottom - wr.top)

    cr = wt.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(cr)):
        return None
    pt = wt.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    client = (pt.x, pt.y, cr.right - cr.left, cr.bottom - cr.top)
    return WindowInfo(hwnd=hwnd, title=title, pid=pid.value, exe=exe, rect=rect, client_rect=client)


def list_windows() -> list[WindowInfo]:
    """枚举可见的顶层窗口（仅返回有标题的）。"""
    user32 = ctypes.windll.user32
    out: list[WindowInfo] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
    def _cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        if user32.GetWindowTextLengthW(hwnd) <= 0:
            return True
        info = _window_info(int(hwnd))
        if info is not None:
            out.append(info)
        return True

    user32.EnumWindows(_cb, 0)
    return out


def _is_usable(info: WindowInfo) -> bool:
    if info.client_rect[2] < 200 or info.client_rect[3] < 120:
        return False
    # 最小化时客户区会落到屏幕外/异常小
    return info.client_rect[0] > -10000 and info.client_rect[1] > -10000


def find_game_window() -> WindowInfo | None:
    for w in list_windows():
        if w.exe.lower() == GAME_EXE and _is_usable(w):
            return w
    return None


def find_client_windows() -> list[WindowInfo]:
    res = []
    for w in list_windows():
        if w.exe.lower() in CLIENT_EXES and w.client_rect[2] > 100 and w.client_rect[3] > 100:
            res.append(w)
    return res


def get_foreground_hwnd() -> int:
    return int(ctypes.windll.user32.GetForegroundWindow())


def foreground_window() -> WindowInfo | None:
    """当前前台窗口的 WindowInfo（失败返回 None）。"""
    try:
        hwnd = get_foreground_hwnd()
        if not hwnd:
            return None
        return _window_info(hwnd)
    except Exception:
        return None


def cursor_pos() -> tuple[int, int]:
    """当前鼠标屏幕坐标（物理像素）；失败返回 (-1, -1)。只读系统光标位置。"""
    try:
        user32 = ctypes.windll.user32
        pt = wt.POINT()
        if user32.GetCursorPos(ctypes.byref(pt)):
            return (int(pt.x), int(pt.y))
    except Exception:
        pass
    return (-1, -1)


class ClickProbe:
    """左键点击探测：GetAsyncKeyState 的「自上次调用以来按过」位 + 按下沿，轮询间隔内

    的快速点击也不会漏。只读取系统键鼠状态，不注入、不模拟输入、不碰游戏内存。
    """

    def __init__(self) -> None:
        self._prev_down = False

    def poll(self) -> bool:
        try:
            user32 = ctypes.windll.user32
            user32.GetAsyncKeyState.restype = ctypes.c_short
            st = int(user32.GetAsyncKeyState(0x01))       # VK_LBUTTON
        except Exception:
            return False
        down = bool(st & 0x8000)
        since = bool(st & 0x0001)
        edge = since or (down and not self._prev_down)
        self._prev_down = down
        return edge

    def reset(self) -> None:
        self._prev_down = False


def _lbutton_state() -> int:
    """GetAsyncKeyState(VK_LBUTTON) 原始值：0x8000=当前按下，0x0001=自上次调用以来按过。"""
    user32 = ctypes.windll.user32
    user32.GetAsyncKeyState.restype = ctypes.c_short
    return int(user32.GetAsyncKeyState(0x01))


class ClickWatcher:
    """高频（约 12ms）记录左键「按下瞬间」的时间戳与光标坐标。

    为什么要单独一个线程：主循环里卡面 OCR 一次要几百毫秒到几秒，等下一轮再读
    GetAsyncKeyState 只能知道「按过」，而那时候 GetCursorPos 读到的光标位置可能
    早就移开了（玩家点完卡就回去操作角色）。这里在独立守护线程里高频采样，把每次
    按下记为 (time, x, y)；只要位（0x0001）置位就记一次（每次物理按压只置位一次）。
    只读系统键鼠状态，不注入、不挂钩子、不模拟输入、不碰游戏进程。
    """

    def __init__(self, interval: float = 0.012, maxlen: int = 96,
                 key_state=None, cursor=None) -> None:
        self.interval = float(interval)
        self._key_state = key_state or _lbutton_state
        self._cursor = cursor or cursor_pos
        self._lock = threading.Lock()
        self._events: collections.deque = collections.deque(maxlen=maxlen)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._prev_down = False
        self.total = 0                      # 启动以来累计捕获的按下次数（诊断用，drain 不清零）

    def start(self) -> "ClickWatcher":
        if self._thread is not None and self._thread.is_alive():
            return self
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="aram-click-watcher", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()

    @property
    def alive(self) -> bool:
        return bool(self._thread is not None and self._thread.is_alive())

    def drain(self) -> list[tuple[float, float, float]]:
        """取出自上次以来记录的点击 [(time, x, y)]（并清空队列）。"""
        with self._lock:
            out = list(self._events)
            self._events.clear()
        return out

    def press_count(self) -> int:
        with self._lock:
            return len(self._events)

    def _sample(self, now: float) -> None:
        try:
            st = int(self._key_state() or 0)
        except Exception:
            return
        down = bool(st & 0x8000)
        since = bool(st & 0x0001)
        edge = since or (down and not self._prev_down)
        self._prev_down = down
        if not edge:
            return
        try:
            x, y = self._cursor()
        except Exception:
            return
        if x is None or y is None or x < 0 or y < 0:
            return
        with self._lock:
            self._events.append((float(now), float(x), float(y)))
            self.total += 1

    def _run(self) -> None:
        while not self._stop.is_set():
            self._sample(time.time())
            time.sleep(self.interval)


_WATCHER_LOCK = threading.Lock()
_CLICK_WATCHER: ClickWatcher | None = None


def get_click_watcher() -> ClickWatcher:
    """进程内共用的点击监听线程（首次调用时启动）。"""
    global _CLICK_WATCHER
    with _WATCHER_LOCK:
        if _CLICK_WATCHER is None or (_CLICK_WATCHER._thread is not None
                                      and not _CLICK_WATCHER._thread.is_alive()):
            _CLICK_WATCHER = ClickWatcher().start()
        return _CLICK_WATCHER


def is_iconic(hwnd: int) -> bool:
    return bool(ctypes.windll.user32.IsIconic(hwnd))


def system_dpi() -> int:
    try:
        return int(ctypes.windll.shcore.GetDpiForSystem())
    except Exception:
        return 96


# --------------------------------------------------------------- 单实例互斥量
_MUTEX_HANDLES: dict[str, int] = {}


def acquire_mutex(name: str) -> bool:
    """按名字创建单实例互斥量（同一会话内有效）。已存在则返回 False。

    句柄保存在模块级字典里直到进程退出，不能提前释放。
    """
    if name in _MUTEX_HANDLES:
        return True
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
        k32.CreateMutexW.restype = ctypes.c_void_p
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        k32.CloseHandle.restype = wt.BOOL
        ctypes.set_last_error(0)
        handle = k32.CreateMutexW(None, False, name)
        err = ctypes.get_last_error()
        if not handle:
            return False
        if err == 183:  # ERROR_ALREADY_EXISTS
            k32.CloseHandle(handle)
            return False
        _MUTEX_HANDLES[name] = int(handle)
        return True
    except Exception:
        # 非 Windows 或异常时退化为不加锁
        return True
