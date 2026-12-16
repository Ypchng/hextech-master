"""命令行入口：
  python -m aramhelper.cli fetch-data [--force]
  python -m aramhelper.cli demo [--champion 10] [--augments 1054,1205,2009] [--round 0] [--picked ...]
  python -m aramhelper.cli draft [--live] [--champions 塔姆,凯尔] [--team 斯莫德] [--top 15]
  python -m aramhelper.cli archetypes [--champion 塔姆]
  python -m aramhelper.cli probe [--watch] [--interval 2.5]
  python -m aramhelper.cli app [--console]
  python -m aramhelper.cli home            # 主页面（推荐：助手启停 / 对局实时 / 海克斯图鉴 / 英雄流派 / 设置）
  python -m aramhelper.cli live [--json] [--watch]  # 对局实时：本人血量/属性 + 双方装备/等级/技能/阵亡
  python -m aramhelper.cli shortcut [--name 海克斯大乱斗助手] [--remove]
  python -m aramhelper.cli autostart [--remove] [--status]
  python -m aramhelper.cli auto [--once] [--stop] [--status] [--poll 3.0]
"""
from __future__ import annotations

import argparse
import json
import sys
import time

from . import __version__
from .config import load_config
from .data import DataMissing, DataStore


def load_store(cfg: dict) -> DataStore:
    store = DataStore()
    store.load()
    for text, aid in (cfg.get("augment_aliases") or {}).items():
        try:
            store.add_augment_alias(str(text), int(aid))
        except Exception:
            continue
    return store


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="aramhelper", description="LOL 海克斯大乱斗本地小助手（只读本地接口 + 屏幕识别）")
    p.add_argument("--version", action="version", version=f"aramhelper {__version__}")
    sub = p.add_subparsers(dest="cmd")

    pf = sub.add_parser("fetch-data", help="下载/更新海克斯与英雄数据")
    pf.add_argument("--force", action="store_true", help="强制重新下载")

    pd = sub.add_parser("demo", help="离线演示：评分 / 出装 / 敌方评估")
    pd.add_argument("--champion", default=None, help="英雄（中文名 / 称号 / 英文名 / 数字id），默认 10=凯尔")
    pd.add_argument("--augments", default=None, help="三张海克斯，逗号分隔（名字或 id），不填则自动挑三张")
    pd.add_argument("--round", dest="round_index", type=int, default=0, help="第几轮选择，0..3（默认 0）")
    pd.add_argument("--picked", default=None, help="已选海克斯（逗号分隔），用于后续轮次演示")

    pp = sub.add_parser("probe", help="环境探针 / 一局验证采集")
    pp.add_argument("--watch", action="store_true", help="进入对局后持续采集聊天/卡面 OCR 并保存关键帧")
    pp.add_argument("--interval", type=float, default=None, help="watch 模式扫描间隔秒数（默认取 config）")

    pdft = sub.add_parser("draft", help="选人阶段：给可选英雄生成「英雄+海克斯+核心装」组合并排序")
    pdft.add_argument("--live", action="store_true", help="读取当前 LCU 选人 session（在选人界面时用）")
    pdft.add_argument("--champions", default=None, help="候选英雄（名字/称号/英文名/id，逗号分隔）离线模拟")
    pdft.add_argument("--team", default=None, help="队友英雄（逗号分隔），用于搭配加成")
    pdft.add_argument("--top", type=int, default=None, help="显示全英雄最强的 N 个组合（离线榜单）")

    par = sub.add_parser("archetypes", help="查看某英雄的几个流派（核心装/成型路线/选取率/胜率）")
    par.add_argument("--champion", default="塔姆", help="英雄（中文名 / 称号 / 英文名 / id），默认 塔姆")

    pa = sub.add_parser("app", help="启动助手（透明浮窗 + 托盘图标）")
    pa.add_argument("--console", action="store_true", help="不开浮窗，仅在终端打印识别结果（建议先用这个验证）")

    ph = sub.add_parser("home", aliases=["gui"], help="打开主页面：助手启停 / 对局实时 / 海克斯图鉴 / 英雄流派 / 设置")
    ph.add_argument("--smoke", default=None, help=argparse.SUPPRESS)

    plv = sub.add_parser("live", help="对局实时：本人血量/属性/装备 + 双方装备/等级/召唤师技能/阵亡（官方本地只读接口）")
    plv.add_argument("--json", action="store_true", help="输出 JSON")
    plv.add_argument("--watch", action="store_true", help="持续刷新（Ctrl+C 退出）")
    plv.add_argument("--interval", type=float, default=1.5, help="watch 刷新间隔秒数（默认 1.5）")

    psc = sub.add_parser("shortcut", help="在桌面创建「海克斯大乱斗助手」启动图标（无黑窗口，带托盘图标）")
    psc.add_argument("--name", default="海克斯大乱斗助手", help="桌面图标名称")
    psc.add_argument("--remove", action="store_true", help="删除桌面图标")

    pas = sub.add_parser("autostart", help="开机自启（登录后静默守护，游戏启动自动拉助手）")
    pas.add_argument("--remove", action="store_true", help="取消开机自启")
    pas.add_argument("--status", action="store_true", help="查看是否已安装开机自启")

    pau = sub.add_parser("auto", help="随游戏启停守护（一般由桌面图标/开机自启在后台拉起）")
    pau.add_argument("--once", action="store_true", help="本次游戏退出后守护也退出（调试用）")
    pau.add_argument("--poll", type=float, default=None, help="检查间隔秒数（默认取 config.auto.poll_seconds）")
    pau.add_argument("--stop", action="store_true", help="停止正在运行的守护与助手进程")
    pau.add_argument("--status", action="store_true", help="查看助手进程是否在运行")

    return p


