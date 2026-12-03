#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""配置读写：config.json 持久化，含默认值与容错。

config.json 是**本地运行时文件**，含窗口坐标等机器相关状态，不进版本控制。
它存在用户数据目录（%APPDATA%\\ccswitch-widget），不在程序目录——装到
Program Files 时后者不可写，且升级安装会覆盖整个安装目录。

仓库里只保留 config.example.json 作为模板，首次启动时复制一份。
"""

import json
from pathlib import Path

from .paths import ensure_data_dir, resource_dir

# 只读资源：模板随程序走（冻结后在 sys._MEIPASS）
EXAMPLE_PATH = resource_dir() / "config.example.json"
# 用户数据：始终在 %APPDATA%，与安装位置无关
CONFIG_PATH = ensure_data_dir() / "config.json"

# 数据库默认位置：不写死绝对路径，换机器也能用
DEFAULT_DB = Path.home() / ".cc-switch" / "cc-switch.db"

DEFAULT_CONFIG = {
    "db_path": None,      # null = 自动定位 ~/.cc-switch/cc-switch.db
    "refresh_seconds": 5,
    "animate_ms": 750,
    "ui_scale": "auto",   # "auto" 按系统 DPI 补偿，或 0.6~2.0 手动指定
    "opacity": 0.95,
    "always_on_top": True,
    # 汇率：null = 启动时联网拉一次；填数字 = 手动指定并覆盖自动值
    "usd_to_cny": None,
    "fx_source": "auto",        # auto = 联网，off = 完全离线
    "usd_to_cny_fallback": 7.2,  # 拉取失败时的兜底值，仅在无法联网时生效
    "max_models": 3,
    "sort_by": "cost",    # cost = 按金额，tokens = 按 Token 用量
    "theme": "dark",
    # 运行期复查版本的间隔（分钟）。0 = 只保留启动时那一次和菜单手动入口。
    # 默认 6 小时：挂件常驻数天，查得太勤没意义；不查又等于永不更新。
    "update_check_minutes": 360,
    "monitor": 0,
    "x": None,
    "y": None,
}


def resolve_db_path(value):
    """把配置里的 db_path 解析成真实路径；空值/非法值回退到默认位置。"""
    if isinstance(value, str) and value.strip():
        try:
            return str(Path(value).expanduser())
        except (OSError, ValueError):
            pass
    return str(DEFAULT_DB)


def _seed_config():
    """首次运行：照抄 config.example.json 生成 config.json；模板缺失或损坏则用内置默认值。"""
    data = dict(DEFAULT_CONFIG)
    try:
        with open(EXAMPLE_PATH, "r", encoding="utf-8") as f:
            example = json.load(f)
        if isinstance(example, dict):
            data.update(example)
    except Exception:
        pass
    save_config(data)


def load_config():
    """读配置；缺失时先按模板生成，缺键用默认值补齐，文件损坏时回退到默认值。"""
    if not CONFIG_PATH.exists():
        _seed_config()
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            loaded = json.load(f)
        if isinstance(loaded, dict):
            cfg.update(loaded)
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
