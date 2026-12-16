from pathlib import Path

import pytest

from aramhelper.capture import sub_rect
from aramhelper.ocr import clean_ocr_text, normalize_text


def test_sub_rect():
    r = sub_rect((100, 50, 2560, 1440), (0.0, 0.56, 0.34, 0.40))
    assert r == (100, 50 + int(round(0.56 * 1440)), int(round(0.34 * 2560)), int(round(0.40 * 1440)))
    # 区域不会小于 1 像素
    r2 = sub_rect((0, 0, 10, 10), (0.99, 0.99, 0.001, 0.001))
    assert r2[2] >= 1 and r2[3] >= 1


def test_norm_text():
    assert clean_ocr_text("珠 光 护 手") == "珠光护手"
    assert normalize_text(" 珠光护手。") == "珠光护手"
    assert normalize_text("Master of Duality") == "masterofduality"
    assert normalize_text("（测试）") == "测试"


def test_ocr_cards_end_to_end(store):
    """渲染一张带三个海克斯名的图，走完整 OCR + 匹配链路（需要 Windows OCR 中文包）。"""
    winocr = pytest.importorskip("winocr")
    from aramhelper import ocr

    ocr_ok, ocr_why = ocr.self_check("zh-Hans")
    if not ocr_ok:
        pytest.skip(f"当前系统缺少中文 OCR 语言包：{ocr_why}")
    from PIL import Image, ImageDraw, ImageFont

    fonts = [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf"]
    font_path = next((p for p in fonts if Path(p).exists()), None)
    if not font_path:
        pytest.skip("没有中文字体")
    font = ImageFont.truetype(font_path, 44)

    names = ["物法皆修", "物理转魔法", "狂热者"]
    img = Image.new("RGB", (1280, 360), "white")
    d = ImageDraw.Draw(img)
    xs = [60, 470, 880]
    for name, x in zip(names, xs):
        d.text((x, 150), name, font=font, fill="black")
    # 模拟聊天框里单独出现一个海克斯名（不在卡名同一行，应被同行聚类排除）
    d.text((60, 300), "玩家 (诺克萨斯统领) 已选择了物法皆修", font=ImageFont.truetype(font_path, 26), fill="gray")

    from aramhelper.vision import find_cards
    matches, lines = find_cards(img, store, lang="zh-Hans", upscale=1.0)
    ids = {m.aug_id for m in matches}
    assert {1054, 1205, 2009} <= ids
    by_id = {m.aug_id: m for m in matches}
    # 三个标题在同一行：y 接近，按 x 排序
    ys = [by_id[i].bbox[1] for i in (1054, 1205, 2009)]
    assert max(ys) - min(ys) <= 24
    assert by_id[1054].bbox[0] < by_id[1205].bbox[0] < by_id[2009].bbox[0]
