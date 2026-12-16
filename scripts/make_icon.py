"""生成应用图标（桌面快捷方式 / 托盘 / 浮窗共用）。

用法：
    python scripts/make_icon.py all      # 生成三款候选 + 预览对比图
    python scripts/make_icon.py install A  # 把候选 A/B/C 安装为 assets/aramhelper.ico/.png

全部在 2048 画布上绘制后 LANCZOS 缩小，保证小尺寸边缘干净。
"""
from __future__ import annotations

import math
import os
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
S = 2048  # 超采样画布


# ------------------------------------------------------------------ helpers
def _sample(stops, t):
    t = max(0.0, min(1.0, t))
    for i in range(len(stops) - 1):
        p0, c0 = stops[i]
        p1, c1 = stops[i + 1]
        if p0 <= t <= p1:
            k = (t - p0) / max(1e-9, p1 - p0)
            return tuple(int(round(c0[j] + (c1[j] - c0[j]) * k)) for j in range(4))
    return stops[-1][1]


def linear(stops, p0=(0.0, 0.0), p1=(1.0, 1.0), res=256):
    small = Image.new("RGBA", (res, res))
    px = small.load()
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    den = dx * dx + dy * dy or 1.0
    for j in range(res):
        ny = (j + 0.5) / res
        for i in range(res):
            nx = (i + 0.5) / res
            t = ((nx - p0[0]) * dx + (ny - p0[1]) * dy) / den
            px[i, j] = _sample(stops, t)
    return small.resize((S, S), Image.BILINEAR)


def radial(cx, cy, radius, color):
    res = 256
    small = Image.new("RGBA", (res, res))
    px = small.load()
    r, g, b, a = color
    for j in range(res):
        ny = (j + 0.5) / res * S
        for i in range(res):
            nx = (i + 0.5) / res * S
            d = math.hypot(nx - cx, ny - cy) / radius
            k = 0.0 if d >= 1.0 else (1.0 - d) ** 2
            px[i, j] = (r, g, b, int(a * k))
    return small.resize((S, S), Image.BILINEAR)


def _mask(pts, blur=0.0):
    m = Image.new("L", (S, S), 0)
    ImageDraw.Draw(m).polygon(pts, fill=255)
    if blur:
        m = m.filter(ImageFilter.GaussianBlur(blur))
    return m


def add_shape(canvas, pts, color=None, grad=None, blur=0.0):
    m = _mask(pts, blur)
    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    src = grad if grad is not None else Image.new("RGBA", (S, S), color)
    layer.paste(src, (0, 0), m)
    return Image.alpha_composite(canvas, layer)


def add_stroke(canvas, pts, width, color=None, grad=None, blur=0.0, closed=True):
    m = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(m)
    seq = list(pts) + ([pts[0]] if closed else [])
    d.line(seq, fill=255, width=int(round(width)), joint="curve")
    r = width / 2.0
    for x, y in pts:
        d.ellipse((x - r, y - r, x + r, y + r), fill=255)
    if blur:
        m = m.filter(ImageFilter.GaussianBlur(blur))
    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    src = grad if grad is not None else Image.new("RGBA", (S, S), color)
    layer.paste(src, (0, 0), m)
    return Image.alpha_composite(canvas, layer)


def add_glow(canvas, cx, cy, radius, color):
    layer = radial(cx, cy, radius, color)
    return Image.alpha_composite(canvas, layer)


def scaled(pts, cx, cy, k):
    return [(cx + (x - cx) * k, cy + (y - cy) * k) for x, y in pts]


# ------------------------------------------------------------------ shapes
def octagon(cx, cy, half, cut):
    s = half
    return [
        (cx - s + cut, cy - s), (cx + s - cut, cy - s), (cx + s, cy - s + cut),
        (cx + s, cy + s - cut), (cx + s - cut, cy + s), (cx - s + cut, cy + s),
        (cx - s, cy + s - cut), (cx - s, cy - s + cut),
    ]


