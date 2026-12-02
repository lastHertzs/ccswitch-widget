#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""配置读写：config.json 持久化，含默认值与容错。"""

import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE_DIR / "config.json"

DEFAULT_CONFIG = {
    "db_path": str(Path.home() / ".cc-switch" / "cc-switch.db"),
    "refresh_seconds": 5,
    "animate_ms": 750,
    "ui_scale": "auto",   # "auto" 按系统 DPI 补偿，或 0.6~2.0 手动指定
    "opacity": 0.95,
    "always_on_top": True,
    "usd_to_cny": 7.2,
    "max_models": 3,
    "sort_by": "cost",    # cost = 按金额，tokens = 按 Token 用量
    "theme": "dark",
    "monitor": 0,
    "x": None,
    "y": None,
}


def load_config():
    """读配置；缺失键用默认值补齐，文件损坏时回退到默认值。"""
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    return cfg


def save_config(cfg):
    try:
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass
