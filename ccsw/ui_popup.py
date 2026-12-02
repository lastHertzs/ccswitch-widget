#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""托盘悬浮小窗：自绘替代系统 tooltip，只展示概览（标题/总成本/命中率/Token）。

依赖主类属性：theme / scale / data / display / cfg / popup_win /
popup_canvas / popup_visible / pos_x / pos_y / tray，以及
virtual_bounds() / draw() / hide_menu() / hide_sort()。
"""

import ctypes
from ctypes import wintypes
from datetime import date

from .draw import mix_color, rounded_rect
from .fmt import fmt_money, fmt_tokens
from .theme import (FONT, FONT_FAMILY, NUM_FAMILY, POPUP_H, POPUP_W)


class PopupMixin:
    """由 UsageWidget 混入，不单独实例化。"""

    # ---------- 托盘悬浮小窗 ----------
    def popup_size(self):
        return round(POPUP_W * self.scale), round(POPUP_H * self.scale)

    def show_popup(self):
        """在托盘图标上方弹出小窗；取不到图标位置时退回鼠标位置。"""
        rect = None
        if self.tray:
            try:
                rect = self.tray.icon_rect()
            except Exception:
                rect = None
        if rect:
            ix, iy, iw, ih = rect
        else:
            pt = ctypes.wintypes.POINT()
            ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
            ix, iy, iw, ih = pt.x - 16, pt.y + 16, 32, 0
        pw, ph = self.popup_size()
        # 水平居中对齐图标，垂直贴在图标上方；空间不足则翻到下方
        x = ix + iw // 2 - pw // 2
        y = iy - ph - 10
        bounds = self.virtual_bounds()
        if y < bounds[1]:
            y = iy + ih + 10
        x = max(bounds[0] + 4, min(x, bounds[0] + bounds[2] - pw - 4))
        y = max(bounds[1] + 4, min(y, bounds[1] + bounds[3] - ph - 4))
        self.popup_win.geometry(f"{pw}x{ph}+{x}+{y}")
        self.draw_popup()
        self.popup_win.deiconify()
        self.popup_win.lift()
        self.popup_win.wm_attributes("-topmost", True)
        self.popup_visible = True

    def hide_popup(self):
        if getattr(self, "popup_visible", False):
            self.popup_win.withdraw()
            self.popup_visible = False

    def draw_popup(self):
        """小窗内容严格限定为：标题 / 总成本 / 命中率圆环 / Token 消耗。"""
        c, t = self.popup_canvas, self.theme
        c.delete("all")
        W, H = POPUP_W, POPUP_H
        left, right = 16, W - 16
        total = ((self.data or {}).get("total")
                 or (self.display or {}).get("total") or {})
        if not total:
            total = dict(cost=0, requests=0, hit_rate=0, input=0, output=0, cache=0, total=0)

        rounded_rect(c, 4, 4, W - 4, H - 4, 14, t["card"], t["card_border"])
        # 顶部渐变线：两端内缩到圆角内，避免压住卡片描边
        seg_w = (right - left) / 20
        for i in range(20):
            x1 = left + i * seg_w
            c.create_line(x1, 14, x1 + seg_w, 14,
                          fill=mix_color(t["accent"], t["hit"], i / 19), width=2)

        # 头部：标题用 semibold 的界面字体，日期用等宽数字更规整
        alive = self.error is None
        c.create_oval(16, 24, 32, 40, fill=t["pill"], outline="")
        c.create_oval(20, 28, 28, 36, fill=t["cache"] if alive else t["error"], outline="")
        self.text_on(c, 40, 32, "CC Switch · 今日用量", FONT["md"], t["text"], "bold")
        d = (self.data or {}).get("date", date.today().isoformat())
        self.num_on(c, 40, 48, d, FONT["xxs"], t["muted"])
        c.create_line(left, 60, right, 60, fill=t["divider"])

        if self.error:
            self.text_on(c, left, 86, "读取用量失败", FONT["md"], t["error"], "bold")
            self.text_on(c, left, 108, (self.error or "")[:36], FONT["xxs"], t["muted"])
            return

        rate = min(1.0, max(0.0, float(total.get("hit_rate", 0) or 0)))
        # 总成本：金额用 DIN 风格数字，字号最大、层级最强
        cny = float(total.get("cost", 0) or 0) * self.fx_rate
        self.text_on(c, left, 77, "今日总成本", FONT["xs"], t["muted"])
        self.num_on(c, left - 1, 109, fmt_money(total.get("cost", 0)), FONT["value"], t["accent"])
        # 副行：≈ ¥金额 · 请求数；¥ 与中文走界面字体，纯数字走 DIN，按实测宽度拼接
        sub_y = 135
        self.text_on(c, left, sub_y, "≈ ", FONT["xs"], t["muted"])
        cur_w = left + self.measure("≈ ", FONT["xs"], family=FONT_FAMILY)
        self.text_on(c, cur_w, sub_y, "¥", FONT["xs"], t["muted"])
        cur_w += self.measure("¥", FONT["xs"], family=FONT_FAMILY) + 3
        cny_s = f"{cny:,.2f}"
        self.num_on(c, cur_w, sub_y, cny_s, FONT["num_xs"], t["muted"])
        cur_w += self.measure(cny_s, FONT["num_xs"]) + 8
        c.create_oval(cur_w, sub_y - 2, cur_w + 3, sub_y + 1, fill=t["faint"], outline="")
        cur_w += 12
        req_s = f"{int(total.get('requests', 0))}"
        self.num_on(c, cur_w, sub_y, req_s, FONT["num_xs"], t["muted"])
        cur_w += self.measure(req_s, FONT["num_xs"]) + 4
        self.text_on(c, cur_w, sub_y, "次请求", FONT["xs"], t["muted"])

        # 命中率圆环：内圈要能同时容纳百分比和标签，半径按文字实测高度反推
        ccx, ccy, r = right - 33, 103, 33
        c.create_arc(ccx - r, ccy - r, ccx + r, ccy + r, start=90, extent=360,
                     style="arc", outline=t["track"], width=6)
        if rate > 0:
            c.create_arc(ccx - r, ccy - r, ccx + r, ccy + r, start=90, extent=360 * rate,
                         style="arc", outline=t["hit"], width=6)
        # 百分比与标签两行排布：整体在圆环内上下居中，行距 17 保证不粘连
        self.num_on(c, ccx, ccy - 7, f"{rate * 100:.1f}%", FONT["num_md"], t["text"], "bold", "center")
        self.text_on(c, ccx, ccy + 10, "缓存命中", FONT["xxs"], t["muted"], anchor="center")
        c.create_line(left, 152, right, 152, fill=t["divider"])

        # Token 消耗：标签轻、数值重，数值统一等宽右对齐
        self.text_on(c, left, 170, "Token 消耗", FONT["sm"], t["text"], "bold")
        tokens = [
            ("输入", total.get("input", 0), t["input"]),
            ("输出", total.get("output", 0), t["output"]),
            ("缓存", total.get("cache", 0), t["cache"]),
        ]
        max_val = max((v for _, v, _ in tokens), default=1) or 1
        for i, (label, val, color) in enumerate(tokens):
            y = 193 + i * 30
            self.text_on(c, left, y, label, FONT["xs"], t["muted"])
            self.num_on(c, right, y, fmt_tokens(val), FONT["num_md"], t["text"], "bold", "e")
            by = y + 12
            c.create_line(left, by, right, by, fill=t["track"], width=4, capstyle="round")
            bw = int((right - left) * max(val, 0) / max_val)
            if bw > 0:
                c.create_line(left, by, left + bw, by, fill=color, width=4, capstyle="round")

        c.create_line(left, H - 40, right, H - 40, fill=t["divider"])
        self.text_on(c, left, H - 22, "共", FONT["xxs"], t["faint"])
        tot_x = left + self.measure("共", FONT["xxs"], family=FONT_FAMILY) + 3
        tot_s = fmt_tokens(total.get("total", 0))
        self.num_on(c, tot_x, H - 22, tot_s, FONT["num_xs"], t["muted"])
        # 右下角「更新 时间」：时间右对齐，标签紧贴其左侧
        ts = self.last_update or "--:--:--"
        upd_right = right - self.measure(ts, FONT["num_xs"]) - 4
        upd_left = upd_right - self.measure("更新", FONT["xxs"], family=FONT_FAMILY)
        self.num_on(c, right, H - 22, ts, FONT["num_xs"], t["faint"], anchor="e")
        self.text_on(c, upd_right, H - 22, "更新", FONT["xxs"], t["faint"], anchor="e")
        # 汇率标注：插在「共 N」与「更新」之间，空间够才画，避免挤成一团
        if self.fx_rate:
            suffix = {"manual": "手动", "off": "固定", "fallback": "兜底"}.get(self.fx_kind, "")
            label = f"{self.fx_rate:.2f}" + (f" {suffix}" if suffix else "")
            bx = tot_x + self.measure(tot_s, FONT["num_xs"]) + 14
            if bx + self.measure(label, FONT["xxs"], family=FONT_FAMILY) < upd_left - 10:
                self.text_on(c, bx, H - 22, label, FONT["xxs"], t["faint"])