def diamond(cx, cy, rx, ry=None):
    ry = rx if ry is None else ry
    return [(cx, cy - ry), (cx + rx, cy), (cx, cy + ry), (cx - rx, cy)]


def hexagon(cx, cy, rad):
    return [(cx + rad * math.sin(math.radians(60 * k)),
             cy - rad * math.cos(math.radians(60 * k))) for k in range(6)]


def star4(cx, cy, r_out, r_in):
    """四角星芒（顶点在上下左右）。"""
    pts = []
    for k in range(4):
        a0 = -90 + 90 * k
        pts.append((cx + r_out * math.cos(math.radians(a0)), cy + r_out * math.sin(math.radians(a0))))
        a1 = a0 + 45
        pts.append((cx + r_in * math.cos(math.radians(a1)), cy + r_in * math.sin(math.radians(a1))))
    return pts


# ------------------------------------------------------------------ 图标 A
def icon_a() -> Image.Image:
    """A · 海克斯三选一：切角深蓝底 + 金框 + 金菱形内三颗菱形（中间青绿高亮）。"""
    c = S / 2
    canvas = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    outer = octagon(c, c, S * 0.485, S * 0.19)

    # 底：切角方块，深蓝纵向对角线渐变
    bg = linear([(0.0, (42, 66, 118, 255)), (0.42, (22, 37, 68, 255)),
                 (0.78, (11, 18, 36, 255)), (1.0, (7, 11, 22, 255))], (0.12, 0.0), (0.88, 1.0))
    bg = Image.alpha_composite(bg, Image.composite(
        radial(S * 0.5, S * 0.42, S * 0.46, (255, 204, 118, 70)),
        Image.new("RGBA", (S, S), (0, 0, 0, 0)), _mask(outer)))
    canvas = add_shape(canvas, outer, grad=bg)

    # 底部青绿氛围光
    teal = Image.composite(radial(S * 0.5, S * 0.78, S * 0.40, (40, 220, 168, 52)),
                           Image.new("RGBA", (S, S), (0, 0, 0, 0)), _mask(outer))
    canvas = Image.alpha_composite(canvas, teal)

    # 金色外框 + 内细线
    gold_diag = linear([(0.0, (255, 240, 198, 255)), (0.34, (228, 184, 106, 255)),
                        (0.68, (164, 118, 54, 255)), (1.0, (244, 210, 142, 255))], (0.0, 0.0), (1.0, 1.0))
    canvas = add_stroke(canvas, outer, S * 0.034, grad=gold_diag)
    canvas = add_stroke(canvas, scaled(outer, c, c, 0.925), S * 0.008, color=(232, 190, 112, 130))
    # 外框外发光
    glow_edge = add_stroke(Image.new("RGBA", (S, S), (0, 0, 0, 0)), outer, S * 0.05,
                           color=(255, 196, 100, 70), blur=S * 0.018)
    canvas = Image.alpha_composite(glow_edge, canvas)

    # 主菱形：金色光晕 → 金边 → 深蓝内芯
    gcx, gcy = S * 0.5, S * 0.452
    R = S * 0.30
    canvas = add_glow(canvas, gcx, gcy, R * 1.55, (255, 194, 96, 90))
    gold_d = linear([(0.0, (255, 240, 200, 255)), (0.42, (232, 184, 102, 255)),
                     (0.72, (178, 128, 60, 255)), (1.0, (246, 212, 144, 255))], (0.5, 0.0), (0.5, 1.0))
    canvas = add_shape(canvas, diamond(gcx, gcy, R), grad=gold_d)
    canvas = add_stroke(canvas, diamond(gcx, gcy, R), S * 0.010, color=(255, 246, 222, 150))
    Rin = R * 0.795
    inner = linear([(0.0, (20, 34, 62, 255)), (0.55, (12, 21, 40, 255)), (1.0, (7, 12, 24, 255))],
                   (0.5, 0.0), (0.5, 1.0))
    canvas = add_shape(canvas, diamond(gcx, gcy, Rin), grad=inner)
    canvas = add_stroke(canvas, diamond(gcx, gcy, Rin), S * 0.008, color=(230, 186, 108, 120))

    # 三颗小菱形：上中亮青绿（选中），下方两颗暗金
    r1 = S * 0.108
    c1y = gcy - S * 0.052
    teal_d = linear([(0.0, (206, 255, 238, 255)), (0.34, (88, 240, 194, 255)),
                     (0.72, (30, 188, 152, 255)), (1.0, (12, 128, 104, 255))], (0.5, 0.0), (0.5, 1.0))
    canvas = add_glow(canvas, gcx, c1y, r1 * 2.0, (64, 236, 186, 85))
    canvas = add_shape(canvas, diamond(gcx, c1y, r1), grad=teal_d)
    canvas = add_stroke(canvas, diamond(gcx, c1y, r1), S * 0.008, color=(230, 255, 246, 170))
    # 高光小菱
    hl = diamond(gcx - r1 * 0.10, c1y - r1 * 0.20, r1 * 0.34)
    canvas = add_shape(canvas, hl, color=(255, 255, 255, 90))

    r2 = S * 0.052
    c2y = gcy + S * 0.105
    dim_gold = linear([(0.0, (208, 172, 112, 255)), (1.0, (104, 76, 40, 255))], (0.5, 0.0), (0.5, 1.0))
    for dx in (-S * 0.112, S * 0.112):
        canvas = add_shape(canvas, diamond(gcx + dx, c2y, r2), grad=dim_gold)
        canvas = add_stroke(canvas, diamond(gcx + dx, c2y, r2), S * 0.006, color=(48, 34, 16, 130))

    return canvas.resize((1024, 1024), Image.LANCZOS)


