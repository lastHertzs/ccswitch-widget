#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""模型明细排序下拉：按金额 / 按 Token 用量切换第一排序权重。

依赖主类属性：cfg / data / theme / scale / sort_win / sort_canvas /
sort_open / sort_hover / sort_rects / pos_x / pos_y，以及 draw() / hide_menu() /
hide_popup() / virtual_bounds() / measure() / text_on() / root。
"""

from .config import save_config
from .draw import mix_color, rounded_rect
from .fmt import snapshot_values
from .theme import (FONT, FONT_FAMILY, SECTION_TITLE_Y, SORT_H,
                    SORT_OPTION_H, SORT_OPTIONS, SORT_PREFIX)


class SortMixin:
    """由 UsageWidget 混入，不单独实例化。"""

    # ---------- 模型明细排序下拉 ----------
    def sort_key(self):
        """当前排序主键，非法值回落到按金额。"""
        k = str(self.cfg.get("sort_by", "cost") or "cost")
        return k if k in ("cost", "tokens") else "cost"

    def sort_label(self):
        for opt in SORT_OPTIONS:
            if opt["key"] == self.sort_key():
                return opt["short"]
        return SORT_OPTIONS[0]["short"]

    def sorted_models(self):
        """按当前主键排序；次键固定用金额，保证同值时顺序稳定可预期。"""
        models = list((self.data or {}).get("models", []))
        if self.sort_key() == "tokens":
            models.sort(key=lambda m: (m.get("total", 0), m.get("cost", 0)), reverse=True)
        else:
            models.sort(key=lambda m: (m.get("cost", 0), m.get("total", 0)), reverse=True)
        return models

    def set_sort(self, key):
        if key not in ("cost", "tokens"):
            return
        self.cfg["sort_by"] = key
        save_config(self.cfg)
        self.hide_sort()
        # 切换排序不需要补间，直接落终值重绘，避免数字从旧顺序滚到新顺序
        self.anim_target = None
        self.anim_from = None
        self.anim_gen += 1
        if self.data:
            self.display = snapshot_values(self.data)
        self.draw()

    def sort_menu_actual(self):
        """下拉宽度按最长文案实测推导（主标签 + 副说明都算，含左右留白与对勾区）。
        不能用收起态按钮宽度——按钮只放短标签，选项是完整文案，会放不下。"""
        sr = self.sort_rect()
        widest = 0
        for o in SORT_OPTIONS:
            widest = max(widest,
                         self.measure(o["label"], FONT["xs"], family=FONT_FAMILY),
                         self.measure(o["hint"], FONT["xxs"], family=FONT_FAMILY))
        sw = max(sr[2] - sr[0], widest + 44)
        return round(sw * self.scale), round((len(SORT_OPTIONS) * SORT_OPTION_H + 12) * self.scale)

    def draw_sort(self):
        """展开态：每项两行——主标签（第一权重）+ 副说明（次键兜底）。"""
        c, t = self.sort_canvas, self.theme
        c.delete("all")
        sw_dev, _ = self.sort_menu_actual()
        SW = sw_dev / self.scale
        n = len(SORT_OPTIONS)
        h = n * SORT_OPTION_H + 12
        rounded_rect(c, 3, 6, SW - 3, h - 2, 10, t["shadow"])
        rounded_rect(c, 3, 3, SW - 3, h - 5, 10, t["card"], t["card_border"])
        self.sort_rects = []
        cur = self.sort_key()
        for i, opt in enumerate(SORT_OPTIONS):
            y = 6 + i * SORT_OPTION_H
            hovered = i == self.sort_hover
            selected = opt["key"] == cur
            if hovered:
                rounded_rect(c, 7, y, SW - 7, y + SORT_OPTION_H - 2, 7, t["hover"])
            elif selected:
                rounded_rect(c, 7, y, SW - 7, y + SORT_OPTION_H - 2, 7,
                             mix_color(t["card"], t["hit"], 0.16))
            color = t["text"] if (hovered or selected) else t["muted"]
            cy = y + (SORT_OPTION_H - 2) / 2
            # 主标签略偏上，给副说明留出呼吸
            self.text_on(c, 15, cy - 6, opt["label"], FONT["xs"], color,
                         "bold" if selected else "normal")
            self.text_on(c, 15, cy + 8, opt["hint"], FONT["xxs"],
                         t["hit"] if selected else t["faint"])
            if selected:  # 右侧对勾，标出当前生效项
                c.create_line(SW - 24, cy, SW - 20, cy + 4, fill=t["hit"], width=2)
                c.create_line(SW - 20, cy + 4, SW - 13, cy - 4, fill=t["hit"], width=2)
            self.sort_rects.append((y, y + SORT_OPTION_H, i, opt))

    def toggle_sort(self, x_root, y_root):
        if self.sort_open:
            self.hide_sort()
        else:
            self.show_sort(x_root, y_root)

    def show_sort(self, x_root=None, y_root=None):
        self.hide_menu()
        self.hide_popup()
        self.sort_open = True
        self.sort_hover = -1
        self.draw_sort()
        sw, sh = self.sort_menu_actual()
        if x_root is None or y_root is None:
            # 未给坐标时贴在按钮正下方，右边缘与按钮右边缘对齐（下拉比按钮宽）
            sr = self.sort_rect()
            x_root = self.pos_x + round(sr[2] * self.scale) - sw
            y_root = self.pos_y + round((sr[3] + 4) * self.scale)
        vx, vy, vw, vh = self.virtual_bounds()
        mx = max(vx + 4, min(x_root, vx + vw - sw - 4))
        my = max(vy + 4, min(y_root, vy + vh - sh - 4))
        self.sort_win.geometry(f"{sw}x{sh}+{mx}+{my}")
        self.sort_win.deiconify()
        self.sort_win.lift()
        self.sort_win.focus_force()
        self.root.after(180, self._bind_sort_focus_out)

    def _bind_sort_focus_out(self):
        if self.sort_open:
            self.sort_win.bind("<FocusOut>", lambda _e: self.root.after(0, self.hide_sort))

    def hide_sort(self):
        if not self.sort_open:
            return
        self.sort_open = False
        self.sort_hover = -1
        self.sort_win.unbind("<FocusOut>")
        self.sort_win.withdraw()

    def on_sort_motion(self, event):
        ey = event.y / self.scale
        new_hover = -1
        for y1, y2, idx, _opt in self.sort_rects:
            if y1 <= ey <= y2:
                new_hover = idx
                break
        if new_hover != self.sort_hover:
            self.sort_hover = new_hover
            self.draw_sort()

    def on_sort_click(self, event):
        ey = event.y / self.scale
        for y1, y2, _idx, opt in self.sort_rects:
            if y1 <= ey <= y2:
                self.set_sort(opt["key"])
                return
        self.hide_sort()

    def on_sort_key(self, event):
        key = event.keysym.lower()
        if key == "escape":
            self.hide_sort()
            return
        if key in ("1", "c"):
            self.set_sort("cost")
        elif key in ("2", "t"):
            self.set_sort("tokens")
