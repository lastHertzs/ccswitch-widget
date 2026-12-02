#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""汇率：启动时拉一次 USD→CNY，失败静默回退到配置里的兜底值。

只依赖标准库（urllib），不引入第三方包。设计上"宁可不更新，也不能拖垮界面"：
网络异常、超时、返回结构异常、数值离谱，一律当作"本次拉取失败"，继续用上一次
成功值或配置兜底值。
"""

import json
import threading
import time
import urllib.request

# 主源 + 兜底源。解析函数各自独立，源站改结构时只需动对应的一个。
SOURCES = (
    ("open.er-api.com", "https://open.er-api.com/v6/latest/USD",
     lambda p: p["rates"]["CNY"] if p.get("result") == "success" else None),
    ("frankfurter.app", "https://api.frankfurter.app/latest?from=USD&to=CNY",
     lambda p: (p.get("rates") or {}).get("CNY")),
)

TIMEOUT = 6.0          # 单源超时（秒）
RATE_MIN, RATE_MAX = 1.0, 20.0   # 合理性区间，挡住返回 0 / 乱码 / 反向汇率


def is_manual(value):
    """配置里的 usd_to_cny 是否是"用户手动指定"的有效数字。

    null 表示交给自动汇率；越界值（0、负数、把 CNY/USD 写反的 0.14）视为无效，
    免得界面上出现 ¥0.00 或 ¥ 比 $ 还小这种明显错的读数。
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return RATE_MIN < float(value) < RATE_MAX


class RateCache:
    """进程内汇率缓存。写操作只在拉取线程，读操作在 UI 线程，用锁隔离。"""

    def __init__(self):
        self._lock = threading.Lock()
        self._rate = None
        self._source = None
        self._updated = None     # unix 时间戳
        self._error = None
        self._tried = False
        self._fetching = False

    def state(self):
        """返回 (rate, source, updated, error)，供 UI 读取。"""
        with self._lock:
            return self._rate, self._source, self._updated, self._error

    @property
    def tried(self):
        with self._lock:
            return self._tried

    @property
    def fetching(self):
        with self._lock:
            return self._fetching

    def fetch(self):
        """阻塞拉取一次。任一步失败都继续试下一个源；全失败则返回 False。"""
        last_err = None
        for name, url, parse in SOURCES:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "ccswitch-widget"})
                with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                    payload = json.loads(resp.read().decode("utf-8", "replace"))
                value = parse(payload)
                rate = float(value) if value is not None else None
                # 合理性校验：挡住 0、负数、字符串、以及把 CNY/USD 搞反的情况
                if rate is not None and RATE_MIN < rate < RATE_MAX:
                    with self._lock:
                        self._rate = rate
                        self._source = name
                        self._updated = time.time()
                        self._error = None
                        self._tried = True
                    return True
                last_err = f"{name} 返回异常值 {value!r}"
            except Exception as exc:
                last_err = f"{name}: {exc}"
        with self._lock:
            self._error = last_err or "无可用汇率源"
            self._tried = True
        return False

    def fetch_async(self):
        """后台拉取，不阻塞 UI。已在拉取中则返回 None，避免重复起线程。"""
        with self._lock:
            if self._fetching:
                return None
            self._fetching = True

        def run():
            try:
                self.fetch()
            finally:
                with self._lock:
                    self._fetching = False

        t = threading.Thread(target=run, name="fx-fetch", daemon=True)
        t.start()
        return t


def resolve(cfg, cache):
    """按配置决定用哪个汇率，返回 (rate, 来源标签)。

    优先级：
      1. fx_source == "off"   → 不联网，用 usd_to_cny 或兜底值
      2. usd_to_cny 是有效数字 → 视为手动指定，覆盖自动汇率
      3. 否则                  → 用已拉到的自动汇率，没拉到则用兜底值

    来源标签取值：manual / off / auto / fallback，供界面区分"这个数从哪来的"。
    """
    fixed = cfg.get("usd_to_cny")
    fallback = cfg.get("usd_to_cny_fallback", 7.2)
    if not is_manual(fallback):
        fallback = 7.2
    manual = is_manual(fixed)

    if str(cfg.get("fx_source", "auto")).lower() == "off":
        return (float(fixed) if manual else float(fallback)), ("manual" if manual else "off")
    if manual:
        return float(fixed), "manual"

    rate, _source, _ts, _err = cache.state()
    if rate:
        return rate, "auto"
    return float(fallback), "fallback"


def should_fetch(cfg):
    """只有在自动模式且没有手动覆盖时才值得联网。"""
    if str(cfg.get("fx_source", "auto")).lower() == "off":
        return False
    return not is_manual(cfg.get("usd_to_cny"))