# ------------------------------------------------------------------ 图标 B
def icon_b() -> Image.Image:
    """B · 海克斯宝石：尖顶六边形深紫蓝底 + 金色六边细框 + 四切面菱形宝石（金/青绿）。"""
    c = S / 2
    canvas = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    hexr = S * 0.475
    hexp = hexagon(c, c, hexr)

    bg = linear([(0.0, (58, 46, 116, 255)), (0.45, (28, 24, 66, 255)),
                 (1.0, (10, 10, 26, 255))], (0.2, 0.0), (0.8, 1.0))
    bg = Image.alpha_composite(bg, Image.composite(
        radial(S * 0.5, S * 0.45, S * 0.45, (120, 96, 255, 60)),
        Image.new("RGBA", (S, S), (0, 0, 0, 0)), _mask(hexp)))
    canvas = add_shape(canvas, hexp, grad=bg)

    gold = linear([(0.0, (255, 240, 200, 255)), (0.32, (228, 184, 106, 255)),
                   (0.68, (160, 114, 52, 255)), (1.0, (244, 210, 142, 255))], (0.0, 0.0), (1.0, 1.0))
    canvas = add_stroke(canvas, hexp, S * 0.032, grad=gold)
    canvas = add_stroke(canvas, scaled(hexp, c, c, 0.925), S * 0.008, color=(232, 190, 112, 120))
    glow_edge = add_stroke(Image.new("RGBA", (S, S), (0, 0, 0, 0)), hexp, S * 0.05,
                           color=(255, 196, 100, 64), blur=S * 0.018)
    canvas = Image.alpha_composite(glow_edge, canvas)

    # 四切面宝石
    gx, gy, rx, ry = S * 0.5, S * 0.5, S * 0.235, S * 0.30
    canvas = add_glow(canvas, gx, gy, rx * 2.1, (90, 220, 210, 70))
    quads = [
        ([(gx, gy), (gx, gy - ry), (gx - rx, gy)],
         linear([(0.0, (255, 246, 220, 255)), (1.0, (230, 178, 96, 255))], (0.0, 0.0), (1.0, 0.6))),
        ([(gx, gy), (gx, gy - ry), (gx + rx, gy)],
         linear([(0.0, (232, 186, 108, 255)), (1.0, (150, 104, 48, 255))], (1.0, 0.0), (0.0, 1.0))),
        ([(gx, gy), (gx, gy + ry), (gx - rx, gy)],
         linear([(0.0, (104, 244, 208, 255)), (1.0, (26, 160, 140, 255))], (0.0, 0.0), (1.0, 1.0))),
        ([(gx, gy), (gx, gy + ry), (gx + rx, gy)],
         linear([(0.0, (48, 206, 176, 255)), (1.0, (10, 96, 92, 255))], (0.0, 0.0), (1.0, 1.0))),
    ]
    for pts, grad in quads:
        canvas = add_shape(canvas, pts, grad=grad)
    # 轮廓与切面线
    gem = diamond(gx, gy, rx, ry)
    canvas = add_stroke(canvas, gem, S * 0.014, color=(255, 244, 214, 200))
    canvas = add_stroke(canvas, [(gx, gy - ry), (gx, gy + ry)], S * 0.008, color=(255, 250, 230, 130))
    canvas = add_stroke(canvas, [(gx - rx, gy), (gx + rx, gy)], S * 0.008, color=(255, 250, 230, 100))
    # 左上切面高光
    canvas = add_shape(canvas, [(gx - rx * 0.52, gy - ry * 0.16), (gx - rx * 0.10, gy - ry * 0.58),
                                (gx - rx * 0.02, gy - ry * 0.42), (gx - rx * 0.44, gy - ry * 0.04)],
                       color=(255, 255, 255, 70))
    return canvas.resize((1024, 1024), Image.LANCZOS)


