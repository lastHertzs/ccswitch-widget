#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""版本检查与自动更新：读 GitHub Release 的 atom feed，判断有没有新版本；
发现新版时下载安装包并调起它，用户装完就是新版本。

为什么不用 api.github.com：匿名调用限 60 次/小时，按 IP 计。用户一多就 403，
而且报错信息对普通用户毫无意义。atom feed 是 GitHub 官方的 Release 通知流，
无认证、不计配额、结构稳定，只需要认出一个 `<entry>`。

同样只依赖标准库，和 fx.py 保持一套"宁可不更新，也不能拖垮界面"的写法。
"""

import os
import re
import subprocess
import threading
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from . import __version__

REPO = "lastHertzs/ccswitch-widget"
FEED_URL = f"https://github.com/{REPO}/releases.atom"
RELEASES_URL = f"https://github.com/{REPO}/releases"
# 资产名固定（不带版本号），这个链接永远指向最新版的安装包。
# 一旦资产名里塞了版本号，latest/download/ 这条路就断了——CI 里必须固定名字。
LATEST_SETUP = f"https://github.com/{REPO}/releases/latest/download/CCSwitchWidget-setup.exe"
TIMEOUT = 6.0
# 下载安装包单独给更长超时：15MB 在慢网下 6 秒根本下不完
DOWNLOAD_TIMEOUT = 90.0

_ATOM = "{http://www.w3.org/2005/Atom}"
_TAG_RE = re.compile(r"/releases/tag/([^/?#]+)")
_NUM_RE = re.compile(r"\d+")


def parse_version(text):
    """把 "v0.2.0" / "0.2.0" / "v1.2.3-beta.1" 拆成可比元组。

    只取数字段，后缀（-beta 之类）不参与比较——这个项目不打算做预发布通道，
    真到那天再加字段。无法解析时返回 None。
    """
    if not isinstance(text, str):
        return None
    nums = _NUM_RE.findall(text)
    if not nums:
        return None
    return tuple(int(n) for n in nums[:4])


def is_newer(current, latest):
    """latest 是否比 current 新。任一方解析失败都返回 False——宁可漏报也不误报。"""
    a, b = parse_version(current), parse_version(latest)
    if not a or not b:
        return False
    # 补齐长度，避免 (0,2) 与 (0,2,0) 被判成不同
    n = max(len(a), len(b))
    a += (0,) * (n - len(a))
    b += (0,) * (n - len(b))
    return b > a


def parse_feed(xml_text):
    """从 atom feed 里取最新一条 release 的 tag，取不到返回 None。

    优先认 `<link href=".../releases/tag/xxx">`，因为 release 标题允许随意写
    （中文、纯描述都行），而 tag 一定是版本号形态。标题只作兜底。
    """
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None
    for entry in root.findall(f"{_ATOM}entry"):
        for link in entry.findall(f"{_ATOM}link"):
            m = _TAG_RE.search(link.get("href") or "")
            if m:
                return m.group(1)
        title = (entry.findtext(f"{_ATOM}title") or "").strip()
        if parse_version(title):
            return title
    return None


class UpdateChecker:
    """进程内检查结果缓存。写在校验线程，读在 UI 线程，用锁隔离。

    可以反复 check：每次都是一次真实的网络请求，结果原地覆盖。
    挂件常驻数天，只在启动时查一次就等于永远不查——所以周期复查和
    菜单里的「检查更新」都走这里。
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._latest = None      # 远端最新 tag
        self._error = None
        self._checked = False
        self._checking = False
        # 本次检查是不是用户主动点的。完成时由 UI 线程 consume_manual() 取走，
        # 决定要不要给一句「已是最新版本」——点了没动静，比没这个按钮更伤。
        self._manual = False

    def state(self):
        """返回 (latest, error, checked)。"""
        with self._lock:
            return self._latest, self._error, self._checked

    @property
    def checking(self):
        with self._lock:
            return self._checking

    @property
    def checked(self):
        with self._lock:
            return self._checked

    def check(self):
        """阻塞查一次。返回是否成功拿到 tag。

        失败时**不清空**上一次拿到的 tag：网络抖一下不该让页脚已经开始
        显示的「新版本 v0.2.4」忽然消失。只记 error 供调用方决定要不要提示。
        """
        try:
            req = urllib.request.Request(
                FEED_URL,
                headers={"User-Agent": f"ccswitch-widget/{__version__}"},
            )
            # 周期性复查必须绕过任何中间缓存，否则 CDN 给的旧 feed
            # 会让「运行中拉更新」这个需求完全落空。
            req.add_header("Cache-Control", "no-cache")
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                body = resp.read().decode("utf-8", "replace")
            tag = parse_feed(body)
            with self._lock:
                if tag:
                    self._latest = tag
                    self._error = None
                else:
                    self._error = "feed 中没有 release 记录"
                self._checked = True
            return bool(tag)
        except Exception as exc:
            with self._lock:
                self._error = str(exc)
                self._checked = True
            return False

    def check_async(self, manual=False):
        """后台检查，不阻塞 UI。已在检查中则返回 None。

        manual=True 表示用户主动点的。此时即使已有结果也强制重拉——
        读缓存等于点了没反应，而这正是这个入口存在的意义。
        """
        with self._lock:
            if self._checking:
                return None
            self._checking = True
            self._manual = bool(manual)

        def run():
            try:
                self.check()
            finally:
                with self._lock:
                    self._checking = False

        t = threading.Thread(target=run, name="update-check", daemon=True)
        t.start()
        return t

    def consume_manual(self):
        """取走「本次是手动触发」标记，取完即清。

        UI 线程在检查结束后调一次：拿到 True 就说明该回一句结果，
        避免用户点了菜单却什么都不发生。
        """
        with self._lock:
            was = self._manual
            self._manual = False
            return was

    def mark_manual(self):
        """把已在飞行中的那次检查认领为「手动」。

        用户点菜单时恰好有一条后台请求在跑（启动检查、或 6 小时的周期
        复查到点了）。这时不该再发一个请求，也不该让用户白等——
        直接给这次在飞的请求打上手动标记，它回来时就会按手动口径回应。
        """
        with self._lock:
            self._manual = True
            return self._checking

    def newer(self):
        """当前是否落后于远端。没查过、查失败、版本一致都返回 False。"""
        latest, _err, checked = self.state()
        if not checked or not latest:
            return False
        return is_newer(__version__, latest)


