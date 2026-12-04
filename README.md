# CC Switch 用量挂件

一个常驻桌面的用量看板，实时显示 **CC Switch** 当日消耗：总成本、Token 消耗、缓存命中率与模型明细。

零第三方运行时依赖 —— 只用标准库 `tkinter` + `ctypes`。装安装包的用户**不需要装 Python**，双击 `setup.exe` 即用。

![挂件主面板](docs/screenshot.png)

---

## 特性

- **当日总览**：总成本（USD + ¥ 估算）、请求次数、缓存命中率圆环
- **Token 三线**：输入 / 输出 / 缓存，带占比条形图
- **模型明细**：按模型 + 来源聚合，展示成本、Token 构成、命中率
- **可切换排序**：模型明细默认按金额排序，可一键切为按 Token 用量
- **数值补间动画**：刷新时数字、条形、圆环平滑滚动，不跳变
- **托盘常驻**：点 × 收进托盘；悬停托盘图标弹出概览小窗；托盘右键有菜单
- **无边框圆角 + 置顶**：头部图钉可切换置顶，整窗可自由拖拽（支持多屏）
- **响应式缩放**：基于 design px + 缩放层，1920×1080 / 2560×1440 / 任意 DPI 下物理尺寸一致
- **自动汇率**：启动时联网取 USD→CNY，失败静默回退，界面上标明汇率来源
- **一键安装**：`CCSwitchWidget-setup.exe` 双击即装，**无需预装 Python**，不弹 UAC
- **自动更新**：启动查一次，之后每 6 小时复查，发现新版弹一次托盘气泡；点页脚即下载并调起安装程序（零 API 配额）
- **单实例**：重复双击不会叠出两个挂件，而是把已有窗口提到最前

<p>
  <img src="docs/tray-popup.png" width="220" alt="托盘悬浮小窗">
  &nbsp;&nbsp;
  <img src="docs/sort.png" width="113" alt="排序下拉">
</p>

左：悬停托盘图标弹出的概览小窗；右：模型明细的排序下拉。

### 应用图标

<img src="docs/app-icon.png" width="520" alt="图标在深浅任务栏上的尺寸对比">

三根竖柱 = Token 的输入 / 输出 / 缓存，配色直接取面板上那三条数据线的颜色，
从托盘扫一眼就能和界面对上号。

图标由 `tools/make_icon.py` 生成，纯标准库 4×4 超采样渲染，不依赖 PIL。
共 8 档尺寸（16 / 20 / 24 / 32 / 48 / 64 / 128 / 256），合计 23.7 KB——
64 以上用 PNG 压缩，48 以下用 DIB 保证托盘 `LoadImageW` 兼容性。

16px 这一档单独调过：柱宽 3px、间隙 2px、不画描边。
按 256 等比缩到 16px 时间隙不足 1px，两侧颜色各侵蚀一半后三柱会糊成一片；
0.7px 的描边在小尺寸上也会占据整列像素，把卡片内部围成一圈。
这一档靠三色的色相差异 + 底色与任务栏的明度差做识别，是 16px 能做的最好结果。

### 置顶图钉

<img src="docs/pin-pushpin.png" width="600" alt="置顶图钉改前改后对比">

右列是当前效果，左列是上一版。造型取 Material「push_pin」的原始路径——
Chrome 固定标签页、Google Keep 用的是同一枚，45° 斜置，18px。

两态用**实心 / 空心**区分，这是所有 pin 图标通用的惯例：
置顶是实心青绿（与 `LIVE` 同色），未置顶是空心灰蓝。
空心态单独用一条加粗针的路径——18px 下针只有约 1.8px 宽，
2px 描边的两条边线会叠成实心，空心语义就丢了。

此前的三版都失败在这两个比例上：帽必须是一条「扁横条」（高仅占整体 10%），
中间那圈法兰必须**比帽更宽**。帽做厚了读成气球 / 水滴，
法兰不外凸就只剩一根钉子，底座加横杠则读成奖杯。

### 右键菜单

<img src="docs/menu-update.png" width="600" alt="挂件与托盘两套右键菜单">

「检查更新」用放大镜图标。两个更直觉的选择都被否掉了：环形箭头和上面的
「立即刷新」几乎一样，向下箭头加底托又和「隐藏到托盘」撞车。12px 下只能靠
形状差异区分，不能指望用户读文字。

---

## 环境要求

