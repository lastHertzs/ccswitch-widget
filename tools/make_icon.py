#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成应用图标：tray.ico（多尺寸）+ 验收用预览 PNG。纯标准库，构建期跑一次。

设计
----
三根竖柱 = Token 的输入 / 输出 / 缓存，配色直接取 theme.py 的三元色。
用户从托盘扫一眼就能和面板上那三条数据线对上号——颜色即语义，不需要学习。

为什么不选圆环 / 表盘
--------------------
那两个在 16px 任务栏尺寸下会失效。圆环缺口只占 9%，缩小后缺口消失，
看起来永远是 100%；表盘指针 3px 缩到 16px 只剩 0.5px，直接看不见。
三根柱缩到 16px 时每根仍有 3px 宽、1px 间隙，是唯一能保住轮廓的方案。

为什么不留顶部渐变细线
----------------------
面板卡片顶部有一条 #FFD479→#8C9CFF 渐变细线。但在 16px 图标里它只有
0.4px，渲染出来是一道灰雾，不承载任何信息，却占掉 24px 垂直空间。
删掉后柱子能高 28%。渐变语言改由三根柱自身的颜色承担——
它们正好是那段渐变的三段。

小尺寸单独调优
--------------
<=24px 时柱宽、间隙、柱高全部取整到整数像素并重新居中。
16px 里 2.75px 的柱经抗锯齿会糊成一片，取整成 3px 才有清晰边界。

用法
----
    python tools/make_icon.py

产物：
    tray.ico            8 个尺寸，32bpp BGRA DIB
    docs/app-icon.png   深浅底实尺寸对照 + 16px 放大，用于人工验收
