#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""挂件主类：窗口装配、交互（拖拽/图钉/托盘）、数值动画、主面板绘制。

面板/菜单/小窗/排序四个浮层分别由 ccsw 下的 Mixin 提供，这里只做组合。
"""

import ctypes
import math
import random
import threading
import time
import webbrowser
from collections import deque
from ctypes import wintypes
from datetime import date, datetime

import tkinter as tk
from tkinter import font as tkfont

from . import __version__
from .config import load_config, resolve_db_path, save_config
from .datasource import fetch_usage
from .draw import PIN_TILT, menu_icon, mix_color, pin_points, rounded_rect
from .fmt import (blend_snapshot, ease_out_cubic, fmt_money, fmt_tokens, lerp,
                  snapshot_values)
from .fx import RateCache, resolve as resolve_fx, should_fetch
from .theme import (DESIGN, DESIGN_W, FONT, FONT_FAMILY, MENU_W, NUM_FAMILY,
                    NUM_FAMILY_LIGHT, NUM_SEMI, PIN_SIZE, POPUP_H, POPUP_W,
                    SECTION_TITLE_Y, SORT_H, SORT_OPTION_H, SORT_OPTIONS,
                    SORT_PREFIX, TRANSPARENT, pick_theme)
from .ui_menu import MenuMixin
from .ui_popup import PopupMixin
from .ui_sort import SortMixin
from .update import (RELEASES_URL, UpdateChecker, download_setup,
                     launch_setup)
from .winapi import (WM_LBUTTONDBLCLK, WM_LBUTTONUP, WM_RBUTTONUP,
                     ScaledCanvas, TrayIcon, compute_scale, get_monitors)


class UsageWidget(MenuMixin, PopupMixin, SortMixin):
    """桌面挂件主窗口。浮层能力由 Mixin 提供，共享本类的 cfg/theme/scale 等状态。"""

    def __init__(self):
        self.cfg = load_config()
        self.theme = pick_theme(self.cfg.get("theme", "dark"))
        self.scale = compute_scale(self.cfg)
        # 汇率缓存：启动时后台拉一次，之后进程内一直复用（汇率一天一变，没必要反复请求）。
        # 先按配置算出可用值（手动值 / 兜底值），保证首帧就有数字可画。
        self.fx = RateCache()
        self.fx_rate, self.fx_kind = resolve_fx(self.cfg, self.fx)
        self._fx_poll = 0
        # 版本检查：启动查一次，之后按 update_check_minutes 周期复查
        # （挂件常驻数天，只在启动查一次等于永不复查）
        self.upd = UpdateChecker()
        self._upd_poll = 0
        # 后台线程 -> UI 线程的唯一通道（见 post_ui）。deque.append 是原子的，
        # 不需要锁；主线程用 _drain_ui_queue 定时排空。
        self._ui_queue = deque()
        # WndProc -> Tk 主线程的通道（见 on_tray_event）。托盘消息在子类化的
        # 窗口过程里到达，那里碰任何 Tk API 都会崩，所以只 append 不处理。
        self._tray_events = deque()
        # 轮询链世代号：启动/周期/手动三条链可能叠在一起，旧链靠它自动作废，
        # 否则手动点的结果会被另一条链抢先消费，页脚「检查中…」一闪就没
        self._poll_gen = 0
        # 已经用气泡提醒过的版本号。同一版本只弹一次，否则每轮复查都弹，
        # 用户会把它当成骚扰直接关掉通知。
        self.upd_notified = None
        # 手动检查是否正在进行：页脚据此临时显示「检查中…」。
        # 用它而不是气泡做即时反馈——气泡只留给结果，0.4 秒连弹两条太吵。
        self.upd_probing = False
        # 一次性结果提示（「已是最新版本」这类），只在页脚闪几秒。
        # 不进系统通知中心：那里只留给「发现新版本」这种需要用户动手的事，
        # 每次点检查都往通知中心塞一条，很快就变成骚扰。
        self.upd_tip = None
        self.upd_tip_gen = 0
        # 更新下载状态：UI 线程读，下载线程写，只读几个标量不需要锁
        self.upd_downloading = False
        self.upd_progress = 0.0
        self.upd_error = None
        self.data = None
        self.error = None
        self.last_update = None
        # 数值补间状态
        self.display = None
        self.anim_from = None
        self.anim_target = None
        self.anim_start = 0.0
        self.anim_gen = 0
        self.anim_ms = max(300, min(1500, int(self.cfg.get("animate_ms", 750))))
        self.flash_start = 0.0
        self.flash_ms = 1000
        self._close_hover = False
        self._pin_hover = False
        self._sort_hover = False
        self.tray = None

        self.root = tk.Tk()
        self.root.title("CC Switch 今日用量")
        self.root.protocol("WM_DELETE_WINDOW", self.quit_app)
        self.root.overrideredirect(True)
        self.root.configure(bg=TRANSPARENT)
        try:
            self.root.wm_attributes("-transparentcolor", TRANSPARENT)
        except Exception:
            pass
        self.root.wm_attributes("-alpha", float(self.cfg.get("opacity", 0.95)))
        self.root.wm_attributes("-topmost", bool(self.cfg.get("always_on_top", True)))

        raw_canvas = tk.Canvas(self.root, bg=TRANSPARENT, highlightthickness=0, bd=0)
        raw_canvas.pack(fill="both", expand=True)
        self.canvas = ScaledCanvas(raw_canvas, self.scale)
        raw_canvas.bind("<ButtonPress-1>", self.on_press)
        raw_canvas.bind("<B1-Motion>", self.on_drag)
        raw_canvas.bind("<ButtonRelease-1>", self.on_release)
        raw_canvas.bind("<Button-3>", self.on_context)
        raw_canvas.bind("<Motion>", self.on_motion)
        raw_canvas.bind("<Leave>", lambda _e: self._clear_head_hover())

        # 自绘右键菜单
        self.menu_open = False
        self.menu_hover = -1
        self.menu_rects = []
        self.menu_source = "widget"  # widget / tray，决定用哪套菜单项
        self.menu_win = tk.Toplevel(self.root)
        self.menu_win.withdraw()
        self.menu_win.overrideredirect(True)
        self.menu_win.configure(bg=TRANSPARENT)
        try:
            self.menu_win.wm_attributes("-transparentcolor", TRANSPARENT)
        except Exception:
            pass
        self.menu_win.wm_attributes("-topmost", True)
        raw_menu = tk.Canvas(self.menu_win, bg=TRANSPARENT, highlightthickness=0, bd=0)
        raw_menu.pack(fill="both", expand=True)
        self.menu_canvas = ScaledCanvas(raw_menu, self.scale)
        raw_menu.bind("<Motion>", self.on_menu_motion)
        raw_menu.bind("<ButtonPress-1>", self.on_menu_click)
        raw_menu.bind("<Button-3>", lambda _e: self.hide_menu())
        self.menu_win.bind("<KeyPress>", self.on_menu_key)

        # 托盘悬浮小窗：自绘，替代系统 tooltip，只展示概览 + Token 消耗
        self.popup_win = tk.Toplevel(self.root)
        self.popup_win.withdraw()
        self.popup_win.overrideredirect(True)
        self.popup_win.configure(bg=TRANSPARENT)
        try:
            self.popup_win.wm_attributes("-transparentcolor", TRANSPARENT)
        except Exception:
            pass
        self.popup_win.wm_attributes("-topmost", True)
        try:
            self.popup_win.wm_attributes("-alpha", 0.97)
        except Exception:
            pass
        raw_popup = tk.Canvas(self.popup_win, bg=TRANSPARENT, highlightthickness=0, bd=0)
        raw_popup.pack(fill="both", expand=True)
        raw_popup.bind("<Button-3>", lambda _e: self.hide_popup())
        self.popup_canvas = ScaledCanvas(raw_popup, self.scale)
        self.popup_visible = False

        # 排序下拉：独立小窗，复用菜单的视觉语言（圆角卡片 + hover 高亮 + 勾选）
        self.sort_open = False
        self.sort_hover = -1
        self.sort_rects = []
        self.sort_win = tk.Toplevel(self.root)
        self.sort_win.withdraw()
        self.sort_win.overrideredirect(True)
        self.sort_win.configure(bg=TRANSPARENT)
        try:
            self.sort_win.wm_attributes("-transparentcolor", TRANSPARENT)
        except Exception:
            pass
        self.sort_win.wm_attributes("-topmost", True)
        raw_sort = tk.Canvas(self.sort_win, bg=TRANSPARENT, highlightthickness=0, bd=0)
        raw_sort.pack(fill="both", expand=True)
        self.sort_canvas = ScaledCanvas(raw_sort, self.scale)
        raw_sort.bind("<Motion>", self.on_sort_motion)
        raw_sort.bind("<ButtonPress-1>", self.on_sort_click)
        raw_sort.bind("<Button-3>", lambda _e: self.hide_sort())
        self.sort_win.bind("<KeyPress>", self.on_sort_key)

        self.monitors = get_monitors()
        try:
            idx = int(self.cfg.get("monitor", 0))
        except (TypeError, ValueError):
            idx = 0
        self.monitor_idx = max(0, min(idx, len(self.monitors) - 1))
        self.pos_x, self.pos_y = self.default_position(self.monitor_idx)
        try:
            x, y = int(self.cfg.get("x")), int(self.cfg.get("y"))
        except (TypeError, ValueError):
            x, y = None, None
        if x is not None and y is not None:
            self.pos_x, self.pos_y = x, y
            self.monitor_idx = self.monitor_at(x + self.actual_w // 2, y + 120)
        self.root.geometry(f"{self.actual_w}x600+{self.pos_x}+{self.pos_y}")

        self.refresh()
        # 汇率在界面出来后异步拉，不占启动时间
        self._init_fx()
        # 版本检查再晚一点，避免和汇率抢带宽、也避开启动瞬间的忙碌期
        self.root.after(2500, self._init_update)
        # 周期复查单独排一条链，与 tick 无关
        self._schedule_update()
        # 托盘图标在窗口映射后初始化，保证 hwnd 稳定
        self.root.after(120, self._init_tray)
        # 后台线程的界面回调从这里开始被主循环消化（见 post_ui）
        self.root.after(50, self._drain_ui_queue)
        interval = max(3, int(self.cfg.get("refresh_seconds", 5))) * 1000
        self.root.after(interval, self.tick)

    # ---------- 汇率 ----------
    def _init_fx(self):
        """启动时按需拉一次汇率。拉取在后台线程，界面先用兜底值照常显示。"""
        if not should_fetch(self.cfg):
            return
        self.fx.fetch_async()
        self.root.after(300, self._poll_fx)

    def _poll_fx(self):
        """轮询拉取结果：拉到就重算并重绘，还在拉就继续等，超时放弃（保持兜底值）。"""
        if not self.fx.fetching:
            if self.fx.tried:
                self.apply_fx()
            return
        self._fx_poll += 1
        # 两个源各 6s 超时，最多等 15 秒；之后不再强求，避免空转的定时器
        if self._fx_poll < 50:
            self.root.after(300, self._poll_fx)

    def apply_fx(self):
        """重新解算汇率；数值变了才重绘，避免无意义的整屏重画。"""
        rate, kind = resolve_fx(self.cfg, self.fx)
        if (rate, kind) != (self.fx_rate, self.fx_kind):
            self.fx_rate, self.fx_kind = rate, kind
            self.draw()
            self._update_tray_tip()

    def draw_fx_badge(self, c, x, y):
        """副行末尾的汇率小标：告诉用户这个 ¥ 是怎么算出来的。

        `6.68` 不加修饰 = 联网拿到的实时值；`6.68 手动` = 配置里写死的；
        `7.20 兜底` = 没联网成功，用的是 fallback。
        """
        if not self.fx_rate:
            return
        t = self.theme
        suffix = {"manual": "手动", "off": "固定", "fallback": "兜底"}.get(self.fx_kind, "")
        c.create_oval(x - 1, y - 2, x + 2, y + 1, fill=t["faint"], outline="")
        x += 11
        rate_s = f"{self.fx_rate:.2f}"
        self.num_on(c, x, y, rate_s, FONT["num_xs"], t["faint"])
        if suffix:
            x += self.measure(rate_s, FONT["num_xs"]) + 3
            self.text(x, y, suffix, FONT["xxs"], t["faint"])

    # ---------- 版本检查 ----------
    def _init_update(self):
        """启动后查一次有没有新版。查不到就静默，绝不打扰用户。"""
        self._poll_gen += 1
        self.upd.check_async()
        self._start_poll(bubble=False)

    def _schedule_update(self):
        """排下一次周期复查。

        单独一条 after 链，不塞进 5 秒的 tick：tick 是刷数据的，让版本检查
        蹭它的频率既浪费请求也难调间隔。间隔按 update_check_minutes 取，
        再叠一点随机抖动——所有用户同一时刻复查会形成对 GitHub 的尖峰，
        虽然 feed 不计配额，但没必要在整点撞一起。
        """
        minutes = self.cfg.get("update_check_minutes", 360)
        try:
            minutes = max(0, int(minutes))
        except (TypeError, ValueError):
            minutes = 360
        if minutes <= 0:
            # 0 = 关闭周期复查，只留启动时那一次和菜单里的手动入口
            return
        jitter = random.uniform(-0.05, 0.05) * minutes
        delay = int((minutes * 60 + jitter) * 1000)
        self.root.after(max(60_000, delay), self._periodic_update)

    def _periodic_update(self):
        """周期复查：查到新版按需提示，然后立刻排下一轮。

        必须排下一轮再查——check_async 里结果未回时 "checking" 为真，
        若把排期放在查完之后，一次网络超时就会让整条链断掉。
        """
        self._schedule_update()
        self._poll_gen += 1
        self.upd.check_async()
        self._start_poll(bubble=True)

    def _start_poll(self, bubble):
        """起一条轮询链，带世代号。

        启动检查、周期复查、手动检查可能叠在一起（用户刚点完菜单，
        6 小时的周期复查正好到点）。之前三条链各自 after，共享一个
        _upd_poll 计数器，还会各自调 apply_update —— 结果是手动检查的
        结果被另一条链抢先消费，页脚「检查更新中…」一闪就没。
        用世代号让旧链自动作废，只留最新那条。
        """
        gen = self._poll_gen
        self._upd_poll = 0
        self.root.after(400, lambda: self._poll_update(gen, bubble))

    def _poll_update(self, gen, bubble):
        # 后来者已经接管，这条旧链安静退出
        if gen != self._poll_gen:
            return
        if not self.upd.checking:
            if self.upd.checked:
                self.apply_update(bubble=bubble)
            return
        self._upd_poll += 1
        # 单请求 6s 超时，最多等 12 秒
        if self._upd_poll < 30:
            self.root.after(400, lambda: self._poll_update(gen, bubble))
        else:
            # 超时放弃：清掉手动标记与「检查中」态，否则下一次周期复查会
            # 莫名其妙弹一句「已是最新版本」，用户完全没点过任何东西
            if self.upd.consume_manual():
                self.upd_probing = False
                self.draw()

    def apply_update(self, bubble=False):
        """版本状态变化后重绘。只有真的发现新版才值得一提。

        bubble=True 表示这次查询来自运行期（周期复查或手动），查出新版值得
        弹一次气泡。启动时那次传 False——页脚已经写着「新版本 vX」了，
        每次开机都弹一遍等于把开机自启做成弹窗广告。
        """
        manual = self.upd.consume_manual()
        self.upd_probing = False
        if not self.upd.newer():
            # 手动查过、结果是最新 -> 得回一句话，否则用户会以为点了没反应。
            # 但只写进页脚，不弹系统通知：这条信息不需要用户做任何事。
            if manual:
                self.flash_upd_tip("已是最新版本")
            return
        latest, _err, _checked = self.upd.state()
        self.draw()
        self._update_tray_tip()
        if getattr(self, "menu_open", False):
            self.draw_menu()
        # 无论这次弹不弹，都要记下「这个版本已告知过」。
        # 这一点是关键：否则开机时页脚静默显示新版、6 小时后周期复查又补弹
        # 一遍气泡，用户会觉得这软件在背后偷偷提醒他。
        if manual:
            # 手动点的必须每次都回应——用户正等着这声答复，
            # 拿「已经提醒过」当理由保持沉默，会让人以为按钮坏了
            self.upd_notified = latest
            self.notify_tray(f"发现新版本 {latest}",
                             "点击页脚「点此更新」即可下载安装。")
        elif self.upd_notified != latest:
            self.upd_notified = latest
            if bubble:
                self.notify_tray(f"发现新版本 {latest}",
                                 "点击页脚「点此更新」即可下载安装。")

    def flash_upd_tip(self, msg, seconds=4.0):
        """在页脚右段临时显示一句话，几秒后自动消失。

        「已是最新版本」这类结论不需要用户做任何事，塞进系统通知中心
        只会让下次真有新版时被一并忽略。放页脚最合适：它本来就是
        版本信息的常显位置，切换文案最自然。

        用世代号防止连点：用户连按两次检查，第一次的 4 秒定时器
        不该把第二次的提示提前清掉。
        """
        self.upd_tip = msg
        self.upd_tip_gen += 1
        gen = self.upd_tip_gen
        self.draw()

        def clear():
            if gen != self.upd_tip_gen:
                return          # 后来者已经接管，这次不作数
            self.upd_tip = None
            try:
                self.draw()
            except tk.TclError:
                pass            # 窗口已销毁（退出流程中）

        self.root.after(int(seconds * 1000), clear)

    def notify_tray(self, title, text):
        """走托盘气泡提示。托盘没建起来（极少数环境）就安静放弃。"""
        tray = getattr(self, "tray", None)
        if not tray:
            return False
        try:
            return tray.notify(title, text)
        except Exception:
            return False

    def check_update_manual(self):
        """菜单里的「检查更新」：强制重拉 feed，不看任何缓存。

        点了必须立刻有反应。这里把页脚临时切成「检查中…」并重绘——
        用气泡做这个即时反馈太吵（0.4 秒后结果气泡就来了），
        页脚本来就是版本信息的常显位置，切换文案最自然。
        """
        if self.upd.checking:
            # 已有请求在飞（多半是启动或周期复查），直接接管它的结果：
            # 打上手动标记，让它回来时按「用户主动查的」口径回应
            self.upd.mark_manual()
            self.upd_probing = True
            self.draw()
            self._poll_gen += 1
            self._start_poll(bubble=True)
            return
        self.upd_probing = True
        self.draw()
        self._poll_gen += 1
        self.upd.check_async(manual=True)
        self._start_poll(bubble=True)

    def open_releases(self):
        """打开 Release 页面。更新链路失败时的兜底——用户还能手动下载。"""
        try:
            webbrowser.open(RELEASES_URL)
        except Exception:
            pass

    # ---------- 自动更新 ----------
    # ---------- 跨线程回调 ----------
    def post_ui(self, fn):
        """把 fn 交给 Tk 主线程执行。**后台线程只能通过这里碰界面。**

        为什么不能直接 root.after：Tk 的 after 不是线程安全的。在工作线程里
        调它，CPython 会在 Tcl 的线程边界上丢失线程状态，轻则事件错乱，
        重则进程直接 abort——表现就是 0xc0000409 + ucrtbase.dll，
        Python 的 except 完全接不住，连 crash.log 都不会有。
        （这一版就是带着这个 bug 发出去的，用户点托盘右键两次崩两次。）

        标准做法是让后台线程只往队列里塞，主线程用 after 轮询取。
        往 deque 追加是原子的，不需要锁。
        """
        try:
            self._ui_queue.append(fn)
        except Exception:
            pass

    def _drain_ui_queue(self):
        """主线程轮询：执行后台线程排进来的回调，顺带取走托盘消息。

        尾巴上的重排放在 finally 里：这条链是托盘唯一的处理入口，
        哪一次回调把异常漏出来（比如画到一半窗口被销毁），链一断
        托盘就永久失灵——比崩溃更难查，因为程序看着还在跑。
        """
        try:
            # 托盘消息和后台回调走同一个节奏。放在最前面：点击的响应
            # 优先级高于"下载进度重绘"这类后台更新。
            self._drain_tray_events()
            for _ in range(64):    # 单轮上限，避免刷爆主循环把界面拖住
                try:
                    fn = self._ui_queue.popleft()
                except IndexError:
                    break
                except Exception:
                    break
                try:
                    fn()
                except Exception:
                    import traceback
                    traceback.print_exc()
        finally:
            try:
                self.root.after(50, self._drain_ui_queue)
            except Exception:
                # 窗口已销毁（退出流程中），没有下一轮了，正常
                pass

    def start_update(self):
        """下载最新安装包并调起它。

        整个链路在后台线程里跑，UI 只通过 post_ui() 收进度——下载 15MB
        在慢网下要几十秒，卡住主线程会让挂件假死，看起来像崩了。
        """
        if self.upd_downloading:
            return
        latest, _err, _checked = self.upd.state()
        if not latest:
            self.open_releases()
            return

        self.upd_downloading = True
        self.upd_error = None
        self.upd_progress = 0.0
        self.draw()

        def report(done, total):
            # 只有能拿到总长才有百分比；拿不到就画个"下载中"的动效位置
            self.upd_progress = (done / total) if total else 0.0
            self.post_ui(self.draw)

        def fail(msg):
            self.upd_error = msg
            self.upd_downloading = False
            self.post_ui(self.draw)

        def work():
            try:
                from .paths import ensure_data_dir
                path = download_setup(latest, ensure_data_dir() / "updates", report)
            except Exception as exc:
                fail(str(exc) or "下载失败")
                return
            # 下载成功：调起安装程序，然后立刻退出自己
            # 安装器要覆盖 exe，本进程不退出文件就被占用
            try:
                launch_setup(path)
            except Exception as exc:
                fail(f"无法启动安装程序：{exc}")
                return
            self.post_ui(self.quit_app)

        threading.Thread(target=work, name="update-download", daemon=True).start()

    def _init_tray(self):
        """托盘不可用不应拖垮主界面，但要留下痕迹——静默吞异常曾让 NameError 隐身。"""
        try:
            hwnd = wintypes.HWND(int(self.root.frame(), 16))
            self.tray = TrayIcon(hwnd, self.on_tray_event)
            self._update_tray_tip()
            self._poll_tray_hover()
        except Exception:
            self.tray = None
            self._tray_error = True
            try:
                import traceback
                traceback.print_exc()
            except Exception:
                pass

    # ---------- 尺寸 / 多屏 ----------
    @property
    def actual_w(self):
        return round(DESIGN_W * self.scale)

    def actual_h(self, design_h):
        return round(design_h * self.scale)

    def menu_actual(self):
        return round(MENU_W * self.scale), round(self.menu_height() * self.scale)

    def virtual_bounds(self):
        x1 = min(m["x"] for m in self.monitors)
        y1 = min(m["y"] for m in self.monitors)
        x2 = max(m["x"] + m["w"] for m in self.monitors)
        y2 = max(m["y"] + m["h"] for m in self.monitors)
        return x1, y1, x2 - x1, y2 - y1

    def default_position(self, idx):
        m = self.monitors[idx]
        return m["x"] + m["w"] - self.actual_w - 40, m["y"] + 80

    def monitor_at(self, x, y):
        for i, m in enumerate(self.monitors):
            if m["x"] <= x < m["x"] + m["w"] and m["y"] <= y < m["y"] + m["h"]:
                return i
        return self.monitor_idx

    def toggle_topmost(self):
        cur = bool(self.root.wm_attributes("-topmost"))
        self.root.wm_attributes("-topmost", not cur)
        self.cfg["always_on_top"] = not cur
        save_config(self.cfg)
        self.draw()

    def close_rect(self):
        """右上角 × 按钮命中区（design px），与 draw 中绘制保持一致。"""
        return (DESIGN_W - 40, 20, DESIGN_W - 8, 50)

    def pin_rect(self):
        """图钉按钮命中区（design px），紧邻 × 左侧。"""
        x2 = DESIGN_W - 46  # 334
        return (x2 - 30, 20, x2, 50)

    def sort_rect(self):
        """模型明细排序下拉按钮命中区（design px），右对齐于内容区右边。

        宽度按「排序 + 当前标签」实测宽度推导，两种标签下留白一致；
        标题行的垂直中心是 313，按钮以它为中心上下对称。
        """
        right = DESIGN_W - DESIGN["pad"]
        w_pre = self.measure(SORT_PREFIX, FONT["xxs"], family=FONT_FAMILY)
        w_val = max(self.measure(o["short"], FONT["xxs"], family=FONT_FAMILY)
                    for o in SORT_OPTIONS)
        # 左内边距 + 图标 + 间距 + 「排序」 + 间距 + 标签 + 间距 + 箭头 + 右内边距
        w = 10 + 8 + 6 + w_pre + 3 + w_val + 7 + 7 + 8
        cy = SECTION_TITLE_Y
        return (right - w, cy - SORT_H / 2, right, cy + SORT_H / 2)

    def _clear_head_hover(self):
        if self._close_hover or self._pin_hover or self._sort_hover:
            self._close_hover = False
            self._pin_hover = False
            self._sort_hover = False
            self.draw()

    def on_press(self, event):
        if self.menu_open:
            self.hide_menu()
            return
        if self.sort_open:
            self.hide_sort()
            return
        dx, dy = event.x / self.scale, event.y / self.scale
        # 排序下拉按钮：展开选项，不启动拖拽
        sr = self.sort_rect()
        if sr[0] <= dx <= sr[2] and sr[1] <= dy <= sr[3]:
            self.toggle_sort(event.x_root, event.y_root)
            return
        # 图钉按钮：切换置顶，不启动拖拽
        pin = self.pin_rect()
        if pin[0] <= dx <= pin[2] and pin[1] <= dy <= pin[3]:
            self.toggle_topmost()
            return
        # × 按钮命中：收进托盘，不启动拖拽
        close = self.close_rect()
        if close[0] <= dx <= close[2] and close[1] <= dy <= close[3]:
            self.minimize_to_tray()
            return
        # 页脚「新版本 …」命中：进入下载流程，不启动拖拽
        hit = self.footer_rect()
        if hit and hit[0] <= dx <= hit[2] and hit[1] <= dy <= hit[3]:
            # 失败态点一下退回手动下载，避免用户反复撞同一个错误
            if self.upd_error:
                self.upd_error = None
                self.open_releases()
                self.draw()
            else:
                self.start_update()
            return
        self._drag_x = event.x_root - self.pos_x
        self._drag_y = event.y_root - self.pos_y
        self._moved = False
        try:
            self.canvas.grab_set()
        except tk.TclError:
            pass

    def on_motion(self, event):
        """检测 × / 图钉 / 排序按钮的 hover 态；事件坐标是设备像素，换算回 design px。"""
        close = self.close_rect()
        pin = self.pin_rect()
        sr = self.sort_rect()
        dx, dy = event.x / self.scale, event.y / self.scale
        close_in = (close[0] <= dx <= close[2] and close[1] <= dy <= close[3])
        pin_in = (pin[0] <= dx <= pin[2] and pin[1] <= dy <= pin[3])
        sort_in = (sr[0] <= dx <= sr[2] and sr[1] <= dy <= sr[3])
        if (close_in != self._close_hover or pin_in != self._pin_hover
                or sort_in != self._sort_hover):
            self._close_hover = close_in
            self._pin_hover = pin_in
            self._sort_hover = sort_in
            self.draw()

    def on_drag(self, event):
        if not hasattr(self, "_drag_x"):
            return
        nx = event.x_root - self._drag_x
        ny = event.y_root - self._drag_y
        if abs(nx - self.pos_x) > 4 or abs(ny - self.pos_y) > 4:
            self._moved = True
        self.pos_x, self.pos_y = nx, ny
        self.root.geometry(f"+{self.pos_x}+{self.pos_y}")

    def on_release(self, _event):
        try:
            self.canvas.grab_release()
        except tk.TclError:
            pass
        if hasattr(self, "_drag_x"):
            del self._drag_x
            del self._drag_y
        if getattr(self, "_moved", False):
            self.monitor_idx = self.monitor_at(self.pos_x + self.actual_w // 2, self.pos_y + 120)
            self.cfg["monitor"] = self.monitor_idx
            self.cfg["x"] = self.pos_x
            self.cfg["y"] = self.pos_y
            save_config(self.cfg)
        self._moved = False

    def on_context(self, event):
        self.hide_sort()
        self.menu_source = "widget"
        self.show_menu(event.x_root, event.y_root)

    # ---------- 托盘 / 窗口显隐 ----------
    def on_tray_event(self, code):
        """托盘消息回调——运行在子类化的 WndProc 栈里，**一行 Tk 都不能碰**。

        这里最初写的是 `self.root.after(0, lambda: self._handle_tray_event(code))`，
        看着"已经延迟到主循环了"，实际上 `after()` 本身就是 Tk 调用：它要进 Tcl
        解释器注册命令。而此刻 Tk 的窗口过程还在栈上、ctypes 回调刚用
        PyGILState_Ensure 拿到 GIL，再往里钻 Tcl 就把线程状态搞坏了。

        现场是用二分脚本夹出来的（`root.after` 是唯一变量）：

            | 子类化 WndProc | 回调里调 root.after | 结果        |
            | 否             | —                  | 正常 2/2    |
            | 是             | 是                 | 崩溃 2/2    |
            | 是             | 否（只 append）     | 正常 3/3    |

        崩溃形态：`Fatal Python error: PyEval_RestoreThread: the function must be
        called with the GIL held ... (the current Python thread state is NULL)`，
        退出码 127；打包成 exe 后变成 0xc0000409 / ucrtbase.dll，Python 的
        except 接不住，连 crash.log 都留不下。

        所以这里只做一件事：把 code 丢进队列，主线程的 _drain_ui_queue 取走再干活。
        deque.append 是原子的，不需要锁。

        触发这条路径的不只是鼠标点击——Shell_NotifyIcon 弹气泡时会回送
        NIN_BALLOONSHOW(0x402)，同样走 WndProc。这解释了为什么"发现新版本"
        的气泡一弹，托盘就跟着崩。
        """
        try:
            self._tray_events.append(code)
        except Exception:
            # 解释器正在退出时队列可能已经没了：托盘消息没有必须完成的义务
            pass

    def _drain_tray_events(self):
        """主循环里取走托盘消息。和 _drain_ui_queue 同一节奏调用。"""
        while True:
            try:
                code = self._tray_events.popleft()
            except IndexError:
                return
            except Exception:
                return
            try:
                self._handle_tray_event(code)
            except Exception:
                import traceback
                traceback.print_exc()

    def _handle_tray_event(self, code):
        """真正处理托盘点击，此时已完全脱离 WndProc 栈。"""
        if code == WM_RBUTTONUP:
            self.hide_popup()
            self.hide_sort()
            self.menu_source = "tray"
            pt = ctypes.wintypes.POINT()
            ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
            self.show_menu(pt.x, pt.y)
        elif code in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
            self.hide_popup()
            self.hide_menu()
            self.show_from_tray()

    def _tray_hover_step(self):
        """单次判定：光标在托盘图标上则显示小窗，移出图标与小窗则收起。

        托盘图标没有可靠的 hover 进出消息，统一用轮询判断光标位置。
        """
        try:
            rect = self.tray.icon_rect() if self.tray else None
        except Exception:
            rect = None
        if not rect:
            if self.popup_visible:
                self.hide_popup()
            return
        ix, iy, iw, ih = rect
        pt = ctypes.wintypes.POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
        on_icon = ix <= pt.x <= ix + iw and iy <= pt.y <= iy + ih
        on_popup = False
        if self.popup_visible:
            rx, ry = self.popup_win.winfo_rootx(), self.popup_win.winfo_rooty()
            on_popup = (rx <= pt.x <= rx + self.popup_win.winfo_width()
                        and ry <= pt.y <= ry + self.popup_win.winfo_height())
        # 鼠标停在小窗上时保持，方便阅读；菜单展开时让位给菜单
        if on_icon and not self.menu_open and not self.popup_visible:
            self.show_popup()
        elif self.popup_visible and (self.menu_open or (not on_icon and not on_popup)):
            self.hide_popup()

    def _poll_tray_hover(self):
        self._tray_hover_step()
        self.root.after(140, self._poll_tray_hover)

    def minimize_to_tray(self):
        self.hide_menu()
        self.hide_sort()
        self._clear_head_hover()
        self.root.withdraw()
        self._update_tray_tip()

    def show_from_tray(self):
        self.root.deiconify()
        self.root.lift()
        if self.cfg.get("always_on_top", True):
            self.root.wm_attributes("-topmost", True)

    def _update_tray_tip(self):
        """托盘悬浮信息改由自绘小窗承载，这里只负责在小窗可见时同步最新数值。"""
        if getattr(self, "popup_visible", False):
            self.draw_popup()

    def quit_app(self):
        self.hide_menu()
        self.hide_popup()
        self.hide_sort()
        if self.tray:
            self.tray.remove()
            self.tray = None
        self.root.destroy()
    def tick(self):
        self.refresh()
        interval = max(3, int(self.cfg.get("refresh_seconds", 5))) * 1000
        self.root.after(interval, self.tick)

    def refresh(self):
        self._refresh_impl()
        self._update_tray_tip()

    def _refresh_impl(self):
        try:
            self.data = fetch_usage(resolve_db_path(self.cfg.get("db_path")))
            self.error = None
        except Exception as exc:
            self.error = str(exc)
        self.last_update = datetime.now().strftime("%H:%M:%S")
        if self.error:
            self.display = None
            self.anim_target = None
            self.draw()
            return
        target = snapshot_values(self.data)
        if self.display is None:
            self.display = target
            self.flash_start = time.monotonic()
            self.draw()
            self.root.after(40, self.fade_flash)
            return
        if target["total"] == self.display["total"] and target["models"] == self.display["models"]:
            self.draw()
            return
        self.anim_gen += 1
        self.anim_from = self.display
        self.anim_target = target
        self.anim_start = time.monotonic()
        self.flash_start = self.anim_start
        self.animate(self.anim_gen)

    def animate(self, gen):
        if self.anim_target is None or gen != self.anim_gen:
            return
        elapsed_ms = (time.monotonic() - self.anim_start) * 1000
        p = min(1.0, elapsed_ms / self.anim_ms)
        self.display = blend_snapshot(self.anim_from, self.anim_target, ease_out_cubic(p))
        self.draw()
        if p < 1.0:
            self.root.after(30, lambda: self.animate(gen))
        else:
            self.display = self.anim_target
            self.anim_target = None
            self.anim_from = None
            if self.flash_level() > 0:
                self.root.after(40, self.fade_flash)

    def fade_flash(self):
        if self.flash_level() <= 0:
            self.draw()
            return
        self.draw()
        self.root.after(40, self.fade_flash)

    def flash_level(self):
        if not self.flash_start:
            return 0.0
        p = (time.monotonic() - self.flash_start) * 1000 / self.flash_ms
        if p < 0 or p >= 1:
            return 0.0
        return math.sin(math.pi * p)

    def measure(self, s, size, family=None, weight="normal"):
        """用 Tk 字体度量真实文本宽度（device px），再换算回 design px。

        等宽估算在 Bahnschrift 上会偏（不同字宽差异明显），所以副行拼接
        必须实测宽度，否则间距会忽紧忽松。
        """
        fam = family or NUM_FAMILY
        f = tkfont.Font(family=fam, size=max(1, round(size * self.scale)), weight=weight)
        return f.measure(s) / self.scale

    def text_on(self, canvas, x, y, s, size=None, color=None, weight="normal", anchor="w", family=None):
        canvas.create_text(
            x, y, text=s, anchor=anchor,
            font=(family or FONT_FAMILY, size or FONT["sm"], weight),
            fill=color or self.theme["text"],
        )

    def text(self, x, y, s, size=None, color=None, weight="normal", anchor="w"):
        self.text_on(self.canvas, x, y, s, size, color, weight, anchor)

    def num_on(self, canvas, x, y, s, size=None, color=None, weight="normal", anchor="w"):
        """数字专用排版：Bahnschrift（DIN 风格）等宽数字，读数对齐更整齐。

        只用纯数字/符号串——Bahnschrift 不含中文字形，中英混排会触发
        字体回落导致字面不一致。混排请用 text_on 或拆成两段分别绘制。
        """
        if weight == "bold":
            family, weight = NUM_SEMI, "normal"
        elif weight == "light":
            family, weight = NUM_FAMILY_LIGHT, "normal"
        else:
            family = NUM_FAMILY
        canvas.create_text(
            x, y, text=s, anchor=anchor,
            font=(family, size or FONT["num_sm"], weight),
            fill=color or self.theme["text"],
        )

    def draw_pin_button(self):
        """头部图钉按钮：切换置顶。

        造型是 Material「push_pin」原路径（Chrome 固定标签页、Google Keep 用的
        同一枚），45° 斜置。前三版分别被读成奖杯、温度计、气球，根因都是帽太厚
        且法兰没比帽宽——细节见 draw.PIN_SHAPE 上方注释。

        状态用**实心 / 空心**表达，这是所有 pin 图标的通用惯例
        （Material 的 push_pin 与 push_pin_outlined 就是这一对）：
            已置顶 = 实心 cache 青绿（与 LIVE 同色，构成「信号」组）
            未置顶 = 空心 muted 灰蓝
        比「亮 / 暗」可靠：不依赖用户记住映射，也不靠明度差——实测 cache 与
        muted 的亮度几乎相同（0.428 vs 0.384），只改颜色两态辨识度不够。
        空心态换用加粗针的路径，否则 2px 描边会把 2.1px 的细针叠成实心。
        """
        c, t = self.canvas, self.theme
        pinned = bool(self.cfg.get("always_on_top", True))
        px1, py1, px2, py2 = self.pin_rect()
        pcx, pcy = (px1 + px2) / 2, (py1 + py2) / 2
        if self._pin_hover:
            rounded_rect(c, px1, py1, px2, py2, 8, t["hover"])
        if pinned:
            fill = mix_color(t["cache"], t["text"], 0.26) if self._pin_hover else t["cache"]
            c.create_polygon(*pin_points(pcx, pcy, PIN_SIZE, PIN_TILT),
                             fill=fill, outline=fill, width=1)
        else:
            edge = t["text"] if self._pin_hover else t["muted"]
            c.create_polygon(*pin_points(pcx, pcy, PIN_SIZE, PIN_TILT, outline_path=True),
                             fill="", outline=edge, width=2)

    def draw_sort_button(self):
        """「模型明细」右侧的排序下拉：可点区域 + 当前排序 + 下拉箭头。

        可发现性优先：底色比卡片明显亮一档、描边用主题色、带「排序」前缀，
        让它在深色卡片上第一眼就能被认出来是个可点的控件。
        """
        c, t = self.canvas, self.theme
        x1, y1, x2, y2 = self.sort_rect()
        active = self.sort_open or self._sort_hover
        r = SORT_H / 2

        if active:
            rounded_rect(c, x1, y1, x2, y2, r, t["hover"], t["hit"])
        else:
            rounded_rect(c, x1, y1, x2, y2, r, t["sort_bg"], t["sort_border"])

        cy = (y1 + y2) / 2
        fg = t["text"] if active else t["muted"]

        # 排序图标：三条从长到短、左对齐的横线，读作「降序」
        ix, iy = x1 + 10, cy
        for k, lw in enumerate((8, 6, 4)):
            c.create_line(ix, iy - 4 + k * 4, ix + lw, iy - 4 + k * 4,
                          fill=t["hit"] if active else t["faint"], width=1.8)

        # 「排序」前缀（固定灰）+ 当前标签（高亮），两段分色才读得出「这是可切换的值」
        px = x1 + 10 + 8 + 6
        self.text_on(c, px, cy, SORT_PREFIX, FONT["xxs"], t["faint"])
        px += self.measure(SORT_PREFIX, FONT["xxs"], family=FONT_FAMILY) + 3
        self.text_on(c, px, cy, self.sort_label(), FONT["xxs"],
                     t["text"] if active else t["hit"])

        # 下拉箭头：收起指向下，展开指向上
        ax = x2 - 9
        ac = t["hit"] if self.sort_open else (t["text"] if self._sort_hover else t["faint"])
        if self.sort_open:
            c.create_line(ax - 3, cy + 1.5, ax, cy - 1.5, fill=ac, width=2)
            c.create_line(ax, cy - 1.5, ax + 3, cy + 1.5, fill=ac, width=2)
        else:
            c.create_line(ax - 3, cy - 1.5, ax, cy + 1.5, fill=ac, width=2)
            c.create_line(ax, cy + 1.5, ax + 3, cy - 1.5, fill=ac, width=2)

    def design_height(self, count):
        return DESIGN["row_top"] + DESIGN["row_h"] * count + DESIGN["footer_h"]

    def draw(self):
        c, t = self.canvas, self.theme
        c.delete("all")
        models = self.sorted_models()
        max_models = max(1, int(self.cfg.get("max_models", 3)))
        shown = models[:max_models]
        W = DESIGN_W
        left, right = DESIGN["pad"], W - DESIGN["pad"]
        outer = DESIGN["outer"]
        h = max(360, min(self.design_height(len(shown)), 720))
        self.root.geometry(f"{self.actual_w}x{self.actual_h(h)}+{self.pos_x}+{self.pos_y}")

        # 卡片 + 顶部渐变细线
        rounded_rect(c, outer, outer, W - outer, h - outer, DESIGN["radius"], t["card"], t["card_border"])
        seg_w = (right - left) / 24
        for i in range(24):
            x1 = left + i * seg_w
            c.create_line(x1, 18, x1 + seg_w, 18,
                          fill=mix_color(t["accent"], t["hit"], i / 23), width=2)

        # 头部
        alive = self.error is None
        flash = self.flash_level()
        dot_cx, dot_cy = 22, 32
        if flash > 0:
            c.create_oval(dot_cx - 9 * flash, dot_cy - 9 * flash,
                          dot_cx + 9 * flash, dot_cy + 9 * flash,
                          outline=mix_color(t["card"], t["cache"], 0.65 * flash), width=2)
        c.create_oval(dot_cx - 8, dot_cy - 8, dot_cx + 8, dot_cy + 8, fill=t["pill"], outline="")
        c.create_oval(dot_cx - 4, dot_cy - 4, dot_cx + 4, dot_cy + 4,
                      fill=t["cache"] if alive else t["error"], outline="")
        self.text(40, 35, "CC Switch · 今日用量", FONT["md"], t["text"], "bold")
        d = (self.data or {}).get("date", date.today().isoformat())
        self.text(40, 51, d, FONT["xxs"], t["muted"])
        self.text(DESIGN_W - 84, 35, "LIVE", FONT["xxs"], t["cache"], "bold", "e")
        self.draw_pin_button()
        # 右上角 × 收进托盘
        bx1, by1, bx2, by2 = self.close_rect()
        cx, cy = (bx1 + bx2) / 2, (by1 + by2) / 2
        if self._close_hover:
            rounded_rect(c, bx1, by1, bx2, by2, 8, t["hover"])
        c.create_line(cx - 4, cy - 4, cx + 4, cy + 4,
                      fill=t["text"] if self._close_hover else t["faint"], width=2)
        c.create_line(cx + 4, cy - 4, cx - 4, cy + 4,
                      fill=t["text"] if self._close_hover else t["faint"], width=2)
        c.create_line(left, 64, right, 64, fill=t["divider"])

        if self.error:
            self.text(left, 100, "读取用量失败", FONT["md"], t["error"], "bold")
            self.text(left, 124, self.error[:40], FONT["xs"], t["muted"])
            self.footer(h)
            return

        disp_total = (self.display or snapshot_values(self.data))["total"]
        rate = min(1.0, max(0.0, disp_total.get("hit_rate", 0.0)))

        # 总成本（更新瞬间提亮）
        self.text(left, 80, "今日总成本", FONT["xs"], t["muted"])
        cost_color = mix_color(t["accent"], "#FFFFFF", 0.75 * flash) if flash > 0 else t["accent"]
        self.num_on(c, left - 1, 112, fmt_money(disp_total["cost"]), FONT["value"], cost_color)
        cny = float(disp_total["cost"]) * self.fx_rate
        # 副行拆成「中文段 + 数字段」分别绘制：¥ 与中文走界面字体，纯数字走 DIN
        self.text(left, 136, "≈ ", FONT["xs"], t["muted"])
        cx0 = left + self.measure("≈ ", FONT["xs"], family=FONT_FAMILY)
        self.text(cx0, 136, "¥", FONT["xs"], t["muted"])
        cx0 += self.measure("¥", FONT["xs"], family=FONT_FAMILY) + 3
        cny_s = f"{cny:,.2f}"
        self.num_on(c, cx0, 136, cny_s, FONT["num_xs"], t["muted"])
        cx0 += self.measure(cny_s, FONT["num_xs"]) + 8
        c.create_oval(cx0, 134, cx0 + 3, 137, fill=t["faint"], outline="")
        cx0 += 12
        req_s = f"{int(disp_total['requests'])}"
        self.num_on(c, cx0, 136, req_s, FONT["num_xs"], t["muted"])
        cx0 += self.measure(req_s, FONT["num_xs"]) + 4
        self.text(cx0, 136, "次请求", FONT["xs"], t["muted"])
        cx0 += self.measure("次请求", FONT["xs"], family=FONT_FAMILY) + 10
        self.draw_fx_badge(c, cx0, 136)

        # 命中率圆环：半径 34 保证内圈能容下百分比 + 标签两行
        cx, cy, r = right - 34, 106, 34
        c.create_arc(cx - r, cy - r, cx + r, cy + r, start=90, extent=360,
                     style="arc", outline=t["track"], width=6)
        if rate > 0:
            arc_color = mix_color(t["hit"], "#FFFFFF", 0.6 * flash) if flash > 0 else t["hit"]
            c.create_arc(cx - r, cy - r, cx + r, cy + r, start=90, extent=360 * rate,
                         style="arc", outline=arc_color, width=6)
        c.create_arc(cx - r + 8, cy - r + 8, cx + r - 8, cy + r - 8, start=90, extent=360,
                     style="arc", outline=t["divider"], width=1)
        self.num_on(c, cx, cy - 7, f"{rate * 100:.1f}%", FONT["num_lg"], t["text"], "bold", "center")
        self.text(cx, cy + 10, "缓存命中", FONT["xxs"], t["muted"], anchor="center")
        c.create_line(left, 152, right, 152, fill=t["divider"])

        # Token 消耗
        self.text(left, 170, "Token 消耗", FONT["sm"], t["text"], "bold")
        tokens = [
            ("输入", disp_total["input"], t["input"]),
            ("输出", disp_total["output"], t["output"]),
            ("缓存", disp_total["cache"], t["cache"]),
        ]
        max_val = max((v for _, v, _ in tokens), default=1) or 1
        for i, (label, val, color) in enumerate(tokens):
            y = 192 + i * 31
            self.text(left, y, label, FONT["sm"], t["muted"])
            self.num_on(c, right, y, fmt_tokens(val), FONT["num_md"], t["text"], "bold", "e")
            by = y + 13
            c.create_line(left, by, right, by, fill=t["track"], width=4, capstyle="round")
            bw = int((right - left) * max(val, 0) / max_val)
            if bw > 0:
                c.create_line(left, by, left + bw, by, fill=color, width=4, capstyle="round")

        c.create_line(left, 296, right, 296, fill=t["divider"])
        self.text(left, SECTION_TITLE_Y, "模型明细", FONT["sm"], t["text"], "bold")
        self.draw_sort_button()

        pill_w = DESIGN["pill_w"]
        disp_models = (self.display or snapshot_values(self.data))["models"]
        for i, m in enumerate(shown):
            y = DESIGN["row_top"] + i * DESIGN["row_h"]
            dv = disp_models.get((m["model"], m["source"]), m)
            name = m["model"]
            if len(name) > 20:
                name = name[:19] + "…"
            self.text(left, y, name, FONT["sm"], t["text"], "bold")
            self.num_on(c, right, y, fmt_money(dv["cost"]), FONT["num_sm"], t["accent"], "bold", "e")
            detail = (f"输入 {fmt_tokens(dv['input'])}  ·  输出 {fmt_tokens(dv['output'])}"
                      f"  ·  缓存 {fmt_tokens(dv['cache'])}  ·  共 {fmt_tokens(dv['total'])}")
            self.text(left, y + 19, detail, FONT["xxs"], t["muted"])
            bar_end = right - pill_w - 10
            by = y + 38
            c.create_line(left, by, bar_end, by, fill=t["track"], width=4, capstyle="round")
            bw = int((bar_end - left) * max(0.0, min(1.0, dv["hit_rate"])))
            if bw > 0:
                c.create_line(left, by, left + bw, by, fill=t["hit"], width=4, capstyle="round")
            self.text(left, y + 52, "命中", FONT["xxs"], t["faint"])
            hit_x = left + self.measure("命中", FONT["xxs"], family=FONT_FAMILY) + 3
            self.num_on(c, hit_x, y + 52, f"{dv['hit_rate'] * 100:.1f}%", FONT["num_xs"], t["faint"])
            rounded_rect(c, right - pill_w, y + 31, right, y + 49, 8, t["pill"])
            self.text(right - pill_w / 2, y + 40, m["source_label"][:9], FONT["xxs"], t["muted"], anchor="center")

        self.footer(h)

    def footer(self, h):
        """页脚：左侧版本号 + 刷新状态，右侧操作提示（有新版时变成更新入口）。"""
        t, c = self.theme, self.canvas
        W = DESIGN_W
        c.create_line(DESIGN["pad"], h - 44, W - DESIGN["pad"], h - 44, fill=t["divider"])
        interval = max(3, int(self.cfg.get("refresh_seconds", 5)))

        # 左段逐段拼接：版本号/秒数/时间走 DIN 数字字体，中文走界面字体，
        # 中英混排交给同一字体会有字面回落，宽度对不齐
        y = h - 24
        x = DESIGN["pad"]
        for s, mono in ((f"v{__version__}", True),
                        ("  ·  ", False),
                        ("自动刷新 ", False),
                        (f"{interval}s", True),
                        ("  ·  ", False),
                        (self.last_update or "--:--:--", True)):
            self.num_on(c, x, y, s, FONT["xxs"], t["faint"]) if mono else \
                self.text(x, y, s, FONT["xxs"], t["faint"])
            x += self.measure(s, FONT["xxs"], family=NUM_FAMILY if mono else FONT_FAMILY)

        # 右段：常态是操作提示，发现新版则换成带版本号的更新入口
        latest, _err, _checked = self.upd.state()
        if self.upd_downloading:
            # 下载中：进度条 + 百分比。这条状态优先于"有新版本"，
            # 否则用户点完还在原地看原文案，会以为没反应
            pct = max(0, min(100, int(self.upd_progress * 100)))
            label = f"正在下载 {pct}%"
            w_label = self.measure(label, FONT["xxs"], family=FONT_FAMILY)
            x = W - DESIGN["pad"] - w_label
            self.text(x, y, label, FONT["xxs"], t["cache"], anchor="w")
            # 在文案下方画一条 2px 细进度条，避免只靠数字跳动
            bar_w = w_label
            self.canvas.create_rectangle(
                x, y + 8, x + bar_w, y + 10, fill=t["divider"], outline="")
            if pct:
                self.canvas.create_rectangle(
                    x, y + 8, x + bar_w * pct / 100.0, y + 10,
                    fill=t["cache"], outline="")
            self._footer_hit = None
        elif self.upd_error:
            # 失败：给一句能看懂的话，点一下回退到 Release 页手动下载
            msg = "更新失败 · 点此手动下载"
            self.text(W - DESIGN["pad"], y, msg, FONT["xxs"], t["error"],
                      anchor="e")
            w_msg = self.measure(msg, FONT["xxs"], family=FONT_FAMILY)
            self._footer_hit = (W - DESIGN["pad"] - w_msg - 4, y - 11,
                                W - DESIGN["pad"] + 4, y + 11)
        elif self.upd_probing:
            # 手动检查中：占住右段，告诉用户「正在查」。
            # 这条必须排在 tip 和「有新版本」之前——用户刚点完按钮，
            # 屏幕上还留着上一次的结论，会以为这次没生效。
            msg = "检查更新中…"
            self.text(W - DESIGN["pad"], y, msg, FONT["xxs"], t["muted"],
                      anchor="e")
            self._footer_hit = None
        elif self.upd_tip:
            # 一次性结论（「已是最新版本」）：几秒后自己消失。
            # 用 muted 而不是 cache/faint——它是"说给你听"的信息，
            # 既不该抢主数据的注意力，也不该淡到看不见。
            self.text(W - DESIGN["pad"], y, self.upd_tip, FONT["xxs"],
                      t["muted"], anchor="e")
            self._footer_hit = None
        elif self.upd.newer() and latest:
            pre, post = "新版本 ", "  ·  点此更新"
            w_pre = self.measure(pre, FONT["xxs"], family=FONT_FAMILY)
            w_ver = self.measure(latest, FONT["xxs"])
            w_post = self.measure(post, FONT["xxs"], family=FONT_FAMILY)
            total = w_pre + w_ver + w_post
            # 按总宽反推起点，保证整段贴住右边距，再从左往右逐段画
            x = W - DESIGN["pad"] - total
            self.text(x, y, pre, FONT["xxs"], t["cache"])
            self.num_on(c, x + w_pre, y, latest, FONT["xxs"], t["cache"])
            self.text(x + w_pre + w_ver, y, post, FONT["xxs"], t["cache"])
            self._footer_hit = (x - 6, y - 11, W - DESIGN["pad"] + 4, y + 11)
        else:
            self.text(W - DESIGN["pad"], y, "图钉置顶  ·  拖动  ·  右键菜单",
                      FONT["xxs"], t["faint"], anchor="e")
            self._footer_hit = None

    def footer_rect(self):
        """「有新版本」那一段的命中区（design px）；没有新版时返回 None。"""
        return getattr(self, "_footer_hit", None)

    def run(self):
        self.root.mainloop()
