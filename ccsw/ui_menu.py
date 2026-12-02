#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自绘右键菜单：挂件右键 / 托盘右键两套菜单项，键盘 R/S/X/Q 快捷操作。

依赖主类属性：cfg / theme / scale / menu_win / menu_canvas / menu_open /
menu_hover / menu_rects / menu_source / pos_x / pos_y / tray，以及
show_from_tray() / minimize_to_tray() / refresh() / toggle_topmost() /
quit_app() / hide_popup() / hide_sort() / virtual_bounds() / draw()。
"""

from . import __version__
from .draw import menu_icon, mix_color, rounded_rect
from .theme import (FONT, FONT_FAMILY, MENU_HEADER_H, MENU_ITEM_H, MENU_W,
                    MONO_FAMILY, TRAY_MENU, WIDGET_MENU)


class MenuMixin:
    """由 UsageWidget 混入，不单独实例化。"""

    # ---------- 自绘右键菜单 ----------
    @property
    def menu_items(self):
        return TRAY_MENU if self.menu_source == "tray" else WIDGET_MENU

    def menu_label(self, item):
        """「版本」项按运行时状态换文案：有新版时直接告诉用户版本号。"""
        if item.get("key") != "version":
            return item["label"]
        latest, _err, checked = self.upd.state()
        if self.upd.newer():
            return f"新版本 {latest}"
        return f"v{__version__}"

    def menu_hint(self, item):
        if item.get("key") == "version" and self.upd.newer():
            return "↑"
        return item["hint"]

    def menu_item_color(self, item, hovered):
        """有新版时给这一项上强调色，让它在菜单里能一眼看到。"""
        t = self.theme
        if item.get("danger"):
            return t["error"]
        if item.get("key") == "version" and self.upd.newer():
            return t["cache"]
        return t["text"] if hovered else t["muted"]

    def menu_height(self):
        return 10 + MENU_HEADER_H + sum(MENU_ITEM_H if item else 15 for item in self.menu_items) + 8

    def draw_menu(self):
        c, t = self.menu_canvas, self.theme
        c.delete("all")
        mh = self.menu_height()
        rounded_rect(c, 5, 8, MENU_W - 5, mh - 3, 12, t["shadow"])
        rounded_rect(c, 5, 5, MENU_W - 5, mh - 6, 12, t["card"], t["card_border"])
        header = "托盘菜单" if self.menu_source == "tray" else "快捷操作"
        c.create_text(18, 20, text=header, anchor="w",
                      font=(FONT_FAMILY, FONT["xs"], "bold"), fill=t["faint"])

        y = 10 + MENU_HEADER_H
        self.menu_rects = []
        for idx, item in enumerate(self.menu_items):
            if item is None:
                c.create_line(16, y + 7, MENU_W - 16, y + 7, fill=t["divider"])
                y += 15
                continue
            hovered = idx == self.menu_hover
            if hovered:
                rounded_rect(c, 10, y + 1, MENU_W - 10, y + MENU_ITEM_H - 1, 8, t["hover"])
                c.create_rectangle(10, y + 8, 13, y + MENU_ITEM_H - 8, fill=t["hit"], outline="")
            color = self.menu_item_color(item, hovered)
            cy = y + MENU_ITEM_H / 2
            menu_icon(c, 26, cy, item["icon"], color)
            c.create_text(42, cy, text=self.menu_label(item), anchor="w",
                          font=(FONT_FAMILY, FONT["sm"], "bold" if hovered else "normal"), fill=color)
            c.create_text(MENU_W - 18, cy, text=self.menu_hint(item), anchor="e",
                          font=(MONO_FAMILY, FONT["xs"]), fill=t["faint"])
            self.menu_rects.append((y, y + MENU_ITEM_H, idx, item))
            y += MENU_ITEM_H

    def show_menu(self, x_root, y_root):
        if self.menu_open:
            self.hide_menu()
            return
        self.menu_open = True
        self.menu_hover = -1
        self.draw_menu()
        mw, mh = self.menu_actual()
        vx, vy, vw, vh = self.virtual_bounds()
        mx = max(vx + 4, min(x_root, vx + vw - mw - 4))
        my = max(vy + 4, min(y_root, vy + vh - mh - 4))
        self.menu_win.geometry(f"{mw}x{mh}+{mx}+{my}")
        self.menu_win.deiconify()
        self.menu_win.lift()
        self.menu_win.focus_force()
        # 托盘菜单：延迟绑定失焦关闭，让用户点击别处时菜单自动消失。
        # 延迟是为了避开 focus_force 弹出瞬间触发的失焦（历史踩坑点）。
        if self.menu_source == "tray":
            self.root.after(180, self._bind_tray_focus_out)

    def _bind_tray_focus_out(self):
        if self.menu_open and self.menu_source == "tray":
            self.menu_win.bind("<FocusOut>", lambda _e: self.root.after(0, self.hide_menu))

    def hide_menu(self):
        if not self.menu_open:
            return
        self.menu_open = False
        self.menu_hover = -1
        self.menu_win.unbind("<FocusOut>")
        self.menu_win.withdraw()

    def on_menu_motion(self, event):
        # 事件坐标是设备像素，命中区是 design px，需要换算
        ey = event.y / self.scale
        new_hover = -1
        for y1, y2, idx, _item in self.menu_rects:
            if y1 <= ey <= y2:
                new_hover = idx
                break
        if new_hover != self.menu_hover:
            self.menu_hover = new_hover
            self.draw_menu()

    def on_menu_click(self, event):
        ey = event.y / self.scale
        for y1, y2, _idx, item in self.menu_rects:
            if y1 <= ey <= y2:
                key = item["key"]
                self.hide_menu()
                self.run_menu_action(key)
                return
        self.hide_menu()

    def on_menu_key(self, event):
        key = event.keysym.lower()
        if key == "escape":
            self.hide_menu()
            return
        actions = {"r": "refresh", "q": "quit",
                   "x": "minimize", "s": "show", "v": "version"}
        if key in actions:
            action = actions[key]
            self.hide_menu()
            self.run_menu_action(action)

    def run_menu_action(self, key):
        if key == "refresh":
            self.refresh()
        elif key == "topmost":
            self.toggle_topmost()
        elif key == "minimize":
            self.minimize_to_tray()
        elif key == "show":
            self.show_from_tray()
        elif key == "version":
            # 有新版就直接走下载安装，没有则打开 Release 页看更新记录
            if self.upd.newer():
                self.start_update()
            else:
                self.open_releases()
        elif key == "quit":
            self.quit_app()
