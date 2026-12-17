"""离屏渲染选人推荐浮窗（极光玻璃）：展开跟随 / 预览他人 / 收起胶囊，生成 logs/draft/draftwin_*.png。"""
import copy
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TAG = "_lol" if os.environ.get("ARAM_THEME", "").strip().lower() == "lol" else ""

from PIL import Image
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication

from aramhelper import draft, lcu, theme
from aramhelper.config import load_config
from aramhelper.data import DataStore
from aramhelper.draftwin import DraftWindow


def _session():
    return {
        "localPlayerCellId": 2,
        "myTeam": [
            {"cellId": 1, "championId": 0, "championPickIntent": 901},
            {"cellId": 2, "championId": 0, "championPickIntent": 223},
            {"cellId": 3, "championId": 21, "championPickIntent": 0},
            {"cellId": 4, "championId": 0, "championPickIntent": 0},
        ],
        "benchChampions": [{"championId": 10, "enabled": True}, {"championId": 22, "enabled": True},
                           {"championId": 157, "enabled": True}],
    }


def _grab(win: DraftWindow, out: Path) -> None:
    QApplication.instance().processEvents()
    w, h = win.width(), win.height()
    img = QImage(w * 2, h * 2, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.scale(2, 2)
    win.render(p, QPoint(0, 0))
    p.end()
    tmp = out.parent / "_draftwin_tmp.png"
    img.save(str(tmp))
    im = Image.open(tmp).convert("RGBA")
    # 叠在深色柔和底上便于查看（窗外透明）
    bg = Image.new("RGBA", (im.width + 48, im.height + 48), (14, 24, 34, 255))
    bg.alpha_composite(im, (24, 24))
    bg.convert("RGB").save(out)


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    store = DataStore().load()
    cfg = copy.deepcopy(load_config())
    cfg.setdefault("ui", {})["theme"] = "lol" if TAG else "aurora"
    theme.set_current(cfg["ui"]["theme"])
    st = lcu.parse_select_state(_session())
    payload = draft.overlay_state(store, st, cfg)
    payload["session"] = 1
    out = ROOT / "logs" / "draft"
    out.mkdir(parents=True, exist_ok=True)
    win = DraftWindow(cfg)
    state = {"visible": True, "rect": (0, 0, 1600, 900), "draft": payload}
    win.apply_state(state)
    app.processEvents()
    win.grab()
    _grab(win, out / ("draftwin_follow" + TAG + ".png"))

    # 预览非当前英雄（长凳里的卡莎/其他）
    hero = next((h for h in payload["heroes"] if not h.get("is_local")), None)
    if hero is not None:
        win.preview_hero(hero["id"])
        app.processEvents()
        win.grab()
        _grab(win, out / ("draftwin_preview" + TAG + ".png"))
        win.preview_hero(None)
        app.processEvents()
        win.grab()

    # 收起胶囊
    win.set_collapsed(True)
    app.processEvents()
    win.grab()
    _grab(win, out / ("draftwin_collapsed" + TAG + ".png"))
    win.apply_state({"visible": False})
    print("drafts ->", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
