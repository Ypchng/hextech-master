"""环境探针：一局验证用。检查接口、OCR、窗口、坐标，并按需保存关键帧。

用法：
  python -m aramhelper.cli probe                # 单次体检
  python -m aramhelper.cli probe --watch        # 对局中持续采集（推荐第一步）
"""
from __future__ import annotations

import json
import platform
import sys
import time
from pathlib import Path

from . import capture, chat, liveclient, ocr, rating, vision, winapi
from .data import DataStore
from .paths import PROBE_DIR, ensure_dirs, now_str

_FONTS = (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhbd.ttc",
          r"C:\Windows\Fonts\simhei.ttf", r"C:\Windows\Fonts\simsun.ttc")


def _font(size: int):
    from PIL import ImageFont
    for p in _FONTS:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


def ocr_selftest() -> dict:
    """生成一张中文图做 OCR 自检。"""
    try:
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (760, 150), "white")
        d = ImageDraw.Draw(img)
        d.text((24, 20), "海克斯大乱斗 珠光护手", font=_font(44), fill="black")
        d.text((24, 88), "玩家 (诺克萨斯统领) 已选择了珠光护手", font=_font(30), fill="black")
        t0 = time.perf_counter()
        lines = ocr.recognize(img, lang="zh-Hans", upscale=1.0)
        ms = (time.perf_counter() - t0) * 1000
        text = " / ".join(l.text for l in lines)
        ok = "珠光护手" in text
        return {"ok": ok, "ms": round(ms, 1), "lines": [l.text for l in lines]}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def _win_brief(w: winapi.WindowInfo) -> dict:
    return {"hwnd": w.hwnd, "title": w.title, "exe": w.exe, "pid": w.pid,
            "rect": w.rect, "client_rect": w.client_rect}


def _foreground_brief() -> dict:
    try:
        hwnd = winapi.get_foreground_hwnd()
        for w in winapi.list_windows():
            if w.hwnd == hwnd:
                return {"title": w.title, "exe": w.exe}
    except Exception:
        pass
    return {}


def _player_brief(store: DataStore | None, snap: liveclient.GameSnapshot) -> list[dict]:
    out = []
    for p in snap.players:
        cid = store.match_champion(p.champion_name) if store is not None else None
        out.append({
            "summoner": p.summoner_name, "champion_raw": p.champion_name,
            "champion_id_matched": cid,
            "champion_name": (store.champion(cid).name if (store is not None and cid) else None),
            "team": p.team, "is_local": p.is_local, "is_dead": p.is_dead,
            "level": p.level, "items": p.items,
        })
    return out


