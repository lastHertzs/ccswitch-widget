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


def sweep_mei_leftovers(root=None, template=None):
    """清掉本程序在 %TEMP% 里留下的 _MEI* 解包残留，返回 (删掉个数, 释放字节数)。

    背景：v0.2.6 及更早用 PyInstaller 单文件打包，每次启动都要把 994 个文件
    解压到 %TEMP%\\_MEIxxxxx。正常退出时 bootloader 会自己删掉，但被强杀、
    崩溃、或解压中途失败时就会留下一个目录。实测这台开发机上攒了 85 个本程序
    的残留，合计 2.3 GB —— 用户的机器只会更多，而且他们完全不知道。

    v0.2.7 换成目录式打包后不再产生新的残留，这个函数只为清理历史遗留。

    **必须精准识别**：%TEMP% 里同名格式的目录属于所有 PyInstaller 程序
    （实测同机还有 16 个别家的）。删除他人目录是彻头彻尾的数据破坏，
    所以判据是「目录里有 config.example.json，且内容与本程序模板逐字节相同」
    —— 这个文件只有本程序会放，指纹唯一。宁可漏删，不可错删。

    任何 OSError 都吞掉：清理是尽力而为，删不掉（文件被占用）不该影响启动。
    """
    import shutil

    if root is None:
        root = Path(os.environ.get("TEMP") or os.environ.get("TMP") or ".")
    if template is None:
        template = resource_dir() / "config.example.json"
    try:
        want = template.read_bytes()
    except OSError:
        return (0, 0)      # 拿不到指纹就不敢删，直接放弃

    removed = freed = 0
    try:
        candidates = list(Path(root).glob("_MEI*"))
    except OSError:
        return (0, 0)

    for d in candidates:
        try:
            if not d.is_dir():
                continue
            probe = d / "config.example.json"
            # 只认内容一致的：残缺目录里往往没有这个文件，也就删不到，
            # 但它们通常是几 MB 的小目录，留着无害
            if not probe.is_file() or probe.read_bytes() != want:
                continue
            size = sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
            shutil.rmtree(d)
            removed += 1
            freed += size
        except OSError:
            continue       # 单个目录失败不影响其余
    return (removed, freed)

