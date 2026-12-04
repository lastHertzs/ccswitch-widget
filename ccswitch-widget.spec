# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：目录式（onedir），无控制台窗口。

为什么不是 onefile（v0.2.7 的关键决策）
--------------------------------------
onefile 把解释器和 994 个文件塞进单个 exe，每次启动都要先把全部内容解压到
`%TEMP%\\_MEIxxxxx`，再从那里加载 `python3XX.dll`。实测这条链路有两个硬伤：

  1. 慢。启动 5.6 秒，其中解包占 3.8 秒以上（对比目录式 0.65 秒，差 8.7 倍）。
     用户双击后近 6 秒没反应，很容易以为没启动成功，又去点第二次。

  2. 会失败，而且失败得很难看。解包期间 `python3XX.dll` 是「边写边可见」的：
     实测 3680ms 时文件已存在但只有 5,660,672 字节，3738ms 才写满 6,945,272 字节；
     而它依赖的 `ucrtbase.dll` 到 3814ms 才落盘——比 python DLL 还晚 76ms。
     中间这段窗口里任何一次 `LoadLibrary` 都返回 126，报错原文正是
     `Failed to load Python DLL ... LoadLibrary: 找不到指定的模块。`
     解包被中断（杀毒扫描、磁盘忙、进程被结束）时同理，只留下一个残缺目录。
     用户报的就是这条错误，而当时 Temp 里 108 个 `_MEI*` 残留中有 3 个是残缺的。

目录式没有自解压这一步：exe 只有 2MB，真正的库常驻安装目录的 `_internal\\`，
双击即加载，不存在「解到一半」的中间状态。代价是分发物变成目录而非单文件，
由 installer/setup.iss 递归打包整个目录解决，对用户仍然是一次安装。

两个数据文件：
  config.example.json  首次启动照着它生成 user config
  tray.ico             多尺寸应用图标（tools/make_icon.py 生成），
                       运行时拷到 %APPDATA% 供 LoadImageW 读取

构建：pyinstaller --clean --noconfirm ccswitch-widget.spec
产物：dist/CCSwitchWidget/CCSwitchWidget.exe + dist/CCSwitchWidget/_internal/
"""

from pathlib import Path

ROOT = Path(SPECPATH).resolve()

a = Analysis(
    [str(ROOT / "usage_widget.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[
        # 模板必须随包走，首次启动要照着它生成 config.json
        (str(ROOT / "config.example.json"), "."),
        # 图标也必须在包内：冻结后 resource_dir() 指向 _internal，
        # 那里没有仓库根目录，读不到项目里的 tray.ico
        (str(ROOT / "tray.ico"), "."),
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

# exclude_binaries=True 是目录式的关键：二进制不再塞进 exe，改由 COLLECT 落到
# _internal/ 下。少了这一句 PyInstaller 仍按单文件处理，体积照样十几 MB。
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CCSwitchWidget",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,          # UPX 压缩极易触发杀毒误报，宁可不省那几 MB
    console=False,      # 无控制台：GUI 程序
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    # exe 自身的图标：资源管理器、任务栏悬停、Alt+Tab 都用这一份
    icon=str(ROOT / "tray.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="CCSwitchWidget",
)
