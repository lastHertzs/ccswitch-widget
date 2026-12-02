#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CC Switch 桌面用量挂件：展示当日成本、Token 消耗、命中率与模型明细。

UI 采用「设计稿像素(design px) + 缩放层」体系：
所有绘制坐标/字号/线宽都基于 DESIGN 基准稿，由 ScaledCanvas 统一映射到设备像素，
因此同一套代码在 1920x1080 / 2560x1440 / 任意 DPI 缩放下都保持一致的物理尺寸与排版。

模块划分：
  ccsw/theme.py       设计令牌、字体、主题色、布局常量
  ccsw/config.py      配置读写
  ccsw/fmt.py         数字格式化 + 动画插值
  ccsw/datasource.py  SQLite 只读查询与聚合
  ccsw/draw.py        画布原语（圆角矩形/混色/图标）
  ccsw/winapi.py      Windows 平台层（DPI/缩放画布/多屏/托盘）
  ccsw/ui_menu.py     右键菜单 Mixin
  ccsw/ui_popup.py    托盘悬浮小窗 Mixin
  ccsw/ui_sort.py     排序下拉 Mixin
  ccsw/widget.py      主类 UsageWidget
"""

import sys

from ccsw.winapi import enable_dpi_awareness
from ccsw.widget import UsageWidget


def main():
    enable_dpi_awareness()   # 必须在 Tk() 之前
    UsageWidget().run()


if __name__ == "__main__":
    sys.exit(main())
