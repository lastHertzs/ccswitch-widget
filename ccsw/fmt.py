#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""数字格式化与动画插值：只依赖标准库，无 UI 耦合。"""


def fmt_tokens(n):
    """Token 数量：1.23M / 45.6K / 原始整数。"""
    n = int(n or 0)
    if n >= 1_000_000_000:
        return f"{n / 1_000_000_000:.2f}B"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


def fmt_money(usd):
    return f"${float(usd or 0):,.2f}"


def ease_out_cubic(t):
    return 1 - (1 - t) ** 3


def lerp(a, b, t):
    return a + (b - a) * t


def snapshot_values(data):
    """抽取可插值的数值快照；模型按 key 对齐，避免顺序变化导致跳变。"""
    total = data["total"]
    total_snap = {k: float(total.get(k, 0) or 0) for k in
                  ("cost", "input", "output", "cache", "total", "hit_rate", "requests")}
    model_snap = {
        (m["model"], m["source"]): {
            k: float(m.get(k, 0) or 0) for k in
            ("cost", "input", "output", "cache", "total", "hit_rate")
        }
        for m in data.get("models", [])
    }
    return dict(total=total_snap, models=model_snap)


def blend_snapshot(a, b, t):
    if a is None:
        return b
    total = {k: lerp(a["total"].get(k, 0.0), v, t) for k, v in b["total"].items()}
    models = {}
    for key, bm in b["models"].items():
        am = a["models"].get(key, {})
        models[key] = {k: lerp(am.get(k, 0.0), v, t) for k, v in bm.items()}
    return dict(total=total, models=models)
