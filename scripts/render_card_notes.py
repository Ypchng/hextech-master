"""离线渲染「三选一卡面徽章 + 知识库提醒条 + 流派面板」预览图。

生成 logs/draft/card_notes_preview.png，用来检查：
- ⚠ 无效（红）/ ⚠ 注意（琥珀）/ ★ 绝配（青绿）提醒条的位置、配色与层级；
- 与卡面评分徽章、左侧流派面板是否重叠。

用法：python scripts/render_card_notes.py
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication
from PIL import Image, ImageDraw, ImageFont

from aramhelper import archetypes as arch_mod
from aramhelper import knowledge, rating
from aramhelper.data import DataStore
from aramhelper.overlay import OverlayWindow
from aramhelper.paths import fmt_pct

W, H = 1280, 720


def find_aug(store: DataStore, text: str) -> int:
    for aid, aug in store.augments.items():
        if text in aug.name:
            return aid
    raise KeyError(text)


def find_champ(store: DataStore, name: str) -> int:
    cid = store.match_champion(name)
    if cid is None:
        raise KeyError(name)
    return cid


def make_state(store: DataStore, kb, cid: int, aug_names: list[str], style: str = "hextech",
               banner: str | None = None) -> dict:
    ids = [find_aug(store, n) for n in aug_names]
    advice = rating.rate_cards(store, cid, 0, ids, cfg={"knowledge": {"card_notes": True}})
    xs = [W * 0.30, W * 0.52, W * 0.74]
    top = H * 0.40
    badges = []
    for i, m_id in enumerate(ids):
        r = next((x for x in advice.ratings if x.aug.id == m_id), None)
        if r is None:
            continue
        if r.rank == 1:
            text, kind = f"#1 推荐 {fmt_pct(r.score)}", "best"
        elif r.score < -0.01:
            text, kind = f"#{r.rank} {fmt_pct(r.score)}", "low"
        else:
            text, kind = f"#{r.rank} {fmt_pct(r.score)}", "second"
        b = {"cx": xs[i], "top": top, "text": text, "kind": kind, "aug_id": m_id}
        note = kb.card_note(cid, m_id)
        if note and note.get("short"):
            b["warn"] = note["short"]
            b["warn_kind"] = note.get("severity", "caution")
        badges.append(b)
    arch = arch_mod.overlay_state(store, cid, {"archetypes": {"style": style}})
    state = {"visible": True, "badges": badges, "archetypes": arch, "build_lines": [], "toast": None}
    if banner:
        state["banner"] = {"text": banner, "warn": True, "y": top + 240}
    return state


def backdrop() -> Image.Image:
    """模拟游戏画面：深蓝渐变 + 三张卡位底框。"""
    im = Image.new("RGBA", (W, H), (12, 22, 36, 255))
    dr = ImageDraw.Draw(im, "RGBA")
    for y in range(H):
        t = y / float(H)
        r = int(14 + 10 * (1 - abs(t - 0.5) * 2))
        g = int(24 + 10 * (1 - abs(t - 0.5) * 2))
        b = int(38 + 12 * (1 - abs(t - 0.5) * 2))
        dr.line([(0, y), (W, y)], fill=(r, g, b, 255))
    for cx in (W * 0.30, W * 0.52, W * 0.74):
        dr.rounded_rectangle([cx - 130, H * 0.26, cx + 130, H * 0.26 + 250], radius=12,
                             fill=(40, 52, 70, 120), outline=(70, 86, 112, 110), width=2)
    return im


def render(win: OverlayWindow, state: dict, out: Path) -> None:
    win._state = state
    win._dpr = 1.0
    win._geom = (0, 0, W, H)
    win.resize(W, H)
    pix = QPixmap(W, H)
    pix.fill(Qt.GlobalColor.transparent)
    win.render(pix)
    with tempfile.TemporaryDirectory() as td:
        fg_path = Path(td) / "fg.png"
        pix.save(str(fg_path))
        fg = Image.open(fg_path).convert("RGBA")
        comp = Image.alpha_composite(backdrop(), fg)
    comp.convert("RGB").save(out)


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)  # noqa: F841
    store = DataStore().load()
    kb = knowledge.get_kb()
    win = OverlayWindow({})
    out_dir = ROOT / "logs" / "draft"
    out_dir.mkdir(parents=True, exist_ok=True)

    cases = [
        ("嘉文四世 · ⚠无效 / ★绝配", "嘉文四世", ["全凭身法", "小蜜蜂！！！", "虚幻武器"]),
        ("图奇 · ⚠无效 / ★绝配", "图奇", ["虚幻武器", "小蜜蜂！！！", "秘术冲拳"]),
        ("卡莎 · ★绝配 / ⚠注意", "卡莎", ["小蜜蜂！！！", "虚幻武器", "全凭身法"]),
        ("锤石 · ★绝配 / ⚠无效", "锤石", ["全凭身法", "虚幻武器", "小蜜蜂！！！"]),
    ]
    tiles = []
    for label, champ, augs in cases:
        cid = find_champ(store, champ)
        state = make_state(store, kb, cid, augs, style="hextech")
        state.pop("archetypes", None)   # 单独看卡面徽章 + 提醒条
        path = out_dir / f"card_notes_{cid}.png"
        render(win, state, path)
        tiles.append((label, Image.open(path).convert("RGB").resize((640, 360), Image.LANCZOS)))

    cid = find_champ(store, "嘉文四世")
    full_state = make_state(store, kb, cid, ["全凭身法", "小蜜蜂！！！", "虚幻武器"], style="hextech")
    full_path = out_dir / "card_notes_full.png"
    render(win, full_state, full_path)
    tiles.append(("完整效果 · 嘉文四世（卡面提醒 + 左侧流派）",
                  Image.open(full_path).convert("RGB").resize((640, 360), Image.LANCZOS)))

    try:
        font = ImageFont.truetype(r"C:/Windows/Fonts/msyhbd.ttc", 20)
    except Exception:
        font = ImageFont.load_default()
    cols, rows = 2, 3
    sheet = Image.new("RGB", (cols * 660 + 12, rows * 400 + 12), (10, 12, 16))
    dr = ImageDraw.Draw(sheet)
    for i, (label, im) in enumerate(tiles):
        r, c = divmod(i, cols)
        x, y = 8 + c * 660, 8 + r * 400
        dr.text((x + 4, y + 2), label, font=font, fill=(240, 220, 160))
        sheet.paste(im, (x, y + 30))
    sheet_path = out_dir / "card_notes_preview.png"
    sheet.save(sheet_path)
    print("preview ->", sheet_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
