"""本人已选海克斯推断：三选一界面「卡面 OCR + 左键按下时的光标位置」。

为什么是推断（实测 2026-12-16 国服海克斯大乱斗 KIWI）：
- Live Client Data API 不返回任何已选海克斯；聊天频道也没有「已选择了XX」广播；
- 界面上的唯一可靠事实：三选一界面显示三张卡（卡名 OCR 基本必中），玩家点哪张就选哪张。
  因此只要在三选一界面期间捕捉到左键按下，并把「按下瞬间」的光标坐标映射到三张卡各自的
  区间，就能知道选的是哪张。只读系统光标与按键状态，不注入、不模拟、不读内存。

两条实测教训（第一版为什么一个都没记到）：
1. 主循环里卡面 OCR 要几百毫秒到几秒，等下一轮再读 GetCursorPos 时玩家早就移开鼠标了，
   而且 offer 的时间戳若取 OCR 前的旧 now，会在第一次轮询就「过期」把点击吞掉；
2. 玩家常在 OCR 还没跑完时就点了卡。
所以现在：后台线程（winapi.ClickWatcher）约 12ms 采样一次左键，记录每次按下的
(时间, x, y)；卡位确定后用时间窗回查——按下时间在 [建立卡位前 pre_window, 建立后 timeout]
之内、且落点在某张卡的区间里，就算选了那张卡（取窗口内最后一次落在卡面上的点击）。

置信度说明：点击识别属于「推断」（source="click"），界面/日志里会如实标注来源；
若玩家用非鼠标方式选择、或点击落点明显不在卡面区间，本轮不会记录。
"""
from __future__ import annotations

import time

from . import winapi
from .data import DataStore

SOURCE_ZH = {"click": "三选一点击", "chat": "聊天广播", "api": "接口信号"}

# 点击时间窗：建立卡位（OCR 认出卡面）之前 pre_window 秒内的点击也算本次选卡（OCR 没跑完就点了）；
# 建立卡位之后 timeout 秒内的点击算超时作废。
DEFAULT_PRE_WINDOW = 12.0
DEFAULT_TIMEOUT = 6.0
PENDING_KEEP_SECONDS = 60.0   # 点击事件缓存多久（实际匹配仍受 pre_window/timeout 时间窗约束）


def source_label(src: str) -> str:
    return SOURCE_ZH.get(src, src or "未知来源")


