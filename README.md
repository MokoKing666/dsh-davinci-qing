<div align="center">

<img src="docs/preview.svg" alt="dsh-davinci-qing preview" width="860" />

# 快乐青青 · `dsh-davinci-qing`

**让青青住进你的 dsh。**

<p>
  <a href="https://github.com/MokoKing666/dsh-davinci-qing/releases/tag/v2.1.2"><img src="https://img.shields.io/badge/release-v2.1.2-0ea5e9?style=flat-square" alt="Release v2.1.2" /></a>
  <img src="https://img.shields.io/badge/DSH-0.2.1%E2%80%930.4.0--rc.1-22c55e?style=flat-square" alt="DSH compatibility" />
  <img src="https://img.shields.io/badge/DaVinci%20Resolve-Studio%2021.2.2-f97316?style=flat-square" alt="DaVinci Resolve Studio 21.2.2" />
  <img src="https://img.shields.io/badge/tools-76%20(Tri--Mode%20%2B%20Node%20Lab)-6366f1?style=flat-square" alt="76 Tools" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MITNC--1.0-64748b?style=flat-square" alt="MITNC-1.0 License" /></a>
</p>

**[简体中文](README.md) · [English](README.en.md) · [工具目录](docs/TOOLS.md) · [设计细节](docs/DETAIL.md) · [Release](https://github.com/MokoKing666/dsh-davinci-qing/releases)**

</div>

---

## 达芬奇的灵魂，从来不是一张死 LUT

凌晨一点，剪辑台前还开着三个文件夹：200 多条素材等着分箱、时间线里一堆空隙等着抠、调色节点套完 `.drx` 后你想让 AI 帮忙看看画面——以前它压根没看见那张图；更扎心的是，很多所谓“AI 调色”，其实只是后台帮你算了一张 `.cube` 往上一糊。

**但达芬奇真正的魅力，是节点图本身。**

每一颗节点职责独立、随时能单独旁通、随时能回去把某一颗的曝光拉半档、把肤色往品红偏一点点。如果一个插件只能生成一张死 LUT 套上去，那它根本没碰到达芬奇的精髓。

所以我们一直在问自己一个问题：哪怕 Blackmagic 官方在 `21.2.2.9` 里依然没开放 `AddSerialNode`——**我们能不能把今天技术上所有能做到的路，全都做出来，把选择权老老实实交到创作者手里？**

这就是 **`dsh-davinci-qing` v2.1.2**。

---

## v2.1.0：Color Node Lab（A + B + C 三路全给）

我们不做单选题。面对“让 AI 建节点、放效果、改数值”这件事，我们同时落地了三条真实可行、各自诚实标明边界的路线：

| 路线 | 工具 | 你能做什么 | 真实边界 |
| --- | --- | --- | --- |
| **A 路线 · 骨架 + 原生 CDL** | `qing_color_auto`（`set_cdl` / `batch_set_cdl` / `reset_cdl`）+ `qing_color_drx_library` | 管真实导出的 `.drx` 节点骨架库（`list` / `inspect` / `save_template` / `apply_template` / `diff_xml` / 带 `.bak` 的 `patch_xml_field`），并用官方 **`SetCDL(NodeIndex)`** 逐颗节点独立改写 `Slope / Offset / Power / Saturation`（不是烘焙 LUT） | 绝不凭空伪造未公开的二进制 `.drx`；`patch_xml_field` 拒绝触碰 `Body` / `EffectFiltersBA` 等私有二进制块 |
| **B 路线 · 参数化 DCTL 热更新节点** | `qing_color_dctl_node` | 内置 **6 套可读 GPU 着色器原型**（`exposure_wb` / `contrast_pivot` / `primary_cdl` / `split_tone` / `vignette` / `film_curve`），可选输出 `DEFINE_UI_PARAMS` 滑块，伴随 `.params.json` sidecar 支持 `tweak` 只改单个参数；Resolve `21.2.2` 官方文档确认：**`Graph.SetLUT(nodeIndex, "MCP/name.dctl")` 挂载后改文件即自动热更新** | DCTL 是 GPU 着色器数学节点，不等同于原生 ResolveFX 拖拽面板；官方不可用时退回本地目录 + `ValidateDCTL` + `RefreshLUTList` |
| **C 路线 · 可选热键建节点宏** | `qing_color_gui_nodes` | 零额外依赖（Windows `ctypes` / macOS `osascript` / Linux `xdotool`），发送 `Alt+S`（串行）/ `Alt+P`（并行）/ `Alt+L`（图层）/ `Shift+S`（前插）/ `Alt+O`（外部），支持 `append_node_chain` 建完一串空白节点后**立刻调用原生 API 打标签和色标**，并对比前后 `GetNumNodes()` | 必须显式传 `confirm_gui=true`（或 `dry_run=true`）；发键前强校验前台窗口是 DaVinci Resolve；依赖默认快捷键与界面焦点 |

---

## 同时完整同步 DaVinci Resolve `21.2.2.9`

当你把达芬奇升到 `21.2.2.9`，官方接口其实悄悄变了很多——我们第一时间全量对齐了：

- **官方 `ResolveMCP.exe` 18 → 19 项能力（`qing_official_*` 共 20 个工具，19/19 零漂移）**：
  - `get_scripting_docs` 对接官方更名后的 **`get_docs`**，新增 **`SKILLS.md`** 工作流配方；
  - 新增 **`qing_official_describe_timeline`**：不切换界面，直接读出任意时间线的紧凑 JSON（片段、起止帧、字幕全文、`TimelineItem` ID、可选附带已有转写）；
  - `qing_official_describe_grade` 支持 1 基 **`layer`** 参数读取节点堆叠层；
  - `run_script` / `run_script_unsafe` 底层升级至 **Python 3.14**。
- **新增 `qing_compound_project`（覆盖 `21.2.1–21.2.2` 原生脚本 API）**：
  - 完整 **`CompoundClip`** 操作（检查内部轨道、`OpenInTimeline`、删空隙、原地分解 `DecomposeInPlace`）；
  - **`ProjectLibrary`** API（替代已废弃的 `Database` API）；
  - **`SetStart` / `SetEnd`**（支持调整非媒体片段）、**`Folder.SetName`**、`GetTimelineFromUniqueId` / `GetItemsByUniqueIds`（直接接 `describe_timeline` 返回的 ID）；
  - **远程渲染工作站**（`GetRemoteRenderingWorkstations` / `Get/SetRenderJobRemoteWorkstation`）。

---

## 三模架构：76 个工具，各司其职

```text
DeepSeek Harness (DSH 0.2.1-rc.2 – 0.4.0-rc.1)
   │  tools (76) + skills (davinci-qing) + systemPrompt (interpolate: false) + ImageBlock
   ▼
dist/index.js  (Cordis TS 壳：只做转发、原生图像内联与安全降级)
   │  stdio JSON-RPC
   ▼
lib/resolve_bridge.py  (常驻 Python 桥：单源 Schema，DSH 严格子集 0 违规)
   ├── Tier 1 · 官方 Resolve MCP（ResolveMCP.exe 21.2.2 · 20 个 qing_official_*）
   │      ↳ get_image(ROI) / get_thumbnails / describe_grade(layer) / describe_timeline /
   │        get_docs(SKILLS.md) / write_dctl(热更新) / generate_lut / Python 3.14 脚本 / Extras
   ├── Tier 2 · CLI-Anything（2 个工具 + agent-harness / dsh-qing / cli-anything-davinci-resolve）
   │      ↳ 白名单工具链探测 / FFprobe 探测 / 预设式 FFmpeg 转码抽帧 / preview-bundle/v1 缓存与像素 diff
   └── Tier 3 · 原生脚本 API + Color Node Lab（54 个）
          ↳ A+B+C 三路调色节点工具 + qing_compound_project + 9 个 21.0–21.2 聚合工具 +
            媒体池智能分箱 / 时间线精剪 / 跨镜头节点一致性审计 / Fusion / Deliver 队列
```

> 画面内联与减法原则延续自 v2.0.0：已移除冗余的 `qing_resolve_version` 和 `qing_color_grab_frame`；在支持视觉输入且提供 `attachments` 的 DSH `0.3.x` 宿主中，`qing_official_get_image`、`qing_official_get_thumbnails`、`qing_preview_bundle` 会把图片原生内联为 `ImageBlock`。

---

## 实测说话，不玩虚的

| 验证项目 | 环境 / 方式 | 实测结果 |
| --- | --- | --- |
| **官方 MCP 21.2.2.9 对齐（`check:official`）** | 本机真实 `ResolveMCP.exe --dump-tools` | **19 / 19** 官方能力完全一致，0 差异（含 `get_docs` 与 `describe_timeline`） |
| **实时 DSH `0.4.0-rc.1` + Cordis `4.3.0` 启动** | 独立目录安装真实 `@deepseek-ai/dsh-tools@0.4.0-rc.1`、`dsh-system-prompt@0.4.0-rc.1` 与 `dsh-skill@0.4.0-rc.1` | **76 / 76 工具通过注册与校验**，`SystemPrompt.assemble()` 真实渲染 `Color Node Lab` 路由提示（`interpolate: false`），`SkillRegistry` 注册 `davinci-qing`，dispose 后归零 `76 → 0` |
| **Schema 严格子集（`check:spec` / `check:schema`）** | 自动化扫描全量注册定义 | **76 个工具 · 0 违规**，`presentCall({})` 全过，22 项包规范检查全过 |
| **Color Node Lab A+B+C 单元测试** | `python -m unittest tests/test_color_node_lab.py -v` | **5 / 5 通过**（DRX 骨架库/XML 安全补丁拒碰二进制、`SetCDL`/`GetCDL` 往返、6 套 DCTL 原型与 `tweak` 热更新、GUI 宏 `confirm_gui` 门禁、`CompoundClip`/项目库/远程渲染） |
| **全工具冒烟 / 降级 / 壳层 / 完整性审查** | `QING_DAVINCI_FAKE=1` 模拟器 + Node.js | `test:smoke` **94 用例 0 崩溃**、`test:degrade` 通过、`test:shell` 含 `ImageBlock` 通过、`audit_features.py` **28 个 Python 文件 0 占位符/孤岛** |
| **CLI-Anything 子进程 E2E** | `CLI_ANYTHING_FORCE_INSTALLED=1` + 本机真实 `ffmpeg` / `ffprobe` | **6 / 6 通过**（任意目录运行 + 真实音视频生成/探测/转码/抽帧往返） |

---

## 四重安全底线，以及几句坦白的话

- **Resolve 没有 Ctrl+Z 撤销栈**：批量删改与调色覆盖默认自动 `SaveProject()` + `[Backup_HHMMSS]_原时间线名` 检查点备份，Pre-flight 预检拦截越界/锁定/缺失文件，覆盖前回读旧值，并记录至 `~/.dsh-davinci-qing/audit.jsonl`。
- **GUI 热键宏（C 路线）默认受双锁保护**：必须显式传 `confirm_gui=true`，且发键前强制校验前台窗口是 `DaVinci Resolve`（可在配置里将 `enableGuiAutomation` 设为 `false` 彻底关闭）。
- **自动化验证口径**：以上测试跑在 `QING_DAVINCI_FAKE=1` 模拟器、真实 `ResolveMCP.exe 21.2.2.9 --dump-tools`、真实 `ffmpeg`/`ffprobe` 及真实 `DSH 0.4.0-rc.1` / `Cordis 4.3.0` npm 包上；**本轮未在运行中的 DaVinci Resolve GUI 真实工程上做端到端写入与真实发键测试**（全局 Python 未装 `pytest`，新增测试与 CLI 测试均用标准库 `unittest` 全量跑通）。
- **截图不是示波器**：导出帧的 8-bit 像素统计与 MAE/RMSE/PSNR 仅供方向性参考，**不是广播级 IRE 或 10-bit 码值**。
- **官方 API 边界仍在**：`qing_official_run_script` / `run_script_unsafe` 会绕过检查点；模拟器模式自动禁用官方 MCP；`Graph` 依然没有原生 `AddSerialNode` / Qualifier / Power Window / Fusion 自动连线接口。

---

## 三步跑起来

### 1. 环境前提
- **DaVinci Resolve Studio**（推荐 `21.2.2+`；从 21.1 起外部 Python 脚本仅限 Studio 版）
- 打开 `首选项 → 系统 → 常规 → External scripting using`，设为 **Local**，保存后**重启 Resolve**
- Node.js `>=22`、Python `3.10+`（可选安装 `ffmpeg` / `ffprobe` 解锁 Tier 2 媒体工具）

### 2. 安装接入

```bash
dsh plugin --profile web add github:MokoKing666/dsh-davinci-qing
```

或从源码安装：

```bash
git clone https://github.com/MokoKing666/dsh-davinci-qing.git
cd dsh-davinci-qing

python scripts/setup_venv.py
python -m pip install -e agent-harness
python check_env.py --simulate
```

### 3. 像跟调色助理说话一样开始工作

- **A 路线**：*“把我导出的 `D:\Grades\6node_base.drx` 存进骨架库并先 `inspect` 看一眼结构；套到第 0 个片段后，用 `SetCDL` 把第 2 颗节点的 `slope` 推成 `'1.06 1.0 0.94'`，读回来确认。”*
- **B 路线**：*“用 `qing_color_dctl_node` 建一颗叫 `shot01_exp` 的 `exposure_wb` 参数化节点（带 UI 滑块）挂到第 2 颗节点上；看图偏暗了，帮我 `tweak` 把 `exposure_ev` 从 `0.3` 提到 `0.65`。”*
- **C 路线**：*“先 `probe_window` 看一眼达芬奇在不在前台，再 `dry_run` 给我看准备发哪些热键；确认后帮我按 `['CST_IN','BALANCE','EXP','LOOK','CST_OUT']` 建一串节点并打好标签。”*
- **21.2.2 协作**：*“用 `qing_official_describe_timeline` 在不打扰我的前提下扫一眼 V1/A1 和转写，再查一下这个工程有哪些远程渲染工作站。”*

---

## 常用配置项（`cordis.patch.yml`）

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `pythonPath` | `''` | Python 解释器路径；留空按 `.venv` → `python` → `python3` 自动探测 |
| `toolTimeoutMs` | `180000` | 单次工具调用超时（毫秒） |
| `startupTimeoutMs` | `60000` | Python 桥启动超时（毫秒） |
| `failOnStartupError` | `false` | 桥启动失败时是否阻断 DSH 加载 |
| `inlinePreviewImages` | `true` | 视觉模型下通过 DSH `attachments` 自动内联预览图 |
| `enableCliEscalation` | `true` | 允许 FFmpeg 导出、批量渲染与白名单 `cli_anything_exec` |
| `enableGuiAutomation` | `true` | 允许 `qing_color_gui_nodes` 在 `confirm_gui=true` 且前台为 Resolve 时发建节点热键 |
| `ffmpegPath` / `ffprobePath` | `''` | 可选覆盖路径；留空从 `PATH` 自动探测 |
| `env` | `{}` | 透传环境变量（例如 `{ QING_DAVINCI_FAKE: '1' }` 使用模拟器） |

## 配套文档与市场授权

- [`SKILL.md`](./SKILL.md) —— DSH 技能声明与工作流规范
- [`docs/TOOLS.md`](./docs/TOOLS.md) —— 76 个 `qing_*` 工具完整参数表（自动生成）
- [`docs/tool-schemas.json`](./docs/tool-schemas.json) —— 同源 JSON Schema
- [`docs/DETAIL.md`](./docs/DETAIL.md) —— 模块设计与安全细节
- [`docs/index.json`](./docs/index.json) —— DSH format-1 市场索引
- [`docs/manual-notes/`](./docs/manual-notes/) —— 基于《DaVinci Resolve 21.1 Reference Manual》（4351 页）整理的带页码笔记

This project authorizes [DSH Plugin](https://dsh-plugin.org/) to list this repository and display its plugin information.

---

<div align="center">

工具的边界在哪里，我们就想把可能性往前多推一厘米。

至于拿到这些工具以后怎么组合、怎么创造、怎么打破套路——那是创作者的自由。而把你能想到的路径尽可能铺在手边，是做工具的人该负的责任。

**把繁琐留给工具，把时间留给创作。无限进步。**

</div>
