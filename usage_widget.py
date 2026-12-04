#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CC Switch 桌面用量挂件：展示当日成本、Token 消耗、命中率与模型明细。

UI 采用「设计稿像素(design px) + 缩放层」体系：
所有绘制坐标/字号/线宽都基于 DESIGN 基准稿，由 ScaledCanvas 统一映射到设备像素，
因此同一套代码在 1920x1080 / 2560x1440 / 任意 DPI 缩放下都保持一致的物理尺寸与排版。

模块划分：
  ccsw/paths.py       路径解析（资源目录 / 用户数据目录，兼容冻结）
  ccsw/theme.py       设计令牌、字体、主题色、布局常量
  ccsw/config.py      配置读写
  ccsw/fmt.py         数字格式化 + 动画插值
  ccsw/datasource.py  SQLite 只读查询与聚合
  ccsw/draw.py        画布原语（圆角矩形/混色/图标）
  ccsw/winapi.py      Windows 平台层（DPI/缩放画布/多屏/托盘）
  ccsw/fx.py          汇率拉取与缓存
  ccsw/update.py      版本检查与安装包下载
  ccsw/ui_menu.py     右键菜单 Mixin
  ccsw/ui_popup.py    托盘悬浮小窗 Mixin
  ccsw/ui_sort.py     排序下拉 Mixin
  ccsw/widget.py      主类 UsageWidget
"""

import faulthandler
import sys
import threading
import traceback


def _log_crash():
    """打包成 exe 后 console=False，启动期异常不会显示给用户。

    不落日志的话，用户看到的就是「双击没反应」，无从排查。
    这里把 traceback 追加到用户数据目录的 crash.log。
    """
    try:
        from ccsw.paths import ensure_data_dir
        with open(ensure_data_dir() / "crash.log", "a", encoding="utf-8") as f:
            f.write("\n===== 启动失败 =====\n")
            traceback.print_exc(file=f)
    except Exception:
        pass


def _enable_hard_crash_log():
    """给「进程级硬崩溃」留证据，返回需要一直持有引用的文件对象。

    为什么需要这个：Python 的 try/except 只能接住 Python 异常。
    崩溃如果发生在 C 运行时层面（例如 0xc0000409 / FAST_FAIL_*），
    进程是被 CRT 直接 __fastfail 掉的，栈 unwind 都不会走，
    所有 except 分支和 atexit 都不会执行——用户看到的就是「突然消失」，
    而 crash.log 里空空如也。我们刚刚就吃过这个亏：
    托盘右键崩溃在两分钟内发生了两次，却一份栈都没拿到。

    faulthandler 是解释器级别的信号/异常处理器，在这类情况下仍能把
    Python 侧的栈写进文件，是唯一能指望的手段。它必须拿到一个
    真实、长期打开的文件句柄（不能是会被 GC 的临时对象）。
    """
    try:
        from ccsw.paths import ensure_data_dir
        path = ensure_data_dir() / "crash.log"
        # 超过 256KB 就轮转一次，避免常驻程序反复崩溃把日志撑爆
        try:
            if path.exists() and path.stat().st_size > 256 * 1024:
                path.replace(path.with_suffix(".log.1"))
        except OSError:
            pass
        f = open(path, "a", encoding="utf-8", buffering=1)
        f.write("\n===== 进程启动 %s =====\n" % __import__("datetime").datetime.now())
        faulthandler.enable(file=f, all_threads=True)
        return f
    except Exception:
        # 日志能力失效不该阻止程序启动
        return None


def _sweep_leftovers_async():
    """后台清掉旧版单文件打包留下的 _MEI* 残留。

    放后台线程：85 个目录、2.3 GB 的删除要好几秒，压在主线程上会直接
    拖慢启动——而这段清理对本次运行毫无必要，纯属给用户回收磁盘。

    daemon=True：清理中途用户关掉程序，线程跟着走，不会吊住进程。
    函数内部已经把 OSError 全吞了，这里再包一层只是防御性地兜底。
    """
    def work():
        try:
            from ccsw.paths import sweep_mei_leftovers
            sweep_mei_leftovers()
        except Exception:
            pass

    try:
        threading.Thread(target=work, name="mei-sweep", daemon=True).start()
    except Exception:
        pass


def main():
    try:
        from ccsw.winapi import (
            activate_existing_window, acquire_single_instance, enable_dpi_awareness,
        )
        # 单实例：双击两次不该叠出两个挂件，第二份也会读同一份 config.json，
        # 保存时互相覆盖窗口坐标。已有实例就把它的窗口拉到前面，然后自己退出。
        if not acquire_single_instance():
            activate_existing_window()
            return 0

        # 放在单实例判定之后：第二个实例不该去碰日志文件
        _crash_log = _enable_hard_crash_log()   # noqa: F841  必须持有到进程结束

        # 同理放在单实例之后：只有真正要跑的那份才去删垃圾
        _sweep_leftovers_async()

        from ccsw.widget import UsageWidget
        enable_dpi_awareness()   # 必须在 Tk() 之前
        UsageWidget().run()
        return 0
    except Exception:
        _log_crash()
        raise


if __name__ == "__main__":
    sys.exit(main())
