#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""清掉旧版单文件打包在 %TEMP% 里留下的 _MEI* 残留。

背景：v0.2.6 及更早是 PyInstaller onefile，每次启动把 994 个文件解压到
%TEMP%\\_MEIxxxxx，正常退出会自删，但被强杀/崩溃/解压失败时就会留下。
实测一台开发机攒了 85 个本程序的残留，合计 2.3 GB。

v0.2.7 改成目录式后不再产生新的，程序每次启动也会在后台顺手清一次。
这个脚本是给「不想开程序，只想回收磁盘」或「想先看看有多少」的场景用的。

用法：
    python tools/repair_mei_leftovers.py          # 只统计，不删
    python tools/repair_mei_leftovers.py --apply  # 真的删

安全边界：只删「目录里有 config.example.json 且内容与本程序模板逐字节相同」的目录。
%TEMP% 里同名的 _MEI* 属于所有 PyInstaller 程序，错删就是数据破坏。
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ccsw.paths import resource_dir, sweep_mei_leftovers  # noqa: E402


def survey():
    """列出候选，按归属分类，不做任何修改。"""
    import os
    root = Path(os.environ.get("TEMP") or os.environ.get("TMP") or ".")
    template = resource_dir() / "config.example.json"
    try:
        want = template.read_bytes()
    except OSError:
        print(f"读不到模板 {template}，无法判定归属")
        return

    mine, theirs, empty, partial = [], [], [], []
    for d in sorted(root.glob("_MEI*")):
        if not d.is_dir():
            continue
        probe = d / "config.example.json"
        n = sum(1 for f in d.rglob("*") if f.is_file())
        try:
            if probe.is_file():
                (mine if probe.read_bytes() == want else theirs).append((d, n))
            elif n == 0:
                empty.append((d, n))
            else:
                partial.append((d, n))
        except OSError:
            continue

    def total(rows):
        s = 0
        for d, _ in rows:
            try:
                s += sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
            except OSError:
                pass
        return s

    print(f"扫描 {root}")
    print(f"  本程序残留 : {len(mine):3d} 个  {total(mine)/1024/1024:8.1f} MB   <- 可安全删除")
    print(f"  其他程序   : {len(theirs):3d} 个  {total(theirs)/1024/1024:8.1f} MB   <- 不动")
    print(f"  空目录     : {len(empty):3d} 个  {total(empty)/1024/1024:8.1f} MB   <- 不动")
    print(f"  无指纹残缺 : {len(partial):3d} 个  {total(partial)/1024/1024:8.1f} MB   <- 不动")
    if not mine:
        print("\n没有可清理的残留。")
    else:
        print("\n可清理样本（前 5 个）:")
        for d, n in mine[:5]:
            print(f"  {d.name}  {n} 个文件")


def main():
    apply = "--apply" in sys.argv
    if not apply:
        survey()
        print("\n这是只读模式。确认要删就加 --apply。")
        return 0

    removed, freed = sweep_mei_leftovers()
    print(f"删除 {removed} 个目录，释放 {freed/1024/1024:.1f} MB")
    if removed == 0:
        print("没有可清理的残留。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