def _print_report(rep: dict, saved: list[str]) -> None:
    print("=" * 58)
    print(" ARAM 助手 · 环境探针")
    print("=" * 58)
    d = rep.get("data") or {}
    print(f"[数据] 版本 {d.get('patch', '?')} | 海克斯 {d.get('augments', 0)} | 英雄 {d.get('champions', 0)} | 装备 {d.get('items', 0)}")
    e = rep.get("env") or {}
    print(f"[屏幕] {e.get('screen', '?')} | 系统 DPI {e.get('dpi', '?')} | 显示器 {e.get('monitor_count', '?')} 个")
    w = rep.get("windows") or {}
    g = w.get("game")
    print("[窗口] 游戏窗口: " + (f"{g.get('title')} 客户区 {g.get('client_rect')}" if g else "未检测到（没进对局，或进程名不是 League of Legends.exe）"))
    print("        客户端窗口: " + (str(len(w.get("clients") or [])) + " 个" if w.get("clients") else "未检测到"))
    print("        前台窗口: " + (f"{w.get('foreground', {}).get('title')} ({w.get('foreground', {}).get('exe')})" if w.get("foreground") else "?"))
    lcu = rep.get("lcu") or {}
    if lcu.get("connected"):
        print(f"[LCU]  已连接 | phase={lcu.get('phase')} | queue={lcu.get('queue_id')} | 选中的英雄 id={lcu.get('champion_id')}")
    else:
        print("[LCU]  未连接（客户端没开，或启动方式特殊；只影响选人阶段辅助）")
    live = rep.get("liveclient") or {}
    if live.get("ok"):
        loc = live.get("local") or {}
        print(f"[Live] 已连接 | 模式={live.get('game_mode')} | 对局时间={live.get('game_time', 0):.0f}s | 我={loc.get('champion_name') or loc.get('champion_raw')}"
              f" | 玩家 {len(live.get('players') or [])} 人（其中未匹配英雄名 {live.get('unmatched_champions') or '无'}）")
    else:
        print("[Live] 未连接（不在对局中；进入游戏后重跑/开 --watch）")
    oc = rep.get("ocr") or {}
    if oc.get("ok"):
        print(f"[OCR]  可用（{oc.get('ms')} ms）| 识别: {' / '.join(oc.get('lines') or [])}")
    else:
        print(f"[OCR]  不可用: {oc.get('error') or '识别结果不含测试词'}")
    print("-" * 58)
    for s in saved:
        print("已保存:", s)
    print("-" * 58)
    print("下一步：")
    print("  1) 进入一局海克斯大乱斗后运行:  python -m aramhelper.cli probe --watch")
    print("  2) 正常玩一局（尽量打一次三选一、并等几次阵亡开商店），结束后看 logs/probe/")
    print("  3) 把 logs/probe/ 里的 report_*.json、probe_log_*.jsonl、watch_summary_*.json 和 frames_* 里少量截图留给下一步校准")


def run_probe_once(store: DataStore | None, cfg: dict, write_files: bool = True) -> dict:
    ensure_dirs()
    ts = time.strftime("%Y%m%d_%H%M%S")
    saved: list[str] = []

    cap = capture.Capturer()
    rep: dict = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "probe_ts": ts}

    # 环境
    screens = [(m.get("width"), m.get("height")) for m in cap.monitors[1:]]
    try:
        import ctypes
        sw, sh = ctypes.windll.user32.GetSystemMetrics(0), ctypes.windll.user32.GetSystemMetrics(1)
    except Exception:
        sw = sh = 0
    rep["env"] = {
        "python": sys.version.split()[0], "platform": platform.platform(),
        "screen": f"{sw}x{sh}", "monitors": cap.monitors[1:],
        "monitor_count": len(screens), "dpi": winapi.system_dpi(),
        "foreground": _foreground_brief(),
    }

    # 数据
    if store is not None and store.loaded:
        rep["data"] = {"patch": store.patch, "augments": store.stats.augments,
                       "champions": store.stats.champions, "items": store.stats.items,
                       "detail_version": store.detail_version}

    # 窗口
    game = winapi.find_game_window()
    clients = winapi.find_client_windows()
    rep["windows"] = {
        "game": _win_brief(game) if game else None,
        "clients": [_win_brief(w) for w in clients],
        "foreground": _foreground_brief(),
    }

    # LCU
    lcu_rep: dict = {"connected": False}
    try:
        from .lcu import LcuClient
        client = LcuClient.connect()
        if client is not None:
            brief = client.session_brief()
            summ = client.summoner() or {}
            lcu_rep = {"connected": True, "phase": brief.get("phase"), "queue_id": brief.get("queue_id"),
                       "game_mode": brief.get("game_mode"), "champion_id": brief.get("champion_id"),
                       "champ_select": brief.get("champ_select"),
                       "summoner": f"{summ.get('gameName', '')}#{summ.get('tagLine', '')}".strip("#"),
                       "last_error": client.last_error}
    except Exception as exc:
        lcu_rep = {"connected": False, "error": str(exc)}
    rep["lcu"] = lcu_rep

    # Live Client
    snap = liveclient.fetch(timeout=1.5)
    if snap is not None and snap.players:
        players = _player_brief(store, snap)
        unmatched = [p["champion_raw"] for p in players if not p["champion_id_matched"]]
        loc = snap.local
        rep["liveclient"] = {
            "ok": True, "game_mode": snap.game_mode, "game_time": round(snap.game_time, 1),
            "local": {"champion_raw": loc.champion_name, "summoner": loc.summoner_name,
                      "is_dead": loc.is_dead, "items": loc.items, "level": loc.level} if loc else None,
            "players": players, "unmatched_champions": unmatched,
        }
        if write_files:
            raw_path = PROBE_DIR / f"live_{ts}.json"
            raw_path.write_text(json.dumps(snap.raw, ensure_ascii=False, indent=1), encoding="utf-8")
            saved.append(str(raw_path))
    else:
        rep["liveclient"] = {"ok": False}

    # OCR 自检
    rep["ocr"] = ocr_selftest()

    # 截图
    if write_files:
        try:
            full = cap.grab(cap.monitors[1])
            p = PROBE_DIR / f"screen_{ts}.jpg"
            capture.save_image(full, p, quality=82)
            saved.append(str(p))
        except Exception as exc:
            rep["screen_error"] = str(exc)
        if game is not None:
            try:
                img = cap.grab_client(game)
                p = PROBE_DIR / f"game_{ts}.jpg"
                capture.save_image(img, p, quality=82)
                saved.append(str(p))
            except Exception as exc:
                rep["game_capture_error"] = str(exc)

    # 保存报告
    if write_files:
        text = json.dumps(rep, ensure_ascii=False, indent=2)
        p = PROBE_DIR / f"report_{ts}.json"
        p.write_text(text, encoding="utf-8")
        saved.append(str(p))
    cap.close()
    rep["_saved"] = saved
    return rep


