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
(时间, x, y)；卡位确定后用时间窗回查——按下时间在 [截图前一点, 建立后 timeout]
之内、且落点在某张卡的区间里，就算选了那张卡（取窗口内最后一次落在卡面上的点击）。

误判修正（2026-12-17，玩家反馈「没选这张却说我选了」）：
- 旧版把「识别到的卡」按相邻中点均分点击区：只认出 2 张时（实测常见），漏掉的那张卡
  整块区域会被分给左右邻卡 → 点漏识别的卡被记成邻卡。现在按三选一固定的 0~2 号卡位
  映射，没认出的卡位是「死区」，点它不归属任何卡。
- 旧版点击缓存留 60 秒、卡位回溯 12 秒，上一轮/走路时的左键可能被算到下一轮。现在卡位
  只回溯到本次截图前一小段（由调用方传 since），点选一组卡后渐隐期间不再重复绑定，
  卡面消失（clear）立即清空缓存点击。
- 纵向只认卡面区域（约 0.16~0.70 屏高），点下方重随按钮/聊天框/商店不算。

置信度说明：点击识别属于「推断」（source="click"），界面/日志里会如实标注来源；
若玩家用非鼠标方式选择、或点击落点明显不在卡面区间，本轮不会记录。
主页「对局实时」页里已选的每张海克斯都可点 ✕ 手动移除（应为 worker.remove_pick）。
"""
from __future__ import annotations

import time

from . import winapi
from .data import DataStore

SOURCE_ZH = {"click": "三选一点击", "chat": "聊天广播", "api": "接口信号"}

# 点击时间窗：未传 since 时的兜底回溯；worker 会传 since=截图时间-余量，把窗口收紧到 OCR 延迟量级
DEFAULT_PRE_WINDOW = 12.0
DEFAULT_TIMEOUT = 6.0
PENDING_KEEP_SECONDS = 20.0   # 没有卡位时点击临时缓存多久（真正匹配仍受 since / deadline 限制）
FADE_GUARD_SECONDS = 3.0      # 同一组卡被点选后，卡面渐隐期间不再重新绑定（避免再吃一次点击）

# 三选一三张卡在客户区里的固定横向中心（相对宽度；按国服 16:9 实测：卡面约 0.23~0.39 / 0.42~0.58 / 0.61~0.78）
SLOT_CENTERS = (0.3125, 0.5, 0.6875)
SLOT_SPACING = 0.1875
CARD_TOP, CARD_BOTTOM = 0.16, 0.70    # 点击有效纵向区间（下方重随/确定按钮在 0.70 以下）


def source_label(src: str) -> str:
    return SOURCE_ZH.get(src, src or "未知来源")


def _build_cells(matches, offset, client_rect) -> list[dict]:
    """把 OCR 到的卡名 bbox 映射成三选一 0/1/2 号卡位的点击矩形（屏幕坐标）。

    - 只给「认出了海克斯的卡位」生成点击格；没认出的卡位留空（死区，点击不算任何卡）；
    - 横向用检测到的卡中心拟合三张卡的固定卡位（间距/中心偏移跟随实际分辨率与偏移）；
    - 纵向固定取卡面高度区间（CARD_TOP~CARD_BOTTOM），避开下方重随按钮。
    """
    try:
        left, top, cw, ch = [float(v) for v in (client_rect or ())[:4]]
    except Exception:
        return []
    if cw <= 0 or ch <= 0:
        return []
    try:
        ox, oy = float((offset or (0, 0))[0]), float((offset or (0, 0))[1])
    except Exception:
        return []
    det: list[tuple[float, int]] = []
    for m in matches or []:
        try:
            bx, by, bw, bh = m.bbox
            aid = int(m.aug_id)
        except Exception:
            continue
        if aid <= 0 or not bw or bw <= 0:
            continue
        cx = left + ox + float(bx) + float(bw) / 2.0
        det.append(((cx - left) / cw, aid))
    if not det:
        return []

    # 每个检测结果就近认领一个卡位（先处理最靠近屏幕中心的）；同卡位冲突或位置离谱的丢弃
    chosen: dict[int, tuple[float, int]] = {}
    for rel, aid in sorted(det, key=lambda t: abs(t[0] - 0.5)):
        k = min(range(3), key=lambda i: abs(rel - SLOT_CENTERS[i]))
        if k in chosen or abs(rel - SLOT_CENTERS[k]) > 0.16:
            continue
        chosen[k] = (rel, aid)
    if not chosen:
        return []

    # 用检测到的卡位拟合「卡位号 -> 相对中心」：>=2 张按实际间距斜率，1 张按标准间距平移
    if len(chosen) >= 2:
        ks = sorted(chosen)
        k0, k1 = ks[0], ks[-1]
        b = (chosen[k1][0] - chosen[k0][0]) / float(k1 - k0)
        if not (0.10 <= b <= 0.30):
            b = SLOT_SPACING
        a = chosen[k0][0] - b * k0
        if abs((a + b * 0.5) - 0.5) > 0.12:
            a = 0.5 - b * 0.5
    else:
        k0 = next(iter(chosen))
        b = SLOT_SPACING
        a = chosen[k0][0] - b * k0
    centers = [a + b * k for k in range(3)]

    cells: list[dict] = []
    for k in sorted(chosen):
        aid = chosen[k][1]
        xl = centers[k] - b / 2.0
        xr = centers[k] + b / 2.0
        cells.append({
            "slot": k,
            "aug_id": aid,
            "x0": left + xl * cw, "x1": left + xr * cw,
            "y0": top + CARD_TOP * ch, "y1": top + CARD_BOTTOM * ch,
        })
    return cells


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
        self._resolved_sig: frozenset | None = None
        self._resolved_at: float | None = None
        self._dbg: dict = {}

    @property
    def has_offer(self) -> bool:
        return self._offer is not None

    def clear(self) -> None:
        """卡面消失/新一轮：丢掉卡位、缓存点击与已选标记（上一轮的点击绝不带到下一轮）。"""
        self._offer = None
        self._pending = []
        self._resolved_sig = None
        self._resolved_at = None

    def reset(self) -> None:
        self.clear()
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
        """对当前 offer 用时间窗回查 pending 点击；命中则消费本轮点击并清掉 offer。"""
        offer = self._offer
        if offer is None:
            return None
        now = float(now)
        deadline = float(offer["deadline"])
        if now > deadline:
            self._offer = None
            self._pending = [c for c in self._pending if c[0] > deadline]
            self._dbg = {"at": offer["at"], "clicks": [], "cells": list(offer["cells"]), "hit": None}
            return None
        lo = float(offer["since"])
        cells = offer["cells"]
        self._pending = [c for c in self._pending if c[0] >= lo]
        hit_t = None
        hit_id = None
        for t, x, y in self._pending:
            if t > deadline:
                continue
            for c in cells:
                if c["x0"] <= x <= c["x1"] and c["y0"] <= y <= c["y1"]:
                    hit_t, hit_id = t, int(c["aug_id"])
                    break
        self._dbg = {"at": offer["at"], "clicks": [c for c in self._pending if c[0] <= deadline],
                     "cells": list(cells), "hit": hit_id}
        # 窗口内已有的点击本次全部判定完毕：没命中的（点卡外/点在未识别卡位）直接消费掉
        self._pending = [c for c in self._pending if c[0] > deadline]
        if hit_id is not None:
            self._offer = None
            self._resolved_sig = offer["sig"]
            self._resolved_at = now
            return hit_id
        return None

    def describe(self) -> str:
        """诊断用：最近一次解析窗口内捕获到的点击坐标 / 卡格区间 / 命中结果。"""
        d = self._dbg or {}
        cells = d.get("cells") or ((self._offer or {}).get("cells") or [])
        at = float(d.get("at") or (self._offer or {}).get("at") or 0.0)
        clicks = d.get("clicks") or []
        ctxt = ", ".join(f"({round(x)},{round(y)})@{t - at:+.1f}s" for t, x, y in clicks[:4]) or "无"
        gtxt = " | ".join(f"{c.get('slot', '?')}号{int(c['aug_id'])}:x{round(c['x0'])}-{round(c['x1'])}"
                          f"/y{round(c['y0'])}-{round(c['y1'])}" for c in cells[:3]) or "无"
        hit = d.get("hit")
        w = self._watcher
        if w is None:
            mon = "监听未建立"
        else:
            alive = bool(getattr(w, "alive", True))
            mon = f"监听累计 {int(getattr(w, 'total', 0) or 0)} 次" + ("" if alive else "（线程已停）")
        return (f"窗内点击 {len(clicks)} 次 [{ctxt}]；卡格 [{gtxt}]；命中 {hit if hit else '无'}；{mon}")

    # ------------------------------------------------------------ 对外
    def set_offer(self, matches, offset, client_rect, now: float | None = None,
                  since: float | None = None) -> int | None:
        """建立本轮卡位；若窗口内已有落在「已识别卡位」卡面上的点击（OCR 跑完前就点了），直接返回其海克斯 id。

        matches: [CardMatch...]（bbox 为所截区域像素坐标）；offset: 截取区域相对客户区偏移 (dx, dy, w, h)；
        client_rect: 客户区屏幕坐标 (left, top, width, height)。
        now: 不传取当前真实时间（不要传 OCR 开始前的旧时间，会让卡位一建好就过期）。
        since: 允许回溯的最早点击时间（worker 传「截图开始时间 - 余量」）；不传退回 now - pre_window。
        """
        at = float(self._clock() if now is None else now)
        cells = _build_cells(matches, offset, client_rect)
        if not cells:
            self._offer = None
            return None
        sig = frozenset(int(c["aug_id"]) for c in cells)

        # 这组卡刚被点选过：卡面渐隐期间 OCR 还会反复认出同一组卡，不再重新绑定吃下一次左键
        if (since is not None and self._resolved_sig == sig and self._resolved_at is not None
                and at - self._resolved_at < FADE_GUARD_SECONDS):
            return None

        cur = self._offer
        if cur is not None and cur.get("sig") == sig and at <= float(cur["deadline"]):
            # 同一轮卡面：沿用最初的 since / deadline（OCR 跑完前点的卡仍能回查到）
            cur["cells"] = cells
            since0 = float(cur["since"])
        else:
            since0 = float(since) if since is not None else at - self.pre_window
            self._offer = {"sig": sig, "cells": cells, "since": since0,
                           "at": at, "deadline": at + self.timeout}
            self._resolved_sig = None
            self._resolved_at = None
        self._pull(at)
        self._pending = [c for c in self._pending if c[0] >= since0]
        return self._resolve(at)

    def poll(self, now: float | None = None) -> int | None:
        """每轮主循环调用：收点击、对照当前卡位，命中返回海克斯 id。"""
        now = self._clock() if now is None else float(now)
        self._pull(now)
        if self._offer is None:
            # 没卡位时点击留在 pending 里：OCR 跑完后 set_offer 会按 since 回查这些点击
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
