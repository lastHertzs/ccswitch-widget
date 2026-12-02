# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：单文件 exe，无控制台窗口。

tray.ico 不打包：它由 winapi.make_tray_icon() 用纯 struct 现场生成，
写进用户数据目录。所以 PyInstaller 只需要带 config.example.json 一个数据文件。

构建：pyinstaller --clean --noconfirm ccswitch-widget.spec
产物：dist/CCSwitchWidget.exe
"""

import sys
from pathlib import Path

ROOT = Path(SPECPATH).resolve()

a = Analysis(
    [str(ROOT / "usage_widget.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[
        # 模板必须随包走，首次启动要照着它生成 config.json
        (str(ROOT / "config.example.json"), "."),
    ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # 项目零第三方依赖，排除掉常见大包能显著减小体积。
    # 注意：email / http 不能排——urllib.request 内部依赖 email.parser，
    # 排掉会在运行时报 ModuleNotFoundError，而 console=False 会把这段
    # traceback 完全吞掉，表现为「双击没反应」。
    excludes=[
        "numpy", "pandas", "matplotlib", "scipy", "PIL", "PyQt5", "PyQt6",
        "PySide2", "PySide6", "setuptools", "pip", "wheel", "pkg_resources",
        "xmlrpc", "unittest", "distutils", "lib2to3",
        "test", "venv", "ensurepip",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="CCSwitchWidget",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,          # UPX 压缩极易触发杀毒误报，宁可不省那几 MB
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,      # 无控制台：GUI 程序
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,          # 图标在 exe 属性里可有可无，托盘图标是代码画的
)
