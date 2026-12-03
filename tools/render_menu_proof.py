#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""渲染 v0.2.4 右键菜单验收图 docs/menu-update.png。

做法是"真刀真枪"：挂真实的 Tk 窗口，调真实的 MenuMixin.draw_menu()，
然后用 GDI BitBlt 把窗口区域截下来。不手抄坐标、不用 PIL——
手抄的验收图会慢慢和代码走偏，截图不会。

跑法：D:/software/Python/python.exe tools/render_menu_proof.py
"""

import ctypes
import struct
import sys
import time
import zlib
from ctypes import wintypes
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import tkinter as tk

from ccsw.theme import (FONT, FONT_FAMILY, MENU_HEADER_H, MENU_ITEM_H,
                        MENU_W, MONO_FAMILY, pick_theme)
from ccsw.ui_menu import MenuMixin

ZOOM = 2
GAP = 26
PAD = 22
BG = "#13161D"
OUT = Path(__file__).resolve().parent.parent / "docs" / "menu-update.png"


class Host(MenuMixin):
    """只提供 draw_menu 需要的属性，窗口用真的。"""

    def __init__(self, root):
        self.root = root
        self.theme = pick_theme("dark")
        self.scale = 1.0
        self.menu_open = True
        self.menu_hover = 1
        self.menu_rects = []
        self.menu_source = "widget"
        self.menu_canvas = tk.Canvas(root, width=MENU_W, height=200,
                                     bg=self.theme["card"], highlightthickness=0)
        self.menu_canvas.place(x=0, y=0)


def menu_h(menu):
    return 10 + MENU_HEADER_H + sum(MENU_ITEM_H if m else 15 for m in menu) + 8


def grab_png(x, y, w, h, path):
    """GDI 截屏 -> zlib 手写 PNG（无 PIL）。"""
    u32, g32 = ctypes.windll.user32, ctypes.windll.gdi32
    hdc_screen = u32.GetDC(0)
    hdc_mem = g32.CreateCompatibleDC(hdc_screen)
    hbmp = g32.CreateCompatibleBitmap(hdc_screen, w, h)
    g32.SelectObject(hdc_mem, hbmp)
    g32.BitBlt(hdc_mem, 0, 0, w, h, hdc_screen, x, y, 0x00CC0020)  # SRCCOPY

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                    ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                    ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD),
                    ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG),
                    ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]

    bi = BITMAPINFOHEADER()
    bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bi.biWidth, bi.biHeight = w, -h      # 负高度 = 自上而下
    bi.biPlanes, bi.biBitCount = 1, 32
    buf = ctypes.create_string_buffer(w * h * 4)
    g32.GetDIBits(hdc_mem, hbmp, 0, h, buf, ctypes.byref(bi), 0)
    g32.DeleteObject(hbmp)
    g32.DeleteDC(hdc_mem)
    u32.ReleaseDC(0, hdc_screen)

    raw = bytearray()
    data = buf.raw
    for row in range(h):
        raw.append(0)                    # filter type 0
        base = row * w * 4
        for col in range(w):
            b, g, r = data[base + col * 4], data[base + col * 4 + 1], data[base + col * 4 + 2]
            raw += bytes((r, g, b))

    def chunk(tag, payload):
        return (struct.pack(">I", len(payload)) + tag + payload
                + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF))

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += chunk(b"IEND", b"")
    path.write_bytes(png)
    return len(png)


def main():
    root = tk.Tk()
    root.overrideredirect(True)
    root.configure(bg=BG)
    h = Host(root)

    # 量高度
    h.menu_source = "widget"
    h1 = menu_h(h.menu_items)
    h.menu_source = "tray"
    h2 = menu_h(h.menu_items)
    col_h = max(h1, h2)

    W = PAD * 2 + MENU_W * ZOOM * 2 + GAP
    H = PAD * 2 + col_h * ZOOM + 30
    root.geometry(f"{W}x{H}+60+60")

    cv = tk.Canvas(root, width=W, height=H, bg=BG, highlightthickness=0)
    cv.place(x=0, y=0)
    cv.create_text(PAD, PAD - 10, text="挂件右键", anchor="sw",
                   fill="#66718A", font=(FONT_FAMILY, 9))
    cv.create_text(PAD + MENU_W * ZOOM + GAP, PAD - 10, text="托盘右键",
                   anchor="sw", fill="#66718A", font=(FONT_FAMILY, 9))

    # 逐个菜单：画到离屏 canvas，再按 ZOOM 重新描到合成画布
    for i, (src, hh) in enumerate((("widget", h1), ("tray", h2))):
        h.menu_source = src
        h.menu_canvas.configure(width=MENU_W, height=hh)
        h.menu_canvas.delete("all")
        h.draw_menu()
        ox = PAD + i * (MENU_W * ZOOM + GAP)
        oy = PAD
        for item in h.menu_canvas.find_all():
            kind = h.menu_canvas.type(item)
            coords = h.menu_canvas.coords(item)
            co = [v * ZOOM + (ox if k % 2 == 0 else oy) for k, v in enumerate(coords)]
            kw = {}
            valid = {"rectangle": ("fill", "outline"),
                     "oval": ("fill", "outline"),
                     "line": ("fill",), "polygon": ("fill", "outline"),
                     "arc": ("outline",), "text": ("fill",)}.get(kind, ())
            for opt in valid:
                v = h.menu_canvas.itemcget(item, opt)
                if v:
                    kw[opt] = v
            if kind != "text":
                wv = h.menu_canvas.itemcget(item, "width")
                if wv:
                    kw["width"] = float(wv) * ZOOM
            if kind == "text":
                fnt = h.menu_canvas.itemcget(item, "font")
                parts = fnt.replace("{", "").replace("}", "").split()
                # font 形如 "{Segoe UI Variable Text} 9 bold" —— 最后一段可能是 bold
                nums = [p for p in parts if p.replace(".", "").isdigit()]
                size = int(float(nums[-1]) * ZOOM) if nums else 9 * ZOOM
                style = "bold" if "bold" in parts else "normal"
                kw["text"] = h.menu_canvas.itemcget(item, "text")
                kw["anchor"] = h.menu_canvas.itemcget(item, "anchor")
                kw["font"] = ("Segoe UI Variable Text" if "Segoe" in fnt
                              else ("Cascadia Mono" if "Cascadia" in fnt
                                    else parts[0]), size, style)
                cv.create_text(*co, **kw)
            elif kind == "rectangle":
                cv.create_rectangle(*co, **kw)
            elif kind == "oval":
                cv.create_oval(*co, **kw)
            elif kind == "line":
                cv.create_line(*co, **kw)
            elif kind == "polygon":
                cv.create_polygon(*co, **kw)
            elif kind == "arc":
                kw["start"] = float(h.menu_canvas.itemcget(item, "start"))
                kw["extent"] = float(h.menu_canvas.itemcget(item, "extent"))
                kw["style"] = h.menu_canvas.itemcget(item, "style")
                cv.create_arc(*co, **kw)

    cv.create_text(PAD, H - PAD + 4, text="U = 检查更新（强制重拉 GitHub feed，不吃缓存）",
                   anchor="w", fill="#3AC49C", font=(MONO_FAMILY, 8))

    root.deiconify()
    root.lift()
    root.attributes("-topmost", True)
    root.update()
    time.sleep(0.6)
    root.update()

    x, y = root.winfo_rootx(), root.winfo_rooty()
    size = grab_png(x, y, W, H, OUT)
    root.destroy()
    print(f"wrote {OUT} ({size} bytes, {W}x{H})")


if __name__ == "__main__":
    main()
