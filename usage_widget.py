#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CC Switch 桌面用量挂件：只展示当日成本、Token 消耗、命中率与模型明细。

UI 采用「设计稿像素(design px) + 缩放层」体系：
所有绘制坐标/字号/线宽都基于 DESIGN 基准稿，由 ScaledCanvas 统一映射到设备像素，
因此同一套代码在 1920x1080 / 2560x1440 / 任意 DPI 缩放下都保持一致的物理尺寸与排版。
"""

import ctypes
import json
import math
import os
import sqlite3
import struct
import sys
import time
from ctypes import wintypes
from datetime import date, datetime, time as dtime
from pathlib import Path

import tkinter as tk
from tkinter import font as tkfont

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"

DEFAULT_CONFIG = {
    "db_path": str(Path.home() / ".cc-switch" / "cc-switch.db"),
    "refresh_seconds": 5,
    "animate_ms": 750,
    "ui_scale": "auto",  # "auto" 按系统 DPI 补偿，或 0.6~2.0 手动指定
    "opacity": 0.95,
    "always_on_top": True,
    "usd_to_cny": 7.2,
    "max_models": 3,
    "sort_by": "cost",  # cost = 按金额，tokens = 按 Token 用量
    "monitor": 0,
    "x": None,
    "y": None,
}

SOURCE_LABELS = {
    "codex_session": "Codex",
    "dsh_session": "DSH",
    "workbuddy_session": "WorkBuddy",
    "claude_session": "Claude",
    "proxy": "Proxy",
}

# ===== Design Tokens =====
# 基准设计稿：380 x ~660 design px（较上一版 440 收窄约 14%）
DESIGN = {
    "w": 380,
    "pad": 20,           # 内容区左右内边距
    "outer": 8,          # 卡片相对窗口的外边距
    "radius": 16,        # 卡片圆角
    "row_h": 72,         # 模型行高
    "row_top": 336,      # 模型区首行 y
    "pill_w": 60,        # 来源标签宽度
    "footer_h": 48,      # 底部预留高度
}
# 字号阶梯（design px）
# 排版策略：中文界面用 Segoe UI Variable Text（Win11 原生，中文回落雅黑，字面更均匀）；
# 金额/Token 等数字用 Bahnschrift（DIN 风格等宽数字，数据看板的标准做法，
# 比 YaHei 里混排的数字更整齐、更有「读数感」）。
FONT = {
    "xxs": 8, "xs": 9, "sm": 10, "md": 11, "lg": 13, "value": 28,
    "num_xs": 9, "num_sm": 11, "num_md": 13, "num_lg": 15,
}
FONT_FAMILY = "Segoe UI Variable Text"
FONT_FALLBACK = "Microsoft YaHei UI"
UI_SEMI = "Segoe UI Variable Text Semibold"
NUM_FAMILY = "Bahnschrift"
NUM_FAMILY_LIGHT = "Bahnschrift Light"
NUM_SEMI = "Bahnschrift SemiBold"
MONO_FAMILY = "Cascadia Mono"

# 右键菜单（design px）：挂件右键 vs 托盘右键两套
WIDGET_MENU = [
    dict(key="refresh", label="立即刷新", hint="R", icon="refresh"),
    None,
    dict(key="minimize", label="隐藏到托盘", hint="X", icon="minimize"),
]
TRAY_MENU = [
    dict(key="show", label="显示挂件", hint="S", icon="show"),
    dict(key="refresh", label="立即刷新", hint="R", icon="refresh"),
    None,
    dict(key="quit", label="退出程序", hint="Q", icon="power", danger=True),
]
MENU_W = 200
MENU_ITEM_H = 34
MENU_HEADER_H = 26

# 模型明细排序下拉框（design px）
SORT_OPTIONS = [
    dict(key="cost", label="按金额", short="金额", hint="金额优先"),
    dict(key="tokens", label="按 Token 用量", short="Token", hint="Token 优先"),
]
SORT_H = 24          # 按钮高度
SORT_OPTION_H = 32   # 展开后单项高度
SORT_PREFIX = "排序"  # 按钮内固定前缀，明确这是「排序方式」而非普通标签
SECTION_TITLE_Y = 313  # 「模型明细」标题基线；排序按钮以此为中心对齐

# 托盘悬浮小窗（design px）：只承载「标题 + 总成本 + 命中率 + Token 消耗」
POPUP_W = 300
POPUP_H = 340

# 主题色板
DARK = {
    "card": "#151B2B", "card_border": "#2C3752",
    "text": "#E9EEF9", "muted": "#9AA7C2", "faint": "#7C8AAB",
    "accent": "#FFD479", "input": "#5B9CF8", "output": "#F0A94B",
    "cache": "#3AC49C", "hit": "#8C9CFF", "track": "#28334C",
    "pill": "#24304A", "divider": "#2C3752", "error": "#FF7B7B",
    "shadow": "#080C16", "hover": "#26334F",
    # 排序控件专用：比 pill 更亮、描边带蓝调，确保在卡片上可辨识
    "sort_bg": "#1E2942", "sort_border": "#3A4A6E",
}
LIGHT = {
    "card": "#F8FAFF", "card_border": "#D8E0F0",
    "text": "#1D263A", "muted": "#56637C", "faint": "#6B7891",
    "accent": "#B57200", "input": "#2F6FDB", "output": "#C27612",
    "cache": "#16835F", "hit": "#4F5BD5", "track": "#E3E9F5",
    "pill": "#E8EEFA", "divider": "#DCE3F0", "error": "#C73636",
    "shadow": "#C4CEE0", "hover": "#E4EBF8",
    "sort_bg": "#EEF3FD", "sort_border": "#C7D3EA",
}
TRANSPARENT = "#010203"
DESIGN_W = DESIGN["w"]


# ===== 显示缩放：design px -> device px =====
def enable_dpi_awareness():
    """必须在创建 Tk 前调用，让坐标使用设备像素而非系统虚拟化像素。"""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PER_MONITOR_DPI_AWARE
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def get_primary_dpi():
    try:
        hdc = ctypes.windll.user32.GetDC(0)
        dpi = ctypes.windll.gdi32.GetDeviceCaps(hdc, 88)  # LOGPIXELSX
        ctypes.windll.user32.ReleaseDC(0, hdc)
        return int(dpi) if dpi else 96
    except Exception:
        return 96


def compute_scale(cfg):
    """auto = 以 96 DPI 为基准做补偿，保证不同 DPI 下物理尺寸一致；否则用 manual 值。"""
    v = cfg.get("ui_scale", "auto")
    if v not in (None, "", "auto"):
        try:
            return max(0.6, min(2.0, float(v)))
        except (TypeError, ValueError):
            pass
    return max(0.75, min(2.0, get_primary_dpi() / 96.0))


class ScaledCanvas:
    """代理 tk.Canvas：所有 create_* 的坐标、线宽、字号按 scale 从 design px 映射。

    draw()/draw_menu() 内部一律使用 design px；geometry 才使用映射后的设备像素。
    """

    def __init__(self, canvas, scale):
        self._canvas = canvas
        self.scale = float(scale or 1.0)

    def _v(self, value):
        return value * self.scale

    def _coords(self, xy):
        return [self._v(v) for v in xy]

    def create_text(self, x, y, **kw):
        font = kw.get("font")
        if isinstance(font, (tuple, list)) and len(font) >= 2:
            kw["font"] = (font[0], max(6, round(font[1] * self.scale)), *font[2:])
        return self._canvas.create_text(self._v(x), self._v(y), **kw)

    def create_line(self, *xy, **kw):
        if "width" in kw:
            kw["width"] = max(1, round(kw["width"] * self.scale))
        return self._canvas.create_line(*self._coords(xy), **kw)

    def create_rectangle(self, *xy, **kw):
        return self._canvas.create_rectangle(*self._coords(xy), **kw)

    def create_oval(self, *xy, **kw):
        return self._canvas.create_oval(*self._coords(xy), **kw)

    def create_arc(self, *xy, **kw):
        if "width" in kw:
            kw["width"] = max(1, round(kw["width"] * self.scale))
        return self._canvas.create_arc(*self._coords(xy), **kw)

    def create_polygon(self, *xy, **kw):
        return self._canvas.create_polygon(*self._coords(xy), **kw)

    def __getattr__(self, name):
        return getattr(self._canvas, name)


# ===== 系统托盘（Shell_NotifyIcon，无第三方依赖）=====
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO = 0x1, 0x2, 0x4, 0x10
WM_USER = 0x0400
TRAY_CALLBACK = WM_USER + 20
WM_LBUTTONUP, WM_RBUTTONUP, WM_LBUTTONDBLCLK = 0x0202, 0x0205, 0x0203
WM_MOUSEMOVE = 0x0200
WM_MOUSELEAVE = 0x02A3
TME_LEAVE = 0x00000002
IMAGE_ICON, LR_LOADFROMFILE = 1, 0x10
GWL_WNDPROC = -4


def make_tray_icon():
    """用纯 struct 生成 32x32 32bpp ICO：深色圆角卡片 + 顶部渐变 + 绿色状态点。"""
    S = 32
    row_bytes = ((S * 32 + 31) // 32) * 4  # AND mask 每行字节数
    xor = bytearray()
    and_mask = bytearray()
    # 自下而上逐行（DIB 约定）
    for yy in range(S - 1, -1, -1):
        for xx in range(S):
            b, g, r, a = 0, 0, 0, 0
            # 圆角矩形：边距 2，圆角半径 6
            in_card = (2 <= xx <= 29 and 2 <= yy <= 29)
            if in_card:
                cx = 8 if xx < 8 else (26 if xx > 26 else xx)
                cy = 8 if yy < 8 else (26 if yy > 26 else yy)
                if (xx - cx) ** 2 + (yy - cy) ** 2 <= 36:
                    r, g, b = 0x15, 0x1B, 0x2B  # card
                    a = 255
                    # 顶部渐变线 y in 5..6
                    if 5 <= yy <= 6 and 6 <= xx <= 25:
                        k = (xx - 6) / 19
                        r = int(0xFF * (1 - k) + 0x8C * k)
                        g = int(0xD4 * (1 - k) + 0x9C * k)
                        b = int(0x79 * (1 - k) + 0xFF * k)
                    # 中心状态点
                    if (xx - 16) ** 2 + (yy - 17) ** 2 <= 20:
                        r, g, b = 0x3A, 0xC4, 0x9C
                    a = 255
            xor += bytes((b, g, r, a))
        and_mask += bytes(row_bytes)
    dib = struct.pack(
        "<IiiHHIIiiII", 40, S, S * 2, 1, 32, 0,
        len(xor) + len(and_mask), 0, 0, 0, 0,
    ) + bytes(xor) + bytes(and_mask)
    image = dib
    entry = struct.pack("<BBBBHHII", S, S, 0, 0, 1, 32, len(image), 22)
    data = struct.pack("<HHH", 0, 1, 1) + entry + image
    path = BASE_DIR / "tray.ico"
    path.write_bytes(data)
    return str(path)


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", ctypes.c_byte * 16),
        ("hBalloonIcon", wintypes.HICON),
    ]


class NOTIFYICONIDENTIFIER(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("guidItem", ctypes.c_byte * 16),
    ]


class TrayIcon:
    """封装 Shell_NotifyIcon：托管图标、tooltip，并通过子类化 WndProc 分发托盘消息。"""

    def __init__(self, hwnd, on_event):
        self.hwnd = hwnd
        self.on_event = on_event
        self.shell = ctypes.windll.shell32
        self.user32 = ctypes.windll.user32
        self.added = False
        self._hid = None

        icon_path = make_tray_icon()
        self.hicon = self.user32.LoadImageW(None, icon_path, IMAGE_ICON, 0, 0, LR_LOADFROMFILE)
        self.nid = NOTIFYICONDATAW()
        self.nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        self.nid.hWnd = hwnd
        self.nid.uID = 1
        self.nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        self.nid.uCallbackMessage = TRAY_CALLBACK
        self.nid.hIcon = self.hicon
        self.nid.szTip = ""  # 悬浮信息交给自绘小窗，系统 tooltip 留空避免重复弹出

        self._install_wndproc()
        self.add()

    def _install_wndproc(self):
        u32 = self.user32
        proto = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT,
            wintypes.WPARAM, wintypes.LPARAM,
        )
        # 64 位必须用 SetWindowLongPtr 并声明返回 c_void_p，否则旧过程指针被截断
        set_ptr = u32.SetWindowLongPtrW
        set_ptr.restype = ctypes.c_void_p
        set_ptr.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
        # CallWindowProc 首参是 64 位过程指针，必须声明为 c_void_p，否则整数被当有符号 int 溢出
        call_proc = u32.CallWindowProcW
        call_proc.restype = ctypes.c_ssize_t
        call_proc.argtypes = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT,
                              wintypes.WPARAM, wintypes.LPARAM]
        self._call_proc = call_proc

        def callback(hwnd, msg, wparam, lparam):
            if msg == TRAY_CALLBACK:
                code = lparam & 0xFFFF
                try:
                    self.on_event(code)
                except Exception:
                    pass
                return 0
            return self._call_proc(self._old_proc, hwnd, msg, wparam, lparam)

        self._wndproc_ref = proto(callback)  # 保持引用，防止 GC
        self._old_proc = set_ptr(self.hwnd, GWL_WNDPROC, ctypes.cast(self._wndproc_ref, ctypes.c_void_p))

    def add(self):
        if not self.added:
            self.added = bool(self.shell.Shell_NotifyIconW(NIM_ADD, ctypes.byref(self.nid)))

    def set_tip(self, text):
        self.nid.szTip = text[:127]
        flags = self.nid.uFlags
        self.nid.uFlags = NIF_TIP
        self.shell.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(self.nid))
        self.nid.uFlags = flags

    def icon_rect(self):
        """返回托盘图标在屏幕上的矩形 (x, y, w, h)；失败返回 None。
        Shell_NotifyIconGetRect 在 Win7+ 可用，用于把自绘小窗贴到图标上方。"""
        nii = NOTIFYICONIDENTIFIER()
        nii.cbSize = ctypes.sizeof(NOTIFYICONIDENTIFIER)
        nii.hWnd = self.nid.hWnd
        nii.uID = self.nid.uID
        rect = wintypes.RECT()
        try:
            hr = self.shell.Shell_NotifyIconGetRect(ctypes.byref(nii), ctypes.byref(rect))
        except Exception:
            return None
        if hr != 0:
            return None
        return (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)

    def remove(self):
        if self.added:
            self.shell.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self.nid))
            self.added = False
        if getattr(self, "_old_proc", None):
            u32 = self.user32
            set_ptr = u32.SetWindowLongPtrW
            set_ptr.restype = ctypes.c_void_p
            set_ptr.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
            set_ptr(self.hwnd, GWL_WNDPROC, self._old_proc)
            self._old_proc = None
        if self.hicon:
            self.user32.DestroyIcon(self.hicon)
            self.hicon = None


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    try:
        if CONFIG_PATH.exists():
            cfg.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
    except Exception:
        pass
    return cfg


def save_config(cfg):
    try:
        CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def get_monitors():
    """枚举所有显示器（虚拟桌面坐标，主屏优先）。失败时返回单屏兜底。"""
    class RECT(ctypes.Structure):
        _fields_ = [
            ("left", wintypes.LONG), ("top", wintypes.LONG),
            ("right", wintypes.LONG), ("bottom", wintypes.LONG),
        ]

    class MONITORINFOEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", RECT), ("rcWork", RECT),
            ("dwFlags", wintypes.DWORD),
            ("szDevice", wintypes.WCHAR * 32),
        ]

    cb_type = ctypes.WINFUNCTYPE(
        wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC,
        ctypes.POINTER(RECT), wintypes.LPARAM,
    )
    found = []

    def callback(hmon, _hdc, _rect, _data):
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(MONITORINFOEXW)
        if ctypes.windll.user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            w = info.rcWork
            found.append(dict(
                x=w.left, y=w.top, w=w.right - w.left, h=w.bottom - w.top,
                primary=bool(info.dwFlags & 1), name=str(info.szDevice),
            ))
        return True

    try:
        ctypes.windll.user32.EnumDisplayMonitors(None, None, cb_type(callback), 0)
        if found:
            found.sort(key=lambda m: not m["primary"])
            return found
    except Exception:
        pass
    return [dict(x=0, y=0, w=1920, h=1040, primary=True, name="fallback")]


def fmt_tokens(n):
    n = int(n or 0)
    if n >= 1_000_000_000:
        return f"{n / 1_000_000_000:.2f}B"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


def fmt_money(usd):
    return f"${float(usd or 0):,.2f}"


def fetch_usage(db_path):
    """读取本地当日的 cc-switch 用量，按 模型 + 来源 聚合。"""
    today = date.today()
    start = int(datetime.combine(today, dtime.min).timestamp())
    end = start + 86_400

    uri = Path(db_path).as_uri() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True, timeout=4)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            """
            SELECT model, data_source, input_tokens, output_tokens,
                   cache_read_tokens, cache_creation_tokens,
                   total_cost_usd, input_token_semantics
              FROM proxy_request_logs
             WHERE created_at >= ? AND created_at < ?
            """,
            (start, end),
        ).fetchall()
        source = "proxy_request_logs"
        if not rows:
            rows = con.execute(
                """
                SELECT model, app_type AS data_source, input_tokens, output_tokens,
                       cache_read_tokens, cache_creation_tokens,
                       total_cost_usd, input_token_semantics
                  FROM usage_daily_rollups
                 WHERE date = ?
                """,
                (today.isoformat(),),
            ).fetchall()
            source = "usage_daily_rollups"
    finally:
        con.close()

    groups = {}
    for r in rows:
        key = (r["model"] or "unknown", r["data_source"] or "unknown")
        g = groups.setdefault(
            key,
            dict(
                model=key[0], source=key[1], requests=0, cost=0.0,
                input=0, output=0, cache=0, hit_tokens=0, prompt_tokens=0, total=0,
            ),
        )
        inp = int(r["input_tokens"] or 0)
        out = int(r["output_tokens"] or 0)
        cache_read = int(r["cache_read_tokens"] or 0)
        cache_create = int(r["cache_creation_tokens"] or 0)
        sem = int(r["input_token_semantics"] or 0)

        # semantics=1: input_tokens 已包含 cache_read；其余语义：input_tokens 为未缓存部分
        uncached = max(inp - cache_read, 0) if sem == 1 else inp
        prompt = uncached + cache_read + cache_create
        hit_base = uncached + cache_read

        g["requests"] += 1
        g["cost"] += float(r["total_cost_usd"] or 0)
        g["input"] += uncached
        g["output"] += out
        g["cache"] += cache_read + cache_create
        g["hit_tokens"] += cache_read
        g["prompt_tokens"] += hit_base
        g["total"] += prompt + out

    models = sorted(groups.values(), key=lambda x: x["cost"], reverse=True)
    total = dict(
        cost=sum(m["cost"] for m in models),
        input=sum(m["input"] for m in models),
        output=sum(m["output"] for m in models),
        cache=sum(m["cache"] for m in models),
        total=sum(m["total"] for m in models),
        hit_tokens=sum(m["hit_tokens"] for m in models),
        prompt_tokens=sum(m["prompt_tokens"] for m in models),
        requests=sum(m["requests"] for m in models),
    )
    total["hit_rate"] = total["hit_tokens"] / total["prompt_tokens"] if total["prompt_tokens"] else 0.0
    for m in models:
        m["hit_rate"] = m["hit_tokens"] / m["prompt_tokens"] if m["prompt_tokens"] else 0.0
        m["source_label"] = SOURCE_LABELS.get(m["source"], m["source"].replace("_session", "").title())
    return dict(date=today.isoformat(), models=models, total=total, source=source)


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


def ease_out_cubic(t):
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def lerp(a, b, t):
    return a + (b - a) * t


def snapshot_values(data):
    """抽取可插值的数值快照；模型按 key 对齐，避免顺序变化导致跳变。"""
    total = data["total"]
    total_snap = {k: float(total.get(k, 0) or 0) for k in
                  ("cost", "input", "output", "cache", "total", "hit_rate", "requests")}
    model_snap = {
        (m["model"], m["source"]): {
            k: float(m.get(k, 0) or 0) for k in
            ("cost", "input", "output", "cache", "total", "hit_rate")
        }
        for m in data.get("models", [])
    }
    return dict(total=total_snap, models=model_snap)


def blend_snapshot(a, b, t):
    if a is None:
        return b
    total = {k: lerp(a["total"].get(k, 0.0), v, t) for k, v in b["total"].items()}
    models = {}
    for key, bm in b["models"].items():
        am = a["models"].get(key, {})
        models[key] = {k: lerp(am.get(k, 0.0), v, t) for k, v in bm.items()}
    return dict(total=total, models=models)


def menu_icon(c, x, y, kind, color):
    """12px 线性图标，中心点 (x, y)，design px。"""
    if kind == "refresh":
        c.create_arc(x - 6, y - 6, x + 6, y + 6, start=40, extent=280,
                     style="arc", outline=color, width=2)
        c.create_polygon(x + 3, y - 9, x + 9, y - 7, x + 7, y - 1, fill=color)
    elif kind == "pin":
        c.create_oval(x - 3, y - 7, x + 3, y - 1, outline=color, width=2)
        c.create_line(x, y - 1, x, y + 7, fill=color, width=2)
        c.create_line(x - 4, y + 7, x + 4, y + 7, fill=color, width=2)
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


class UsageWidget:
    def __init__(self):
        self.cfg = load_config()
        self.theme = DARK if str(self.cfg.get("theme", "dark")).lower() != "light" else LIGHT
        self.scale = compute_scale(self.cfg)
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
        # 托盘图标在窗口映射后初始化，保证 hwnd 稳定
        self.root.after(120, self._init_tray)
        interval = max(3, int(self.cfg.get("refresh_seconds", 5))) * 1000
        self.root.after(interval, self.tick)

    def _init_tray(self):
        try:
            hwnd = wintypes.HWND(int(self.root.frame(), 16))
            self.tray = TrayIcon(hwnd, self.on_tray_event)
            self._update_tray_tip()
            self._poll_tray_hover()
        except Exception:
            self.tray = None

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
        """托盘消息回调（运行于 Tk 主线程，经 after 调度）。"""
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
        cny = float(total.get("cost", 0) or 0) * float(self.cfg.get("usd_to_cny", 7.2))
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
        self.num_on(c, tot_x, H - 22, fmt_tokens(total.get("total", 0)), FONT["num_xs"], t["muted"])
        # 右下角「更新 时间」：时间右对齐，标签紧贴其左侧实测宽度
        ts = self.last_update or "--:--:--"
        self.num_on(c, right, H - 22, ts, FONT["num_xs"], t["faint"], anchor="e")
        upd_x = right - self.measure(ts, FONT["num_xs"]) - 4
        self.text_on(c, upd_x, H - 22, "更新", FONT["xxs"], t["faint"], anchor="e")

    # ---------- 自绘右键菜单 ----------
    @property
    def menu_items(self):
        return TRAY_MENU if self.menu_source == "tray" else WIDGET_MENU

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
            color = t["error"] if item.get("danger") else (t["text"] if hovered else t["muted"])
            cy = y + MENU_ITEM_H / 2
            menu_icon(c, 26, cy, item["icon"], color)
            c.create_text(42, cy, text=item["label"], anchor="w",
                          font=(FONT_FAMILY, FONT["sm"], "bold" if hovered else "normal"), fill=color)
            c.create_text(MENU_W - 18, cy, text=item["hint"], anchor="e",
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
                   "x": "minimize", "s": "show"}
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
        elif key == "quit":
            self.quit_app()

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

    def tick(self):
        self.refresh()
        interval = max(3, int(self.cfg.get("refresh_seconds", 5))) * 1000
        self.root.after(interval, self.tick)

    def refresh(self):
        self._refresh_impl()
        self._update_tray_tip()

    def _refresh_impl(self):
        try:
            self.data = fetch_usage(self.cfg["db_path"])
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
        # 图钉按钮：切换置顶；钉住时高亮并显示发光底，松开时暗淡
        pinned = bool(self.cfg.get("always_on_top", True))
        px1, py1, px2, py2 = self.pin_rect()
        pcx, pcy = (px1 + px2) / 2, (py1 + py2) / 2
        if self._pin_hover:
            rounded_rect(c, px1, py1, px2, py2, 8, t["hover"])
        if pinned:
            c.create_oval(pcx - 9, pcy - 9, pcx + 9, pcy + 9,
                          fill=mix_color(t["card"], t["accent"], 0.16), outline="")
        pin_color = t["accent"] if pinned else (t["text"] if self._pin_hover else t["faint"])
        c.create_oval(pcx - 4, pcy - 6, pcx + 4, pcy + 2, outline=pin_color, width=2)
        c.create_line(pcx, pcy + 1, pcx, pcy + 7, fill=pin_color, width=2)
        c.create_line(pcx - 4, pcy + 7, pcx + 4, pcy + 7, fill=pin_color, width=2)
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
        cny = float(disp_total["cost"]) * float(self.cfg.get("usd_to_cny", 7.2))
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
        t, c = self.theme, self.canvas
        W = DESIGN_W
        c.create_line(DESIGN["pad"], h - 44, W - DESIGN["pad"], h - 44, fill=t["divider"])
        interval = max(3, int(self.cfg.get("refresh_seconds", 5)))
        self.text(DESIGN["pad"], h - 24, f"自动刷新 {interval}s  ·  更新于 {self.last_update or '--:--:--'}",
                  FONT["xxs"], t["faint"])
        self.text(W - DESIGN["pad"], h - 24, "图钉置顶  ·  拖动  ·  右键菜单", FONT["xxs"], t["faint"], anchor="e")

    def run(self):
        self.root.mainloop()


def main():
    enable_dpi_awareness()
    widget = UsageWidget()
    widget.run()


if __name__ == "__main__":
    main()
