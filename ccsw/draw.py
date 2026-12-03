#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""画布原语：圆角矩形、颜色混合、线性图标、推针。纯绘制，不持有状态。"""

import math

# ===== 图钉（推针）几何 =====
# 局部坐标：针尖朝下（+y），整体 span 20（y -10..10）、宽 14。
# 这组点就是 Material Icons「push_pin」24dp 原始路径按 (x-12, y-12) 归一化、
# 把贝塞尔圆角折成直线段的结果——也就是 Chrome 的「固定标签页」、
# Google Keep、Edge 等一大批软件在用的同一枚图钉。
#
# 关键比例（前面几版全栽在这里，务必别再改）：
#   帽   y -10..-8   高仅 2，宽 12   ← 帽是一条「扁横条」，不是球
#   身   y  -8..-3   宽 8
#   喇叭 y  -3..0    由 8 外扩到 14  ← 这一圈比帽更宽，才是图钉的识别特征
#   裙边 y   0..2    宽 14
#   针   y   2..10   宽 2
#
# 三版失败史：① 空心环 + 竖杆 + 底横杠 → 读成奖杯；② 圆头 + 短粗针 → 读成温度计；
# ③ 帽做太高（占 1/3 高度）→ 读成气球 / 水滴。共同病根是帽太厚、法兰不突出。
PIN_TILT = 45.0          # 倾斜角；与 Chrome 固定标签页、Keep 一致，正着放像温度计
PIN_SHAPE = (
    (4.00, -3.00), (4.00, -8.00), (5.00, -8.00), (6.00, -9.00), (5.00, -10.00),
    (-5.00, -10.00), (-6.00, -9.00), (-5.00, -8.00), (-4.00, -8.00), (-4.00, -3.00),
    (-7.00, 0.00), (-7.00, 2.00), (-1.03, 2.00), (-1.03, 9.00), (-0.03, 10.00),
    (0.97, 9.00), (0.97, 2.00), (7.00, 2.00), (7.00, 0.00),
)
PIN_SPAN = 20.0          # 局部总高：10.0 - (-10.0)
PIN_WIDTH = 14.0         # 最宽处（法兰/裙边）

# 描边专用路径：把针从 2.0 加粗到 3.4、针尖略微加长，其余不动。
# 原因是 21px 下针只有 2.1px 宽，2px 描边的左右两条边线会叠在一起，
# 看起来像一根实心粗棍，空心语义就丢了。实测（docs/_tmp_pin_twostate.png）
# 胖化后 1:1 下仍能看出是空心轮廓，且形状识别度没有下降。
PIN_SHAPE_OUTLINE = (
    (4.00, -3.00), (4.00, -8.00), (5.00, -8.00), (6.00, -9.00), (5.00, -10.00),
    (-5.00, -10.00), (-6.00, -9.00), (-5.00, -8.00), (-4.00, -8.00), (-4.00, -3.00),
    (-7.00, 0.00), (-7.00, 2.00), (-1.70, 2.00), (-1.70, 8.60), (-0.50, 10.00),
    (0.90, 8.60), (0.90, 2.00), (7.00, 2.00), (7.00, 0.00),
)


def pin_points(cx, cy, size, tilt=PIN_TILT, outline_path=False):
    """把图钉轮廓缩放、旋转、平移到 (cx, cy)，返回展平的坐标列表。

    Tk Canvas 不能旋转图元，角度只能自己算。size 是**局部高度**（未旋转时
    从帽顶到针尖），旋转 45° 后包围盒约 0.89×size。旋转后形状关于中心并不
    对称（针在右下、帽在左上），所以最后按包围盒回正——否则视觉重心会偏离
    命中区中心，30px 的点击区看起来像偏了一角。

    outline_path=True 换用加粗针的版本，供空心描边绘制；实心填充用默认路径。
    """
    shape = PIN_SHAPE_OUTLINE if outline_path else PIN_SHAPE
    k = size / PIN_SPAN
    rad = math.radians(tilt)
    cos_t, sin_t = math.cos(rad), math.sin(rad)
    raw = []
    for lx, ly in shape:
        x, y = lx * k, ly * k
        raw.append((x * cos_t - y * sin_t, x * sin_t + y * cos_t))
    xs = [p[0] for p in raw]
    ys = [p[1] for p in raw]
    ox = cx - (min(xs) + max(xs)) / 2
    oy = cy - (min(ys) + max(ys)) / 2
    out = []
    for x, y in raw:
        out.append(x + ox)
        out.append(y + oy)
    return out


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
        # 与头部图钉同一套几何（draw.pin_points），菜单里缩到 14px。
        # 菜单项自带 hover 高亮，这里不区分置顶状态。
        c.create_polygon(*pin_points(x, y, 14.0), fill=color, outline=color, width=1)
    elif kind == "update":
        # 放大镜 = 检查。两个更直觉的选择都试过并否掉了：
        # 环形箭头和上面的「立即刷新」几乎一样，向下箭头加底托又和
        # 「隐藏到托盘」的箭头撞车。12px 下只能靠形状差异区分，不能靠语义猜。
        c.create_oval(x - 6, y - 7, x + 2, y + 1, outline=color, width=2)
        c.create_line(x + 2, y + 1, x + 7, y + 6, fill=color, width=2)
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