"""

import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# ===== 设计规格（以 256×256 为基准，其余等比缩放）=====
# 卡片边距 8/256 = 3.1%：比常见的 12 更满，小尺寸时能多榨出 4% 的画布
CARD_BOX = (8.0, 8.0, 248.0, 248.0)
# 圆角 46/256 = 18%：够现代，又不至于缩到 16px 时糊成一个圆
CARD_RADIUS = 46.0
CARD_FILL = (0x1A, 0x22, 0x38)
# 描边必须够亮：深色卡片压在深色任务栏上，全靠它分离边缘
CARD_EDGE = (0x3D, 0x4E, 0x76)
EDGE_W = 3.0

# 三根柱：颜色从 theme.py 的 input / output / cache 原样搬来，不另配色
BAR_COLORS = (
    (0x5B, 0x9C, 0xF8),   # input
    (0xF0, 0xA9, 0x4B),   # output
    (0x3A, 0xC4, 0x9C),   # cache
)
# 高度递增，读作「用量在累积」。最矮那根必须留够高度：
# 64 高配 44 宽只有 1.45:1，接近方形，圆角一加就读成药丸。
# 拉成 78 起跳、相邻差 52，比例为 1.8 / 3.0 / 4.2，柱感才立得起来。
BAR_HEIGHTS = (78.0, 130.0, 182.0)
BAR_W = 42.0
# 间隙 18（柱宽的 43%）：16px 时取整成 1.13px→1px，仍能把三根柱分开。
# 间隙若只有 14，缩到 16px 是 0.875px，抗锯齿后三柱会糊成一片。
BAR_GAP = 18.0
BASELINE = 212.0          # 三柱共底；距卡片底边 248 留 36px
# 柱顶圆角 8（柱宽的 19%）：保持「柱」的硬朗，14 会读成药丸
BAR_CAP = 8.0

SIZES = (16, 20, 24, 32, 48, 64, 128, 256)
SS = 4                    # 超采样 4x4 = 16 个子采样点/像素

# 预览用底色：Windows 11 深色 / 浅色任务栏的实际取值
BG_DARK = (0x20, 0x20, 0x20)
BG_LIGHT = (0xF2, 0xF2, 0xF2)
PAGE_BG = (0xFA, 0xFA, 0xFB)


def _in_round_rect(x, y, box, r):
    """点是否落在圆角矩形内。圆心钳制法：内部点的距离自然为 0。"""
    x0, y0, x1, y1 = box
    if x < x0 or x > x1 or y < y0 or y > y1:
        return False
    r = max(0.0, min(r, (x1 - x0) / 2.0, (y1 - y0) / 2.0))
    cx = min(max(x, x0 + r), x1 - r)
    cy = min(max(y, y0 + r), y1 - r)
    dx, dy = x - cx, y - cy
    return dx * dx + dy * dy <= r * r


def _geometry(size):
    """按目标尺寸算出全部形状位置。"""
    k = size / 256.0
    card = tuple(v * k for v in CARD_BOX)
    radius = CARD_RADIUS * k

    small = size <= 24
    # 小尺寸不画描边。16px 画布上一个像素格就是 1px，任何亚像素描边
    # 都会把整列渗成描边色——实测 0.35px 仍占掉 8 列，柱子周围没有呼吸空间，
    # 卡片内部被描边围成一圈。这一档改用底色与任务栏的明度差来分离边缘，
    # 16px 图标本来就该做减法，细节留给 32px 以上。
    edge = 0.0 if small else max(0.8, EDGE_W * k)

    if small:
        # 小尺寸不能等比缩：等比下来间隙不足 1px，两侧颜色各侵蚀一半就没了。
        # 手工指定整数像素，且间隙 >= 柱宽的 2/3 —— 间隙比这更窄一定被吃掉。
        if size <= 16:
            bw, gap = 3.0, 2.0      # 3*3+2*2 = 13，卡片内可用 15，左右各留 1
        else:
            bw, gap = 4.0, 3.0
    else:
        bw = BAR_W * k
        gap = BAR_GAP * k

    total = bw * 3 + gap * 2
    left = (size - total) / 2.0
    base = BASELINE * k
    cap = min(BAR_CAP * k, bw / 2.0)

    bars = []
    for i, color in enumerate(BAR_COLORS):
        h = BAR_HEIGHTS[i] * k
        if small:
            h = max(3.0, float(round(h)))   # 柱高取整，避免柱顶落在半像素上
        x0 = left + i * (bw + gap)
        bars.append((color, (x0, base - h, x0 + bw, base), cap))
    return card, radius, edge, bars


def _sample(x, y, geo):
    """取一个子采样点的颜色；None 表示透明。柱优先于卡片。"""
    card, radius, edge, bars = geo
    for color, box, cap in bars:
        if _in_round_rect(x, y, box, cap):
            return color
    if _in_round_rect(x, y, card, radius):
        if edge <= 0:
            return CARD_FILL      # 小尺寸不描边，整个卡片一个色
        inner = (card[0] + edge, card[1] + edge, card[2] - edge, card[3] - edge)
        if not _in_round_rect(x, y, inner, max(0.0, radius - edge)):
            return CARD_EDGE
        return CARD_FILL
    return None


def render_rgba(size):
    """渲染 size×size 图标，返回自上而下的 RGBA 行列表。"""
    geo = _geometry(size)
    rows = []
    n = float(SS * SS)
    for py in range(size):
        row = bytearray()
        for px in range(size):
            ar = ag = ab = 0.0
            hit = 0
            for sy in range(SS):
                y = py + (sy + 0.5) / SS
                for sx in range(SS):
                    c = _sample(px + (sx + 0.5) / SS, y, geo)
                    if c is not None:
                        ar += c[0]
                        ag += c[1]
                        ab += c[2]
                        hit += 1
            if hit:
                # 颜色按覆盖点平均（否则边缘会被透明处拉黑），透明度单独算
                row += bytes((round(ar / hit), round(ag / hit),
                              round(ab / hit), round(hit * 255 / n)))
            else:
                row += b"\x00\x00\x00\x00"
        rows.append(bytes(row))
    return rows


def _dib(size, rows):
    """RGBA 行 → ICO 内嵌 32bpp BGRA DIB（自下而上，含 AND 掩码）。"""
    header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0,
                         size * size * 4, 0, 0, 0, 0)
    px = bytearray()
    for row in reversed(rows):
        for i in range(0, len(row), 4):
            r, g, b, a = row[i:i + 4]
            px += bytes((b, g, r, a))
    mask_row = ((size + 31) // 32) * 4
    return header + bytes(px) + bytes(mask_row * size)


def write_ico(path, size_to_rows, png_sizes=(64, 128, 256)):
    """写多尺寸 ICO。

    大尺寸（>=64）用 PNG 压缩，小尺寸用 DIB：
      - Vista 以后的 shell 支持 PNG 条目，256x256 存 DIB 要 262KB，
        PNG 只占几 KB，不压缩会让 ico 涨到 370KB
      - 托盘走 LoadImageW，老接口对 DIB 兼容最稳，16/20/24/32/48 全用 DIB
    """
    items = sorted(size_to_rows.items())
    blobs = []
    for size, rows in items:
        if size in png_sizes:
            blobs.append(_png_bytes(size, rows))
        else:
            blobs.append(_dib(size, rows))
    out = bytearray(struct.pack("<HHH", 0, 1, len(items)))
    offset = 6 + 16 * len(items)
    for (size, _), blob in zip(items, blobs):
        # 256 在 ICONDIRENTRY 的 bWidth 里必须写 0（单字节存不下 256）
        dim = 0 if size >= 256 else size
        out += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(blob), offset)
        offset += len(blob)
    for blob in blobs:
        out += blob
    path.write_bytes(bytes(out))
    return len(out)


def _png_bytes(width, rgba_rows):
    """内存中编码 PNG（8 位 RGBA），供 ICO 条目内嵌。"""
    height = len(rgba_rows)
    raw = b"".join(b"\x00" + bytes(r) for r in rgba_rows)

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    out = b"\x89PNG\r\n\x1a\n"
    out += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
    out += chunk(b"IDAT", zlib.compress(raw, 9))
    out += chunk(b"IEND", b"")
    return out


def write_png(path, width, height, rgba_rows):
    """独立 PNG 文件，用于人工验收预览。"""
    path.write_bytes(_png_bytes(width, rgba_rows))


class Canvas:
    """极简 RGBA 画布：填底色 + 贴图标（alpha 混合）+ 最近邻放大。"""

    def __init__(self, w, h, bg):
        self.w, self.h = w, h
        self.buf = bytearray()
        row = bytes(bg + (0xFF,)) * w
        for _ in range(h):
            self.buf += row

    def fill(self, x0, y0, x1, y1, bg):
        x0, y0 = max(0, x0), max(0, y0)
        x1, y1 = min(self.w, x1), min(self.h, y1)
        row = bytes(bg + (0xFF,)) * (x1 - x0)
        for y in range(y0, y1):
            i = (y * self.w + x0) * 4
            self.buf[i:i + len(row)] = row

    def blit(self, rows, ox, oy):
        for y, row in enumerate(rows):
            yy = oy + y
            if not (0 <= yy < self.h):
                continue
            for x in range(len(row) // 4):
                xx = ox + x
                if not (0 <= xx < self.w):
                    continue
                i = x * 4
                a = row[i + 3] / 255.0
                if a <= 0:
                    continue
                j = (yy * self.w + xx) * 4
                for c in range(3):
                    self.buf[j + c] = round(row[i + c] * a + self.buf[j + c] * (1 - a))

    def rows(self):
        stride = self.w * 4
        return [bytes(self.buf[y * stride:(y + 1) * stride]) for y in range(self.h)]


def _zoom(rows, size, factor):
    """最近邻放大，用来看清 16px 图标的真实像素边界。"""
    out = []
    for row in rows:
        wide = bytearray()
        for x in range(size):
            wide += row[x * 4:x * 4 + 4] * factor
        for _ in range(factor):
            out.append(bytes(wide))
    return out


def build_preview(cache):
    """验收图：大图标对照 → 任务栏实尺寸条 → 16px 放大。

    布局全部用显式 y 游标累加，不靠公式拼凑，避免上次那种溢出与重叠。
    """
    pad = 24
    label_h = 22
    big = 256
    strip_h = 44
    zoom_f = 12
    zoom_side = 16 * zoom_f

    # 宽度预算：两个 256 并排 = 512，加中间 24 间距与两侧 24 边距 = 584 <= 680
    cw = 680
    y = pad
    y += label_h
    row_big_top = y
    y += big + pad
    y += label_h
    row_strip_top = y
    y += strip_h * 2 + 12
    y += pad + label_h
    row_zoom_top = y
    y += zoom_side + pad
    ch = y

    cv = Canvas(cw, ch, PAGE_BG)

    # --- 大图标：深底 / 浅底 各一个 256 ---
    for i, bg in enumerate((BG_DARK, BG_LIGHT)):
        x0 = pad + i * (big + 24)
        cv.fill(x0, row_big_top, x0 + big, row_big_top + big, bg)
        cv.blit(cache[256], x0, row_big_top)

    # --- 任务栏实尺寸：16/20/24/32/48 底部对齐，模拟真实栏高 ---
    strip_sizes = (16, 20, 24, 32, 48)
    for i, bg in enumerate((BG_DARK, BG_LIGHT)):
        sy = row_strip_top + i * (strip_h + 12)
        cv.fill(pad, sy, cw - pad, sy + strip_h, bg)
        x = pad + 16
        for s in strip_sizes:
            cv.blit(cache[s], x, sy + (strip_h - s) // 2)
            x += s + 22

    # --- 16px 放大 12 倍：最容易崩的一档，单独看清楚 ---
    zr = _zoom(cache[16], 16, zoom_f)
    for i, bg in enumerate((BG_DARK, BG_LIGHT)):
        x0 = pad + i * (zoom_side + 24)
        cv.fill(x0, row_zoom_top, x0 + zoom_side, row_zoom_top + zoom_side, bg)
        cv.blit(zr, x0, row_zoom_top)

    return cw, ch, cv.rows()


def main():
    cache = {}
    for size in SIZES:
        cache[size] = render_rgba(size)
        print(f"  渲染 {size:>3}x{size:<3} 完成")

    ico = ROOT / "tray.ico"
    n = write_ico(ico, cache)
    print(f"\ntray.ico            {len(SIZES)} 个尺寸, {n / 1024:.1f} KB")

    w, h, rows = build_preview(cache)
    png = ROOT / "docs" / "app-icon.png"
    write_png(png, w, h, rows)
    print(f"docs/app-icon.png   {w}x{h}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
