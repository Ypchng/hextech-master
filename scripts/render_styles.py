"""离线渲染三种流派面板皮肤并叠加到真实三选一截图上（生成 logs/draft/style_options.png）。

用法：python scripts/render_styles.py
依赖：logs/probe/frames_20261216_072623/cards_02_072717.jpg（真实对局三选一截图）与缓存数据。
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TAG = "_lol" if os.environ.get("ARAM_THEME", "").strip().lower() == "lol" else ""

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication
from PIL import Image, ImageDraw, ImageFont

from aramhelper import archetypes as arch_mod
from aramhelper import theme
from aramhelper.data import DataStore
from aramhelper.overlay import OverlayWindow

STYLE_LABEL = {
    "hextech": "A · 海克斯切角（切角青线 + 菱形排名）",
    "glass": "B · 极光琉璃（独立玻璃卡 + 奖牌 + 数据胶囊）",
    "hud": "C · 斜切 HUD（无底板斜带 + 大号编号，最轻量）",
}


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)   # noqa: F841  (需要保活)
    theme.set_current("lol" if TAG else "aurora")
    store = DataStore().load()
    base_path = ROOT / "logs/probe/frames_20261216_072623/cards_02_072717.jpg"
    if not base_path.exists():
        print(f"缺少截图素材: {base_path}")
        return 1
    base = Image.open(base_path).convert("RGBA")
    W_PHYS, H_PHYS = base.size
    DPR = 1.5
    W, H = W_PHYS / DPR, H_PHYS / DPR
    win = OverlayWindow({})
    out_dir = ROOT / "logs/draft"
    out_dir.mkdir(parents=True, exist_ok=True)

    sheets = []
    with tempfile.TemporaryDirectory() as td:
        for style in ("hextech", "glass", "hud"):
            st = arch_mod.overlay_state(store, 223, {"archetypes": {"style": style}})
            img = QImage(W_PHYS, H_PHYS, QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(Qt.GlobalColor.transparent)
            p = QPainter(img)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            p.scale(DPR, DPR)
            win._paint_archetypes(p, W, H, st)
            p.end()
            tmp = os.path.join(td, f"panel_{style}.png")
            img.save(tmp)
            comp = Image.alpha_composite(base, Image.open(tmp).convert("RGBA"))
            comp.convert("RGB").save(out_dir / f"style_{style}_on_game{TAG}.png")
            crop = comp.crop((0, 0, 660, 580)).convert("RGB")
            full = comp.convert("RGB").resize((1040, 585), Image.LANCZOS)
            sheets.append((style, crop, full))

    try:
        font = ImageFont.truetype(r"C:/Windows/Fonts/msyhbd.ttc", 26)
    except Exception:
        font = ImageFont.load_default()
    row_h = 640
    sheet = Image.new("RGB", (660 + 1040 + 20, row_h * 3 + 20), (10, 12, 16))
    dr = ImageDraw.Draw(sheet)
    for i, (style, crop, full) in enumerate(sheets):
        y = 10 + i * row_h
        dr.text((14, y + 4), STYLE_LABEL[style], font=font, fill=(240, 220, 160))
        sheet.paste(crop, (0, y + 42))
        sheet.paste(full, (670, y + 26))
    sheet.save(out_dir / ("style_options" + TAG + ".png"))
    print("preview ->", out_dir / ("style_options" + TAG + ".png"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
