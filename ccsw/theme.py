#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""设计令牌与主题：所有绘制坐标/字号/配色的唯一来源。

基准稿 380 x ~660 design px。绘制层一律用 design px，
由 winapi.ScaledCanvas 统一映射到设备像素，因此 1920x1080 / 2560x1440 / 任意 DPI 下物理尺寸一致。
"""

# ===== Design Tokens =====
DESIGN = {
    "w": 380,
    "pad": 20,           # 内容区左右内边距
    "outer": 8,          # 卡片相对窗口的外边距
    "radius": 16,        # 卡片圆角
    "row_h": 72,         # 模型行高
    "row_top": 336,      # 模型区首行 y
    "pill_w": 60,        # 来源标签宽度
    "footer_h": 48,      # 底部预留高度
}
DESIGN_W = DESIGN["w"]

# ===== 字号阶梯（design px）=====
# 中文界面用 Segoe UI Variable Text（Win11 原生，中文回落雅黑，字面更均匀）；
# 金额/Token 等数字用 Bahnschrift（DIN 风格等宽数字，数据看板标准做法，
# 比 YaHei 里混排的数字更整齐、更有「读数感」）。
FONT = {
    "xxs": 8, "xs": 9, "sm": 10, "md": 11, "lg": 13, "value": 28,
    "num_xs": 9, "num_sm": 11, "num_md": 13, "num_lg": 15,
}
FONT_FAMILY = "Segoe UI Variable Text"
FONT_FALLBACK = "Microsoft YaHei UI"
UI_SEMI = "Segoe UI Variable Text Semibold"
NUM_FAMILY = "Bahnschrift"
NUM_FAMILY_LIGHT = "Bahnschrift Light"
NUM_SEMI = "Bahnschrift SemiBold"
MONO_FAMILY = "Cascadia Mono"

# ===== 挂件主面板布局 =====
SECTION_TITLE_Y = 313      # 「模型明细」标题基线；排序按钮以此为中心对齐
PIN_SIZE = 18.0            # 头部图钉局部高度（design px）；旋转后包围盒约 15.9px，
                           # 略大于 × 的 11px —— 图钉有帽檐和针尖，视觉上该比 × 大一点，
                           # 但 21px（包围盒 18.6）会压过头，看起来笨重

# ===== 右键菜单（design px）=====
MENU_W = 200
MENU_ITEM_H = 34
MENU_HEADER_H = 26

# 挂件右键 vs 托盘右键两套菜单项。
# 不放假版本号项：版本号在面板页脚常显，菜单里再列一条只会让这个短菜单变长。
# 但「检查更新」要放：挂件常驻数天，光靠内部计时器用户没法确认它到底查没查，
# 手动入口给的是「我现在就想知道」这个确定性。
UPDATE_MENU_ITEM = dict(key="update", label="检查更新", hint="U", icon="update")
WIDGET_MENU = [
    dict(key="refresh", label="立即刷新", hint="R", icon="refresh"),
    UPDATE_MENU_ITEM,
    None,
    dict(key="minimize", label="隐藏到托盘", hint="X", icon="minimize"),
]
TRAY_MENU = [
    dict(key="show", label="显示挂件", hint="S", icon="show"),
    dict(key="refresh", label="立即刷新", hint="R", icon="refresh"),
    UPDATE_MENU_ITEM,
    None,
    dict(key="quit", label="退出程序", hint="Q", icon="power", danger=True),
]

# ===== 模型明细排序下拉框（design px）=====
SORT_OPTIONS = [
    dict(key="cost", label="按金额", short="金额", hint="金额优先"),
    dict(key="tokens", label="按 Token 用量", short="Token", hint="Token 优先"),
]
SORT_H = 24              # 按钮高度
SORT_OPTION_H = 32       # 展开后单项高度
SORT_PREFIX = "排序"      # 按钮内固定前缀，明确这是「排序方式」而非普通标签

# ===== 托盘悬浮小窗（design px）=====
# 只承载「标题 + 总成本 + 命中率 + Token 消耗」
POPUP_W = 300
POPUP_H = 340

# ===== 主题色板 =====
DARK = {
    "card": "#151B2B", "card_border": "#2C3752",
    "text": "#E9EEF9", "muted": "#9AA7C2", "faint": "#7C8AAB",
    "accent": "#FFD479", "input": "#5B9CF8", "output": "#F0A94B",
    "cache": "#3AC49C", "hit": "#8C9CFF", "track": "#28334C",
    "pill": "#24304A", "divider": "#2C3752", "error": "#FF7B7B",
    "shadow": "#080C16", "hover": "#26334F",
    # 排序控件专用：比 pill 更亮、描边带蓝调，确保在卡片上可辨识
    "sort_bg": "#1E2942", "sort_border": "#3A4A6E",
}
LIGHT = {
    "card": "#F8FAFF", "card_border": "#D8E0F0",
    "text": "#1D263A", "muted": "#56637C", "faint": "#6B7891",
    "accent": "#B57200", "input": "#2F6FDB", "output": "#C27612",
    "cache": "#16835F", "hit": "#4F5BD5", "track": "#E3E9F5",
    "pill": "#E8EEFA", "divider": "#DCE3F0", "error": "#C73636",
    "shadow": "#C4CEE0", "hover": "#E4EBF8",
    "sort_bg": "#EEF3FD", "sort_border": "#C7D3EA",
}

# 透明色键：圆角外的区域用这个颜色抠掉，形成真透明圆角
TRANSPARENT = "#010203"


def pick_theme(name):
    """按配置名取主题色板，默认深色。"""
    return LIGHT if str(name or "dark").lower() == "light" else DARK
