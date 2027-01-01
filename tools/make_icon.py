# -*- coding: utf-8 -*-
"""生成 KeySteam 验证码助手的原创应用图标（仅构建机使用，需要 Pillow）。

用法（使用带 Pillow 的构建解释器）：
    py -3.13 tools/make_icon.py            # 重新生成 assets 下的 ICO 与 PNG 预览
    py -3.13 tools/make_icon.py --check    # 只校验仓库资产是否与生成器一致

图形为原创矢量式构图：蓝色渐变圆角底板 + 白色钥匙 + 青绿色验证对勾徽记。
不依赖字体、文字或第三方商标；输出是确定性的，不含时间戳与个人路径。
"""
from __future__ import annotations

import argparse
import io
import sys
from pathlib import Path

try:
    from PIL import Image, ImageChops, ImageDraw, ImageOps
except ImportError:  # pragma: no cover - 构建机提示
    print('缺少 Pillow：请用安装了 Pillow 的构建解释器运行，例如 py -3.13 tools/make_icon.py')
    raise SystemExit(2)

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / 'assets'
ICO_PATH = ASSETS / 'KeySteamAutoVerify.ico'
PNG_PATH = ASSETS / 'KeySteamAutoVerify.png'
ICO_SIZES = [(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)]

# 绘制时用 2048 像素超采样，再缩小到 1024 母版，边缘与细线自然抗锯齿。
WORK = 2048
MASTER = 1024
DESIGN = 1024.0


def _gradient_background(size: int) -> Image.Image:
    # 自上而下由亮蓝过渡到深蓝，与 GUI 按钮的蓝色系呼应。
    t = Image.linear_gradient('L').resize((size, size), Image.Resampling.BICUBIC)
    return ImageOps.colorize(t, black=(47, 129, 247), white=(20, 86, 168)).convert('RGBA')


def _render_master() -> Image.Image:
    s = WORK
    k = s / DESIGN
    def p(v: float) -> int:
        return int(round(v * k))

    tile_margin = 30
    tile_radius = 224
    bg = _gradient_background(s)
    rounded = Image.new('L', (s, s), 0)
    ImageDraw.Draw(rounded).rounded_rectangle(
        [tile_margin, tile_margin, s - tile_margin, s - tile_margin],
        radius=p(tile_radius), fill=255,
    )
    bg.putalpha(rounded)
    # 极淡的内沿高光，只在较大尺寸可见；小尺寸缩小后自然淡出。
    ImageDraw.Draw(bg, 'RGBA').rounded_rectangle(
        [tile_margin + p(8), tile_margin + p(8), s - tile_margin - p(8), s - tile_margin - p(8)],
        radius=p(tile_radius - 8), outline=(255, 255, 255, 38), width=max(4, p(7)),
    )

    key = Image.new('RGBA', (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(key)
    white = (248, 251, 255, 255)
    # 钥匙头：粗圆环；稍后把中心打回透明，让渐变底板透出来。
    bow = (p(240), p(150), p(544), p(454))
    d.ellipse(bow, fill=white)
    # 钥匙杆与两枚圆角齿。
    d.rounded_rectangle([p(350), p(302), p(434), p(782)], radius=p(42), fill=white)
    d.rounded_rectangle([p(392), p(542), p(632), p(620)], radius=p(30), fill=white)
    d.rounded_rectangle([p(392), p(668), p(580), p(746)], radius=p(30), fill=white)
    d.ellipse((p(326), p(236), p(458), p(368)), fill=(0, 0, 0, 0))

    # 右下角验证徽记：白色外边 + 青绿色内圆 + 圆头粗对勾。
    cx, cy, outer, inner = 742, 738, 148, 130
    d.ellipse((p(cx - outer), p(cy - outer), p(cx + outer), p(cy + outer)), fill=white)
    green = (18, 185, 129, 255)
    d.ellipse((p(cx - inner), p(cy - inner), p(cx + inner), p(cy + inner)), fill=green)
    check = [(p(690), p(737)), (p(728), p(775)), (p(796), p(694))]
    width = p(36)
    d.line(check, fill=white, width=width, joint='curve')
    for x, y in check:
        r = width // 2
        d.ellipse((x - r, y - r, x + r, y + r), fill=white)

    composed = Image.alpha_composite(bg, key)
    return composed.resize((MASTER, MASTER), Image.Resampling.LANCZOS)


def _ico_bytes(master: Image.Image) -> bytes:
    buf = io.BytesIO()
    master.save(buf, format='ICO', sizes=ICO_SIZES)
    return buf.getvalue()


def _png_bytes(master: Image.Image) -> bytes:
    buf = io.BytesIO()
    master.resize((256, 256), Image.Resampling.LANCZOS).save(buf, format='PNG', optimize=True)
    return buf.getvalue()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='生成或校验应用图标资产')
    parser.add_argument('--check', action='store_true', help='只检查现有资产是否为最新生成结果')
    args = parser.parse_args(argv)
    master = _render_master()
    outputs = {ICO_PATH: _ico_bytes(master), PNG_PATH: _png_bytes(master)}
    if args.check:
        stale = [p for p, data in outputs.items() if not p.exists() or p.read_bytes() != data]
        if stale:
            print('图标资产与生成器不一致：' + '、'.join(str(p.relative_to(ROOT)) for p in stale))
            return 1
        print('图标资产校验通过：ICO 多尺寸帧与 256px PNG 预览均为最新。')
        return 0
    ASSETS.mkdir(parents=True, exist_ok=True)
    for p, data in outputs.items():
        p.write_bytes(data)
        print(f'已生成 {p.relative_to(ROOT)}（{len(data)} 字节）')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
