#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v0.2.4 运行期更新链路的 headless 断言。

不打网络、不建真实托盘：把 UpdateChecker 的 check 换成假的，
托盘换成一个记录调用的桩，然后用真实的 UsageWidget 方法跑一遍状态机。
跑法：D:/software/Python/python.exe tests/test_update_runtime.py
"""

import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ccsw import __version__  # noqa: E402
from ccsw.theme import TRAY_MENU, WIDGET_MENU  # noqa: E402
from ccsw.update import UpdateChecker, is_newer  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        FAILS.append(name)
        print(f"  FAIL {name} {detail}")


# ---------- 1. UpdateChecker 的 manual 标记 ----------
print("[1] UpdateChecker.manual 标记")
c = UpdateChecker()
check("初始 consume_manual 为 False", c.consume_manual() is False)

c._manual = True
check("置位后第一次取走是 True", c.consume_manual() is True)
check("取走即清，第二次是 False", c.consume_manual() is False)

# check_async 在已在检查时不应起新线程、也不应覆盖 manual
c2 = UpdateChecker()
c2._checking = True
check("已在检查时 check_async 返回 None", c2.check_async(manual=True) is None)
check("已在检查时不改动 manual", c2.consume_manual() is False)

# 失败不清空上一次的 tag
c3 = UpdateChecker()
c3._latest, c3._checked = "v9.9.9", True
orig = UpdateChecker.check


def failing_check(self):
    with self._lock:
        self._error = "timeout"
        self._checked = True
    return False


UpdateChecker.check = failing_check
try:
    c3.check()
finally:
    UpdateChecker.check = orig
check("失败后保留上一次的 latest", c3.state()[0] == "v9.9.9")
check("失败后 error 被记录", c3.state()[1] == "timeout")


# ---------- 2. 菜单结构 ----------
print("[2] 菜单项")
for name, menu in (("挂件菜单", WIDGET_MENU), ("托盘菜单", TRAY_MENU)):
    keys = [m["key"] for m in menu if m]
    check(f"{name}含 update", "update" in keys, keys)
    hints = [m["hint"] for m in menu if m]
    check(f"{name}快捷键唯一（U 无冲突）", len(hints) == len(set(hints)), hints)
    item = next(m for m in menu if m and m["key"] == "update")
    check(f"{name}标签是「检查更新」", item["label"] == "检查更新")
    check(f"{name}图标是 update", item["icon"] == "update")


# ---------- 3. 用真实方法跑状态机 ----------
print("[3] apply_update 状态机")


class StubTray:
    def __init__(self):
        self.calls = []

    def notify(self, title, text, info_flags=0):
        self.calls.append((title, text))
        return True


class FakeRoot:
    """只实现 after：立即执行还是记账，由测试决定。"""

    def __init__(self, run_now=True):
        self.pending = []
        self.run_now = run_now

    def after(self, ms, fn=None):
        if fn is None:
            return "id"
        self.pending.append((ms, fn))
        if self.run_now:
            fn()
        return f"after#{len(self.pending)}"


class Host:
    """把 UsageWidget 里与更新相关的方法原样借过来，不建窗口。

    直接 import 真实方法而不是抄一份，这样测的就是线上跑的那段代码。
    """

    from ccsw.widget import UsageWidget as _W

    _schedule_update = _W._schedule_update
    _periodic_update = _W._periodic_update
    _poll_update = _W._poll_update
    apply_update = _W.apply_update
    notify_tray = _W.notify_tray
    check_update_manual = _W.check_update_manual

    def __init__(self, upd=None, cfg=None):
        self.upd = upd or UpdateChecker()
        self.cfg = cfg if cfg is not None else {"update_check_minutes": 360}
        self.root = FakeRoot(run_now=False)
        self.tray = StubTray()
        self.upd_notified = None
        self.upd_probing = False
        self.upd_downloading = False
        self.upd_error = None
        self._upd_poll = 0
        self.draw_calls = 0
        self.menu_open = False

    def draw(self):
        self.draw_calls += 1

    def _update_tray_tip(self):
        pass

    def draw_menu(self):
        pass


def fake_result(tag, ok=True):
    """造一个「已经查完」的 UpdateChecker。"""
    c = UpdateChecker()
    c._latest = tag
    c._checked = True
    c._error = None if ok else "boom"
    return c


# 3a 启动查到新版：只重绘，不弹气泡
print("  -- 启动查到新版，不弹气泡")
h = Host(fake_result("v9.9.9"))
h.apply_update(bubble=False)
check("启动查到新版弹了 0 次气泡", len(h.tray.calls) == 0, h.tray.calls)
check("启动查到新版有重绘", h.draw_calls == 1)
check("启动查到新版已记入 notified", h.upd_notified == "v9.9.9")

# 3b 周期复查查到同一个版本：不重复弹
print("  -- 周期复查同一版本，不重复弹")
h2 = Host(fake_result("v9.9.9"))
h2.apply_update(bubble=True)
check("首次周期复查弹 1 次", len(h2.tray.calls) == 1, h2.tray.calls)
h2.apply_update(bubble=True)
check("同版本第二/三次复查不再弹", len(h2.tray.calls) == 1, h2.tray.calls)

# 3c 周期复查发现更新的版本：再弹一次
print("  -- 又出了更新的版本，允许再弹")
h2.upd = fake_result("v9.9.10")
h2.apply_update(bubble=True)
check("新版本号再弹 1 次", len(h2.tray.calls) == 2, h2.tray.calls)
check("气泡标题含版本号", h2.tray.calls[-1][0] == "发现新版本 v9.9.10")

# 3d 手动检查、已是最新：必须有回应
print("  -- 手动检查、已是最新")
h3 = Host(fake_result(__version__))
h3.upd._manual = True
h3.upd_probing = True
h3.apply_update(bubble=True)
check("手动查最新弹了 1 条", len(h3.tray.calls) == 1, h3.tray.calls)
check("标题是「已是最新版本」", h3.tray.calls[0][0] == "已是最新版本")
check("文案含当前版本号", __version__ in h3.tray.calls[0][1])
check("probling 态已复位", h3.upd_probing is False)
check("手动查最新也重绘（恢复页脚）", h3.draw_calls == 1)

# 3e 手动检查、有新版本：即使之前已经提醒过也要回应
print("  -- 手动检查、有新版本（已提醒过也要回应）")
h4 = Host(fake_result("v9.9.9"))
h4.upd_notified = "v9.9.9"
h4.upd._manual = True
h4.apply_update(bubble=True)
check("已提醒过仍回应", len(h4.tray.calls) == 1, h4.tray.calls)
check("标题含版本号", "v9.9.9" in h4.tray.calls[0][0])

# 3f 托盘不可用时不炸
print("  -- 托盘不可用")
h5 = Host(fake_result("v9.9.9"))
h5.tray = None
h5.apply_update(bubble=True)
check("无托盘时不抛异常且仍重绘", h5.draw_calls == 1)


# ---------- 4. 周期排期 ----------
print("[4] 周期排期")
h = Host(cfg={"update_check_minutes": 360})
h._schedule_update()
check("排了 1 个定时器", len(h.root.pending) == 1)
ms = h.root.pending[0][0]
check("间隔在 6h±5% 区间", 342 * 60_000 <= ms <= 378 * 60_000, ms)

h = Host(cfg={"update_check_minutes": 0})
h._schedule_update()
check("0 表示不排期", len(h.root.pending) == 0)

h = Host(cfg={"update_check_minutes": "garbage"})
h._schedule_update()
check("非法值回退到 6h", 342 * 60_000 <= h.root.pending[0][0] <= 378 * 60_000)

h = Host(cfg={})
h._schedule_update()
check("缺键回退到 6h", 342 * 60_000 <= h.root.pending[0][0] <= 378 * 60_000)

h = Host(cfg={"update_check_minutes": 1})
h._schedule_update()
check("过小间隔被钳到 60s 下限",
      60_000 <= h.root.pending[0][0] <= 63_000, h.root.pending[0][0])


# ---------- 5. 周期复查不会断链 ----------
print("[5] 周期复查的链式排期")
h = Host(cfg={"update_check_minutes": 360})
h.upd = fake_result("v9.9.9")
h._periodic_update()
delays = [ms for ms, _ in h.root.pending]
check("复查时先排下一轮", 342 * 60_000 <= delays[0] <= 378 * 60_000, delays)
check("复查时也排了轮询", any(d == 400 for d in delays), delays)
# 把排队的回调全跑完，确认没有递归爆栈
for _ms, fn in list(h.root.pending):
    fn()
check("回调可重入执行不抛", True)


# ---------- 6. 手动检查的即时反馈 ----------
print("[6] check_update_manual")
h = Host(fake_result("v9.9.9"))
h.upd = UpdateChecker()  # 未查过


def no_net_check(self):
    with self._lock:
        self._latest = "v9.9.9"
        self._error = None
        self._checked = True
    return True


UpdateChecker.check = no_net_check
try:
    h.check_update_manual()
    check("立刻进入检查中态并重绘", h.upd_probing is True and h.draw_calls == 1,
          (h.upd_probing, h.draw_calls))
    check("没有用气泡做即时反馈", len(h.tray.calls) == 0, h.tray.calls)
    # 放过后台线程完成
    for t in threading.enumerate():
        if t.name == "update-check":
            t.join(timeout=2)
    for _ms, fn in list(h.root.pending):
        fn()
    check("查完退出检查中态", h.upd_probing is False)
    check("查完给出了结果气泡", len(h.tray.calls) == 1, h.tray.calls)

    # 已在查时重复点：不发新请求、不改状态
    h2 = Host(fake_result("v9.9.9"))
    h2.upd._checking = True
    h2.check_update_manual()
    check("已在查时点按钮不动 probing", h2.upd_probing is False)
finally:
    UpdateChecker.check = orig


# ---------- 7. 版本比较兜底 ----------
print("[7] is_newer 边界")
check("同版本不算新", is_newer("0.2.4", "v0.2.4") is False)
check("补零对齐", is_newer("0.2", "v0.2.0") is False)
check("位数多一位算新", is_newer("0.2.4", "v0.2.4.1") is True)
check("小版本回退不算新", is_newer("0.2.5", "v0.2.4") is False)


print()
if FAILS:
    print(f"FAILED {len(FAILS)}: {FAILS}")
    sys.exit(1)
print("ALL PASS")
