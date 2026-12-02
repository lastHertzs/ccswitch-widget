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

import sys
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

        from ccsw.widget import UsageWidget
        enable_dpi_awareness()   # 必须在 Tk() 之前
        UsageWidget().run()
        return 0
    except Exception:
        _log_crash()
        raise


if __name__ == "__main__":
    sys.exit(main())
