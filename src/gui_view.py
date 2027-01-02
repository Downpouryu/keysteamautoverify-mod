"""轻量取码窗口的绘制和动效。所有 Tk 对象只在主线程中使用。"""
from __future__ import annotations

import math
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

WIDTH = 408
HEIGHT = 374
CENTERS = (55, 113, 171, 237, 295, 353)
INK = "#15243e"
MUTED = "#60718c"
ACCENT = "#2563eb"


def _panel(width: int, height: int, radius: int, color: str, outline=None) -> Image.Image:
    """大图绘制后缩放，消除圆角锯齿。"""
    w, h = width * 4, height * 4
    img = Image.new("RGB", (w, h), "white")
    ImageDraw.Draw(img).rounded_rectangle(
        (0, 0, w-1, h-1), radius=radius*4, fill=color, outline=outline,
        width=max(4, round(w/50)))
    return img.resize((width, height), Image.Resampling.LANCZOS)


def _symbol(kind: str, size: int, color: str) -> Image.Image:
    """按钮图形，右侧留出与文字的间隔。"""
    image = Image.new("RGBA", (112, 80))
    draw = ImageDraw.Draw(image)
    if kind == "scan":
        for x, y, u, v in [(8, 8, 1, 1), (72, 8, -1, 1),
                            (8, 72, 1, -1), (72, 72, -1, -1)]:
            draw.line([(x+u*18, y), (x, y), (x, y+v*18)], color, 7, joint="curve")
        draw.line((12, 40, 68, 40), color, 7)
    elif kind == "copy":
        draw.rounded_rectangle((27, 27, 71, 73), radius=9, outline=color, width=7)
        draw.line([(14, 55), (9, 55), (9, 9), (53, 9), (53, 15)], color, 7, joint="curve")
    elif kind == "check":
        draw.line([(10, 40), (30, 60), (70, 18)], color, 9, joint="curve")
    elif kind == "retry":
        draw.arc((9, 9, 69, 69), 32, 330, fill=color, width=7)
        draw.line([(46, 26), (68, 26), (68, 4)], color, 7, joint="curve")
    return image.resize((round(size * 1.4), size), Image.Resampling.LANCZOS)


