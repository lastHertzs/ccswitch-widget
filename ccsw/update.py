#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""版本检查：读 GitHub Release 的 atom feed，判断有没有新版本。

为什么不用 api.github.com：匿名调用限 60 次/小时，按 IP 计。用户一多就 403，
而且报错信息对普通用户毫无意义。atom feed 是 GitHub 官方的 Release 通知流，
无认证、不计配额、结构稳定，只需要认出一个 `<entry>`。

同样只依赖标准库，和 fx.py 保持一套"宁可不更新，也不能拖垮界面"的写法。
"""

import re
import threading
import urllib.request
import xml.etree.ElementTree as ET

from . import __version__

REPO = "lastHertzs/ccswitch-widget"
FEED_URL = f"https://github.com/{REPO}/releases.atom"
RELEASES_URL = f"https://github.com/{REPO}/releases"
# 资产名固定，这个链接永远指向最新版
LATEST_ZIP = f"https://github.com/{REPO}/releases/latest/download/ccswitch-widget-source.zip"
TIMEOUT = 6.0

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
    """进程内检查结果缓存。写在校验线程，读在 UI 线程，用锁隔离。"""

    def __init__(self):
        self._lock = threading.Lock()
        self._latest = None      # 远端最新 tag
        self._error = None
        self._checked = False
        self._checking = False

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
        """阻塞查一次。返回是否成功拿到 tag。"""
        try:
            req = urllib.request.Request(
                FEED_URL,
                headers={"User-Agent": f"ccswitch-widget/{__version__}"},
            )
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                body = resp.read().decode("utf-8", "replace")
            tag = parse_feed(body)
            with self._lock:
                self._latest = tag
                self._error = None if tag else "feed 中没有 release 记录"
                self._checked = True
            return bool(tag)
        except Exception as exc:
            with self._lock:
                self._error = str(exc)
                self._checked = True
            return False

    def check_async(self):
        """后台检查，不阻塞 UI。已在检查中则返回 None。"""
        with self._lock:
            if self._checking:
                return None
            self._checking = True

        def run():
            try:
                self.check()
            finally:
                with self._lock:
                    self._checking = False

        t = threading.Thread(target=run, name="update-check", daemon=True)
        t.start()
        return t

    def newer(self):
        """当前是否落后于远端。没查过、查失败、版本一致都返回 False。"""
        latest, _err, checked = self.state()
        if not checked or not latest:
            return False
        return is_newer(__version__, latest)
