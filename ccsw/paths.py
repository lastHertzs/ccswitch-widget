#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""路径解析：区分「只读资源」与「用户数据」，兼容源码运行和 PyInstaller 冻结。

两套路径，不能混：

  只读资源（config.example.json / tray.ico）
    源码运行 → 仓库根目录
    冻结运行 → sys._MEIPASS（onefile 是临时解压目录，每次启动都变）

  用户数据（config.json / tray.ico 生成物）
    永远在 %APPDATA%\\ccswitch-widget，与安装位置无关
    装在 Program Files 时程序目录不可写，写那儿必然失败

这也解释了为什么不能把 config.json 放在 exe 旁边：升级安装会覆盖整个
安装目录，用户配置会跟着丢。
"""

import os
import sys
from pathlib import Path

APP_NAME = "ccswitch-widget"


def is_frozen():
    """是否运行在 PyInstaller 打包的 exe 里。"""
    return bool(getattr(sys, "frozen", False))


def resource_dir():
    """只读资源所在目录。"""
    if is_frozen():
        # onefile 模式解压到临时目录；onedir 模式是 exe 旁边的 _internal
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def data_dir():
    """用户数据目录，始终可写。"""
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return Path(base) / APP_NAME


def ensure_data_dir():
    """确保数据目录存在，返回其路径。"""
    d = data_dir()
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return d
