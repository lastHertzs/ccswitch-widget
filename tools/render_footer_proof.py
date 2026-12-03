#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""渲染 v0.2.4 页脚多态验收图 docs/footer-update.png。

关键原则：**直接调真实的 UsageWidget.footer()**，不抄一份绘制逻辑。
抄出来的图会慢慢和代码走偏——上一版图钉就吃过这个亏。

做一个只有 canvas/theme/scale/cfg 的壳子，把 footer 从主类上借过来，
所以画出来的每一段文案、每个颜色都是线上那段代码的结果。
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

from ccsw.theme import DESIGN_W, FONT_FAMILY, pick_theme
from ccsw.widget import UsageWidget

ZOOM = 2
PAD = 26
BG = "#13161D"
ROW_H = 46          # design px，够放下页脚那一行
FOOT = 24           # footer(h) 里 y = h - 24，所以 h 取 ROW_H 时基线在 22 附近
OUT = Path(__file__).resolve().parent.parent / "docs" / "footer-update.png"


def grab_png(x, y, w, h, path):
    u32, g32 = ctypes.windll.user32, ctypes.windll.gdi32
    hdc_screen = u32.GetDC(0)
    hdc_mem = g32.CreateCompatibleDC(hdc_screen)
    hbmp = g32.CreateCompatibleBitmap(hdc_screen, w, h)
    g32.SelectObject(hdc_mem, hbmp)
    g32.BitBlt(hdc_mem, 0, 0, w, h, hdc_screen, x, y, 0x00CC0020)

    class BIH(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                    ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                    ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD),
                    ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG),
                    ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]

    bi = BIH()
    bi.biSize = ctypes.sizeof(BIH)
    bi.biWidth, bi.biHeight = w, -h
    bi.biPlanes, bi.biBitCount = 1, 32
    buf = ctypes.create_string_buffer(w * h * 4)
    g32.GetDIBits(hdc_mem, hbmp, 0, h, buf, ctypes.byref(bi), 0)
    g32.DeleteObject(hbmp)
    g32.DeleteDC(hdc_mem)
    u32.ReleaseDC(0, hdc_screen)

    raw = bytearray()
    data = buf.raw
    for row in range(h):
        raw.append(0)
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


class Checker:
    def __init__(self, latest=None):
        self._latest = latest

    def state(self):
        return self._latest, None, True

    def newer(self):
        return bool(self._latest)

    def consume_manual(self):
        return False


class Shell:
    """只提供 footer() 需要的属性，真正的方法从 UsageWidget 借过来。"""

    footer = UsageWidget.footer
    text = UsageWidget.text
    text_on = UsageWidget.text_on
    num_on = UsageWidget.num_on
    measure = UsageWidget.measure

    def __init__(self, c, cfg, theme):
        self.canvas = c
        self.cfg = cfg
        self.theme = theme
        self.scale = 1.0
        self.last_update = "14:23:07"
        self._footer_hit = None
        self.upd_downloading = False
        self.upd_progress = 0.0
        self.upd_error = None
        self.upd_probing = False
        self.upd = Checker()


def main():
    root = tk.Tk()
    root.overrideredirect(True)
    root.configure(bg=BG)
    theme = pick_theme("dark")

    cases = [
        ("常态（无新版）", {}),
        ("运行中查到新版本", dict(latest="v0.2.4")),
        ("手动点了「检查更新」", dict(probing=True)),
        ("下载中 62%", dict(latest="v0.2.4", downloading=True, progress=0.62)),
        ("下载失败", dict(latest="v0.2.4", error="timed out")),
    ]

    total_h = PAD * 2 + (ROW_H * ZOOM + 22) * len(cases)
    W = DESIGN_W * ZOOM + PAD * 2
    root.geometry(f"{W}x{total_h}+60+60")
    cv = tk.Canvas(root, width=W, height=total_h, bg=BG, highlightthickness=0)
    cv.place(x=0, y=0)

    # 用 design px 坐标画，再统一乘 ZOOM 贴上去。canvas 自带缩放层不好用，
    # 所以先把每行画到独立离屏 canvas，再按 ZOOM 重描。
    off = tk.Canvas(root, width=DESIGN_W, height=ROW_H)

    yy = PAD
    for name, kw in cases:
        cv.create_text(PAD, yy - 4, text=name, anchor="sw",
                       fill="#66718A", font=(FONT_FAMILY, 8))
        cv.create_rectangle(PAD, yy, PAD + DESIGN_W * ZOOM, yy + ROW_H * ZOOM,
                            fill=theme["card"], outline="")

        sh = Shell(off, {"refresh_seconds": 5}, theme)
        sh.upd = Checker(kw.get("latest"))
        sh.upd_probing = kw.get("probing", False)
        sh.upd_downloading = kw.get("downloading", False)
        sh.upd_progress = kw.get("progress", 0.0)
        sh.upd_error = kw.get("error")
        off.delete("all")
        off.configure(width=DESIGN_W, height=ROW_H)
        sh.footer(ROW_H)

        ox, oy = PAD, yy
        for item in off.find_all():
            kind = off.type(item)
            co = [v * ZOOM + (ox if k % 2 == 0 else oy)
                  for k, v in enumerate(off.coords(item))]
            kw2 = {}
            valid = {"rectangle": ("fill", "outline"), "oval": ("fill", "outline"),
                     "line": ("fill",), "polygon": ("fill", "outline"),
                     "arc": ("outline",), "text": ("fill",)}.get(kind, ())
            for opt in valid:
                v = off.itemcget(item, opt)
                if v:
                    kw2[opt] = v
            if kind != "text":
                wv = off.itemcget(item, "width")
                if wv:
                    kw2["width"] = float(wv) * ZOOM
            if kind == "text":
                fnt = off.itemcget(item, "font")
                parts = fnt.replace("{", "").replace("}", "").split()
                nums = [p for p in parts if p.replace(".", "").isdigit()]
                size = int(float(nums[-1]) * ZOOM) if nums else 8 * ZOOM
                style = "bold" if "bold" in parts else "normal"
                fam = ("Segoe UI Variable Text" if "Segoe" in fnt else
                       ("Cascadia Mono" if "Cascadia" in fnt else
                        ("Bahnschrift" if "Bahnschrift" in fnt else "Microsoft YaHei UI")))
                kw2["text"] = off.itemcget(item, "text")
                kw2["anchor"] = off.itemcget(item, "anchor")
                kw2["font"] = (fam, size, style)
                cv.create_text(*co, **kw2)
            elif kind == "rectangle":
                cv.create_rectangle(*co, **kw2)
            elif kind == "oval":
                cv.create_oval(*co, **kw2)
            elif kind == "line":
                cv.create_line(*co, **kw2)
            elif kind == "polygon":
                cv.create_polygon(*co, **kw2)
            elif kind == "arc":
                kw2["start"] = float(off.itemcget(item, "start"))
                kw2["extent"] = float(off.itemcget(item, "extent"))
                kw2["style"] = off.itemcget(item, "style")
                cv.create_arc(*co, **kw2)

        yy += ROW_H * ZOOM + 22

    root.deiconify()
    root.lift()
    root.attributes("-topmost", True)
    root.update()
    time.sleep(0.6)
    root.update()
    x0, y0 = root.winfo_rootx(), root.winfo_rooty()
    size = grab_png(x0, y0, W, total_h, OUT)
    root.destroy()
    print(f"wrote {OUT} ({size} bytes, {W}x{total_h})")


if __name__ == "__main__":
    main()
