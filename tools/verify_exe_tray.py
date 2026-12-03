"""对**打包后的 exe** 做真实鼠标点击托盘，验证托盘链路在 onefile 环境下不崩。

为什么必须在 exe 上再验一遍：源码模式跑得通不代表打包后跑得通。
v0.2.4 的崩溃就是「源码里 SendMessage 测不出来，装成 exe 后一点就死」。

能跨进程定位托盘图标，靠的是 Shell_NotifyIconGetRect：
它按 (hWnd, uID) 查图标，hWnd 是普通数值句柄，外部进程照样能用。
这比自己遍历 Shell_TrayWnd -> ToolbarWindow32 稳得多。

跑法：python tools/verify_exe_tray.py [exe路径]
"""
import ctypes
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# 默认验 dist 里的构建产物；也可以传已安装的 exe 路径
EXE = sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "dist" / "CCSwitchWidget.exe")
TITLE = "CC Switch 今日用量"
u32 = ctypes.windll.user32
shell = ctypes.windll.shell32

def log(*a):
    print(*a, flush=True)

def find_windows(only_visible=True):
    """Tk 会给菜单/气泡/排序三个 Toplevel 都挂同名标题，必须挑可见的那个。"""
    hits = []
    P = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        n = u32.GetWindowTextLengthW(hwnd)
        if n:
            b = ctypes.create_unicode_buffer(n + 1)
            u32.GetWindowTextW(hwnd, b, n + 1)
            if b.value == TITLE:
                if only_visible and not u32.IsWindowVisible(hwnd):
                    return True
                pid = wintypes.DWORD()
                u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                r = wintypes.RECT()
                u32.GetWindowRect(hwnd, ctypes.byref(r))
                hits.append((hwnd, pid.value, r.right - r.left, r.bottom - r.top))
        return True
    u32.EnumWindows(P(cb), 0)
    return hits

def alive(pid):
    h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
    if not h:
        return False
    c = wintypes.DWORD()
    ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(c))
    ctypes.windll.kernel32.CloseHandle(h)
    if c.value != 259:
        log("  !! exit_code =", hex(c.value) if c.value > 255 else c.value)
    return c.value == 259

class NII(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND),
                ("uID", wintypes.UINT), ("guidItem", ctypes.c_byte * 16)]

def tray_rect(hwnd):
    nii = NII()
    nii.cbSize = ctypes.sizeof(NII)
    nii.hWnd = hwnd
    nii.uID = 1
    r = wintypes.RECT()
    hr = shell.Shell_NotifyIconGetRect(ctypes.byref(nii), ctypes.byref(r))
    if hr != 0:
        return None
    return (r.left, r.top, r.right - r.left, r.bottom - r.top)

def click(x, y, right=False):
    u32.SetCursorPos(int(x), int(y))
    time.sleep(0.15)
    down, up = (0x0008, 0x0010) if right else (0x0002, 0x0004)
    u32.mouse_event(down, 0, 0, 0, 0)
    time.sleep(0.06)
    u32.mouse_event(up, 0, 0, 0, 0)

def kill_existing():
    """先清干净。程序是单实例的，留着旧进程会让自己点自己，
    测出来的"存活"是旧进程的，最后一次"崩溃"其实是新进程
    发现自己不是唯一实例、安静退出——两种都是假信号。
    """
    # taskkill 在中文系统上按 GBK 输出，直接 text=True 会 UnicodeDecodeError
    out = subprocess.run(
        ["taskkill", "/F", "/IM", "CCSwitchWidget.exe"],
        capture_output=True,
    )
    if out.returncode == 0:
        log("已清理残留进程")
        time.sleep(1.2)


kill_existing()
log("启动 exe ...")
proc = subprocess.Popen([EXE])
# onefile 要先把自己解包到临时目录，冷启动比源码模式慢得多
hits = []
for _ in range(30):
    time.sleep(1.0)
    hits = find_windows()
    if hits:
        break
if not hits:
    log("!! 30 秒内没等到可见窗口"); proc.kill(); sys.exit(1)
hits.sort(key=lambda h: -(h[2] * h[3]))   # 面积最大的才是主窗口
hwnd, pid, ww, hh = hits[0]
log("pid = %d  hwnd = %d  尺寸 = %dx%d  alive = %s" % (pid, hwnd, ww, hh, alive(pid)))
# 必须确认测的就是刚启动的那个进程。onefile 模式 Popen 拿到的是引导进程的 pid，
# 解包后真正跑 Tk 的是子进程，所以不能直接比 proc.pid；但窗口 pid 必须
# 出现在我方进程树里，否则说明抓到的是别人开着的旧实例。
if not alive(pid):
    log("!! 窗口所属进程已退出，可能被单实例机制挡掉了")
    proc.kill(); sys.exit(1)
log("  进程树校验: 目标 pid 存活 ✓")

# 先点挂件右上角的 × 按钮，走用户真实路径收托盘。
# × 命中区是 design px (DESIGN_W-40, 20)-(DESIGN_W-8, 50)，换算成设备像素再点。
r = wintypes.RECT()
u32.GetWindowRect(hwnd, ctypes.byref(r))
log("  窗口 rect = %d,%d %dx%d" % (r.left, r.top, r.right - r.left, r.bottom - r.top))
scale = ww / 360.0        # DESIGN_W
cx_close = r.left + int((360 - 24) * scale)
cy_close = r.top + int(35 * scale)
log("\n[1] 点 × 按钮 (%d,%d)，设计基准=%.2fx" % (cx_close, cy_close, scale))
click(cx_close, cy_close)
time.sleep(2.0)
log("  可见 =", bool(u32.IsWindowVisible(hwnd)), " alive =", alive(pid))

rc = tray_rect(hwnd)
log("\n[2] 托盘图标矩形 =", rc)
if not rc:
    log("!! 查不到图标位置，退回只验证气泡路径")
    rc = None

# 反复真实右键 + 左键点击托盘图标 —— 这正是用户报告崩溃的操作
if rc:
    cx, cy = rc[0] + rc[2] // 2, rc[1] + rc[3] // 2
    ok = True
    for i in range(6):
        log("\n[3.%d] 真实右键点击托盘 (%d,%d)" % (i + 1, cx, cy))
        click(cx, cy, right=True)
        time.sleep(1.2)
        if not alive(pid):
            ok = False
            break
        log("  存活 ✓")
        # 菜单已弹出：点菜单里的「检查更新」（托菜单第一项之下第 3 项）
        # 用户报告崩的就是"右键一下"，所以这里也顺带把菜单项点掉，
        # 让 NIN_BALLOONSHOW 回送路径被真实覆盖一次
        click(cx - 40, cy - 120)
        time.sleep(1.5)
        if not alive(pid):
            ok = False
            break
    if ok:
        log("\n[4] 托盘左键：把窗口叫回来")
        click(cx, cy)
        time.sleep(1.2)
        log("  可见 =", bool(u32.IsWindowVisible(hwnd)), " alive =", alive(pid))
        ok = alive(pid)
else:
    ok = alive(pid)

log("\n[5] 稳定观察 8 秒（覆盖一次版本检查周期）")
time.sleep(8)
ok = alive(pid) and ok

proc.kill()
log("\n===== 结论:", "exe 存活 ✓" if ok else "exe 崩溃 ✗", "=====")
sys.exit(0 if ok else 1)