class ClickPickTracker:
    """维护三选一的卡位区间，并把「按下瞬间」的点击映射到海克斯 id。

    probe:   可选注入函数 () -> (clicked: bool, (x, y))，测试用；每次调用即「此刻是否按过」。
    watcher: 可选注入对象，需有 drain() -> [(t, x, y)]（winapi.ClickWatcher 或测试假对象）。
    默认用进程共享的 ClickWatcher（后台高频采样，记录按下瞬间的位置）。
    """

    def __init__(self, timeout: float = DEFAULT_TIMEOUT, pre_window: float = DEFAULT_PRE_WINDOW,
                 probe=None, watcher=None, clock=None):
        self.timeout = float(timeout)
        self.pre_window = float(pre_window)
        self._probe = probe
        self._watcher = watcher
        self._clock = clock or time.time
        self._pending: list[tuple[float, float, float]] = []   # [(t, x, y)] 已捕获、待匹配卡位的点击
        self._offer: dict | None = None
        self._dbg: dict = {}

    @property
    def has_offer(self) -> bool:
        return self._offer is not None

    def clear(self) -> None:
        self._offer = None

    def reset(self) -> None:
        self._offer = None
        self._pending = []
        self._dbg = {}

    # ------------------------------------------------------------ 内部
    def _pull(self, now: float) -> None:
        """把新发生的点击收进 pending（probe 模式按调用时刻记；watcher 模式用按下时的真实时间）。"""
        if self._probe is not None:
            try:
                clicked, pos = self._probe()
            except Exception:
                clicked, pos = False, None
            if clicked and pos:
                self._pending.append((float(now), float(pos[0]), float(pos[1])))
        else:
            w = self._watcher
            if w is None:
                w = winapi.get_click_watcher()
                self._watcher = w
            try:
                evs = w.drain()
            except Exception:
                evs = []
            if evs:
                self._pending.extend(evs)
        if self._pending:
            keep_from = float(now) - max(PENDING_KEEP_SECONDS, self.pre_window + self.timeout)
            self._pending = [c for c in self._pending if c[0] >= keep_from]
            if len(self._pending) > 128:
                self._pending = self._pending[-128:]

    def _resolve(self, now: float) -> int | None:
        """对当前 offer 用时间窗回查 pending 点击；命中则消费点击并清掉 offer。"""
        offer = self._offer
        if offer is None:
            return None
        at = float(offer.get("at") or 0.0)
        lo = at - self.pre_window
        hi = at + self.timeout
        cells = offer.get("cells") or []
        # 比窗口更早的点击以后也用不上了，直接丢弃
        self._pending = [c for c in self._pending if c[0] >= lo]
        in_win = [c for c in self._pending if lo <= c[0] <= hi]
        hit_t = None
        hit_id = None
        for t, x, y in self._pending:
            if t > hi:
                continue
            for c in cells:
                if c["x0"] <= x <= c["x1"] and c["y0"] <= y <= c["y1"]:
                    hit_t, hit_id = t, int(c["aug_id"])
                    break
        self._dbg = {"at": at, "clicks": list(in_win), "cells": list(cells), "hit": hit_id}
        if hit_id is not None:
            # 命中：窗口内更早的点击一并消费，offer 用掉即失效
            self._pending = [c for c in self._pending if c[0] > hit_t]
            self._offer = None
            return hit_id
        # 窗口内落在卡面之外的点击不是选卡（比如点刷新区/卡面下方），消费掉，卡位保留等下一次点击
        self._pending = [c for c in self._pending if c[0] > hi]
        if float(now) - at > self.timeout:
            self._offer = None
        return None

    def describe(self) -> str:
        """诊断用：最近一次解析窗口内捕获到的点击坐标 / 卡格区间 / 命中结果。"""
        d = self._dbg or {}
        cells = d.get("cells") or ((self._offer or {}).get("cells") or [])
        at = float(d.get("at") or (self._offer or {}).get("at") or 0.0)
        clicks = d.get("clicks") or []
        ctxt = ", ".join(f"({round(x)},{round(y)})@{t - at:+.1f}s" for t, x, y in clicks[:4]) or "无"
        gtxt = " | ".join(f"{c['aug_id']}:x{round(c['x0'])}-{round(c['x1'])}/y{round(c['y0'])}-{round(c['y1'])}"
                          for c in cells[:3]) or "无"
        hit = d.get("hit")
        return f"窗内点击 {len(clicks)} 次 [{ctxt}]；卡格 [{gtxt}]；命中 {hit if hit else '无'}"

    # ------------------------------------------------------------ 对外
    def set_offer(self, matches, offset, client_rect, now: float | None = None) -> int | None:
        """建立本轮卡位；若窗口内已有落在卡面上的点击（OCR 跑完前就点了），直接返回其海克斯 id。

        matches: [CardMatch...]（bbox 为所截区域像素坐标）；offset: 截取区域相对客户区偏移 (dx, dy, w, h)；
        client_rect: 客户区屏幕坐标 (left, top, width, height)。
        注意：now 默认取当前真实时间；不要传 OCR 开始前的旧时间（会让卡位一建好就过期）。
        """
        cells: list[dict] = []
        if not client_rect or len(client_rect) < 4:
            self._offer = None
            return None
        left, top, cw, ch = [float(v) for v in client_rect[:4]]
        if cw <= 0 or ch <= 0:
            self._offer = None
            return None
        ox, oy = float(offset[0]), float(offset[1])
        items: list[tuple[float, float, int]] = []
        for m in matches or []:
            try:
                bx, by, bw, bh = m.bbox
            except Exception:
                continue
            if not bw or bw <= 0:
                continue
            cx = left + ox + float(bx) + float(bw) / 2.0
            cy = top + oy + float(by) + float(bh) / 2.0
            items.append((cx, cy, int(m.aug_id)))
        if not items:
            self._offer = None
            return None
        items.sort(key=lambda x: x[0])
        n = len(items)
        for i, (cx, cy, aid) in enumerate(items):
            if n == 1:
                half_l = half_r = cw * 0.15
            elif i == 0:
                half_l = (items[1][0] - cx) / 2.0
                half_r = half_l
            elif i == n - 1:
                half_r = (cx - items[i - 1][0]) / 2.0
                half_l = half_r
            else:
                half_l = (cx - items[i - 1][0]) / 2.0
                half_r = (items[i + 1][0] - cx) / 2.0
            cells.append({
                "aug_id": aid,
                "x0": cx - half_l, "x1": cx + half_r,
                # 卡面纵向范围按标题行上下估算：标题大致在卡面 40% 处，点击多落在标题上下
                "y0": cy - ch * 0.17, "y1": cy + ch * 0.34,
            })
        at = self._clock() if now is None else float(now)
        self._offer = {"cells": cells, "at": at}
        self._pull(at)
        return self._resolve(at)

    def poll(self, now: float | None = None) -> int | None:
        """每轮主循环调用：收点击、对照当前卡位，命中返回海克斯 id。"""
        now = self._clock() if now is None else float(now)
        self._pull(now)
        if self._offer is None:
            # 没卡位时点击留在 pending 里：OCR 跑完后 set_offer 会回查这些点击
            return None
        return self._resolve(now)


def api_pick_ids(store: DataStore, keys) -> list[int]:
    """把接口里的 Augment_ARAM_xxx 窄信号解析成本地海克斯 id（去重、保序）。"""
    out: list[int] = []
    for k in keys or ():
        aug = store.augment_by_key(str(k))
        if aug is not None and aug.id not in out:
            out.append(aug.id)
    return out
