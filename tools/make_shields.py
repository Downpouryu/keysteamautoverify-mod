"""生成 GUI 的钥匙孔、成功和提醒插图。只在调整插图时运行。"""
from __future__ import annotations

from math import cos, pi, sin
from pathlib import Path

from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFilter, ImageOps

S = 6
WIDTH, HEIGHT = 408, 144
SIZE = (WIDTH * S, HEIGHT * S)
PALETTES = [
    ("#77CEFF", "#3987FF", "#184BDD", "#102EB0"),
    ("#7CEBD2", "#1CC0A4", "#008E83", "#006564"),
    ("#FFCC80", "#FF9252", "#EC5F35", "#BB3928"),
]


def point(x, y):
    return round((204 + x) * S), round((73 + y) * S)


def curve(start, *segments):
    points = [start]
    for b, c, d in segments:
        a = points[-1]
        for step in range(1, 33):
            t = step / 32
            u = 1 - t
            points.append(tuple(u**3*i + 3*u*u*t*j + 3*u*t*t*k + t**3*l
                                for i, j, k, l in zip(a, b, c, d)))
    return points


def shield(size, dy=0):
    half = curve((0, -47),
                 ((6, -47), (21, -37), (36, -34)),
                 ((41, -33), (43, -30), (43, -24)),
                 ((43, 6), (42, 29), (5, 47)),
                 ((3, 48), (1, 48), (0, 48)))
    coords = half + [(-x, y) for x, y in reversed(half)]
    mask = Image.new("L", SIZE)
    ImageDraw.Draw(mask).polygon([point(x * size, y * size + dy) for x, y in coords], 255)
    return mask


def ramp(top, bottom, y0=20, y1=120):
    gradient = Image.linear_gradient("L").resize((1, SIZE[1]))
    gradient = gradient.point(lambda x: (x * HEIGHT - 255 * y0) / (y1 - y0))
    return ImageOps.colorize(gradient, top, bottom).resize(SIZE)


def ring(draw, start, end, color, w):
    path = []
    for i in range(241):
        t = (start + (end - start) * i / 240) * pi
        path.append(point(99*cos(t), 21*sin(t) - 14*cos(t) + 2))
    draw.line(path, color, width=round(w*S))


def render(index):
    light, middle, dark, edge = PALETTES[index]
    img = ramp("#f4f8ff", "white", 0, 142)
    color = ImageColor.getrgb(middle)

    def paint(fill, mask, opacity=1, blur=0):
        if blur:
            mask = mask.filter(ImageFilter.GaussianBlur(blur * S))
        img.paste(fill, (0, 0, *SIZE), mask.point(lambda x: x * opacity))

    def ellipse(x, y, w, h):
        return (*point(x-w, y-h), *point(x+w, y+h))

    haze = Image.new("L", SIZE)
    hd = ImageDraw.Draw(haze)
    hd.ellipse(ellipse(0, 0, 100, 29), 120)
    paint(light, haze, 0.3, 24)
    paint(middle, shield(.93, 6), .22, 12)
    draw = ImageDraw.Draw(img, "RGBA")
    for x, y, r in [(-77, -23, 6), (77, 21, 4.6), (61, -38, 3.7), (-57, 33, 2.6)]:
        spark = [point(x+r*cos(t)**3, y+r*sin(t)**3) for t in (i*pi/32 for i in range(64))]
        draw.polygon(spark, (*color, 160))
    for x, y, r in [(-109, 1, 1.6), (108, -7, 1.4), (-58, -34, 1.1), (93, 9, 1.4)]:
        draw.ellipse(ellipse(x, y, r, r), (*color, 96))
    ring(draw, 0, 2, (*color, 64), 1.1)
    ring(draw, 1.1, 1.84, (255, 255, 255, 160), 0.9)

    # 半透明的外沿与有厚度的内层。
    paint(middle, shield(1.07), .26)
    paint(ramp("white", light), shield(1.053), .86)
    paint(ramp(light, middle), shield(1.015), .49)
    paint("white", shield(.98), .55)
    paint(dark, shield(.916, 3), .48, 3)
    paint(ramp(middle, edge), shield(.9, 1.5))
    paint(ramp("white", middle), shield(.899, -.5))
    face = shield(.876)
    paint(ramp(light, dark, 23, 93), face)
    paint(ramp(middle, dark, 38, 114), face, .64)
    right = Image.new("L", SIZE)
    ImageDraw.Draw(right).rectangle((*point(0, -50), *point(50, 50)), 255)
    paint(edge, ImageChops.darker(face, right), .20)
    sheen = Image.new("L", SIZE)
    ImageDraw.Draw(sheen).ellipse(ellipse(-40, -53, 74, 63), 255)
    paint("white", ImageChops.darker(sheen, face), .085)

    mark = Image.new("L", SIZE)
    md = ImageDraw.Draw(mark)
    if index == 0:
        md.ellipse(ellipse(0, -10, 11, 11), 255)
        md.rounded_rectangle((*point(-4, -4), *point(4, 14)), radius=4*S, fill=255)
    elif index == 1:
        path = [(-15, -3), (-5, 7), (16, -14)]
        md.line([point(x, y) for x, y in path], 255, 8*S)
        for x, y in path:
            md.ellipse(ellipse(x, y, 4, 4), 255)
    else:
        md.rounded_rectangle((*point(-4, -20), *point(4, 2)), radius=4*S, fill=255)
        md.ellipse(ellipse(0, 11, 4.2, 4.2), 255)
    paint(edge, ImageChops.offset(mark, 0, 2*S), .72, 2)
    paint(light, ImageChops.offset(mark, 0, S), .97)
    paint("white", mark)

    # 轨道从盾牌前方穿过。
    draw = ImageDraw.Draw(img, "RGBA")
    ring(draw, .04, .96, (255, 255, 255, 168), 1.4)
    for t, r in [(.13, 3.4), (.83, 2.5)]:
        x, y = 99*cos(t*pi), 21*sin(t*pi) - 14*cos(t*pi) + 2
        draw.ellipse(ellipse(x, y, r+1.2, r+1.2), "white")
        draw.ellipse(ellipse(x, y, r, r), (*color, 195))
    return img.resize((WIDTH*2, HEIGHT*2), Image.Resampling.LANCZOS)


if __name__ == "__main__":
    sheet = Image.new("RGB", (WIDTH*2, HEIGHT*6))
    for i in range(3):
        sheet.paste(render(i), (0, i*HEIGHT*2))
    sheet.save(Path(__file__).resolve().parents[1] / "assets" / "shields.png", optimize=True)
