"""屏幕截取（mss）：按显示器、按客户区、按比例子区域。"""
from __future__ import annotations

from PIL import Image

from . import winapi


def sub_rect(client_rect, ratios):
    """把 [x, y, w, h] 比例区域换算成客户区内的绝对像素矩形 (left, top, w, h)。

    client_rect: (left, top, width, height) 客户区屏幕坐标。
    """
    left, top, cw, ch = client_rect
    rx, ry, rw, rh = [float(v) for v in ratios]
    x = int(round(left + rx * cw))
    y = int(round(top + ry * ch))
    w = max(1, int(round(rw * cw)))
    h = max(1, int(round(rh * ch)))
    return (x, y, w, h)


class Capturer:
    """每个线程用自己的 Capturer 实例（mss 句柄不跨线程共享）。"""

    def __init__(self):
        import mss
        self._sct = mss.MSS()

    def close(self) -> None:
        try:
            self._sct.close()
        except Exception:
            pass

    @property
    def monitors(self) -> list[dict]:
        """mss 显示器列表；[0] 是全部显示器合成的虚拟屏，[1:] 是各个物理显示器。"""
        return list(self._sct.monitors)

    def grab(self, rect) -> Image.Image:
        """rect: (left, top, width, height) 或 mss 的 monitor 字典，虚拟屏幕物理像素。"""
        if isinstance(rect, dict):
            left, top = rect.get("left", 0), rect.get("top", 0)
            w, h = rect.get("width", 1), rect.get("height", 1)
        else:
            left, top, w, h = rect
        left, top, w, h = int(left), int(top), int(w), int(h)
        w = max(1, w)
        h = max(1, h)
        shot = self._sct.grab({"left": left, "top": top, "width": w, "height": h})
        return Image.frombytes("RGB", (shot.width, shot.height), shot.rgb)

    def grab_client(self, win: winapi.WindowInfo) -> Image.Image:
        return self.grab(win.client_rect)

    def grab_ratio(self, win: winapi.WindowInfo, ratios) -> tuple[Image.Image, tuple[int, int, int, int]]:
        """返回 (截图, 区域相对客户区的偏移与尺寸 (dx, dy, w, h))。"""
        rect = sub_rect(win.client_rect, ratios)
        img = self.grab(rect)
        return img, (rect[0] - win.client_rect[0], rect[1] - win.client_rect[1], rect[2], rect[3])


def save_image(img: Image.Image, path, quality: int | None = None) -> None:
    """quality 不为空时按 JPEG 压缩保存（探针日志用），否则保存 PNG。"""
    if quality is not None:
        img.convert("RGB").save(path, "JPEG", quality=quality)
    else:
        img.save(path)
