#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v0.2.7 打包方式与残留清理的断言。

覆盖两件在真机上踩过的事：

  1. spec 必须是目录式（onedir）。单文件每次启动自解压 994 个文件到 %TEMP%，
     期间 python3XX.dll 边写边可见、依赖的 ucrtbase.dll 更晚落盘，
     于是 LoadLibrary 返回 126 —— 就是用户截图里那句
     「Failed to load Python DLL ... 找不到指定的模块」。

  2. 清理 _MEI* 残留必须只认本程序。%TEMP% 里同名格式的目录属于所有
     PyInstaller 程序，错删就是数据破坏。

跑法：D:/software/Python/python.exe tests/test_packaging.py
"""

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ccsw.paths import sweep_mei_leftovers  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        FAILS.append(name)
        print(f"  FAIL {name} {detail}")


# ---------- 1. spec 必须是目录式 ----------
print("[1] 打包配置是 onedir")
spec = (ROOT / "ccswitch-widget.spec").read_text(encoding="utf-8")

check("有 COLLECT（目录式标志）", "COLLECT(" in spec)
check("exe 设了 exclude_binaries=True", "exclude_binaries=True" in spec)
# 少写 COLLECT 或 exclude_binaries，PyInstaller 会退回单文件，
# 体积悄悄涨回十几 MB 且重新引入自解压失败
check("没有 runtime_tmpdir（单文件专用参数）", "runtime_tmpdir" not in spec)
check("spec 里写明了为什么不用 onefile", "LoadLibrary" in spec)

# ---------- 2. 安装器必须递归拷目录 ----------
print("[2] 安装器递归分发 _internal")
iss = (ROOT / "installer" / "setup.iss").read_text(encoding="utf-8")

check("[Files] 指向 onedir 产物目录", r"dist\CCSwitchWidget\*" in iss)
check("[Files] 带 recursesubdirs", "recursesubdirs" in iss)
check("[Files] 带 createallsubdirs", "createallsubdirs" in iss)
# 装完只有 exe 没有 _internal，双击会弹一个只有 "Error" 的框
check("不再直接拷单个 exe", r"dist\{#AppShortName}.exe" not in iss)


# ---------- 3. 残留清理只认本程序 ----------
print("[3] sweep_mei_leftovers 精准识别")


def build_tree(base, dirs):
    """在 base 下造目录。dirs: {名字: 模板内容或 None}"""
    for name, content in dirs.items():
        d = base / name
        d.mkdir(parents=True)
        if content is not None:
            (d / "config.example.json").write_bytes(content)
        (d / "python312.dll").write_bytes(b"x" * 1024)


def write_template(base, content):
    """把指纹模板落到 base 下，返回路径。"""
    p = base / "_template.json"
    p.write_bytes(content)
    return p


with tempfile.TemporaryDirectory() as td:
    tmp = Path(td)
    mine = b'{"db_path": null, "refresh_seconds": 5}'
    theirs = b'{"i am": "another pyinstaller app"}'

    build_tree(tmp, {
        "_MEIaaaaaaaaa": mine,      # 本程序的
        "_MEIbbbbbbbbb": mine,      # 本程序的
        "_MEIccccccccc": theirs,    # 别家的
        "_MEIddddddddd": None,      # 无指纹（残缺），碰不得
    })
    # 同级的非目录不该被当候选
    (tmp / "_MEInot_a_dir").write_bytes(b"keep me")

    removed, freed = sweep_mei_leftovers(root=tmp, template=write_template(tmp, mine))

    check("删掉 2 个本程序目录", removed == 2, f"got {removed}")
    check("释放字节数 > 0", freed > 0, f"got {freed}")
    check("本程序目录已消失", not (tmp / "_MEIaaaaaaaaa").exists()
          and not (tmp / "_MEIbbbbbbbbb").exists())
    check("别家目录完好", (tmp / "_MEIccccccccc").exists())
    check("无指纹目录完好", (tmp / "_MEIddddddddd").exists())
    check("同名普通文件完好", (tmp / "_MEInot_a_dir").exists())


# ---------- 4. 拿不到模板时宁可不删 ----------
print("[4] 模板不可读时放弃清理")
with tempfile.TemporaryDirectory() as td:
    tmp = Path(td)
    build_tree(tmp, {"_MEIaaaaaaaaa": b"whatever"})
    missing = tmp / "no-such-template.json"
    removed, freed = sweep_mei_leftovers(root=tmp, template=missing)
    check("不删任何东西", removed == 0 and freed == 0, f"{removed},{freed}")
    check("目录还在", (tmp / "_MEIaaaaaaaaa").exists())


# ---------- 5. 根目录不存在不抛异常 ----------
print("[5] 边界容错")
try:
    r = sweep_mei_leftovers(root=Path("Z:/definitely/not/here"),
                            template=ROOT / "config.example.json")
    ok = (r == (0, 0))
except Exception as exc:
    ok = False
    r = exc
check("不存在的根目录返回 (0,0)", ok, str(r))


print()
if FAILS:
    print(f"FAILED {len(FAILS)}: {FAILS}")
    sys.exit(1)
print("ALL PASS")
