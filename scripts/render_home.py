"""离屏渲染主页面各页签截图（logs/draft/home_*.png），用于自检布局/配色。

用法：python scripts/render_home.py
"""
import copy
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TAG = "_lol" if os.environ.get("ARAM_THEME", "").strip().lower() == "lol" else ""

from PySide6.QtWidgets import QApplication

from aramhelper import home as home_mod
from aramhelper import theme
from aramhelper import liveclient, winapi
from aramhelper.config import load_config
from aramhelper.data import DataStore
from aramhelper.overlay import _ui_font


def _pump(app, times: int = 4) -> None:
    for _ in range(times):
        app.processEvents()


def _find_aug(store, text: str) -> int:
    for aid, a in store.augments.items():
        if text in a.name:
            return aid
    raise KeyError(text)


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setFont(_ui_font(10))
    store = DataStore().load()
    cfg = copy.deepcopy(load_config())
    cfg.setdefault("home", {})["auto_start"] = False
    cfg.setdefault("ui", {})["theme"] = "lol" if TAG else "aurora"
    theme.set_current(cfg["ui"]["theme"])
    # 截图时不抢占单实例互斥量、不启动真实助手线程
    winapi.acquire_mutex = lambda name: True  # type: ignore[assignment]

    win = home_mod.HomeWindow(store, cfg)
    win.resize(1220, 780)
    win.show()
    _pump(app)
    out = ROOT / "logs" / "draft"
    out.mkdir(parents=True, exist_ok=True)
    win.grab().save(str(out / ("home_overview" + TAG + ".png")))

    # ---------- 海克斯图鉴（默认 + 属性标签筛选 + 详情）
    bees = _find_aug(store, "小蜜蜂")
    win.goto_augment(bees)
    _pump(app)
    win.grab().save(str(out / ("home_augments" + TAG + ".png")))

    win.goto_page(win.idx_augs)
    win.page_augs.set_tags(["atkspd"])
    _pump(app)
    win.grab().save(str(out / ("home_augments_tagfilter" + TAG + ".png")))

    win.goto_augment(_find_aug(store, "全凭身法"))
    _pump(app)
    win.grab().save(str(out / ("home_augment_fullbody" + TAG + ".png")))

    # ---------- 英雄流派（卡莎 / 婕拉双定位 / 定位筛选）
    kaisa = store.match_champion("卡莎")
    win.goto_champion(kaisa)
    _pump(app)
    win.grab().save(str(out / ("home_champions" + TAG + ".png")))
    win.page_champs.scroll.verticalScrollBar().setValue(
        win.page_champs.scroll.verticalScrollBar().maximum())
    _pump(app)
    win.grab().save(str(out / ("home_champions_bottom" + TAG + ".png")))

    zyra = store.match_champion("婕拉")
    win.goto_champion(zyra)
    _pump(app)
    win.grab().save(str(out / ("home_champions_zyra" + TAG + ".png")))

    win.goto_page(win.idx_champs)
    win.page_champs.set_roles(["Support"])
    _pump(app)
    win.grab().save(str(out / ("home_champions_roles" + TAG + ".png")))
    win.page_champs.clear_roles()

    jarvan = store.match_champion("嘉文四世")
    win.goto_champion(jarvan)
    _pump(app)
    win.grab().save(str(out / ("home_champions_jarvan" + TAG + ".png")))

    # ---------- 对局实时（真实样本在时用真实样本，否则用空状态）
    win.goto_page(win.idx_live)
    samples = sorted((ROOT / "logs" / "probe").glob("live_*.json"))
    if samples:
        try:
            raw = json.loads(samples[-1].read_text(encoding="utf-8"))
            snap = liveclient.parse(raw)
            win.page_live._show_empty()      # 先切回空态，确保下方重建被绘到
            _pump(app)
            win.page_live.show_snapshot(snap)
            _pump(app, 12)
            win.grab().save(str(out / ("home_live" + TAG + ".png")))
            # 带「本人已选（三选一点击推断）」的视图：核心玩法 + 后续优先 + 本英雄可刷海克斯/流派
            from types import SimpleNamespace
            win.worker = SimpleNamespace(self_pick_records=lambda: [
                {"aug_id": 1029, "source": "click", "at": 0.0},
            ])
            try:
                win.page_live.show_snapshot(snap)
                _pump(app)
                win.grab().save(str(out / ("home_live_picks" + TAG + ".png")))
            finally:
                win.worker = None
        except Exception as exc:  # pragma: no cover
            print("渲染对局样本失败:", exc)
    win.page_live._show_empty()
    _pump(app)
    win.grab().save(str(out / ("home_live_empty" + TAG + ".png")))

    # ---------- 设置
    win.goto_page(win.idx_settings)
    _pump(app)
    win.grab().save(str(out / ("home_settings" + TAG + ".png")))

    win.stop_assistant()
    print("screens ->", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