# --------------------------------------------------------------------- watch
def run_probe_watch(store: DataStore | None, cfg: dict) -> int:
    ensure_dirs()
    interval = float(cfg.get("probe", {}).get("interval", 2.5))
    max_card_frames = int(cfg.get("probe", {}).get("max_card_frames", 20))
    max_chat_frames = int(cfg.get("probe", {}).get("max_chat_frames", 25))
    ts = time.strftime("%Y%m%d_%H%M%S")
    frame_dir = PROBE_DIR / f"frames_{ts}"
    frame_dir.mkdir(parents=True, exist_ok=True)
    log_path = PROBE_DIR / f"probe_log_{ts}.jsonl"

    # 先存一份体检
    rep = run_probe_once(store, cfg, write_files=True)
    _print_report(rep, rep.get("_saved") or [])
    print()
    print(f"进入监听模式（每 {interval}s 扫一次）。保持游戏窗口在前台；Ctrl+C 退出。")
    print(f"日志: {log_path}")
    print(f"关键帧: {frame_dir}")
    print("-" * 58)

    cap = capture.Capturer()
    ocr_cfg = cfg.get("ocr", {})
    lang = str(ocr_cfg.get("lang", "zh-Hans"))
    upscale = float(ocr_cfg.get("upscale", 2.0))
    tracker = chat.ChatTracker()

    seen_chat: list[str] = []
    seen_card_lines: list[str] = []
    chat_frames = 0
    card_frames = 0
    last_cards_sig = None
    last_wait_print = 0.0
    counters = {"chat_lines": 0, "pick_lines": 0, "card_screens": 0, "frames": 0}
    logf = log_path.open("a", encoding="utf-8")
    post_pick_n = 0
    offer_active = False
    offer_round = 0
    last_summary_at = 0.0

    def _log(obj: dict) -> None:
        logf.write(json.dumps(obj, ensure_ascii=False) + "\n")
        logf.flush()

    def _write_summary() -> dict:
        summary = {"ts": ts, "counters": counters, "log": str(log_path), "frames_dir": str(frame_dir),
                   "interval": interval, "running": False}
        try:
            (PROBE_DIR / f"watch_summary_{ts}.json").write_text(
                json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
        return summary

    def _remember(store_list: list[str], item: str, keep: int = 120) -> None:
        store_list.append(item)
        if len(store_list) > keep:
            del store_list[: len(store_list) - keep]

    try:
        while True:
            loop_t = time.time()
            win = winapi.find_game_window()
            snap = liveclient.fetch(timeout=1.0)
            if win is None or snap is None or not snap.players:
                if time.time() - last_wait_print > 8.0:
                    last_wait_print = time.time()
                    print(f"[{now_str()}] 等待对局…（未检测到游戏窗口或 Live 数据；请确认已进入海克斯大乱斗且用无边框/窗口化）")
                time.sleep(max(0.2, min(interval, 1.5)))
                continue

            fg = winapi.get_foreground_hwnd()
            if fg != win.hwnd:
                if time.time() - last_wait_print > 8.0:
                    last_wait_print = time.time()
                    print(f"[{now_str()}] 游戏窗口不在前台，暂停扫屏")
                time.sleep(0.4)
                continue

            refs = chat.player_refs(store, snap) if store is not None else []

            # ---------- 聊天区域 ----------
            try:
                img, _off = cap.grab_ratio(win, cfg["regions"]["chat"])
                lines = ocr.recognize(img, lang=lang, upscale=upscale)
                for ln in lines:
                    t = ln.text
                    if not t or t in seen_chat:
                        continue
                    _remember(seen_chat, t)
                    counters["chat_lines"] += 1
                    _log({"ts": time.strftime("%H:%M:%S"), "kind": "chat_ocr", "text": t})
                    if ("选择" in t) or ("质变" in t) or ("已选" in t) or ("selected" in t.lower()) or ("picked" in t.lower()):
                        counters["pick_lines"] += 1
                        extra = {}
                        parsed = chat.parse_pick_line(t)
                        if parsed:
                            extra["parsed"] = {"name": parsed.name, "champion": parsed.champion, "aug": parsed.augment_text}
                            if store is not None:
                                aid, sc = store.match_augment(parsed.augment_text)
                                extra["aug_id"] = aid
                                extra["aug_name"] = store.augment(aid).name if aid else None
                                ref = chat.attribute(parsed.name, parsed.champion, refs, store)
                                extra["attributed_to"] = (ref.name if ref else None)
                                extra["side"] = ("自己" if ref and ref.is_local else
                                                 ("友方" if ref and snap.local and ref.team == snap.local.team else
                                                  ("敌方" if ref else None)))
                        _log({"ts": time.strftime("%H:%M:%S"), "kind": "pick_line", "text": t, **extra})
                        print(f"[{now_str()}] 聊天OCR: {t}")
                        if extra.get("parsed"):
                            print(f"            -> {extra.get('attributed_to') or '未归属'} [{extra.get('side') or '?'}] 海克斯: {extra.get('aug_name') or extra['parsed']['aug']}"
                                  + (f" (匹配度 {sc:.2f})" if store is not None and extra.get('aug_id') else ""))
                        if chat_frames < max_chat_frames:
                            chat_frames += 1
                            try:
                                fimg = cap.grab_client(win)
                                fp = frame_dir / f"chat_{chat_frames:02d}_{time.strftime('%H%M%S')}.jpg"
                                capture.save_image(fimg, fp, quality=80)
                                counters["frames"] += 1
                                _log({"ts": time.strftime("%H:%M:%S"), "kind": "frame_saved", "path": str(fp), "why": "chat_pick"})
                            except Exception:
                                pass
            except Exception as exc:
                print(f"[{now_str()}] 聊天区域 OCR 失败: {exc}")

            # ---------- 卡面区域 ----------
            try:
                img, off = cap.grab_ratio(win, cfg["regions"]["cards"])
                if store is not None:
                    matches, lines = vision.find_cards(img, store, lang=lang, upscale=upscale)
                else:
                    matches, lines = [], ocr.recognize(img, lang=lang, upscale=upscale)
                for m in matches:
                    t = store.augment(m.aug_id)
                    if t is not None:
                        _log({"ts": time.strftime("%H:%M:%S"), "kind": "card_match", "text": m.raw_text,
                              "aug_id": m.aug_id, "aug_name": t.name, "score": round(m.score, 2),
                              "bbox": [round(float(x), 1) for x in m.bbox]})
                if len(matches) >= 2:
                    if not offer_active:
                        offer_active = True
                    counters["card_screens"] += 1
                    sig = tuple(sorted(m.aug_id for m in matches))
                    if sig != last_cards_sig:
                        last_cards_sig = sig
                        names = [f"{store.augment(m.aug_id).name}" for m in matches]
                        tail = f"（仅识别到 {len(matches)}/3 张）" if len(matches) < 3 else ""
                        print(f"[{now_str()}] 卡面OCR(第{min(offer_round, 3) + 1}轮): {' | '.join(names)}{tail}")
                        cid = None
                        if snap.local is not None:
                            cid = store.match_champion(snap.local.champion_name)
                        advice = rating.rate_cards(store, cid, offer_round, [m.aug_id for m in matches], cfg=cfg)
                        for r in advice.ratings:
                            print("            " + rating.format_card_line(r))
                        print("            => " + advice.text)
                        _log({"ts": time.strftime("%H:%M:%S"), "kind": "cards", "round": min(offer_round, 3),
                              "aug_ids": [m.aug_id for m in matches], "names": names, "advice": advice.text})
                        if card_frames < max_card_frames:
                            card_frames += 1
                            try:
                                fimg = cap.grab_client(win)
                                fp = frame_dir / f"cards_{card_frames:02d}_{time.strftime('%H%M%S')}.jpg"
                                capture.save_image(fimg, fp, quality=80)
                                counters["frames"] += 1
                                _log({"ts": time.strftime("%H:%M:%S"), "kind": "frame_saved", "path": str(fp), "why": "cards"})
                            except Exception:
                                pass
                    elif last_cards_sig is None:
                        last_cards_sig = sig
                else:
                    # 记录中心区域出现的陌生文本行（帮助确认卡面文字位置/字体）
                    for ln in lines:
                        t = ln.text
                        if not t or len(t) < 2 or t in seen_card_lines:
                            continue
                        _remember(seen_card_lines, t)
                        _log({"ts": time.strftime("%H:%M:%S"), "kind": "center_ocr", "text": t,
                              "bbox": [round(float(x), 1) for x in ln.bbox]})
                    if last_cards_sig is not None:
                        last_cards_sig = None
                        if offer_active:
                            offer_active = False
                            offer_round += 1
                        # 三选一刚结束：立刻存一张全屏帧（此时商店常已打开、聊天区可能被遮住）
                        try:
                            fimg = cap.grab_client(win)
                            post_pick_n += 1
                            fp = frame_dir / f"post_pick_{post_pick_n:02d}_{time.strftime('%H%M%S')}.jpg"
                            capture.save_image(fimg, fp, quality=80)
                            counters["frames"] += 1
                            _log({"ts": time.strftime("%H:%M:%S"), "kind": "frame_saved", "path": str(fp), "why": "post_pick"})
                        except Exception:
                            pass
            except Exception as exc:
                print(f"[{now_str()}] 卡面区域 OCR 失败: {exc}")

            elapsed = time.time() - loop_t
            if time.time() - last_summary_at >= 10.0:
                last_summary_at = time.time()
                _write_summary()
            time.sleep(max(0.1, interval - elapsed))
    except KeyboardInterrupt:
        print("\n停止监听。")
    finally:
        try:
            logf.close()
        except Exception:
            pass
        try:
            cap.close()
        except Exception:
            pass

    _write_summary()
    print("-" * 58)
    print(f"统计: 聊天行 {counters['chat_lines']} | 选取广播 {counters['pick_lines']} | 卡面帧 {counters['card_screens']} | 保存截图 {counters['frames']}")
    print(f"日志: {log_path}")
    print(f"截图: {frame_dir}")
    print("把 logs/probe 下这次生成的 report / probe_log / watch_summary 和少量截图发我即可做下一步校准。")
    return 0
