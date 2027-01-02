"""离线生成测试二维码，不读取桌面或网盘。"""
from __future__ import annotations

from unittest.mock import patch

import zxingcpp as zx
from PIL import Image, ImageOps

from src import qr, screencap

CONTENT = "https://example.org/q/test"


def _image(scale):
    barcode = zx.create_barcode(CONTENT, zx.BarcodeFormat.QRCode)
    pixels = zx.write_barcode_to_image(barcode, scale=scale)
    return Image.frombytes("L", pixels.shape[::-1], bytes(pixels)).convert("RGB")


def test_decode_small_rotated_inverted_and_dim_qr():
    normal = _image(6)
    for image in (normal, _image(2), normal.rotate(90), ImageOps.invert(normal),
                  normal.point(lambda pixel: 105 + pixel // 3)):
        assert qr.decode_img(image) == CONTENT
    assert qr.decode_img(None) is None
    assert qr.decode_img(Image.new("RGB", (160, 160))) is None


def test_window_capture_reuses_frame_and_respects_screen_origin():
    image = _image(5)
    w, h = image.size
    element = dict(x=-250, y=100, w=w, h=h)
    frame = ImageOps.expand(image, border=20, fill="white")
    with patch.object(screencap, "capture_window", return_value=frame) as capture, \
            patch.object(screencap, "get_window_rect", return_value=(-270, 80, w+40, h+40)), \
            patch.object(qr.ImageGrab, "grab", side_effect=AssertionError) as grab:
        result, diag = qr.grab_qr_from_element(element, 1, lambda _: None)
        assert result == CONTENT and diag["source"].startswith("printwindow")
        capture.assert_called_once()
        grab.assert_not_called()
    assert screencap.crop(frame, -5, -6, 10, 10).size == (5, 4)
    assert screencap.crop(frame, 1000, 1000, 5, 5) is None


def test_blank_window_uses_screen_fallback_once():
    image = _image(6)
    w, h = image.size
    with patch.object(screencap, "capture_window", return_value=Image.new("RGB", (w, h))) as capture, \
            patch.object(screencap, "get_window_rect", return_value=(0, 0, w, h)), \
            patch.object(qr.ImageGrab, "grab", return_value=image):
        result, diag = qr.grab_qr_from_element(dict(x=0, y=0, w=w, h=h), 1, lambda _: None)
        assert result == CONTENT and diag["source"].startswith("screen")
        capture.assert_called_once()