# ------------------------------------------------------------------ 图标 C
def icon_c() -> Image.Image:
    """C · 星芒核心：切角深蓝底 + 金框 + 金色四角星芒 + 青绿菱形核心。"""
    c = S / 2
    canvas = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    outer = octagon(c, c, S * 0.485, S * 0.19)

    bg = linear([(0.0, (30, 48, 88, 255)), (0.5, (15, 25, 48, 255)), (1.0, (6, 10, 20, 255))],
                (0.2, 0.0), (0.8, 1.0))
    bg = Image.alpha_composite(bg, Image.composite(
        radial(S * 0.5, S * 0.5, S * 0.46, (60, 220, 190, 60)),
        Image.new("RGBA", (S, S), (0, 0, 0, 0)), _mask(outer)))
    canvas = add_shape(canvas, outer, grad=bg)

    gold_diag = linear([(0.0, (255, 240, 198, 255)), (0.34, (228, 184, 106, 255)),
                        (0.68, (164, 118, 54, 255)), (1.0, (244, 210, 142, 255))], (0.0, 0.0), (1.0, 1.0))
    canvas = add_stroke(canvas, outer, S * 0.030, grad=gold_diag)
    canvas = add_stroke(canvas, scaled(outer, c, c, 0.93), S * 0.007, color=(232, 190, 112, 120))

    # 星芒
    gx, gy = S * 0.5, S * 0.5
    canvas = add_glow(canvas, gx, gy, S * 0.40, (255, 198, 104, 96))
    star = star4(gx, gy, S * 0.365, S * 0.150)
    gold_star = linear([(0.0, (255, 244, 206, 255)), (0.45, (236, 190, 108, 255)),
                        (0.75, (176, 126, 58, 255)), (1.0, (250, 218, 152, 255))], (0.5, 0.0), (0.5, 1.0))
    canvas = add_shape(canvas, star, grad=gold_star)
    canvas = add_stroke(canvas, star, S * 0.012, color=(255, 248, 226, 170))

    # 青绿菱形核心
    rc = S * 0.150
    core = linear([(0.0, (214, 255, 240, 255)), (0.35, (92, 242, 198, 255)),
                   (0.75, (28, 186, 152, 255)), (1.0, (10, 122, 100, 255))], (0.5, 0.0), (0.5, 1.0))
    canvas = add_glow(canvas, gx, gy, rc * 2.1, (64, 236, 186, 95))
    canvas = add_shape(canvas, diamond(gx, gy, rc, rc * 1.12), grad=core)
    canvas = add_stroke(canvas, diamond(gx, gy, rc, rc * 1.12), S * 0.011, color=(232, 255, 247, 190))
    canvas = add_shape(canvas, diamond(gx - rc * 0.12, gy - rc * 0.22, rc * 0.34, rc * 0.38),
                       color=(255, 255, 255, 100))
    return canvas.resize((1024, 1024), Image.LANCZOS)


