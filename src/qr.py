# -*- coding: utf-8 -*-
"""从 KeySteam 开屏弹窗里把二维码抠出来并解码。

取图方式（从稳到糙）：
    1. PrintWindow 抓窗口位图 —— 不受窗口遮挡/失焦影响，最可靠
    2. 屏幕截图兜底（需要窗口在最前）
定位方式：UI Automation 给出二维码元素的精确屏幕矩形，据此裁剪。

解码方式：ZXing-C++ 直接读取 Pillow 图像，支持旋转、反色和多种二值化方式。
"""
from __future__ import annotations

import re

import zxingcpp as zx
from PIL import Image, ImageGrab

from . import screencap


def decode_img(img: Image.Image | None) -> str | None:
    if img is None or not img.width or not img.height:
        return None
    gray = img.convert("L")
    for mode in (zx.Binarizer.LocalAverage, zx.Binarizer.GlobalHistogram):
        result = zx.read_barcode(gray, formats=zx.BarcodeFormat.QRCode,
                                 binarizer=mode, try_invert=True)
        if result and result.text:
            return result.text
    if min(gray.size) < 160:
        big = gray.resize((gray.width * 3, gray.height * 3), Image.Resampling.NEAREST)
        result = zx.read_barcode(big, formats=zx.BarcodeFormat.QRCode, try_invert=True)
        if result:
            return result.text or None
    return None


def grab_qr_from_element(qr_el: dict, hwnd: int, log=print):
    """qr_el 是 uia.snapshot() 里的二维码条目；hwnd 是主窗口句柄。"""
    diag = {"tried": []}
    x, y, w, h = qr_el["x"], qr_el["y"], qr_el["w"], qr_el["h"]
    log(f"[二维码] 元素矩形 = ({x},{y}) {w}x{h}")

    # 同一帧供三种裁剪和整窗识别复用。
    left, top, _, _ = screencap.get_window_rect(hwnd)
    full = screencap.capture_window(hwnd)
    for pad in (8, 0, 20):
        sub = screencap.crop(full, x - left - pad, y - top - pad,
                             w + 2 * pad, h + 2 * pad)
        text = decode_img(sub)
        diag["tried"].append(f"PrintWindow(pad{pad}) -> {'OK' if text else 'fail'}")
        if text:
            diag["source"] = f"printwindow(pad{pad})"
            return text, diag

    # --- 2) 屏幕截图兜底（窗口需要在前）---
    try:
        for pad in (8, 0, 20):
            img = ImageGrab.grab(bbox=(x - pad, y - pad,
                                       x + w + pad, y + h + pad),
                                 all_screens=True)
            text = decode_img(img)
            diag["tried"].append(f"screenGrab(pad{pad}) -> {'OK' if text else 'fail'}")
            if text:
                diag["source"] = f"screen(pad{pad})"
                return text, diag
    except Exception as e:
        diag["tried"].append(f"screenGrab 失败: {e}")

    # --- 3) 整个窗口位图里全图扫 ---
    text = decode_img(full)
    diag["tried"].append(f"PrintWindow(full) -> {'OK' if text else 'fail'}")
    if text:
        diag["source"] = "printwindow(full)"
        return text, diag

    return None, diag


_QUARK_RE = re.compile(
    r"https?://(?:pan\.quark\.cn|drive\.quark\.cn|pan\.uc\.cn)/s/[A-Za-z0-9]+[^\s\"']*",
    re.I,
)


def looks_like_quark(text: str) -> bool:
    return bool(_QUARK_RE.search(text or ""))
