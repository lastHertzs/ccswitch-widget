#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CC Switch 用量挂件的实现包。

分层依赖（自上而下，不允许反向）：
    widget  ->  ui_*  ->  draw / fmt  ->  theme
                      ->  winapi（唯一平台耦合层）
                      ->  datasource / config（纯标准库）

版本号唯一来源。发版时打 tag（如 v0.2.0），CI 会校验这个值是否与 tag 一致，
不一致直接失败——避免"tag 写了 0.2.0，程序里还写着 0.1.0"。
"""

__version__ = "0.2.3"
