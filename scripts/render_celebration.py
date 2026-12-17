"""生成神卡高光时刻的关键帧截图（docs/screenshots/）。

- celebration_t3.png：真实三选一画面上叠 T3 封神时刻（爆发帧，落章在中间卡位）
- celebration_t2.png：T2 命定神卡爆发帧（更克制的金色落章）
- celebration_phases.png：同一张 T3 的三个阶段（屏息 → 爆发 → 余韵）对比条
- sidebar_highlights.png：展开侧边栏「本局高光 / 联动 1/2」叠在游戏画面右侧
"""
import copy
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw, ImageFont
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication

from aramhelper import celebrate, champguide, knowledge
from aramhelper.config import load_config
from aramhelper.data import DataStore
from aramhelper.overlay import OverlayWindow
from aramhelper.sidebar import SidebarWindow

W, H = 1706, 960
BASE = ROOT / "logs/probe/frames_20261216_072623/cards_02_072717.jpg"
OUT = ROOT / "docs/screenshots"


def _base() -> Image.Image:
    im = Image.open(BASE).convert("RGBA")
    if im.size != (W, H):
        im = im.resize((W, H), Image.LANCZOS)
    return im


def _cel(store, cfg, cname, picks, aid, center):
    kb = knowledge.get_kb()
    cid = store.match_champion(cname)
    before = [x for x in picks if x != aid]
    cel = dict(celebrate.classify_pick(store, kb, cid, aid, picks_before=before, cfg=cfg))
    cel["start"] = 0.0
    cel["duration"] = float(cel.get("duration") or celebrate.T2_DURATION)
    cel["until"] = cel["duration"]
    cel["center"] = dict(center)
    return cel


def _overlay_alpha(cel: dict, t: float) -> Image.Image:
    img = QImage(W, H, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    win = OverlayWindow({"overlay": {}})
    win._paint_celebration(p, float(W), float(H), cel, t)
    p.end()
    tmp = ROOT / "logs/draft/_cel_tmp.png"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(tmp))
    return Image.open(tmp).convert("RGBA")


def _frame_on_game(cel: dict, t: float) -> Image.Image:
    base = _base()
    base.alpha_composite(_overlay_alpha(cel, t))
    return base


def _sidebar_alpha(payload: dict, cfg: dict, scale: int = 2) -> Image.Image:
    sb = SidebarWindow(copy.deepcopy(cfg))
    sb.apply_state({"visible": True, "rect": (0, 0, 1920, 1080), "sidebar": payload})
    QApplication.instance().processEvents()
    w, h = sb.width(), sb.height()
    img = QImage(w * scale, h * scale, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.scale(scale, scale)
    sb.render(p, QPoint(0, 0))
    p.end()
    tmp = ROOT / "logs/draft/_sb_hl_tmp.png"
    img.save(str(tmp))
    sb.apply_state({"visible": False})
    return Image.open(tmp).convert("RGBA")


def _font(size: int, bold: bool = False):
    for path in (r"C:/Windows/Fonts/msyhbd.ttc" if bold else r"C:/Windows/Fonts/msyh.ttc",
                 r"C:/Windows/Fonts/simhei.ttf"):
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    return ImageFont.load_default()


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)  # noqa: F841
    store = DataStore().load()
    cfg = copy.deepcopy(load_config())
    cfg["overlay"]["enabled"] = True
    cfg["overlay"]["sidebar"] = True
    cfg["overlay"]["sidebar_expanded"] = True
    cfg.setdefault("celebration", {})
    cfg["celebration"]["enabled"] = True
    cfg["celebration"]["sound"] = True
    OUT.mkdir(parents=True, exist_ok=True)
    mid = {"cx": 853.0, "top": 182.0, "w": 256.0, "h": 468.0}
    right = {"cx": 1172.0, "top": 182.0, "w": 256.0, "h": 468.0}

    # 1) T3 封神时刻（卡莎 · 小蜜蜂核心）爆发帧
    t3 = _cel(store, cfg, "卡莎", [3086], 3086, mid)
    burst_t = 0.78
    _frame_on_game(t3, burst_t).convert("RGB").save(OUT / "celebration_t3.png")

    # 2) T2 命定神卡（阿狸 · 无限循环往复）爆发帧
    t2 = _cel(store, cfg, "阿狸", [1388], 1388, mid)
    _frame_on_game(t2, 0.72).convert("RGB").save(OUT / "celebration_t2.png")

    # 3) T3 三阶段对比条（屏息 / 爆发 / 余韵）
    phases = [(0.25, "屏息 0.25s"), (burst_t, "爆发 0.78s"), (1.38, "余韵 1.38s")]
    fw, fh = 568, 320
    gap, band = 10, 46
    strip = Image.new("RGB", (fw * 3 + gap * 4, fh + band + gap * 2), (10, 15, 23))
    dr = ImageDraw.Draw(strip)
    font = _font(18, True)
    for i, (tt, label) in enumerate(phases):
        fr = _frame_on_game(t3, tt).convert("RGB").resize((fw, fh), Image.LANCZOS)
        x = gap + i * (fw + gap)
        strip.paste(fr, (x, gap))
        dr.text((x + 4, gap + fh + 10), label, fill=(255, 224, 156), font=font)
    strip.save(OUT / "celebration_phases.png")

    # 4) 侧边栏本局高光（易已选 秘术冲拳 → 封神×1 + 联动 1/2 差 虚幻武器）
    yi = store.match_champion("易")
    payload = champguide.build_sidebar(store, cfg, yi, [1058])
    # 叠在游戏画面右侧（1x）
    sb1 = _sidebar_alpha(payload, cfg, 1)
    game = _base()
    game.alpha_composite(sb1, (W - sb1.width - 10, int(H * 0.13)))
    game.convert("RGB").save(OUT / "sidebar_highlights_on_game.png")
    # 2x 大图（深色底）
    hi = _sidebar_alpha(payload, cfg, 2)
    pad = 24
    bg = Image.new("RGBA", (hi.width + pad * 2, hi.height + pad * 2), (10, 15, 23, 255))
    bg.alpha_composite(hi, (pad, pad))
    bg.convert("RGB").save(OUT / "sidebar_highlights.png")

    print("saved:", [p.name for p in OUT.glob("celebration_*.png")] + ["sidebar_highlights.png",
                                                                       "sidebar_highlights_on_game.png"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