ICONS = {"A": icon_a, "B": icon_b, "C": icon_c}
LABELS = {
    "A": "A · 海克斯三选一（金菱形 + 青绿高亮）",
    "B": "B · 海克斯宝石（六边金框 + 四切面）",
    "C": "C · 星芒核心（金色四角星 + 青绿芯）",
}

ICO_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def build_all() -> dict[str, Image.Image]:
    out_dir = ROOT / "assets" / "candidates"
    out_dir.mkdir(parents=True, exist_ok=True)
    imgs: dict[str, Image.Image] = {}
    for key, fn in ICONS.items():
        img = fn()
        imgs[key] = img
        img.save(out_dir / f"icon_{key}.png")
    # 预览对比图（浅底 + 深底，多尺寸）
    try:
        from PIL import ImageFont
        font = ImageFont.truetype(r"C:/Windows/Fonts/msyhbd.ttc", 26)
    except Exception:
        font = None
    W, H = 1560, 1180
    sheet = Image.new("RGB", (W, H), (24, 26, 32))
    dr = ImageDraw.Draw(sheet)
    for row, key in enumerate(("A", "B", "C")):
        y0 = 16 + row * 384
        dr.rounded_rectangle((10, y0, W - 10, y0 + 372), 16, fill=(33, 37, 46))
        img = imgs[key]
        if font:
            dr.text((28, y0 + 10), LABELS[key], font=font, fill=(238, 222, 176))
        big = img.resize((256, 256), Image.LANCZOS)
        sheet.paste(big, (26, y0 + 56), big)
        # 小尺寸条：深色底（中线 y0+122）
        dr.rounded_rectangle((310, y0 + 52, 930, y0 + 192), 12, fill=(14, 16, 22))
        x = 334
        for sz in (128, 64, 48, 32, 24, 16):
            ic = img.resize((sz, sz), Image.LANCZOS)
            sheet.paste(ic, (x, y0 + 122 - sz // 2), ic)
            x += sz + 28
        # 浅色底（中线 y0+276）
        dr.rounded_rectangle((310, y0 + 206, 930, y0 + 346), 12, fill=(232, 235, 240))
        x = 334
        for sz in (128, 64, 48, 32, 24, 16):
            ic = img.resize((sz, sz), Image.LANCZOS)
            sheet.paste(ic, (x, y0 + 276 - sz // 2), ic)
            x += sz + 28
        # 实际桌面观感
        dr.rounded_rectangle((960, y0 + 44, 1532, y0 + 344), 12, fill=(18, 34, 58))
        ic64 = img.resize((64, 64), Image.LANCZOS)
        sheet.paste(ic64, (1040, y0 + 110), ic64)
        if font:
            dr.text((1010, y0 + 192), "海克斯大乱斗助手", font=font, fill=(240, 244, 250))
    path = ROOT / "logs" / "draft" / "icon_options.png"
    sheet.save(path)
    return imgs


def install(key: str) -> None:
    img = ICONS[key.upper()]()
    assets = ROOT / "assets"
    img.save(assets / "aramhelper.png")
    img.save(assets / "aramhelper.ico", format="ICO", sizes=ICO_SIZES)
    print("installed", key, assets / "aramhelper.ico", (assets / "aramhelper.ico").stat().st_size)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd == "all":
        build_all()
        print("preview ->", ROOT / "logs" / "draft" / "icon_options.png")
    elif cmd == "install":
        install(sys.argv[2] if len(sys.argv) > 2 else "A")
    else:
        raise SystemExit(__doc__)
