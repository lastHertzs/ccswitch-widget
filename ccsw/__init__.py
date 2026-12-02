#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CC Switch 用量挂件的实现包。

分层依赖（自上而下，不允许反向）：
    widget  ->  ui_*  ->  draw / fmt  ->  theme
                      ->  winapi（唯一平台耦合层）
                      ->  datasource / config（纯标准库）
"""