# ===== 下载并调起安装包 =====
# 文件名带版本号，新旧安装包不会互相覆盖，也方便用户认出下载的是哪版
_SETUP_NAME = "CCSwitchWidget-{ver}-setup.exe"


def download_setup(version, dest_dir, progress=None):
    """把指定版本的安装包下到 dest_dir。成功返回本地路径，失败抛异常。

    先写 .part 临时文件，完整下完再改名。中途断网/取消不会留下半个 exe
    被误当成"已下载好"，下次启动直接拿去执行。
    """
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / _SETUP_NAME.format(ver=version or "latest")
    part = target.with_suffix(".part")

    req = urllib.request.Request(
        LATEST_SETUP,
        headers={"User-Agent": f"ccswitch-widget/{__version__}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=DOWNLOAD_TIMEOUT) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            with open(part, "wb") as f:
                while True:
                    chunk = resp.read(64 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
                    done += len(chunk)
                    if progress:
                        progress(done, total)
        # GitHub 的 latest/download 在资产缺失时会重定向到 404 页面，
        # 那样下来的"exe"其实是 HTML。校验 MZ 头能挡住这种静默失败。
        with open(part, "rb") as f:
            head = f.read(2)
        if head != b"MZ":
            raise ValueError("下载到的不是可执行文件（可能该版本没有上传安装包）")
        os.replace(part, target)
        return str(target)
    except Exception:
        try:
            part.unlink()
        except OSError:
            pass
        raise


def launch_setup(setup_path):
    """静默调起安装程序，然后调用方应当立刻退出自己。

    这里不用 /VERYSILENT：安装过程要给用户看得见的进度，中途还能取消。
    用 /CLOSEAPPLICATIONS 让 Inno 自己处理"程序正在跑"，再配合
    /NORESTART 避免它擅自重启系统。
    """
    subprocess.Popen(
        [str(setup_path), "/CLOSEAPPLICATIONS", "/NORESTART"],
        close_fds=True,
        # 脱离父进程：本程序马上要退出，安装器不能跟着被回收
        creationflags=getattr(subprocess, "DETACHED_PROCESS", 0),
    )