class VerifyView:
    def __init__(self, root: tk.Tk, art_path: Path, run, copy):
        self.root = root
        self.scale = max(1.0, round(root.winfo_fpixels("1i") / 96, 2))
        px = self.px
        root.title("KeySteam 验证码助手")
        root.configure(bg="white")
        root.resizable(False, False)
        root.geometry(f"{px(WIDTH)}x{px(HEIGHT)}")
        self.canvas = canvas = tk.Canvas(root, highlightthickness=0, bd=0, bg="white")
        canvas.pack(fill="both", expand=True)
        self.pictures = []
        with Image.open(art_path) as sheet:
            for i in range(3):
                frame = sheet.crop((0, 288*i, 816, 288*(i+1)))
                self.pictures.append(self.photo(frame.resize(
                    (px(WIDTH), px(144)), Image.Resampling.LANCZOS)))
        canvas.create_rectangle(0, 0, px(WIDTH), px(40), fill="#f4f8ff", outline="")
        self.hero = canvas.create_image(0, 0, image=self.pictures[0], anchor="nw", tags="intro")
        self.title = canvas.create_text(px(204), px(154), fill=INK,
                                        font=("Microsoft YaHei UI", -px(23), "bold"), tags="intro")
        self.subtitle = canvas.create_text(px(204), px(187), fill=MUTED,
                                           font=("Microsoft YaHei UI", -px(14)), tags="intro")
        self.steps = []
        for i, name in enumerate(("连接", "识别", "下载", "提交")):
            x = 99 + i*70
            if i:
                canvas.create_line(px(x-48), px(188), px(x-22), px(188),
                                   width=px(1), fill="#d4ddea", tags="steps")
            self.steps.append(canvas.create_text(px(x), px(187), text=name, tags="steps",
                                                 font=("Microsoft YaHei UI", -px(14))))
        self.tile = self.photo(_panel(px(50), px(60), px(11), "#f6f8fc", "#e0e6f0"))
        self.digits = []
        self.dashes = []
        for x in CENTERS:
            canvas.create_image(px(x), px(247), image=self.tile, tags="slots")
            self.digits.append(canvas.create_text(
                px(x), px(245), fill=INK, font=("Segoe UI Semibold", -px(34)), tags="slots"))
            self.dashes.append(canvas.create_line(
                px(x-5), px(247), px(x+5), px(247), width=px(3),
                fill="#b6c3d7", capstyle="round", tags="slots"))
        self.style = ttk.Style(root)
        self.images = []
        self._button_style("Primary", ("#2664ed", "#1555dd", "#1644ba", "#eaf1ff"), "white")
        self._button_style("Secondary", ("#eff4fc", "#e2ecfc", "#d5e5fa", "#f1f4f9"), "#385581")
        self.icons = {key: self.photo(_symbol(key, px(19), "white"))
                      for key in ("scan", "copy", "check", "retry")}
        self.button = ttk.Button(root, command=run, compound="left", cursor="hand2")
        self.copy_button = ttk.Button(root, command=copy, compound="left", cursor="hand2",
                                      style="Primary.TButton")
        self._frame_id = None
        self._copy_id = None
        self._has_code = False
        self._compact = False
        root.bind("<Return>", self._enter)
        root.bind("<Control-c>", lambda _: copy())
        root.bind("<Destroy>", self._destroy, add=True)
        canvas.tag_bind("slots", "<Button-1>", lambda _: copy())
        canvas.tag_bind("slots", "<Enter>", lambda _: canvas.configure(
            cursor="hand2" if self._has_code and self.copy_button.winfo_ismapped() else ""))
        canvas.tag_bind("slots", "<Leave>", lambda _: canvas.configure(cursor=""))

    def px(self, value):
        return round(value * self.scale)

    def photo(self, image):
        return ImageTk.PhotoImage(image, master=self.root)

    def _button_style(self, name, palette, foreground):
        px = self.px
        images = [self.photo(_panel(px(50), px(50), px(13), c)) for c in palette]
        self.images.extend(images)
        style = name + ".TButton"
        element = name + ".background"
        self.style.element_create(element, "image", images[0], ("disabled", images[3]),
                                  ("pressed", images[2]), ("active", images[1]),
                                  ("focus", images[1]), border=px(15), sticky="nsew")
        self.style.layout(style, [(element, {"sticky": "nsew", "children": [
            ("Button.label", {"sticky": ""})]})])
        self.style.configure(style, font=("Microsoft YaHei UI", -px(16), "bold"),
                             anchor="center", foreground=foreground, padding=0, width=0)
        self.style.map(style, foreground=[("disabled", ACCENT), ("!disabled", foreground)])

    def _enter(self, event):
        if event.widget == self.button or not self._has_code:
            self.button.invoke()
        else:
            self.copy_button.invoke()
        return "break"

    def status(self, title, subtitle, picture=0):
        self.canvas.itemconfigure("steps", state="hidden")
        self.canvas.itemconfigure(self.hero, image=self.pictures[picture])
        self.canvas.itemconfigure(self.title, text=title)
        self.canvas.itemconfigure(self.subtitle, text=subtitle)

    def progress(self, stage, title):
        self.status(title, "")
        self.canvas.itemconfigure("steps", state="normal")
        for i, item in enumerate(self.steps):
            self.canvas.itemconfigure(item, fill=ACCENT if i == stage else MUTED,
                                      font=("Microsoft YaHei UI", -self.px(14),
                                            "bold" if i == stage else "normal"))

    def actions(self, text, *, busy=False, complete=False, retry=False):
        px = self.px
        if complete != self._compact:
            self.canvas.move("intro", 0, px(38) if complete else -px(38))
            self.canvas.itemconfigure("slots", state="hidden" if complete else "normal")
            self._compact = complete
        split = self._has_code and not busy
        self.button.configure(text=text, state="disabled" if busy else "normal",
                              style="Secondary.TButton" if split else "Primary.TButton",
                              image="" if busy or split else self.icons["retry" if retry else "scan"],
                              cursor="arrow" if busy else "hand2")
        self.button.place(x=px(30), y=px(299), width=px(142 if split else 348), height=px(50))
        if split:
            self.copy_button.place(x=px(184), y=px(299), width=px(194), height=px(50))
            if self.root.focus_get() is self.button:
                self.copy_button.focus_set()
        else:
            if self.root.focus_get() is self.copy_button:
                self.button.focus_set()
            self.copy_button.place_forget()

    def _cancel(self):
        for timer in (self._frame_id, self._copy_id):
            if timer is not None:
                self.root.after_cancel(timer)
        self._frame_id = self._copy_id = None

    def _destroy(self, event):
        if event.widget == self.root:
            self._cancel()

    def set_digits(self, code="", *, loading=False):
        self._cancel()
        self._has_code = bool(code)
        self.canvas.configure(cursor="")
        for i, x in enumerate(CENTERS):
            self.canvas.itemconfigure(self.digits[i], text=code[i] if code else "", fill=INK)
            self.canvas.coords(self.digits[i], self.px(x), self.px(245))
            self.canvas.itemconfigure(self.dashes[i], fill="" if code else "#b6c3d7")
            self.canvas.coords(self.dashes[i], self.px(x-5), self.px(247),
                               self.px(x+5), self.px(247))
        if loading or code:
            self._animate(time.monotonic())

    def _animate(self, start):
        # 只改变六个已有对象的位置与颜色，不反复生成位图或累积帧。
        t = time.monotonic() - start
        px = self.px
        for i, x in enumerate(CENTERS):
            if self._has_code:
                f = max(0, 1 - max(0, t-i*.028)/.19)**3
                self.canvas.coords(self.digits[i], px(x), px(245+7*f))
                self.canvas.itemconfigure(self.digits[i], fill=_blend(INK, "#f6f8fc", f))
            else:
                f = max(0, math.cos(4.8*t - .72*i))**3
                y = px(247-5*f)
                self.canvas.coords(self.dashes[i], px(x-5), y, px(x+5), y)
                self.canvas.itemconfigure(self.dashes[i], fill=_blend("#bdcae1", ACCENT, f))
        self._frame_id = None
        if not self._has_code or t < .34:
            self._frame_id = self.root.after(16, self._animate, start)

    def copy_feedback(self, text="复制验证码", icon="copy"):
        if self._copy_id:
            self.root.after_cancel(self._copy_id)
            self._copy_id = None
        self.copy_button.configure(text=text, image=self.icons[icon])
        if text != "复制验证码":
            self._copy_id = self.root.after(1600, self.copy_feedback)


def _blend(a, b, f):
    return "#" + "".join(f"{round(int(a[i:i+2],16)*(1-f) + int(b[i:i+2],16)*f):02x}"
                          for i in (1, 3, 5))
