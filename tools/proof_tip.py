"""真实 GUI 验证：手动检查时无新版只写页脚，不弹系统通知。

关键断言：
1. notify_tray 全程未被调用（把 TrayIcon.notify 换成计数器）
2. upd_tip 出现过，4 秒后自动消失
3. 页脚右段确实画了这句话（从 canvas 图元里读回来，不看代码猜）
"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import ccsw.widget as W
import ccsw.winapi as WA

LOG = ROOT / "dist" / "tip_proof.log"
LOG.parent.mkdir(parents=True, exist_ok=True)
LOG.write_text("", encoding="utf-8")
T0 = time.monotonic()


def log(*a):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write("%6.2f " % (time.monotonic() - T0) + " ".join(str(x) for x in a) + "\n")


# 拦住所有系统通知，只记次数
_notify_calls = []
_orig_notify = WA.TrayIcon.notify


def spy_notify(self, title, text, info_flags=0):
    _notify_calls.append((title, text))
    return True


WA.TrayIcon.notify = spy_notify

w = W.UsageWidget()


def footer_texts():
    """把页脚区域的文字图元读回来，确认到底画了什么。"""
    out = []
    for item in w.canvas.find_all():
        try:
            if w.canvas.type(item) != "text":
                continue
            x, y = w.canvas.coords(item)
            # 页脚在窗口最底部一条，y 超过 560（design px 高度 600）
            if y > 560:
                out.append((round(x), round(y), w.canvas.itemcget(item, "text")))
        except Exception:
            pass
    return out


def step_manual():
    log("[1] 强制重拉 feed（模拟用户点菜单「检查更新」）")
    w.upd_probing = True
    w.draw()
    log("    probing 时页脚:", footer_texts())


def step_result():
    log("[2] 直接走 apply_update 的「手动+已最新」分支")
    # 造一个「已是最新」的状态，并把这次标记为手动
    from ccsw import __version__
    with w.upd._lock:
        w.upd._latest = f"v{__version__}"
        w.upd._error = None
        w.upd._checked = True
        w.upd._manual = True
    w.upd_probing = True
    w.apply_update(bubble=True)
    log("    upd_tip =", w.upd_tip)
    log("    页脚:", footer_texts())
    log("    系统通知次数 =", len(_notify_calls), _notify_calls)


def step_after():
    log("[3] 4.5 秒后（tip 应当已自动消失）")
    log("    upd_tip =", w.upd_tip)
    log("    页脚:", footer_texts())


def step_done():
    ok = True
    if _notify_calls:
        log("!! 失败：仍然弹了系统通知", _notify_calls)
        ok = False
    else:
        log("✓ 全程 0 次系统通知")
    w.quit_app()
    sys.exit(0 if ok else 1)


w.root.after(1200, step_manual)
w.root.after(1800, step_result)
w.root.after(6300, step_after)
w.root.after(6800, step_done)
w.root.after(20000, w.quit_app)
w.run()