def _parse_champ_list(store: DataStore, text: str | None) -> list[int]:
    """逗号分隔的英雄（名字/称号/英文名/id）→ id 列表，保持顺序去重。"""
    out: list[int] = []
    for part in (text or "").replace("，", ",").split(","):
        part = part.strip()
        if not part:
            continue
        cid = store.match_champion(part)
        if cid is None:
            try:
                n = int(part)
                if n in store.champions:
                    cid = n
            except Exception:
                cid = None
        if cid is None:
            print(f"[忽略] 无法识别的英雄: {part}")
            continue
        if cid not in out:
            out.append(cid)
    return out


def _run_draft(args, store: DataStore, cfg: dict) -> int:
    from . import draft as draft_mod

    team = _parse_champ_list(store, args.team)
    # 离线榜单：全英雄最强的 N 个组合
    if args.top:
        combos = draft_mod.top_combos(store, n=int(args.top), team_ids=team, cfg=cfg)
        print(f"== 全英雄最强组合 Top {len(combos)}（海克斯大乱斗 {store.patch}，数据 AramMeta）==")
        for c in combos:
            print("\n".join(draft_mod.combo_lines(c)))
        return 0
    # 离线模拟：指定候选英雄（如自己这局长凳）
    if args.champions:
        ids = _parse_champ_list(store, args.champions)
        combos = draft_mod.rank_combos(store, ids, team_ids=team, cfg=cfg)
        if not combos:
            print("没有可评估的英雄（检查英雄名或样本量）。")
            return 1
        print(f"== 候选英雄组合排行（{len(combos)} 个，数据 AramMeta {store.patch}）==")
        for c in combos:
            print("\n".join(draft_mod.combo_lines(c)))
        print("\n粗估胜率 = 英雄基础胜率 + 25%×三档海克斯上限 + 50%×队友搭配；上限是条件统计的折价估算，不是精确预测。")
        return 0
    # 实时：读 LCU 选人 session
    from .lcu import LcuClient, parse_select_state

    client = LcuClient.connect()
    if client is None:
        print("未发现英雄联盟客户端（LCU 未运行）。离线用法：")
        print("  python -m aramhelper.cli draft --champions 塔姆,凯尔 --team 斯莫德")
        print("  python -m aramhelper.cli draft --top 15")
        return 1
    phase = client.phase()
    if phase != "ChampSelect":
        print(f"当前不在选人阶段（LCU phase={phase!r}）。进入海克斯大乱斗选人后再运行 draft；"
              "或先用 --champions 离线模拟。")
        return 1
    sess = client.champ_select_session()
    state = parse_select_state(sess, "ChampSelect")
    path = draft_mod.save_select_debug(sess, state)
    if state is None or not state.candidates:
        print(f"选人 session 里没有解析到可选英雄（字段可能不同）。session 摘要已存: {path}")
        return 1
    combos = draft_mod.rank_combos(store, state.candidates, team_ids=state.team_ids, cfg=cfg)
    print(f"自己={state.local_champion_id} 长凳={state.bench_ids} 队友={state.team_ids}；session 摘要 -> {path}")
    for c in combos:
        print("\n".join(draft_mod.combo_lines(c, local_id=state.local_champion_id)))
    return 0


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    cfg = load_config()
    if not args.cmd:
        parser.print_help()
        return 0

    if args.cmd == "fetch-data":
        from .fetch_data import fetch_all
        return 0 if fetch_all(force=bool(args.force)) else 1

    if args.cmd == "shortcut":
        from . import shortcut
        if args.remove:
            path = shortcut.desktop_shortcut_path(args.name)
            if path and path.exists():
                try:
                    path.unlink()
                    print(f"已删除桌面图标: {path}")
                    return 0
                except Exception as exc:
                    print(f"删除失败: {exc}")
                    return 1
            print("桌面没有这个图标（可能已删除）。")
            return 0
        ok, msg = shortcut.create_desktop_shortcut(args.name)
        if ok:
            print(f"已创建桌面图标: {msg}")
            print("双击它会在后台启动助手（右下角托盘出现图标，没有黑窗口）；之后进选人/对局会自动显示提示。")
            print("想开机后完全不用点图标、游戏一开就自动就绪: python -m aramhelper.cli autostart")
            return 0
        print(f"创建失败: {msg}")
        return 1

    if args.cmd == "autostart":
        from . import shortcut
        if args.status:
            on = shortcut.startup_shortcut_installed()
            print("开机自启: " + ("已安装" if on else "未安装"))
            return 0
        if args.remove:
            ok, msg = shortcut.remove_startup_shortcut()
            print(msg)
            return 0 if ok else 1
        ok, msg = shortcut.install_startup_shortcut()
        if ok:
            print(f"已安装开机自启: {msg}")
            print("以后登录 Windows 就会静默等待英雄联盟启动并自动打开助手；取消: python -m aramhelper.cli autostart --remove")
            return 0
        print(f"安装失败: {msg}")
        return 1

    if args.cmd == "auto":
        from . import auto as auto_mod
        if args.stop:
            killed = auto_mod.stop_all()
            if not killed:
                print("没有正在运行的助手进程。")
            else:
                for k in killed:
                    print(f"已停止 {k['role']} 进程 pid={k['pid']}")
            return 0
        if args.status:
            procs = auto_mod.find_helper_processes()
            if not procs:
                print("没有正在运行的助手进程。")
            for pinfo in procs:
                print(f"{pinfo['role']} 运行中 pid={pinfo['pid']}")
            print("英雄联盟进程: " + ("运行中" if auto_mod.league_running() else "未运行"))
            return 0
        return auto_mod.run_auto(cfg, once=bool(args.once), poll=args.poll)

    if args.cmd == "probe":
        import logging
        logging.basicConfig(level=logging.WARNING)
        from .probe import _print_report, run_probe_once, run_probe_watch
        from . import winapi
        winapi.enable_dpi_awareness()
        if args.interval:
            cfg.setdefault("probe", {})["interval"] = float(args.interval)
        store: DataStore | None
        try:
            store = load_store(cfg)
        except DataMissing as exc:
            print(f"[提示] {exc}（探针仍可运行，但不做海克斯名匹配）")
            store = None
        if args.watch:
            return run_probe_watch(store, cfg)
        rep = run_probe_once(store, cfg, write_files=True)
        _print_report(rep, rep.get("_saved") or [])
        return 0

    if args.cmd == "live":
        from . import gameinfo, liveclient
        from .data import DataStore as _DataStore
        try:
            store = load_store(cfg)
        except DataMissing as exc:
            if not args.json:
                print(f"[提示] {exc}（仍可读取对局，但英雄/装备名无法本地化）")
            store = _DataStore()
        if not args.watch:
            snap = liveclient.fetch(timeout=1.2)
            view = gameinfo.empty_live_view() if snap is None else gameinfo.build_live_view(store, snap)
            if args.json:
                print(json.dumps(gameinfo.view_to_dict(view), ensure_ascii=False, indent=2))
            else:
                print(gameinfo.format_view_text(view))
            return 0 if view.available else 1
        try:
            while True:
                snap = liveclient.fetch(timeout=1.2)
                view = gameinfo.empty_live_view() if snap is None else gameinfo.build_live_view(store, snap)
                if args.json:
                    print(json.dumps(gameinfo.view_to_dict(view), ensure_ascii=False))
                else:
                    print(gameinfo.format_view_text(view))
                    print("-" * 60)
                time.sleep(max(0.3, float(args.interval or 1.5)))
        except KeyboardInterrupt:
            return 0

    if args.cmd in ("home", "gui"):
        try:
            store = load_store(cfg)
        except DataMissing as exc:
            print(str(exc))
            return 2
        from .app import setup_logging
        setup_logging(console=False)
        from .home import run_home
        return run_home(store, cfg, smoke_png=args.smoke)

    if args.cmd in ("demo", "app", "draft", "archetypes"):
        try:
            store = load_store(cfg)
        except DataMissing as exc:
            print(str(exc))
            return 2
        if args.cmd == "demo":
            from .demo import run_demo
            return run_demo(store, cfg, champion=args.champion, augments=args.augments,
                            round_index=int(args.round_index), picked=args.picked)
        if args.cmd == "draft":
            return _run_draft(args, store, cfg)
        if args.cmd == "archetypes":
            from . import archetypes as arch_mod
            ids = _parse_champ_list(store, args.champion)
            if not ids:
                print("无法识别英雄。")
                return 1
            cid = ids[0]
            archs = arch_mod.list_archetypes(store, cid, cfg)
            ch = store.champion(cid)
            cname = ch.name if ch else f"#{cid}"
            if not archs:
                print(f"{cname} 暂无流派数据（详情未缓存且下载失败，或该英雄没有出装分组）。")
                return 1
            print(f"{cname} 的流派（AramMeta {store.patch}，按选取率排序）：")
            for a in archs:
                tail = list(a.continuation[:2]) + ([a.boots] if a.boots else [])
                print(f"  #{a.rank} {a.name}（{a.tag}）选{a.pick * 100:.0f}% 胜{a.wr * 100:.1f}% "
                      f"lift {__import__('aramhelper.paths', fromlist=['fmt_pct']).fmt_pct(a.lift)} "
                      f"({a.games} 局)")
                print(f"      核心 {' + '.join(a.core)}" + (f" → {' → '.join(tail)}" if tail else ""))
            return 0

        # app
        from .app import HelperWorker, run_console, setup_logging
        setup_logging(console=bool(args.console))
        if args.console:
            return run_console(store, cfg)
        try:
            from .overlay import run_overlay
        except Exception as exc:
            print(f"无法加载 PySide6 浮窗（{exc}）。可先用: python -m aramhelper.cli app --console")
            return 2
        from . import winapi
        if not winapi.acquire_mutex(r"Local\AramHelperApp"):
            print("助手已经在运行（看系统托盘图标），不重复启动；要退出请在托盘右键。")
            return 0
        rc = run_overlay(lambda emit: HelperWorker(store, cfg, emit=emit, console=False), cfg)
        return int(rc)

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
