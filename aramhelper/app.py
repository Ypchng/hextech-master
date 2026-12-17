"""主循环：读取对局状态 + OCR 卡面/聊天 + 计算建议 + 驱动浮窗。

只做只读操作：官方本地 API + 屏幕识别；不读内存、不注入、不模拟键鼠。
"""
from __future__ import annotations

import logging
import threading
import time

from . import archetypes as arch_mod
from . import build as build_mod
from . import capture, champguide, chat, coreplan, knowledge, liveclient, ocr, rating, selfpick, vision, winapi
from . import celebrate
from . import draft as draft_mod
from .data import DataStore
from .lcu import LcuClient, parse_select_state
from .paths import LOG_DIR, fmt_pct, now_str

log = logging.getLogger("aramhelper")


def setup_logging(console: bool = False) -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger("aramhelper")
    root.setLevel(logging.INFO)
    if not root.handlers:
        fh = logging.FileHandler(LOG_DIR / "app.log", encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        root.addHandler(fh)
        root.propagate = False
    if console and not any(isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler)
                           for h in root.handlers):
        sh = logging.StreamHandler()
        sh.setFormatter(logging.Formatter("%(message)s"))
        root.addHandler(sh)
        root.propagate = False


class HelperWorker(threading.Thread):
    def __init__(self, store: DataStore, cfg: dict, emit=None, console: bool = False):
        super().__init__(daemon=True, name="aram-helper-worker")
        self.store = store
        self.cfg = cfg
        self.emit = emit or (lambda _s: None)
        self.console = console
        self._stop_evt = threading.Event()

        # 对局级状态
        self._tracker = chat.ChatTracker()
        self._self_picks: list[int] = []
        self._pick_log: list[dict] = []          # [{aug_id, source, at}] 本人已选（带来源）
        self._enemy_picks: dict[str, list[int]] = {}   # 敌方玩家 -> 已观测到的海克斯（仅界面/聊天有信号时）
        self._click_tracker = selfpick.ClickPickTracker()
        self._strong_counts: dict[str, int] = {}
        self._champ_cache: dict[str, int | None] = {}
        self._last_game_time: float | None = None
        self._lcu = None
        self._lcu_checked = 0.0

        # 卡面 / 提示
        self._cards_badges: list[dict] = []
        self._cards_banner: dict | None = None
        self._cards_seen_at = 0.0
        self._cards_sig = None
        self._offer_active = False      # 当前是否正显示一轮三选一
        self._offers_done = 0           # 本局已结束的三选一轮数（0 起，即当前轮次索引）
        self._toast: dict | None = None
        self._celebration: dict | None = None       # 神卡高光时刻（落章动画，≤1.65s）
        self._build_lines: list[str] = []
        self._arch_cache: dict[int, dict | None] = {}   # 英雄 id -> 流派浮窗状态
        self._arch_logged: set[int] = set()
        self._arch_current: dict | None = None
        self._current_cid: int | None = None             # 当前对局本人英雄（侧边栏/实时用）
        self._current_items: list[int] = []              # 本人已购装备 id（侧边栏按装备动态推荐）
        self._current_enemies: list[int] = []            # 敌方英雄 id（阵亡/侧边栏的敌方伤害构成）
        self._enemy_key: tuple | None = None
        self._cards_grab_at = 0.0                        # 本轮卡面截图开始时间（点击回溯只认这之后）
        self._sidebar_cache: tuple | None = None         # ((cid, picks, items, enemies), payload)

        # 调度
        self._last_chat_ocr = 0.0
        self._last_cards_ocr = 0.0
        self._last_build = 0.0
        self._win_cache: winapi.WindowInfo | None = None
        self._win_checked = 0.0
        self._visible = False
        self._visible_kind = ""           # "game" / "draft"
        self._live_fail = 0
        self._err_logged: dict[str, float] = {}

        # 选人阶段（LCU champ-select）：组合推荐
        self._select_polled = 0.0
        self._select_state = None
        self._draft_state: dict | None = None
        self._draft_sig = None
        self._draft_logged_sig = None
        self._in_select = False           # 是否处于一轮选人（ChampSelect）
        self._select_epoch = 0            # 选人轮次编号：每次重新进入 ChampSelect +1（推荐浮窗关闭按轮次记忆）

    # ------------------------------------------------------------------ utils
    def stop(self) -> None:
        self._stop_evt.set()

    def _print(self, msg: str) -> None:
        line = f"[{now_str()}] {msg}"
        log.info(msg)
        if self.console:
            print(line, flush=True)

    def _err(self, key: str, exc: Exception) -> None:
        now = time.time()
        if now - self._err_logged.get(key, 0.0) > 15.0:
            self._err_logged[key] = now
            msg = f"[{key}] {type(exc).__name__}: {exc}"
            log.warning(msg)
            if self.console:
                print(f"[{now_str()}] {msg}", flush=True)

    def _reset_game(self) -> None:
        self._tracker.reset()
        self._self_picks.clear()
        self._pick_log.clear()
        self._enemy_picks.clear()
        self._click_tracker.reset()
        self._strong_counts.clear()
        self._champ_cache.clear()
        self._cards_badges = []
        self._cards_banner = None
        self._cards_sig = None
        self._cards_seen_at = 0.0
        self._offer_active = False
        self._offers_done = 0
        self._toast = None
        self._celebration = None
        self._build_lines = []
        self._arch_cache.clear()
        self._arch_logged.clear()
        self._arch_current = None
        self._current_cid = None
        self._current_items = []
        self._current_enemies = []
        self._enemy_key = None
        self._cards_grab_at = 0.0
        self._sidebar_cache = None
        self._last_game_time = None

    def _game_window(self) -> winapi.WindowInfo | None:
        now = time.time()
        if self._win_cache is not None and now - self._win_checked < 4.0:
            return self._win_cache
        self._win_checked = now
        try:
            self._win_cache = winapi.find_game_window()
        except Exception:
            self._win_cache = None
        return self._win_cache

    def _local_champion_id(self, snap: liveclient.GameSnapshot) -> int | None:
        local = snap.local
        if local is None:
            return None
        key = local.champion_name
        if key in self._champ_cache:
            return self._champ_cache[key]
        cid = self.store.match_champion(key)
        if cid is None:
            # LCU 兜底（选人 session 可能还在）
            now = time.time()
            if now - self._lcu_checked > 5.0:
                self._lcu_checked = now
                try:
                    from .lcu import LcuClient
                    self._lcu = LcuClient.connect()
                    if self._lcu:
                        cid = self._lcu.current_champion_id()
                except Exception:
                    cid = None
        self._champ_cache[key] = cid
        return cid

    # ------------------------------------------------------------ archetypes
    def _archetype_state(self, cid: int | None) -> dict | None:
        """当前英雄的几个出装/玩法流派（详情懒加载+缓存；每个英雄每局只打印一次）。"""
        if not cid:
            return None
        if cid in self._arch_cache:
            return self._arch_cache[cid]
        state = None
        try:
            archs = arch_mod.list_archetypes(self.store, cid, self.cfg)
            style = (self.cfg.get("archetypes") or {}).get("style")
            state = arch_mod.overlay_state_from(archs, self.store, cid, style=style)
            if archs and cid not in self._arch_logged:
                self._arch_logged.add(cid)
                self._print(arch_mod.log_line(archs))
        except Exception as exc:
            self._err("archetype", exc)
        self._arch_cache[cid] = state
        return state

    def _sidebar_payload(self) -> dict | None:
        """对局内右侧可折叠流派侧边栏的数据（英雄/已选不变时复用缓存）。"""
        if not bool((self.cfg.get("overlay") or {}).get("sidebar", True)):
            return None
        cid = self._current_cid
        if not cid:
            return None
        items = tuple(int(x) for x in (self._current_items or ()))
        enemies = tuple(int(x) for x in (self._current_enemies or ()))
        key = (int(cid), tuple(self._self_picks), items, enemies)
        cached = self._sidebar_cache
        if cached is not None and cached[0] == key:
            return cached[1]
        data = None
        try:
            data = champguide.build_sidebar(self.store, self.cfg, cid, self._self_picks,
                                            owned_items=items, enemy_ids=enemies)
        except Exception as exc:
            self._err("sidebar", exc)
        self._sidebar_cache = (key, data)
        return data

    # --------------------------------------------------------------- emission
    def _emit_hidden(self) -> None:
        if self._visible:
            self._visible = False
            self._visible_kind = ""
            self.emit({"visible": False})

    def _emit_visible(self, win: winapi.WindowInfo, now: float) -> None:
        cards_ok = (now - self._cards_seen_at) < 3.0
        toast = self._toast if (self._toast and now < float(self._toast.get("until") or 0)) else None
        if self._toast and toast is None:
            self._toast = None
        cel = self._celebration
        if cel is not None and now > float(cel.get("until") or 0):
            self._celebration = None
            cel = None
        state = {
            "visible": True,
            "rect": win.client_rect,
            "badges": self._cards_badges if cards_ok else [],
            "banner": self._cards_banner if cards_ok else None,
            "archetypes": self._arch_current if cards_ok else None,
            "build_lines": list(self._build_lines),
            "sidebar": self._sidebar_payload(),
            "toast": toast,
            "celebration": cel,
        }
        self._visible = True
        self._visible_kind = "game"
        self.emit(state)

    # ----------------------------------------------------------- champ select
    def _clear_select(self) -> None:
        self._select_state = None
        self._draft_state = None
        self._draft_sig = None
        self._draft_logged_sig = None

    def _apply_select(self, state, session: dict | None) -> None:
        self._draft_sig = state.signature
        self._select_state = state
        try:
            self._draft_state = draft_mod.overlay_state(self.store, state, self.cfg)
        except Exception as exc:
            self._draft_state = None
            self._err("draft", exc)
            return
        if self._draft_state is not None:
            self._draft_state["session"] = int(self._select_epoch)
        if state.signature != self._draft_logged_sig:
            self._draft_logged_sig = state.signature
            try:
                path = draft_mod.save_select_debug(session, state)
            except Exception:
                path = None
            if self.console:
                head = f"选人: 候选 {len(state.candidates)} 个"
                if self._draft_state and self._draft_state.get("rows"):
                    top = self._draft_state["rows"][0]
                    head += f" | 首选 {top['name']} {top['score']}"
                self._print(head + (f" | session -> {path.name}" if path else ""))
        if self._draft_state and self._draft_state.get("rows") and self.console:
            self._dlog_draft()

    def _dlog_draft(self) -> None:
        if not self._draft_state:
            return
        for r in self._draft_state.get("rows") or []:
            line = f"  #{r['rank']} {r['name']}{'【你】' if r.get('is_local') else ''} {r['score']} | {r['augs']} | {r['items']}"
            if r.get("synergy"):
                line += f" | {r['synergy']}"
            self._print(line)

    def _select_tick(self) -> None:
        """对局外（选人阶段）：读 LCU 选人 session，算可选英雄组合并驱动浮窗。"""
        now = time.time()
        interval = 1.0 if (self._draft_state is not None or self._select_state is not None) else 2.5
        if now - self._select_polled >= interval:
            self._select_polled = now
            try:
                client = self._lcu or LcuClient.connect()
                self._lcu = client
                if client is not None:
                    phase = client.phase()
                    if phase is None and client.last_error:
                        # 客户端换了端口/关了：下次重新发现
                        self._lcu = None
                        client = None
                        phase = None
                    if phase == "ChampSelect":
                        if not self._in_select:
                            self._in_select = True
                            self._select_epoch += 1
                        sess = client.champ_select_session()
                        state = parse_select_state(sess, phase)
                        if state is None:
                            self._clear_select()
                        elif state.signature != self._draft_sig:
                            self._apply_select(state, sess)
                    else:
                        self._in_select = False
                        if self._draft_state is not None or self._draft_sig is not None:
                            self._clear_select()
            except Exception as exc:
                self._err("select", exc)

        draft = self._draft_state
        if not draft or not draft.get("rows"):
            self._emit_hidden()
            return
        try:
            fg = winapi.foreground_window()
        except Exception:
            fg = None
        if fg is None or fg.exe.lower() not in winapi.CLIENT_EXES or winapi.is_iconic(fg.hwnd):
            self._emit_hidden()
            return
        self._visible = True
        self._visible_kind = "draft"
        self.emit({"visible": True, "rect": fg.client_rect, "draft": draft})

    # ------------------------------------------------------------ own picks
    def self_pick_records(self) -> list[dict]:
        """本人已选海克斯（带来源），给主页面「对局实时」用。"""
        return [dict(x) for x in self._pick_log]

    def _toast_now(self, text: str, kind: str = "enemy", seconds: float | None = None) -> None:
        if seconds is None:
            seconds = float((self.cfg.get("overlay") or {}).get("toast_seconds", 7))
        self._toast = {"text": str(text), "until": time.time() + float(seconds), "kind": kind}

    def _track_card_offer(self, matches, off, client_rect, snap) -> None:
        """卡面 OCR 认出后建立点击卡位；若 OCR 期间（跑完前）已有落在卡面区间内的点击，
        按「按下瞬间的位置」回查出来并记录为本人已选（来源=三选一点击）。"""
        since = None
        gat = float(getattr(self, "_cards_grab_at", 0.0) or 0.0)
        if gat > 0 and time.time() - gat < 12.0:
            # 只回溯到本轮截图前 3 秒（覆盖空闲 OCR 间隔 2 秒 + 识别耗时）；更早的左键属于上一轮/走路
            since = gat - 3.0
        try:
            clicked = self._click_tracker.set_offer(matches, off, client_rect, since=since)
        except Exception as exc:
            clicked = None
            self._err("click-offer", exc)
        if clicked:
            self._record_pick(clicked, "click", snap)
        # 诊断（每 6 秒最多一行）：本轮卡位窗口内抓到的点击（数量/坐标/落在哪格），便于校准
        now_dbg = time.time()
        if now_dbg - getattr(self, "_offer_dbg_at", 0.0) >= 6.0:
            self._offer_dbg_at = now_dbg
            try:
                self._print("卡位: " + self._click_tracker.describe())
            except Exception:
                pass

    def _record_pick(self, aug_id: int, source: str, snap: liveclient.GameSnapshot | None = None) -> None:
        """记录本人已选海克斯（来源：click=三选一点击推断 / chat=聊天广播 / api=接口窄信号）。"""
        try:
            aid = int(aug_id)
        except Exception:
            return
        if aid <= 0 or aid in self._self_picks:
            return
        aug = self.store.augment(aid)
        if aug is None:
            return
        before_picks = list(self._self_picks)
        self._self_picks.append(aid)
        self._pick_log.append({"aug_id": aid, "source": source, "at": time.time()})
        self._cards_sig = None              # 已选变了 → 下一轮卡面重算
        self._print(f"本人已选[{selfpick.source_label(source)}]: {aug.name}（{rating.rarity_cn(aug.rarity)}）")

        cid = self._local_champion_id(snap) if snap is not None else None
        plan = None
        try:
            plan = coreplan.build_plan(self.store, knowledge.get_kb(), cid, self._pick_log)
        except Exception as exc:
            self._err("core-plan", exc)
        if plan and int(plan.get("augment_id") or 0) == aid:
            if plan.get("special_only"):
                txt = f"已选 {aug.name} → {plan.get('title') or '特殊联动'}"
            else:
                txt = f"已选 {aug.name} → 核心玩法「{plan.get('title') or plan.get('augment')}」"
            if plan.get("next_names"):
                txt += f"；后续优先：{'、'.join(plan['next_names'])}"
            if plan.get("items"):
                txt += f"；出装方向：{'/'.join(plan['items'][:3])}"
            self._toast_now(txt, "core")
            self._print("核心玩法: " + coreplan.format_plan_text(plan))
        cname = ""
        if snap is not None:
            cid2 = self._local_champion_id(snap)
            ch2 = self.store.champion(cid2) if cid2 else None
            cname = ch2.name if ch2 is not None else ""
        for combo in coreplan.check_combos(self.store, self._self_picks, cname):
            if aid in combo["ids"]:
                hype = str(combo.get("hype") or "")
                txt = (f"{hype}｜" if hype else "") + f"组合成型：{' + '.join(combo['names'])} → {combo['title']}"
                self._toast_now(txt, "combo")
                self._print(txt)
        self._maybe_celebrate(cid or self._current_cid, aid, before_picks)

    def _maybe_celebrate(self, cid: int | None, aid: int, before_picks: list[int]) -> None:
        """本次选卡达到神卡线（T2 命定 / T3 封神）→ 生成高光时刻并播放提示音。"""
        try:
            kb = knowledge.get_kb()
        except Exception:
            kb = None
        cel = None
        try:
            cel = celebrate.classify_pick(self.store, kb, cid, aid, picks_before=before_picks, cfg=self.cfg)
        except Exception as exc:
            self._err("celebrate", exc)
        if not cel:
            return
        now = time.time()
        cel = dict(cel)
        cel["start"] = now
        cel["until"] = now + float(cel.get("duration") or 1.3)
        badge = next((b for b in self._cards_badges if int(b.get("aug_id") or 0) == aid), None)
        if badge is not None:
            cel["center"] = {
                "cx": float(badge.get("cx") or 0.0), "top": float(badge.get("top") or 0.0),
                "w": float(badge.get("w") or 0.0), "h": float(badge.get("h") or 0.0),
            }
        self._celebration = cel
        ov = self.cfg.get("overlay") or {}
        cel_cfg = self.cfg.get("celebration") or {}
        sound_on = bool(cel_cfg.get("sound", True)) and bool(ov.get("enabled", True))
        try:
            if sound_on:
                celebrate.play_cue(int(cel.get("tier") or 2), enabled=True)
        except Exception:
            pass
        self._print(f"高光时刻 T{cel.get('tier')}: {cel.get('eyebrow')} · {cel.get('headline')}（{cel.get('sub')}）")

    def remove_pick(self, aug_id: int) -> bool:
        """手动纠正：移除被误记为「已选」的海克斯（主页面对局实时里点 ✕ 调用）。"""
        try:
            aid = int(aug_id)
        except Exception:
            return False
        if aid not in self._self_picks:
            return False
        self._self_picks = [x for x in self._self_picks if x != aid]
        self._pick_log = [x for x in self._pick_log if int(x.get("aug_id") or 0) != aid]
        self._cards_sig = None
        self._cards_badges = [b for b in self._cards_badges if int(b.get("aug_id") or 0) != aid]
        if self._celebration is not None and int(self._celebration.get("aug_id") or 0) == aid:
            self._celebration = None
        self._sidebar_cache = None
        aug = self.store.augment(aid)
        self._print(f"手动移除已选: {aug.name if aug is not None else aid}")
        return True

    def _apply_api_signals(self, snap: liveclient.GameSnapshot) -> None:
        """处理 Live API 召唤师技能 rawDisplayName 里残留的 Augment_ARAM_xxx 窄信号。"""
        for p in snap.players:
            if not p.augment_keys:
                continue
            ids = selfpick.api_pick_ids(self.store, p.augment_keys)
            if not ids:
                continue
            if p.is_local:
                for aid in ids:
                    self._record_pick(aid, "api", snap)
            else:
                for aid in ids:
                    self._note_enemy_pick(p, aid)

    def _note_enemy_pick(self, p, aug_id: int) -> None:
        """敌方海克斯（仅当界面/接口偶发信号时才有）→ 攒组合并预警。

        p 可以是聊天识别出的 PlayerRef，也可以是接口里的 liveclient.Player。
        """
        key = str(getattr(p, "key", "") or "")
        who = str(getattr(p, "summoner_name", "") or getattr(p, "name", "") or getattr(p, "riot_id", "") or "敌方")
        if not key:
            key = f"{getattr(p, 'team', '?')}:{who}"
        lst = self._enemy_picks.setdefault(key, [])
        if aug_id in lst:
            return
        lst.append(aug_id)
        cid = getattr(p, "champion_id", None)
        if not cid:
            raw_c = str(getattr(p, "champion_name", "") or getattr(p, "champion_alias", "") or "")
            cid = self.store.match_champion(raw_c) if raw_c else None
        ch = self.store.champion(cid) if cid else None
        cname = f"（{ch.name}）" if ch is not None else ""
        for combo in coreplan.check_combos(self.store, lst, ch.name if ch is not None else None):
            if aug_id not in combo["ids"]:
                continue
            hype = str(combo.get("hype") or "")
            text = (f"敌方 {who}{cname} 凑齐 {combo['title']}："
                    f"{' + '.join(combo['names'])}！{(hype + ' ') if hype else ''}{combo['warn']}")
            self._toast_now(text, "combo")
            self._print("预警: " + text)

    # ------------------------------------------------------------------- chat
    def _handle_events(self, events: list[chat.PickEvent], snap: liveclient.GameSnapshot) -> None:
        my_team = snap.local.team if snap.local else None
        for ev in events:
            ref = ev.player
            aug = self.store.augment(ev.aug_id) if ev.aug_id else None
            aug_name = aug.name if aug else ev.parsed.augment_text
            if ref is None:
                self._print(f"聊天(未归属): {ev.parsed.name} ({ev.parsed.champion}) 选了 {aug_name} | 原句: {ev.raw}")
                continue
            if ref.is_local:
                side = "自己"
            elif my_team and ref.team == my_team:
                side = "友方"
            else:
                side = "敌方"
            self._print(f"聊天[{side}]: {ref.name} 选了 {aug_name}"
                        + (f"（{rating.rarity_cn(aug.rarity)}）" if aug else f"（未识别原文: {ev.parsed.augment_text}）"))
            if ref.is_local and ev.aug_id:
                self._record_pick(ev.aug_id, "chat", snap)
            if side == "敌方" and ev.aug_id:
                info = rating.enemy_pick_info(self.store, ref.champion_id, ev.aug_id, self.cfg)
                if info and info.get("strong"):
                    cnt = self._strong_counts.get(ref.key, 0) + 1
                    self._strong_counts[ref.key] = cnt
                    a = info["aug"]
                    if info.get("champ_lift") is not None:
                        lift_txt = f"本命 {fmt_pct(info['champ_lift'])} / 全局 {fmt_pct(info['global_lift'])}"
                    else:
                        lift_txt = f"全局 {fmt_pct(info['global_lift'])}"
                    extra = f"（该玩家已连拿 {cnt} 个强强化）" if cnt >= 2 else ""
                    text = f"敌方 {ref.name} 拿到强强化：{a.name}（{rating.rarity_cn(a.rarity)}）{lift_txt}{extra}"
                    self._toast_now(text, "enemy")
                    self._print("预警: " + text)
                self._note_enemy_pick(ref, ev.aug_id)

    # ------------------------------------------------------------------ cards
    def _update_cards(self, matches: list[vision.CardMatch], offset, snap: liveclient.GameSnapshot) -> None:
        cid = self._local_champion_id(snap)
        self._arch_current = self._archetype_state(cid)
        card_ids = [m.aug_id for m in matches]
        # 轮次靠「一轮三选一结束」计数（实测国服聊天里没有本人选取广播，不能靠聊天记已选）
        round_index = min(self._offers_done, 3)
        advice = rating.rate_cards(self.store, cid, round_index, card_ids,
                                   picked_ids=self._self_picks, cfg=self.cfg)
        if not advice.ratings:
            return
        if len(matches) < 3:
            advice.text += f"（已识别 {len(matches)}/3 张）"
        self._offer_active = True
        reroll_th = float(self.cfg.get("thresholds", {}).get("reroll_if_best_below", -0.01))
        kcfg = dict(knowledge.DEFAULTS)
        kcfg.update({k: v for k, v in (self.cfg.get("knowledge") or {}).items() if v is not None})
        show_notes = bool(kcfg.get("card_notes", True))
        kb = knowledge.get_kb() if show_notes else None
        badges: list[dict] = []
        for m in matches:
            r = next((x for x in advice.ratings if x.aug.id == m.aug_id), None)
            if r is None:
                continue
            bx, by, bw, _bh = m.bbox
            cx = offset[0] + bx + bw / 2.0
            top = offset[1] + by
            if r.rank == 1:
                text, kind = f"#1 推荐 {fmt_pct(r.score)}", "best"
            elif r.score < reroll_th:
                text, kind = f"#{r.rank} {fmt_pct(r.score)}", "low"
            else:
                text, kind = f"#{r.rank} {fmt_pct(r.score)}", "second"
            badge = {"cx": cx, "top": top, "w": bw, "h": _bh, "text": text, "kind": kind,
                     "aug_id": m.aug_id}
            note = kb.card_note(cid, m.aug_id) if (kb is not None and cid) else None
            if r.combo:
                short = str(r.combo.get("short") or r.combo.get("title") or "特殊联动")
                hype = str(r.combo.get("hype") or r.combo.get("base_hype") or "")
                badge["warn"] = f"{short}！{hype}" if hype else f"特殊联动·{short}"
                badge["warn_kind"] = "synergy"
                badge["combo_id"] = r.combo.get("id")
            elif note and note.get("short"):
                badge["warn"] = str(note["short"])
                badge["warn_kind"] = str(note.get("severity") or "caution")
            elif r.core_next:
                badge["warn"] = str(r.note or "核心玩法搭档")
                badge["warn_kind"] = "synergy"
            badges.append(badge)
        self._cards_badges = badges
        if advice.reroll:
            label = "三张偏弱" if len(matches) >= 3 else f"可见的{len(matches)}张都偏弱"
            self._cards_banner = {"text": f"{label}，可重随（同稀有度）", "warn": True,
                                  "y": offset[1] + offset[3] + 220}
        else:
            self._cards_banner = None

        sig = (tuple(sorted(card_ids)), round_index, cid)
        if sig != self._cards_sig:
            self._cards_sig = sig
            detail = " | ".join(rating.format_card_line(r) for r in advice.ratings)
            self._print(f"卡面(第{round_index + 1}轮, 英雄#{cid if cid else '?'}): {detail} => {advice.text}")

    # -------------------------------------------------------------------- run
    def run(self) -> None:  # noqa: C901
        winapi.enable_dpi_awareness()
        admin = winapi.is_admin()
        self._print("权限: " + ("管理员（选卡点击识别可用）" if admin
                               else "普通权限 — 游戏内选卡识别/高光提示需要管理员权限（UAC 提权后重启助手）"))
        try:
            winapi.get_click_watcher()
        except Exception as exc:
            self._err("click-watcher", exc)
        try:
            cap = capture.Capturer()
        except Exception as exc:
            self._err("capture-init", exc)
            return

        cfg = self.cfg
        ocr_cfg = cfg.get("ocr", {})
        lang = str(ocr_cfg.get("lang", "zh-Hans"))
        upscale = float(ocr_cfg.get("upscale", 2.0))
        th = cfg.get("thresholds", {})
        build_hint = bool(th.get("build_hint", True))

        while not self._stop_evt.is_set():
            t0 = time.time()
            try:
                snap = liveclient.fetch(timeout=1.2)
                if snap is None or not snap.players:
                    self._live_fail += 1
                    if self._live_fail >= 3:
                        self._reset_game()
                    # 对局外：可能是选人阶段 → 给可选英雄的组合推荐
                    self._select_tick()
                    self._stop_evt.wait(0.5 if self._draft_state else 0.8)
                    continue
                self._live_fail = 0
                # 进入对局：清掉选人阶段的推荐状态
                self._in_select = False
                if self._draft_state is not None or self._draft_sig is not None:
                    self._clear_select()

                # 新开一局：游戏时间回跳
                if self._last_game_time is not None and snap.game_time + 5.0 < self._last_game_time:
                    self._print("检测到新对局，重置状态")
                    self._reset_game()
                self._last_game_time = snap.game_time
                try:
                    self._apply_api_signals(snap)
                except Exception as exc:
                    self._err("api-signals", exc)

                win = self._game_window()
                fg = winapi.get_foreground_hwnd()
                game_fg = bool(win and fg == win.hwnd and not winapi.is_iconic(win.hwnd))
                if not game_fg:
                    self._emit_hidden()
                    self._stop_evt.wait(0.4)
                    continue

                now = time.time()
                try:
                    self._current_cid = self._local_champion_id(snap)
                except Exception:
                    self._current_cid = None
                # 当前装备 / 敌方阵容（侧边栏动态出装与敌方伤害应对用；敌方阵容不变时复用）
                try:
                    local_p = snap.local
                    if local_p is not None:
                        self._current_items = [int(x) for x in (local_p.items or ()) if int(x) > 0]
                        ekey = tuple(sorted(f"{p.team or ''}:{p.champion_name or ''}" for p in snap.players
                                            if p is not local_p and local_p.team and p.team != local_p.team))
                        if ekey != self._enemy_key:
                            self._enemy_key = ekey
                            cids: list[int] = []
                            for p in snap.players:
                                if not local_p.team or p.team == local_p.team:
                                    continue
                                ecid = self.store.match_champion(p.champion_name or "")
                                if ecid is None and getattr(p, "champion_alias", ""):
                                    ecid = self.store.match_champion(p.champion_alias)
                                if ecid and ecid not in cids:
                                    cids.append(ecid)
                            self._current_enemies = cids
                except Exception:
                    pass

                # ---------- 三选一点击探测（推断本人已选海克斯） ----------
                try:
                    clicked_pick = self._click_tracker.poll(now)
                except Exception as exc:
                    clicked_pick = None
                    self._err("click-pick", exc)
                if clicked_pick:
                    self._record_pick(clicked_pick, "click", snap)

                # ---------- 聊天 OCR（敌方强化） ----------
                if now - self._last_chat_ocr >= 1.5:
                    self._last_chat_ocr = now
                    try:
                        img, _off = cap.grab_ratio(win, cfg["regions"]["chat"])
                        lines = ocr.recognize(img, lang=lang, upscale=upscale)
                        refs = chat.player_refs(self.store, snap)
                        events = self._tracker.process(lines, refs, self.store)
                        if events:
                            self._handle_events(events, snap)
                    except Exception as exc:
                        self._err("chat-ocr", exc)

                # ---------- 卡面 OCR（三选一建议） ----------
                cards_interval = 0.9 if (now - self._cards_seen_at) < 3.0 else 2.0
                if now - self._last_cards_ocr >= cards_interval:
                    self._last_cards_ocr = now
                    try:
                        self._cards_grab_at = time.time()
                        img, off = cap.grab_ratio(win, cfg["regions"]["cards"])
                        matches, _lines = vision.find_cards(img, self.store, lang=lang, upscale=upscale)
                        if len(matches) >= 2:
                            self._cards_seen_at = now
                            self._update_cards(matches, off, snap)
                            self._track_card_offer(matches, off, win.client_rect, snap)
                        elif now - self._cards_seen_at > 2.5:
                            self._click_tracker.clear()
                            if self._offer_active:
                                # 卡面消失 = 这一轮三选一已结束，下一次出现的轮次 +1
                                self._offer_active = False
                                self._offers_done += 1
                            if self._cards_badges or self._cards_banner is not None or self._cards_sig is not None:
                                self._cards_badges = []
                                self._cards_banner = None
                                self._cards_sig = None
                    except Exception as exc:
                        self._err("cards-ocr", exc)

                # ---------- 出装面板（阵亡 / 商店打开时） ----------
                local = snap.local
                if build_hint and local is not None and local.is_dead:
                    if now - self._last_build >= 3.0:
                        self._last_build = now
                        try:
                            cid = self._local_champion_id(snap)
                            enemy_ids = [self.store.match_champion(p.champion_name)
                                         for p in snap.players if local.team and p.team != local.team]
                            advice = build_mod.advise_build(
                                self.store, cid, local.items,
                                [x for x in enemy_ids if x], cfg,
                            )
                            lines = advice.panel_lines() if advice else []
                            if lines != self._build_lines:
                                self._build_lines = lines
                                if lines:
                                    self._print("出装: " + " | ".join(lines))
                        except Exception as exc:
                            self._err("build", exc)
                elif self._build_lines and (local is None or not local.is_dead):
                    self._build_lines = []

                self._emit_visible(win, time.time())
            except Exception as exc:  # 保底，主循环不能挂
                self._err("loop", exc)

            elapsed = time.time() - t0
            self._stop_evt.wait(max(0.05, 0.35 - elapsed))

        self._emit_hidden()
        try:
            cap.close()
        except Exception:
            pass


def run_console(store: DataStore, cfg: dict) -> int:
    """无浮窗控制台模式：在终端打印识别/建议，用来验证是否正常工作。"""
    setup_logging(console=True)
    worker = HelperWorker(store, cfg, emit=lambda _s: None, console=True)
    worker.start()
    print("控制台模式运行中（Ctrl+C 退出）。请保持游戏窗口在前台（无边框/窗口化）。")
    try:
        while worker.is_alive():
            worker.join(0.5)
    except KeyboardInterrupt:
        print("\n退出中...")
        worker.stop()
        worker.join(3.0)
    return 0
