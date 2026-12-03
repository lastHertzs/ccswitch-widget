#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""画布原语：圆角矩形、颜色混合、线性图标。纯绘制，不持有状态。"""


def rounded_rect(c, x1, y1, x2, y2, r, fill, outline=None, width=1):
    """用圆弧 + 矩形绘制圆角矩形，避免依赖 PIL。坐标均为 design px。"""
    r = max(0, min(r, (x2 - x1) // 2, (y2 - y1) // 2))
    items = [
        c.create_arc(x1, y1, x1 + 2 * r, y1 + 2 * r, start=90, extent=90, fill=fill, outline=fill),
        c.create_arc(x2 - 2 * r, y1, x2, y1 + 2 * r, start=0, extent=90, fill=fill, outline=fill),
        c.create_arc(x1, y2 - 2 * r, x1 + 2 * r, y2, start=180, extent=90, fill=fill, outline=fill),
        c.create_arc(x2 - 2 * r, y2 - 2 * r, x2, y2, start=270, extent=90, fill=fill, outline=fill),
        c.create_rectangle(x1 + r, y1, x2 - r, y2, fill=fill, outline=fill),
        c.create_rectangle(x1, y1 + r, x2, y2 - r, fill=fill, outline=fill),
    ]
    if outline:
        items += [
            c.create_arc(x1, y1, x1 + 2 * r, y1 + 2 * r, start=90, extent=90, style="arc", outline=outline, width=width),
            c.create_arc(x2 - 2 * r, y1, x2, y1 + 2 * r, start=0, extent=90, style="arc", outline=outline, width=width),
            c.create_arc(x1, y2 - 2 * r, x1 + 2 * r, y2, start=180, extent=90, style="arc", outline=outline, width=width),
            c.create_arc(x2 - 2 * r, y2 - 2 * r, x2, y2, start=270, extent=90, style="arc", outline=outline, width=width),
            c.create_line(x1 + r, y1, x2 - r, y1, fill=outline, width=width),
            c.create_line(x1 + r, y2, x2 - r, y2, fill=outline, width=width),
            c.create_line(x1, y1 + r, x1, y2 - r, fill=outline, width=width),
            c.create_line(x2, y1 + r, x2, y2 - r, fill=outline, width=width),
        ]
    return items


def mix_color(a, b, ratio):
    """线性插值两个 #RRGGBB 颜色。"""
    ar, ag, ab = (int(a[i:i + 2], 16) for i in (1, 3, 5))
    br, bg, bb = (int(b[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02X%02X%02X" % (
        int(ar + (br - ar) * ratio),
        int(ag + (bg - ag) * ratio),
        int(ab + (bb - ab) * ratio),
    )


def menu_icon(c, x, y, kind, color):
    """12px 线性图标，中心点 (x, y)，design px。"""
    if kind == "refresh":
        c.create_arc(x - 6, y - 6, x + 6, y + 6, start=40, extent=280,
                     style="arc", outline=color, width=2)
        c.create_polygon(x + 3, y - 9, x + 9, y - 7, x + 7, y - 1, fill=color)
    elif kind == "pin":
        # 与 widget.py 头部图钉同一套画法：圆头 + 收尖的针，没有底座横杠。
        # 旧版那三笔（空心环 / 竖杆 / 底横）在 12px 里读成奖杯，别再复用。
        # 菜单项自带选中态，这里不画右上角的状态点。
        c.create_oval(x - 3, y - 6.5, x + 3, y - 0.5, outline=color, width=2)
        c.create_polygon(x - 1.2, y - 1, x + 1.2, y - 1, x, y + 6,
                         fill="", outline=color, width=2)
    elif kind == "power":
        c.create_arc(x - 6, y - 6, x + 6, y + 6, start=315, extent=270,
                     style="arc", outline=color, width=2)
        c.create_line(x, y - 8, x, y, fill=color, width=2)
    elif kind == "minimize":
        # 向下收进托盘
        c.create_rectangle(x - 7, y + 2, x + 7, y + 5, fill=color)
        c.create_line(x, y - 7, x, y + 1, fill=color, width=2)
        c.create_polygon(x - 3, y - 3, x + 3, y - 3, x, y + 3, fill=color)
    elif kind == "show":
        # 窗口从托盘弹出
        c.create_rectangle(x - 7, y + 3, x + 7, y + 6, outline=color, width=2)
        c.create_line(x, y + 1, x, y - 6, fill=color, width=2)
        c.create_polygon(x - 3, y - 2, x + 3, y - 2, x, y - 8, fill=color)
    elif kind == "tag":
        # 版本标签：左侧圆孔 + 右侧尖角，读作「吊牌」
        c.create_polygon(x - 7, y - 6, x + 2, y - 6, x + 7, y, x + 2, y + 6,
                         x - 7, y + 6, outline=color, fill="", width=2)
        c.create_oval(x - 4, y - 2, x - 2, y + 1, outline=color, fill=color)
