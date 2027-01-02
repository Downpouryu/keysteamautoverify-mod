# -*- coding: utf-8 -*-
"""打包资产离线检查：多尺寸 ICO、PNG 预览、资源定位与构建参数（只用标准库）。"""
from __future__ import annotations

import struct
import sys
import tempfile
import zlib
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src import gui  # noqa: E402

EXPECTED_SIZES = {(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)}
PNG_SIG = b'\x89PNG\r\n\x1a\n'


def _png_ihdr(payload: bytes) -> tuple[int, int, int, int]:
    assert payload[:8] == PNG_SIG, '不是 PNG 数据'
    length, kind = struct.unpack_from('>I4s', payload, 8)
    assert kind == b'IHDR' and length == 13
    width, height, depth, color, comp, filt, interlace = struct.unpack_from('>IIBBBBB', payload, 16)
    assert (depth, comp, filt, interlace) == (8, 0, 0, 0), (depth, comp, filt, interlace)
    return width, height, color, depth


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    return a if pa <= pb and pa <= pc else (b if pb <= pc else c)


def _decode_png_rgba(path: Path) -> tuple[int, list[bytes]]:
    data = path.read_bytes()
    width, height, color, _depth = _png_ihdr(data)
    assert (width, height, color) == (256, 256, 6), '预览必须是 256×256 RGBA'
    pos, idat = 8, []
    while pos < len(data):
        length, kind = struct.unpack_from('>I4s', data, pos)
        chunk = data[pos + 8:pos + 8 + length]
        if kind == b'IDAT':
            idat.append(chunk)
        pos += 12 + length
    raw = zlib.decompress(b''.join(idat))
    stride = width * 4
    assert len(raw) == height * (stride + 1)
    rows, prev, pos = [], bytearray(stride), 0
    for _y in range(height):
        filt, scan = raw[pos], raw[pos + 1:pos + 1 + stride]
        pos += stride + 1
        recon = bytearray(stride)
        for i, val in enumerate(scan):
            a = recon[i - 4] if i >= 4 else 0
            b = prev[i]
            c = prev[i - 4] if i >= 4 else 0
            if filt == 0:
                pred = 0
            elif filt == 1:
                pred = a
            elif filt == 2:
                pred = b
            elif filt == 3:
                pred = (a + b) // 2
            elif filt == 4:
                pred = _paeth(a, b, c)
            else:
                raise AssertionError(f'未知 PNG 行过滤类型 {filt}')
            recon[i] = (val + pred) & 255
        rows.append(bytes(recon))
        prev = recon
    return width, rows


def test_ico_has_all_target_sizes_and_32bit_frames():
    data = (ROOT / 'assets' / gui.ICON_FILE_NAME).read_bytes()
    reserved, kind, count = struct.unpack_from('<HHH', data, 0)
    assert (reserved, kind, count) == (0, 1, len(EXPECTED_SIZES)), (reserved, kind, count)
    found = set()
    for i in range(count):
        w, h, colors, res, planes, bpp, size, offset = struct.unpack_from('<BBBBHHII', data, 6 + 16 * i)
        width, height = w or 256, h or 256
        assert width == height, (width, height)
        found.add((width, height))
        assert bpp == 32 and colors == 0 and size > 0 and offset + size <= len(data), (width, bpp, size, offset)
        payload = data[offset:offset + size]
        if payload[:8] == PNG_SIG:
            pw, ph, color, _depth = _png_ihdr(payload)
            assert (pw, ph, color) == (width, height, 6), (pw, ph, color, width)
        else:
            hdr, bw, bh, _planes, dbpp = struct.unpack_from('<IiiHH', payload, 0)
            assert hdr == 40 and bw == width and bh == height * 2 and dbpp == 32, (width, hdr, bw, bh, dbpp)
    assert found == EXPECTED_SIZES, sorted(found)


def test_png_preview_is_rgba_with_transparent_rounded_corners():
    path = ROOT / 'assets' / 'KeySteamAutoVerify.png'
    width, rows = _decode_png_rgba(path)
    assert rows[0][3] == 0, '顶部圆角外应透明'
    row = rows[width // 2]  # 底板中心纵线
    center = width // 2 * 4
    assert row[center + 3] == 255, '中央蓝色底板应不透明'
    # 底板是蓝色系：蓝通道明显高于红通道。
    assert row[center + 2] > row[center] + 40, tuple(row[center:center + 4])


def test_resource_path_source_and_frozen():
    source_icon = gui.window_icon_path().resolve()
    assert source_icon == (ROOT / 'assets' / 'KeySteamAutoVerify.ico').resolve()
    assert source_icon.is_file()
    with tempfile.TemporaryDirectory(prefix='ksav_meipass_') as d:
        with mock.patch.object(sys, 'frozen', True, create=True), mock.patch.object(sys, '_MEIPASS', d, create=True):
            assert gui.window_icon_path() == Path(d) / 'assets' / 'KeySteamAutoVerify.ico'


def test_build_script_keeps_windowed_mode_and_embeds_icon():
    text = (ROOT / 'build_gui.bat').read_text(encoding='utf-8')
    for token in ('--onefile', '--windowed', '--name KeySteamAutoVerify',
                  'set "ICON_FILE=%~dp0assets\\KeySteamAutoVerify.ico"',
                  '--icon "%ICON_FILE%"',
                  '--add-data "%ICON_FILE%;assets"'):
        assert token in text, f'build_gui.bat 缺少 {token}'
    assert '--noconsole' not in text  # 用更明确的 --windowed 即可，不重复参数
    assert '%PY_CMD% -m PyInstaller' in text
    assert 'py -3.13 -c "import PyInstaller"' in text


def test_gui_shield_art_is_packaged_at_double_resolution():
    from PIL import Image
    with Image.open(ROOT / "assets" / "shields.png") as sheet:
        assert sheet.size == (816, 864)
        sheet.verify()
    batch = (ROOT / "build_gui.bat").read_text(encoding="utf-8")
    assert '--add-data "%~dp0assets\\shields.png;assets"' in batch
