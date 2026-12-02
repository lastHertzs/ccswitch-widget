#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Windows 平台层：DPI 感知、design px 缩放画布、多屏枚举、系统托盘。

**这是全项目唯一依赖 Win32 API 的文件。**
移植到 macOS / Linux 时只需替换本模块的四个导出：
  enable_dpi_awareness / get_primary_dpi / compute_scale / ScaledCanvas / get_monitors / TrayIcon
"""

import ctypes
import os
import struct
from ctypes import wintypes
from pathlib import Path

import tkinter as tk

BASE_DIR = Path(__file__).resolve().parent.parent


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
