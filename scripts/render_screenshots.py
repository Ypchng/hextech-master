"""生成 README 用的界面截图（docs/screenshots/）。

- 侧边栏单独大图（2x，透明底）：卡莎已选台风 + 已出鬼索，展示动态出装/✓/配套思路
- 侧边栏叠在真实三选一截图右侧（还原游戏内位置）：sidebar_on_game.png
主页面各页签截图由 scripts/render_home.py 生成到 logs/draft/，再复制过来。
"""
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

from aramhelper import champguide, theme
from aramhelper.config import load_config
from aramhelper.data import DataStore
from aramhelper.sidebar import SidebarWindow


def _render_sidebar_alpha(payload, cfg, scale: int = 2) -> Image.Image:
    sb = SidebarWindow(copy.deepcopy(cfg))
    sb.apply_state({"visible": True, "rect": (0, 0, 1920, 1080), "sidebar": payload})
    app = QApplication.instance()
    app.processEvents()
    w, h = sb.width(), sb.height()
    img = QImage(w * scale, h * scale, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.scale(scale, scale)
    sb.render(p, QPoint(0, 0))
    p.end()
    tmp = ROOT / "logs" / "draft" / f"_sidebar_alpha_{scale}x.png"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(tmp))
    im = Image.open(tmp).convert("RGBA")
    sb.apply_state({"visible": False})
    return im


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)  # noqa: F841
    theme.set_current("lol" if TAG else "aurora")
    store = DataStore().load()
    cfg = copy.deepcopy(load_config())
    cfg["overlay"]["enabled"] = True
    cfg["overlay"]["sidebar"] = True
    cfg["overlay"]["sidebar_expanded"] = True
    out = ROOT / "docs" / "screenshots"
    out.mkdir(parents=True, exist_ok=True)

    item_map = {v.get("name"): int(k) for k, v in store.items.items() if str(k).isdigit()}
    cid = store.match_champion("卡莎")
    payload = champguide.build_sidebar(
        store, cfg, cid, [1087],
        owned_items=[item_map["鬼索的狂暴之刃"]],
        enemy_ids=[store.match_champion("易"), store.match_champion("皮城女警")],
    )

    # 1) 侧边栏单独大图（2x）
    hi = _render_sidebar_alpha(payload, cfg, 2)
    # 放在深色柔和底上（README 亮/暗主题都清晰，且不会因透明底发虚）
    pad = 28
    bg = Image.new("RGBA", (hi.width + pad * 2, hi.height + pad * 2), (10, 15, 23, 255))
    bg.alpha_composite(hi, (pad, pad))
    bg.convert("RGB").save(out / ("sidebar_expanded" + TAG + ".png"))

    # 2) 叠在真实三选一截图右侧（还原游戏内位置，逻辑分辨率 1706x960）
    one = _render_sidebar_alpha(payload, cfg, 1)
    base_path = ROOT / "logs/probe/frames_20261216_072623/cards_02_072717.jpg"
    if base_path.exists():
        game = Image.open(base_path).convert("RGBA").resize((1706, 960), Image.LANCZOS)
        x = 1706 - one.width - 10
        y = int(960 * 0.13)
        game.alpha_composite(one, (x, y))
        game.convert("RGB").save(out / ("sidebar_on_game" + TAG + ".png"))
    else:
        print("缺少真实对局截图，跳过 sidebar_on_game" + TAG + ".png")

    # 3) 主页面各页签（来自 render_home.py）
    src = ROOT / "logs" / "draft"
    for name in ("home_overview.png", "home_live_picks.png", "home_champions.png",
                 "home_augments.png", "home_settings.png"):
        tagged = name[:-4] + TAG + ".png"
        p = src / tagged
        if p.exists():
            Image.open(p).convert("RGB").save(out / tagged)
    # 4) 选人阶段可交互推荐浮窗（来自 render_draft.py）
    for src_name, dst_name in (("draftwin_follow.png", "draft_window_follow.png"),
                               ("draftwin_preview.png", "draft_window_preview.png"),
                               ("draftwin_collapsed.png", "draft_window_collapsed.png")):
        p = src / (src_name[:-4] + TAG + ".png")
        if p.exists():
            Image.open(p).convert("RGB").save(out / (dst_name[:-4] + TAG + ".png"))
    print("screenshots ->", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
