"""托盘链路的极限压测：真实鼠标点托盘 x 反复弹气泡 x 下载进度 x 版本检查叠加。

目标是把「WndProc 里碰 Tk」这类隐患一次性压出来：
托盘消息、气泡回送、后台线程进度、Tk 主循环四者互相穿插。

v0.2.4 的崩溃就是在这类交叉条件下才现形：单独点托盘不崩，
单独弹气泡不崩，但 WndProc 里只要调一次 root.after 就必死。

跑法：python tools/stress_tray.py
"""
import ctypes
import faulthandler
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "dist" / "stress_tray.log"
LOG.parent.mkdir(parents=True, exist_ok=True)
T0 = time.monotonic()


def log(*a):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write("%7.3f " % (time.monotonic() - T0) + " ".join(str(x) for x in a) + "\n")


LOG.write_text("", encoding="utf-8")
f = open(LOG.with_name("stress_tray_stderr.log"), "w", encoding="utf-8", buffering=1)
faulthandler.enable(file=f, all_threads=True)

sys.path.insert(0, str(ROOT))
import ccsw.widget as W  # noqa: E402
from ccsw.winapi import TRAY_CALLBACK, WM_RBUTTONUP, WM_LBUTTONUP  # noqa: E402

w = W.UsageWidget()
u32 = ctypes.windll.user32
u32.SetCursorPos(10, 10)
u32.SetCursorPos.restype = wintypes.BOOL
u32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]

def fake_click(code):
    """把光标挪到托盘图标上再发消息，模拟真实点击（hover 轮询也会跟着动）。"""
    r = w.tray.icon_rect()
    if r:
        u32.SetCursorPos(r[0] + r[2] // 2, r[1] + r[3] // 2)
    u32.SendMessageW(w.tray.nid.hWnd, TRAY_CALLBACK, 1, code)

def s_loop(n=[0]):
    n[0] += 1
    if n[0] > 24:
        log("压测轮次结束")
        return
    i = n[0]
    if i % 4 == 1:
        w.minimize_to_tray()
        log("[%d] 收托盘" % i)
    elif i % 4 == 2:
        fake_click(WM_RBUTTONUP); log("[%d] 托盘右键" % i)
    elif i % 4 == 3:
        w.notify_tray("已是最新版本", "当前 v0.2.4，没有可更新内容。"); log("[%d] 气泡" % i)
    else:
        fake_click(WM_LBUTTONUP); log("[%d] 托盘左键" % i)
    w.root.after(260, s_loop)

def s_upd():
    log("发起版本检查")
    w.upd.check_async(manual=True)

def s_dl():
    # 假装在下载：从后台线程狂刷进度（走 post_ui，是最容易踩错的那条路）
    log("模拟下载进度 60 次")
    def work():
        for i in range(60):
            w.upd_progress = i / 60
            w.post_ui(w.draw)
            time.sleep(0.03)
        log("下载进度线程结束")
    threading.Thread(target=work, name="fake-dl", daemon=True).start()

def s_end():
    log("存活，收尾")
    w.quit_app()

w.root.after(1200, s_upd)
w.root.after(1400, s_loop)
w.root.after(2200, s_dl)
w.root.after(11000, s_end)
w.root.after(20000, w.quit_app)
w.run()
log(">>> 正常退出")