| 项目 | 要求 |
|---|---|
| 操作系统 | **Windows 10/11 x64**（当前仅支持，见「跨平台」一节） |
| Python | **装安装包的用户无需 Python**。仅源码运行/自己打包才需要 3.9+（开发环境 3.14.4；CI 用 `ast` 逐版本校验 3.9–3.13 语法兼容） |
| 依赖 | 无。Tk 需随 Python 安装（Windows 官方安装包默认包含） |
| 数据源 | 本机已运行 **CC Switch**，存在 `~/.cc-switch/cc-switch.db` |

---

## 快速开始

### 方式一：下载安装包（推荐，双击即用，无需 Python）

从 [Releases](https://github.com/lastHertzs/ccswitch-widget/releases) 下载 `CCSwitchWidget-setup.exe`，双击安装。

这个链接始终指向最新版，可以收藏：

```
https://github.com/lastHertzs/ccswitch-widget/releases/latest/download/CCSwitchWidget-setup.exe
```

安装位置与行为：

| 项目 | 说明 |
|---|---|
| 程序目录 | `%LOCALAPPDATA%\Programs\CCSwitchWidget`（用户目录，**不弹 UAC**） |
| 用户配置 | `%APPDATA%\ccswitch-widget\config.json`（升级、卸载都保留） |
| 快捷方式 | 开始菜单默认创建；桌面图标与开机自启在安装时可勾选 |
| 卸载 | 设置 → 应用 → 「CC Switch 用量挂件」，或用安装目录里的 `unins000.exe` |

卸载只删程序目录，**不动** `%APPDATA%\ccswitch-widget`。要彻底清干净，卸载后手动删掉那个文件夹。

升级安装直接再跑一遍新版 `setup.exe` 即可：安装程序靠固定 `AppId` 识别成同一个软件，不会出现两份；正在运行的挂件会被自动关闭再覆盖。

### 方式二：克隆仓库（开发用）

```bash
git clone https://github.com/lastHertzs/ccswitch-widget.git
cd ccswitch-widget
```

双击 `start_widget.vbs` 启动（无控制台窗口）。

或直接用 Python 启动以查看日志：

```bash
python usage_widget.py
```

> `start_widget.vbs` 里不含任何绝对路径：它会自动定位自身所在目录，并以该目录为工作目录启动同目录下的 `usage_widget.py`。**前提是 `pythonw.exe` 在 `PATH` 中**（Windows 官方安装包勾选「Add Python to PATH」即满足）。
>
> 若 `pythonw.exe` 不在 `PATH`，把脚本最后一行改成它的完整路径即可：
>
> ```vbscript
> ws.Run """D:\software\Python\pythonw.exe"" """ & dir & "\usage_widget.py""", 0, False
> ```

首次启动会自动生成 `config.json`（内容来自 `config.example.json`），并把挂件落在主屏右上角。

> 源码运行和安装版共用同一份配置：`%APPDATA%\ccswitch-widget\config.json`。
> 两者不共用程序目录，所以换着跑不会互相干扰。

退出方式：**右键任意位置的挂件 → 隐藏到托盘**，再**右键托盘图标 → 退出程序**。

程序只允许运行一个实例。重复双击不会叠出两个挂件，而是把已有窗口提到最前。

---

## 交互说明

### 挂件窗口

| 操作 | 效果 |
|---|---|
| 拖动卡片 | 移动窗口，支持跨屏，位置自动记忆 |
| 点击头部图钉 | 切换置顶 / 取消置顶（置顶为**实心青绿**，未置顶为**空心灰蓝**） |
| 点击头部 × | 收进系统托盘 |
| 点击「排序」胶囊 | 展开排序下拉（金额 / Token 用量） |
| 点击页脚「新版本 …」 | 下载并调起安装程序（仅在有新版时出现） |
| 右键卡片 | 打开右键菜单 |

### 右键菜单快捷键

菜单打开时可用键盘操作：

| 键 | 动作 |
|---|---|
| `R` | 立即刷新 |
| `U` | 检查更新（强制重拉 GitHub feed，不吃缓存） |
| `X` | 隐藏到托盘 |
| `S` | 显示挂件（仅托盘菜单） |
| `Q` | 退出程序（仅托盘菜单） |
| `Esc` | 关闭菜单 |

### 排序下拉快捷键

下拉展开后：

| 键 | 动作 |
|---|---|
| `1` / `C` | 按金额排序 |
| `2` / `T` | 按 Token 用量排序 |
| `Esc` | 关闭下拉 |

排序选择会写回 `config.json` 的 `sort_by`，重启后保持。

### 托盘图标

| 操作 | 效果 |
|---|---|
| 悬停 | 弹出概览小窗（标题 / 总成本 / 命中率 / Token），移开即收起 |
| 左键单击或双击 | 显示挂件窗口 |
| 右键 | 托盘菜单（显示 / 刷新 / 检查更新 / 退出） |

---

## 配置

### 配置文件在哪

**`%APPDATA%\ccswitch-widget\config.json`**

完整路径一般是 `C:\Users\<你>\AppData\Roaming\ccswitch-widget\config.json`。

复制到资源管理器地址栏即可直达：

```
%APPDATA%\ccswitch-widget
```

为什么放在这里而不是程序目录：

- 安装版装在 `%LOCALAPPDATA%\Programs\CCSwitchWidget`，**升级安装会整个覆盖该目录**，配置跟着放就会每次升级都丢
- 装到 `Program Files` 时程序目录不可写，写配置必然失败
- 用户数据与程序分离是 Windows 的惯例，卸载也能保留设置

仓库里只有模板 `config.example.json`，**真正的 `config.json` 不进版本控制**——它含窗口坐标这类机器相关状态，换台电脑就该是另一份。

首次启动时程序会拿着模板自动生成 `config.json`，一般不需要你手动做什么。若想提前改配置：

```bash
# 源码运行时（改的是你将要生成的那份）
mkdir -p "%APPDATA%\ccswitch-widget"
cp config.example.json "%APPDATA%\ccswitch-widget\config.json"
```

`config.json` 缺失、损坏、或少了某个键，都会回退到默认值，所以也可以只手写你想改的那几项：

```json
{
  "refresh_seconds": 10,
  "theme": "light"
}
```

> 改完配置需要重启程序才生效（配置只在启动时读一次）。

### 配置项

| 键 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `db_path` | string \| null | `null` | CC Switch 数据库路径；`null` 自动定位 `~/.cc-switch/cc-switch.db` |
| `refresh_seconds` | int | `5` | 自动刷新间隔，最小 3 秒 |
| `animate_ms` | int | `750` | 数值补间时长，钳制 300–1500 ms |
| `ui_scale` | `"auto"` \| float | `"auto"` | `auto` 按系统 DPI 补偿；也可手动指定 0.6–2.0 |
| `opacity` | float | `0.95` | 窗口整体不透明度 0–1 |
| `always_on_top` | bool | `true` | 启动时是否置顶 |
| `usd_to_cny` | float \| null | `null` | 汇率；`null` = 启动时联网拉取，填数字 = 手动指定并覆盖自动值 |
| `fx_source` | `"auto"` \| `"off"` | `"auto"` | `auto` 联网取汇率，`off` 完全离线 |
| `usd_to_cny_fallback` | float | `7.2` | 联网失败时的兜底汇率 |
| `max_models` | int | `3` | 模型明细最多显示几行，最小 1 |
| `sort_by` | `"cost"` \| `"tokens"` | `"cost"` | 模型明细的第一排序权重 |
| `theme` | `"dark"` \| `"light"` | `"dark"` | 主题（修改后需重启生效） |
| `update_check_minutes` | int | `360` | 运行期复查版本的间隔（分钟）；`0` = 只保留启动时那一次和菜单里的手动入口 |
| `monitor` | int | `0` | 首次启动的屏幕索引（0 = 主屏），决定默认落点；拖动后自动更新 |
| `x` / `y` | int \| null | `null` | 窗口坐标；`null` 时按 `monitor` 定位到该屏右上角 |

> `x` / `y` / `monitor` 会在拖动后自动写回，属于运行时状态，这也是 `config.json` 不适合入库的原因。
> `theme` 目前没有界面切换入口，需手改配置并重启挂件。
> `config.json` 里若存在代码中未定义的键（如 `flash_ms`），加载时会被保留但不生效。

### 数据库不在默认位置

CC Switch 装在非默认路径、或用便携版时，把 `db_path` 指过去：

```json
{
  "db_path": "D:/tools/cc-switch/data/cc-switch.db"
}
```

支持 `~` 展开（`"~/my/cc-switch.db"`）。路径写错、为空或类型不对，都不会崩溃——会静默回退到默认位置，面板上若仍读不到数据就会显示「读取用量失败」并给出原因。

### 汇率怎么来的

面板和托盘小窗里的 ¥ 金额是**本地估算**，汇率默认在启动时联网拉一次，之后整个进程复用，不再重复请求（汇率一天一变，面板 5 秒刷新一次完全没必要反复打接口）。

- 主源 `open.er-api.com`，失败自动换 `api.frankfurter.app`（欧洲央行数据）
- 单源 6 秒超时，两个源都失败就静默回退到 `usd_to_cny_fallback`，**不会弹窗也不会阻塞界面**
- 拉到的值会做合理性校验，落在 1–20 之外（比如返回 0、或把 USD/CNY 写反的 0.14）一律丢弃

副行末尾那个小数字就是当前用的汇率，后缀说明它从哪来：

| 显示 | 含义 |
|---|---|
| `6.68` | 联网拉到的实时值 |
| `6.90 手动` | 你在配置里写死了 `usd_to_cny` |
| `7.20 兜底` | 没联网成功，用的是 `usd_to_cny_fallback` |

想固定一个汇率、彻底不联网：

```json
{
  "fx_source": "off",
  "usd_to_cny": 7.0
}
```

只想自己指定汇率但仍允许联网失败时回退到它，把 `fx_source` 留 `auto`、`usd_to_cny` 填数字即可——手动值优先级高于自动值，此时程序不会发起请求。

> 这里只影响 ¥ 的估算展示，与 CC Switch 或服务商的真实结算汇率无关，以 USD 数值为准。

### 更新是怎么触发的

<img src="docs/footer-update.png" width="600" alt="页脚五种状态">

挂件是常驻程序，一开就是好几天。只靠「启动时查一次」等于永不复查，
所以有三个入口：

| 时机 | 行为 |
|---|---|
| 启动后 2.5 秒 | 查一次。查到新版只改页脚，**不弹气泡**——每次开机都弹一遍就成了开机广告 |
| 运行中每 6 小时 | 复查。**第一次**发现某个版本时弹一条托盘气泡，同一版本只弹一次 |
| 右键 →「检查更新」（`U`） | 强制重新拉 feed，不吃任何缓存；结果写进页脚，4 秒后自动消失 |

`检查更新` 这一项在两个菜单里都有。它一定会真的发一次网络请求——
如果只是重读启动时的那份缓存，用户点了没反应，比没有这个按钮更伤。

**系统通知只留给「发现新版本」。** 「已是最新版本」这类结论不需要用户
做任何事，塞进通知中心只会让下次真有新版时被一并忽略，所以它只在页脚
显示几秒：

```
v0.2.5  ·  自动刷新 5s  ·  17:20:18              已是最新版本
```

最后一次检查的结果记在内存里，重启后重新开始。网络失败**不会**清掉
已经拿到的版本号：抖一下网络不该让页脚已经显示出来的「新版本 v0.2.4」忽然消失。

想关掉周期复查（只保留启动时那一次和手动入口）：

```json
{
  "update_check_minutes": 0
}
```

> 托盘气泡走的是系统通知通道，在 Windows 的「专注助手 / 勿扰」开启时可能被静音。
> 这是系统行为，程序不做绕过。页脚提示不受影响——它画在挂件自己的画布上，
> 不经过系统通知中心。

### 恢复默认

删掉 `config.json` 再启动，程序会按模板重新生成一份。窗口位置、排序选择等也会一起重置。

---

## 数据来源与口径

数据来自 CC Switch 的 SQLite 库，**以只读 URI 打开**（`?mode=ro`），不会影响 CC Switch 自身写入。

- 主数据源：`proxy_request_logs`，按本地自然日 `created_at` 过滤
- 兜底数据源：当日无请求记录时，退回 `usage_daily_rollups`（按日期）

### Token 语义

`input_token_semantics` 字段决定如何统计输入：

| 取值 | 含义 | 未缓存输入 |
|---|---|---|
| `1` | Codex 系，`input_tokens` **已包含** `cache_read` | `input - cache_read` |
| 其他 | DSH / WorkBuddy 系，`input_tokens` 即未缓存部分 | `input` |

- 缓存命中率 = `cache_read / (未缓存输入 + cache_read)`
- 单行 Token 总量 = 未缓存输入 + `cache_read` + `cache_creation` + 输出
- 模型按 `(model, data_source)` 聚合，成本为 `total_cost_usd` 求和
- 来源标签映射：`codex_session` → Codex、`dsh_session` → DSH、`workbuddy_session` → WorkBuddy，其余取 `data_source` 去掉 `_session` 后首字母大写

> 汇总表 `usage_daily_rollups` 中的数据可能滞后，因此仅作为兜底，不作为主数据源。

---

## 项目结构

```
usage_widget.py        入口：单实例检查 + DPI 预处理 + main()
ccsw/
  theme.py             设计令牌、字体阶梯、深浅主题色板、布局常量
  paths.py             路径解析：只读资源目录 / 用户数据目录（兼容冻结）
  config.py            配置读写、默认值与首次生成
  fmt.py               数字格式化 + 动画插值
  datasource.py        SQLite 只读查询与聚合
  draw.py              画布原语（圆角矩形 / 颜色混合 / 线性图标）
  winapi.py            Windows 平台层（DPI / 缩放画布 / 多屏 / 托盘 / 单实例）
  ui_menu.py           右键菜单 Mixin
  ui_popup.py          托盘悬浮小窗 Mixin
  ui_sort.py           排序下拉 Mixin
  fx.py                汇率拉取与缓存
  update.py            版本检查 + 下载安装包 + 调起安装程序
  widget.py            主类 UsageWidget
config.example.json    配置模板（入库）
ccswitch-widget.spec   PyInstaller 打包配置
installer/setup.iss    Inno Setup 安装脚本
docs/                  README 用截图（图钉 / 菜单 / 页脚状态）
.github/workflows/     release.yml：打 tag 自动打包 exe + 安装包并发布
```

依赖方向单向，不允许反向引用：

```
widget  →  ui_*  →  draw / fmt  →  theme
             ↘  winapi（唯一平台耦合层）
             ↘  datasource / config（纯标准库）
```

四个浮层（菜单 / 小窗 / 排序）都是 Mixin，通过 `UsageWidget(MenuMixin, PopupMixin, SortMixin)` 组合，共享主类的 `cfg` / `theme` / `scale` 状态，彼此不互相引用。

---

## 设计要点

**用 design px 写界面，而不是设备像素。** 所有绘制坐标基于 `DESIGN` 基准稿（宽 380），由 `ScaledCanvas` 代理统一乘缩放系数映射到设备像素，只有窗口 `geometry` 直接用设备像素。这样换分辨率或改 DPI 都不需要动任何绘制代码。

**双字体系统。** 中文用 `Segoe UI Variable Text`，数字用 `Bahnschrift`（DIN 风格等宽，读数更整齐）。因为 Bahnschrift 字面偏小，专设 `num_*` 字阶做视觉补偿；且它不含中文字形，中英混排会触发字体回落，所以数字专用方法只接受纯数字串，混排必须拆成多段分别绘制。

**零依赖画圆角。** Tk Canvas 没有原生圆角矩形，用「两矩形 + 四段圆弧 + 四条直边」拼出，避开了引入 PIL。

**托盘用 ctypes 自实现。** 通过 `Shell_NotifyIconW` + 子类化 `WndProc` 收发托盘消息，`Shell_NotifyIconGetRect` 取图标屏幕矩形用于定位悬浮小窗。托盘图标由 `tools/make_icon.py` 在构建期逐尺寸调优成多档 `tray.ico`（随包分发，运行时拷到 `%APPDATA%` 供 `LoadImageW` 读取）。因为托盘图标没有可靠的 hover 进出消息，用了 140 ms 轮询判断光标位置。

**WndProc 里一行 Tk 都不能碰（v0.2.4 事故）。** 子类化的窗口过程里只做一件事：把消息码 `append` 进 `deque`，主线程的 `_drain_ui_queue` 再取走处理。这条规则看起来多余——`root.after(0, ...)` 不也是"延迟到主循环"吗？不是。`after()` 本身就是一次 Tcl 调用，而此刻 Tk 自己的窗口过程还在栈上，再往里钻就会破坏 Tcl 的线程状态。表现是：

```
Fatal Python error: PyEval_RestoreThread: the function must be called with
the GIL held ... (the current Python thread state is NULL)
```

退出码 127；打包成 exe 后变成 `0xc0000409` + `ucrtbase.dll`，Python 的 `except` 完全接不住，连 `crash.log` 都留不下。用户看到的就是一个写着 `ucrtbase.dll` 的错误框，然后程序消失。

定位靠的是控制变量，因为"感觉像什么"全是错的：

| 子类化 WndProc | 回调里调 `root.after` | 结果 |
|---|---|---|
| 否 | — | 正常 |
| 是 | 是 | **崩** |
| 是 | 否（只 `append`） | 正常 |

顺带一个容易误判的点：`Shell_NotifyIcon` 弹气泡时会回送 `NIN_BALLOONSHOW (0x402)`，同样走 WndProc。所以"发现新版本"的气泡一弹，托盘就跟着崩——看起来像气泡的锅，其实是所有托盘消息共同的锅。

`tests/test_update_runtime.py` 第 7 节把这条规则做成了断言：用会抛错的假 `root` 调 `on_tray_event`，只要碰任何 Tk 属性就失败。

**动画用代次令牌防串帧。** 每次刷新 `anim_gen += 1`，补间回调发现代次变化即放弃，避免快速刷新时多个动画同时改同一批数字。

**后台线程只往队列塞，主线程用 `after` 取（`post_ui`）。** 同理，Tk 的 `after` 不是线程安全的，工作线程里调它会在 Tcl 线程边界丢线程状态。下载进度、版本检查结果一律走 `post_ui()` → `deque` → `_drain_ui_queue()`。

---

## 开发

没有构建步骤，改完直接跑：

```bash
python usage_widget.py
```

打包成 exe / 安装包的步骤见「本地构建」。

单独调数据层（不启动界面，适合排查「读不到数据」）：

```python
from ccsw.config import load_config, resolve_db_path
from ccsw.datasource import fetch_usage

cfg = load_config()
db = resolve_db_path(cfg["db_path"])   # None 会解析成 ~/.cc-switch/cc-switch.db
print(db)
print(fetch_usage(db))
```

清空 `__pycache__` 后重跑可排除旧的字节码缓存。

---

## 跨平台

**当前不支持 macOS / Linux。** 平台专有代码已全部收敛在 `ccsw/winapi.py`（321 行，占全项目约 17%），迁移时只需替换该模块的六个导出：

```
enable_dpi_awareness / get_primary_dpi / compute_scale
ScaledCanvas / get_monitors / TrayIcon
```

主要障碍：

| 功能 | Windows 实现 | macOS / Linux 替代 |
|---|---|---|
| 系统托盘 | `Shell_NotifyIconW` | macOS: `rumps` / PyQt `QSystemTrayIcon`；Linux 依赖桌面环境（GNOME 需 AppIndicator 扩展） |
| 圆角透明 | `-transparentcolor` | 不支持该属性，只能用 `-alpha` 整窗透明，圆角效果受限 |
| DPI | `SetProcessDpiAwareness` | macOS Tk 走 Retina，需另做缩放探测 |
| 多屏 | `EnumDisplayMonitors` | Tk 自带 `winfo_screenwidth` 与虚拟根窗口 |
| 字体 | Segoe UI Variable / Bahnschrift | 均不存在，需换系统字体，排版基线要重校 |

如果只是想在别的平台查看数据，成本更低的方案是把 `ccsw/datasource.py` 抽出来做一个本地 HTTP 只读页面，那部分完全不依赖平台。

---

## 常见问题

**挂件不显示 / 闪一下就没了**

安装版：先看 `%APPDATA%\ccswitch-widget\crash.log`。`console=False` 让启动期异常无处显示，只能落日志。

源码运行：用 `python usage_widget.py` 而不是 `.vbs` 启动，能看到报错。最常见的是 `start_widget.vbs` 里的 Python 路径不对，或 Python 安装时没勾选 Tcl/Tk。

**装完双击没反应，第二次点才出来**

不会。程序是单实例的，第二次双击只是把已有窗口提到最前。如果第一次真的没起来，查 `crash.log`。

**弹出「ucrtbase.dll」错误框，程序随即消失**

这是 v0.2.4 的 bug，v0.2.5 已修。不是缺运行库，也不是杀毒误杀——`ucrtbase.dll` 只是进程被 `abort()` 时 CRT 的落点，真正原因见「设计要点」里的 WndProc 一节。判断方法：

- 事件查看器 → Windows 日志 → 应用程序，找来源 `Application Error`，异常代码 `0xc0000409`、出错模块 `ucrtbase.dll`。
- 这个形态**不会**留下 `crash.log`，因为 `__fastfail` 是进程级终止，Python 捕获不到。

升级到 v0.2.5 即可。如果已经在 v0.2.5 还遇到同样的框，那说明是另一回事，请带上事件查看器里的「错误偏移」提 issue。

**Windows 提示「已保护你的电脑」**

安装包没做数字签名，SmartScreen 对陌生 exe 的标准提示。点「更多信息 → 仍要运行」即可。介意的话可以自己用自签名证书签一遍。

**安装时杀毒软件报警**

PyInstaller 打的包（自解压型 exe）是误报重灾区。本项目已关掉 UPX 压缩来降低触发率；仍被拦就把 `%LOCALAPPDATA%\Programs\CCSwitchWidget` 加进白名单。

**托盘图标不出现**

托盘初始化失败不会拖垮主界面（只是没有托盘功能）。控制台会打印 traceback，按提示排查即可；注意挂件被「隐藏到托盘」后如果托盘也没起来，就只能从任务管理器结束进程了。

**显示「读取用量失败」**

面板上会直接显示异常信息。依次确认：`db_path` 指向的文件存在（`null` 时会自动找 `~/.cc-switch/cc-switch.db`）、CC Switch 至少运行过一次、当天有请求记录（没有记录时会退回 `usage_daily_rollups`，若那里也没有数据则显示 0）。

**找不到 `config.json`，是不是装错了**

不是。它不在程序目录里，而在 `%APPDATA%\ccswitch-widget\config.json`，首次启动时由 `config.example.json` 自动生成。想提前改配置就手动复制一份，参见「配置」一节。

**¥ 金额和实际账单对不上**

¥ 是本地估算，汇率默认取启动时的实时值，与 CC Switch 或服务商的结算汇率无关。以 USD 数值为准；想固定汇率见「汇率怎么来的」。

**副行末尾写着「兜底」**

说明启动时两个汇率源都没连上（断网、公司网络拦截、源站临时故障）。挂件会继续用 `usd_to_cny_fallback` 显示，不影响 USD 数据；联网后重启挂件即可恢复。

**改了 `theme` 没反应**

主题只在启动时读取一次，需要退出进程后重新启动。

**页脚没出现「新版本」，是不是检查坏了**

检查是静默的，断网或 GitHub 不可达时不会有任何提示（这是设计如此）。另外程序启动 2.5 秒后才查，且只查一次——挂件长时间运行期间不会重复检查。想看最新版直接开 Release 页面。

**菜单里找不到「版本」项**

右键菜单不列版本号——它已在页脚常显，菜单里再来一条只会让这个短菜单变长。发现新版时的更新入口在**页脚右侧**（青色 `新版本 vX.Y.Z · 点此更新`）。

**数字字体看起来偏小**

这是 Bahnschrift 的字面特性，已通过 `num_*` 字阶补偿；如需进一步调整可改 `ccsw/theme.py` 的 `FONT`。

---

## 版本与更新

### 当前版本在哪看

主面板左下角页脚：`v0.1.0  ·  自动刷新 5s  ·  17:52:54`。版本号由 `ccsw/__init__.py` 的 `__version__` 唯一维护。

### 发现新版本时

启动约 2.5 秒后，程序会在后台查一次 GitHub Release。查到新版时：

- 页脚右侧的操作提示换成青色的 `新版本 v0.2.0  ·  点此更新`，**这段文字可点击**

点即进入自动更新：

1. 页脚变成 `正在下载 42%`，下方一条细进度条
2. 下载完成后自动调起安装程序（走正常安装界面，可取消）
3. 安装程序会先关掉正在运行的挂件，覆盖文件，装完可勾选立即启动
4. 配置在 `%APPDATA%`，升级后窗口位置、汇率设置、主题全部照旧

下载失败（断网、该版本没传安装包）时页脚显示 `更新失败 · 点此手动下载`，点一下改用浏览器打开 Release 页面。

### 为什么能把「下载安装包」做得靠谱

几个容易踩的坑，都在代码里挡住了：

| 坑 | 处理 |
|---|---|
| 资产名带版本号 | CI 里额外 `cp` 一份固定名 `CCSwitchWidget-setup.exe`，`releases/latest/download/` 才能永久有效 |
| 断网留下半个 exe | 先写 `.part`，完整下完校验 `MZ` 头再改名 |
| 版本没传安装包，GitHub 返回 404 页面 | 同样靠 `MZ` 头校验拦下，不会拿 HTML 当 exe 执行 |
| 下载卡住主线程，界面假死 | 下载跑在后台线程，UI 只通过 `after()` 收进度 |
| 安装程序覆盖不了正在运行的 exe | 调起后立即退出自身；Inno 那边也有 `taskkill` + `CloseApplications=yes` |

### 怎么实现的（零配额）

版本探测走 `https://github.com/lastHertzs/ccswitch-widget/releases.atom`——GitHub 官方的 Release 通知流，**无需认证、不计 API 配额**。

对比一下：`api.github.com/repos/.../releases/latest` 匿名限 60 次/小时且按 IP 计，用户一多就 403 且报错信息对用户毫无意义。实测未发布任何 Release 时 atom feed 返回空 `<feed>`，程序会正确判定"无新版"，不会误报。

拉取失败（断网、源站故障、XML 异常）一律静默忽略，页面照常显示，不提示、不打扰。

### 发版流程

版本号三处必须一致，CI 会校验，不一致直接失败：

1. 改 `ccsw/__init__.py` 的 `__version__`
2. 提交
3. 打 tag 并推送：

```bash
git tag v0.2.0
git push origin v0.2.0
```

推 tag 后 `.github/workflows/release.yml` 会自动跑：

```
校验版本号与 tag 一致
  → ast 检查 3.9–3.13 语法兼容
  → 冒烟测试
  → PyInstaller 打包 dist/CCSwitchWidget/（目录式）
  → 校验 _internal 里有解释器与 tcl/tk
  → Inno Setup 编译安装包
  → 重命名为固定的 CCSwitchWidget-setup.exe
  → 发布 Release（自动生成变更说明）
```

Release 里只有一个附件 `CCSwitchWidget-setup.exe`。

### 本地构建

```bash
# 1. 打包（需要 Python 3.9+ 与 pyinstaller）
python -m pip install --upgrade pyinstaller
python -m PyInstaller --noconfirm --clean ccswitch-widget.spec

# 2. 编译安装包（需要 Inno Setup 6）
#    默认装在 %LOCALAPPDATA%\Programs\Inno Setup 6\
winget install -e --id JRSoftware.InnoSetup

ISCC="%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
ver=$(python -c "import ccsw; print(ccsw.__version__)")
"$ISCC" "//DAppVersion=$ver" installer/setup.iss

# 3. 产物
# dist/CCSwitchWidget/                目录式产物（约 20MB）
#   ├─ CCSwitchWidget.exe             启动器，约 2MB
#   └─ _internal/                     解释器、tcl/tk、全部依赖
# dist/CCSwitchWidget-0.2.7-setup.exe 安装包，约 10MB
```

安装包配置在 `installer/setup.iss`。几个关键选择：

- `PrivilegesRequired=lowest`：装到 `%LOCALAPPDATA%`，不弹 UAC
- 固定 `AppId` GUID：升级安装识别成同一个软件，不会装成两份
- `CloseApplications=yes` + `PrepareToInstall` 里 `taskkill`：升级时自动关掉运行中的挂件
- `UninstallDelete` 只清安装目录，不碰 `%APPDATA%` 里的用户配置
- `[Files]` 必须 `recursesubdirs createallsubdirs`，把 `_internal` 整个带进去

### 为什么是目录式而不是单文件（v0.2.7）

v0.2.6 及更早用 onefile：整个解释器塞进一个 exe，每次启动先自解压 994 个文件到
`%TEMP%\_MEIxxxxx`，再从那里加载 `python3XX.dll`。实测有两个硬伤：

| | onefile | onedir |
|---|---|---|
| 启动耗时 | 5.6s | **0.65s** |
| 每次启动解包 | 994 个文件 | 无 |
| `%TEMP%` 残留 | 每次 +1 个目录 | 无 |

慢还不是最要命的。解包期间 `python3XX.dll` 是**边写边可见**的：实测 3680ms 时文件已存在
但只有 5,660,672 字节，3738ms 才写满 6,945,272 字节；而它依赖的 `ucrtbase.dll` 到 3814ms
才落盘——比 python DLL 还晚 76ms。中间这段窗口里任何一次 `LoadLibrary` 都返回 126：

```
Failed to load Python DLL "C:\Users\...\Temp\_MEI174522\python312.dll".
LoadLibrary: 找不到指定的模块。
```

解包被中断（杀毒扫描、磁盘忙、进程被杀）时同理，只留下一个残缺目录。用户报的正是这条错误。
改成目录式后没有自解压这一步，双击即加载，这类失败整个消失。

`tools/repair_mei_leftovers.py` 可以清掉旧版留下的残留（只认本程序的，不会碰别人的）。

### 关于体积

目录式产物约 20MB，压成安装包约 10MB，里面是整个 Python 解释器和标准库。
这是「用户不装 Python」必须付的成本。启动器 exe 本身只有 2MB。

想再瘦身可以试 UPX，但**不建议**：压缩后极易触发杀毒误报，省下的几 MB 不值得换来「下载完就被 Windows Defender 删掉」。

`console=False` 有个副作用：启动期异常不会显示给用户，只表现为「双击没反应」。所以 `usage_widget.py` 里包了 `_log_crash()`，把 traceback 写到 `%APPDATA%\ccswitch-widget\crash.log`。装完双击没反应时先看这个文件。

---

## 已知限制

- ~~由 agent 会话启动的 GUI 进程会随会话结束被回收~~（安装版从开始菜单/快捷方式启动，无此问题）
- 实时数据依赖 CC Switch 写入 `proxy_request_logs` 的时延，刷新间隔最小 3 秒，不追求秒级同步
- 安装包未做数字签名，首次运行 SmartScreen 会提示「Windows 已保护你的电脑」，点「更多信息 → 仍要运行」即可

---

## 许可证

[MIT](LICENSE)
