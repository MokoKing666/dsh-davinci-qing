<div align="center">

<img src="docs/preview.svg" alt="dsh-davinci-qing preview" width="860" />

# 快乐青青 · `dsh-davinci-qing`

**让青青住进你的 dsh。**

<p>
  <a href="https://github.com/MokoKing666/dsh-davinci-qing/releases/tag/v2.0.0"><img src="https://img.shields.io/badge/release-v2.0.0-0ea5e9?style=flat-square" alt="Release v2.0.0" /></a>
  <img src="https://img.shields.io/badge/DSH-0.2.1%E2%80%930.3.0--rc.4-22c55e?style=flat-square" alt="DSH compatibility" />
  <img src="https://img.shields.io/badge/DaVinci%20Resolve-Studio%2021.2-f97316?style=flat-square" alt="DaVinci Resolve Studio 21.2" />
  <img src="https://img.shields.io/badge/tools-71%20(Tri--Mode)-6366f1?style=flat-square" alt="71 Tri-Mode Tools" />
  <img src="https://img.shields.io/badge/license-MIT-64748b?style=flat-square" alt="MIT License" />
</p>

**[简体中文](README.md) · [English](README.en.md) · [工具目录](docs/TOOLS.md) · [设计细节](docs/DETAIL.md) · [Release](https://github.com/MokoKing666/dsh-davinci-qing/releases)**

</div>

---

## 你有没有过这样的深夜？

凌晨一点，剪辑台前还开着三个文件夹：

- 200 多条素材等着按机位和日期分箱，写场景、写镜号、改元数据；
- 时间线里一堆空隙、静音段和多机位同步等着一点点抠；
- 调色节点树套完 `.drx`，你切到波形图、截图、再切回聊天框问 AI“高光是不是有点爆了”——**结果 AI 压根没看见那张图。**

其实我们一直在想一件事：**真正把剪辑师熬累的，往往不是决定“这一刀切在哪个呼吸上”，也不是思考“这一帧到底想要冷一点还是暖一点”，而是那些重复了成千上万次的体力活。**

如果有一天，我们把 DaVinci Resolve Studio 真正连上 AI——不是停留在聊天框里给你念教程，而是像给你的剪辑台配了一位 24 小时待命、手稳心细、**而且每次动手前都会先帮你复制一份备份时间线**的 DIT 助理——这到底能把后期体验推到哪一步？

这就是 **快乐青青（`dsh-davinci-qing`）v2.0.0** 想回答的问题。

---

## 这一次，我们把整个架构拆开重来

上一版（`v1.0.6`）已经跑通了双通道，但当我们真的拿它往更深处压的时候，三个硬伤暴露得特别彻底：

1. **DSH `0.3.0-rc` 直接把门关上了**：旧版 `engines.dsh` 卡在 `<0.3.0-0`，更夸张的是，工具参数里躺着 **101 处** DSH 严格 JSON Schema 子集不认的关键词（`minimum` / `maximum` / `anyOf` 等），插件加载阶段就可能被拒之门外。
2. **模型其实一直是“盲审”的**：以前 `get_image` 和 `get_thumbnails` 虽然辛辛苦苦把图渲染出来了，但桥接层只拿了第一段文本，**把图像块直接丢掉了**；TS 壳也没有接通 DSH 原生附件内联——说白了，之前我们一直在让它“盲猜画面”。
3. **三条通道混在一起，工具越堆越重**：官方 `ResolveMCP.exe` 已经把单帧渲染、缩略图网格和调色参数读取做得很强了，旧版却还留着重叠的包装；而 **Resolve 21.0–21.2** 新开放的 Auto Color、原生 CDL、波纹删静音、音频 AI、转写字幕、多机位、照片相册、DCTL 校验，再加上 **FFmpeg / FFprobe** 转码探测和前后像素对比，全都还没打通。

所以这一次，我们没有简单叠功能，而是做了一次挺彻底的拆解和重组：

> **能交给官方的，老老实实交给官方；官方做不到的，让 CLI-Anything 顶上；这两层还覆盖不到的，再由原生脚本 API 兜底。**

---

## 三模架构：71 个工具，各司其职

```text
DeepSeek Harness (DSH 0.2.1-rc.2 – 0.3.0-rc.4)
   │  tools + skills (davinci-qing) + systemPrompt (interpolate: false) + ImageBlock
   ▼
dist/index.js  (Cordis TS 壳：只做转发、内联附件与安全降级，不重复写业务)
   │  stdio JSON-RPC
   ▼
lib/resolve_bridge.py  (常驻 Python 桥：71 个工具单源 Schema，DSH 严格子集 0 违规)
   ├── Tier 1 · 官方 Resolve MCP（ResolveMCP.exe · 19 个 qing_official_*）
   │      ↳ 渲染单帧（含 ROI 局部放大，不动播放头）、缩略图网格、单镜头 describe_grade / CDL、
   │        DCTL/LUT 读写与函数生成 .cube、沙箱/完全权限脚本、实时 API 存根检索与文档、Extras 包
   │
   ├── Tier 2 · CLI-Anything（2 个工具 + agent-harness / dsh-qing / cli-anything-davinci-resolve）
   │      ↳ 白名单化工具链探测（Resolve/MCP/FFmpeg/FFprobe/uv）、FFprobe 探测、预设式 FFmpeg 转码抽帧、
   │        批量渲染投递、preview-bundle/v1 指纹缓存、MAE/RMSE/PSNR 像素差分与可复用配方
   │
   └── Tier 3 · 原生脚本 API（50 个，含 9 个 Resolve 21.0–21.2 新工具）
          ↳ 媒体池智能分箱与元数据闭环、时间线精剪（qing_edit_ops）、多机位（qing_multicam）、
            效果栈（qing_effects）、音频 AI（qing_audio_ai）、转写与自动字幕（qing_transcription）、
            素材 AI 与选中项（qing_media_ai）、照片相册（qing_photo_album）、DCTL 校验快导（qing_dctl_presets）、
            Auto Color 与原生 CDL（qing_color_auto）、跨镜头节点一致性审计、Fusion 与 Deliver 队列
```

### 我们还主动做了一次“减法”

做工程最怕什么？怕“舍不得删”。当两个工具干同一件事，AI 反而会在路口犹豫。所以在 v2.0.0，我们删掉了两个冗余工具：

- **移除 `qing_resolve_version`** → 统一由 `qing_resolve_health` / `qing_official_status` 给出。
- **移除 `qing_color_grab_frame`** → 单帧与缩略图网格走官方 `qing_official_get_image` / `qing_official_get_thumbnails`；需要缓存、配方与前后差分对比时走 `qing_preview_bundle`（官方 MCP 不可用时，会自动退回 Resolve 21.2 原生 `ExportFrame`）。
- **收窄 `qing_color_inspect_nodes`** → 专门负责**跨时间线批量检查节点标签、色标与 LUT 是否统一**；只看单个镜头的实际调色参数与 ASC CDL，优先交给官方 `qing_official_describe_grade`。

---

## 太夸张了，但真的做到了：几个核心体验升级

### 1. 画面，终于真的递到模型眼前了
在支持视觉输入、且提供 `attachments` 服务的 DSH `0.3.x` 环境里，只要调用 `qing_official_get_image`、`qing_official_get_thumbnails` 或 `qing_preview_bundle`，插件就会把渲染出来的图**原生内联成 `ImageBlock`**。它不需要你再手动截图拖进对话框——改之前抓一张、改之后再抓一张，`preview_bundle(action="diff")` 直接给你算出 **MAE / RMSE / PSNR / 变化像素占比**，外加一张放大差分图。如果当前是纯文本模型，或者你关掉了 `inlinePreviewImages`，它也会安安静静退回文本和本地路径，绝不报错。

### 2. 把 Resolve 21.0–21.2 真正搬上桌
这一次新增的 9 个聚合工具，几乎把 21 系列最实用的新接口都接齐了：
- **Auto Color & CDL（`qing_color_auto`）**：批量套用、开关、清除 Auto Color，并原生读取节点 `GetCDL`；
- **精剪连招（`qing_edit_ops`）**：一键删空隙、波纹删静音、加转场、设淡入淡出与变速、批量复制属性、控制遮幅；
- **音频 AI（`qing_audio_ai`）**：响度标准化、EBU R128 / BS.1770 电平分析、轨道/片段级 AI 人声隔离、音频分类、语音生成；
- **转写与字幕（`qing_transcription`）**：说话人识别转写、读写/清空转写、一键生成字幕轨并查进度；
- **多机位 & 效果栈（`qing_multicam` / `qing_effects`）**：建多机位、智能切镜、展平、波形/时间码自动对齐，以及查询/增删 ResolveFX 与音频效果；
- **素材 AI、照片相册与 DCTL 快导（`qing_media_ai` / `qing_photo_album` / `qing_dctl_presets`）**：去运动模糊、人脸/高精度智能检索、场记板识别、21.1.2 照片相册工作流、原生 `ValidateDCTL` / `EncryptDCTL` 与纯音频/快速导出。

### 3. CLI-Anything：跳出单个 GUI 的边界
除了 MCP 工具，我们还按标准 PEP 420 规范打包了 `agent-harness`（同时提供 Node 入口 `bin/dsh-qing.mjs`）。在终端里直接敲 `dsh-qing` 或 `cli-anything-davinci-resolve`，既可以进交互式 REPL，也能加 `--json` 给任意 Agent 做自动化编排：
- 严格白名单，只允许 `ffmpeg`、`ffprobe`、`ResolveMCP` 与固定子命令前缀，全部 argv 列表执行，**零任意 Shell 注入**；
- 预设化导出 `h264_review`、`h264_master`、`prores_proxy`、`prores_422`、`dnxhr_lb`、`audio_wav`、`still_png`，连素材色彩空间和编码都能在进 Resolve 前先用 `ffprobe` 探明白。

---

## 实测说话，不玩虚的

我们很讨厌“参数写得天花乱坠，一跑全报错”的工具。v2.0.0 推上来之前，我们在本地把能测的门禁一项项全跑了一遍：

| 验证项目 | 环境 / 方式 | 实测结果 |
| --- | --- | --- |
| **实时 DSH `0.3.0-rc.4` + Cordis `4.2.1` 组合启动** | 独立目录安装真实 `@deepseek-ai/dsh-tools@0.3.0-rc.4` 与 `dsh-system-prompt@0.3.0-rc.4` | **71/71 工具全部通过注册与校验**，`SystemPrompt.assemble()` 真实渲染 `Tri-Mode routing`（`interpolate: false`），`skills` 注册 `davinci-qing`，dispose 后干净归零 `71 → 0` |
| **Schema 严格子集门禁（`check:spec` / `check:schema`）** | 自动化扫描全量注册定义 | `101` 处旧违规全部清零 → **0 违规**；`presentCall({})` 全通过；22 项包规范检查全过 |
| **官方 MCP 接口对齐（`check:official`）** | 本机真实 `ResolveMCP.exe --dump-tools` | **18 / 18** 官方能力完全对齐，修复中文 Windows 下 GBK stderr 解码报错 |
| **全工具冒烟 / 降级 / 壳层 / 完整性审查** | `QING_DAVINCI_FAKE=1` 模拟器 + Node.js | `test:smoke` **80 用例 0 崩溃**、`test:degrade` 通过、`test:shell` 含 `ImageBlock` 内联通过、`audit_features.py` **24 个 Python 文件 0 占位符/孤岛**、`check_manifest.py` **89 个跟踪文件全对齐** |
| **CLI-Anything 子进程 E2E** | `CLI_ANYTHING_FORCE_INSTALLED=1` + 本机真实 `ffmpeg` / `ffprobe` | **6/6 通过**（任意目录运行 + 真实音视频生成/探测/转码/抽帧往返） |

> **也顺手抓出并修掉了 4 个真坑**：实测 `dsh-system-prompt@0.3.0-rc.4` 时，我们抓到 `section()` 读的是 `text` 而不是 `content`（要是只跑假 mock，这个静默空提示的 bug 根本藏得死死的）；同时顺手修掉了 Node `existsSync()` 对 Microsoft Store Python 别名误报 `false`、中文 Windows 下 `reg.exe` / `ResolveMCP.exe` 解码崩线程、以及 `find_item_by_index` 报错写死 `video` 轨道的问题。

---

## 四重安全底线，以及几句坦白的话

Resolve 的外部脚本操作**没有 Ctrl+Z 撤销栈**——这一点我们绝不含糊。所以所有批量删改与调色覆盖工具，默认都会走完四道护栏：

1. **自动检查点**：动手前强制 `SaveProject()` 并复制 `[Backup_HHMMSS]_原时间线名`；备份建不出来就拒绝执行。
2. **Pre-flight 预检**：轨道越界、轨道锁定、`.cube`/`.drx` 文件缺失、输出重名，全部在真正碰工程之前拦下来，并给你可照做的中文 `hint`。
3. **覆盖前回读**：挂 LUT 回读被覆盖的 `replaced_luts`，切换节点状态回读 `previous_enabled`。
4. **审计日志**：每次检查点与写入都追加记录到 `~/.dsh-davinci-qing/audit.jsonl`。

**同时，这些限制今天依然存在，我们如实写在这里：**
- **自动化验证口径说明**：以上自动化测试跑在 `QING_DAVINCI_FAKE=1` 模拟器、真实 `ResolveMCP.exe --dump-tools`、真实 `ffmpeg`/`ffprobe` 与真实 `DSH 0.3.0-rc.4` npm 包上；**本轮未在运行中的 DaVinci Resolve GUI 真实工程上做端到端写入测试**（全局 Python 未装 `pytest`，CLI 侧由标准库 `unittest` 全量覆盖）。
- **截图不是示波器**：导出帧附带的死白/死黑占比、亮度分位与 MAE/RMSE/PSNR 都基于 **8-bit 显示参考图**，只能帮你快速看方向和变化幅度，**不能当广播级 IRE 或 10-bit 码值**。精确过冲判断，请一定要回到 Resolve 的波形图（开 `Extents`）与 Parade。
- **两个官方脚本工具会绕过检查点**：`qing_official_run_script` 与 `qing_official_run_script_unsafe` 属于直通脚本通道，调用前请务必确认影响范围。
- **模拟器模式下隔离官方 MCP**：开着 `QING_DAVINCI_FAKE=1` 时官方 MCP 会自动禁用，避免误碰你的真实工程。
- **官方 API 还没放开的地方**：限定器（Qualifier）取色、Power Window 绘制、Tracker 解算以及 Fusion 新节点的自动连线（`AddTool` 仍需手动接 `MediaOut`，工具会诚实返回 `connected_to_output`）。

---

## 三步跑起来

### 1. 环境前提
- **DaVinci Resolve Studio**（推荐 `21.1+` / `21.2`；从 21.1 起外部 Python 脚本仅限 Studio 版，免费版只开放控制台 Lua）
- 打开 `首选项 → 系统 → 常规 → External scripting using`，设为 **Local**，保存后**重启 Resolve**
- Node.js `>=22`、Python `3.10+`（可选安装 `ffmpeg` / `ffprobe` 解锁 Tier 2 媒体工具）

### 2. 一键接入 DSH

```bash
dsh plugin --profile web add github:MokoKing666/dsh-davinci-qing
```

或者从源码克隆安装：

```bash
git clone https://github.com/MokoKing666/dsh-davinci-qing.git
cd dsh-davinci-qing

# 推荐创建独立 .venv 并安装 Python 依赖
python scripts/setup_venv.py

# 安装 Tier 2 CLI-Anything 命令行（dsh-qing / cli-anything-davinci-resolve）
python -m pip install -e agent-harness

# 离线模拟器自检（不用打开 Resolve 也能先验全链路）
python check_env.py --simulate
```

> Windows 上若用 Microsoft Store 版 Python，`cli-anything-davinci-resolve.exe` 所在脚本目录可能默认不在 `PATH` 中，可以直接用 `node bin/dsh-qing.mjs` 或 `python -m cli_anything.davinci_resolve`。

### 3. 像跟剪辑助理说话一样开始工作

- **素材整备**：*“先扫描 `D:\Shoot\2026_Film` 里有什么，按机位自动分箱导入，再建一条 1080×1920 25fps 的竖屏时间线。”*
- **精剪 + 转写**：*“帮我把当前时间线删掉空隙、做一下音频转写并生成字幕轨，再看看 EBU R128 响度。”*
- **调色审片闭环**：*“先用 `qing_official_get_thumbnails` 扫一眼整条时间线的调性，再用 `qing_preview_bundle` 拍下当前基准帧；套完 `Kodak2383.drx` 后再拍一张做 diff，给我看变化有多大。”*
- **安全交付**：*“用 `ffprobe` 先探一下源片色彩空间，再把当前时间线用 `H.265 Master` 入队到 `D:\Exports`，同名文件策略设成 `unique`。”*

---

## 常用配置项（`cordis.patch.yml`）

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `pythonPath` | `''` | Python 解释器路径；留空按 `.venv` → `python` → `python3` 自动探测 |
| `toolTimeoutMs` | `180000` | 单次工具调用超时（毫秒） |
| `startupTimeoutMs` | `60000` | Python 桥启动超时（毫秒） |
| `failOnStartupError` | `false` | 桥启动失败时是否阻断 DSH 加载 |
| `inlinePreviewImages` | `true` | 是否在视觉模型下通过 DSH `attachments` 自动内联预览图 |
| `enableCliEscalation` | `true` | 是否允许 FFmpeg 导出、批量渲染与白名单 `cli_anything_exec` |
| `ffmpegPath` / `ffprobePath` | `''` | 可选覆盖路径；留空从 `PATH` 自动探测 |
| `env` | `{}` | 透传环境变量（例如 `{ QING_DAVINCI_FAKE: '1' }` 切换内置模拟器） |

## 配套文档与市场授权

- [`SKILL.md`](./SKILL.md) —— DSH 技能声明、三模路由优先级与工作流
- [`docs/TOOLS.md`](./docs/TOOLS.md) —— 71 个 `qing_*` 工具完整参数与副作用表（自动生成）
- [`docs/tool-schemas.json`](./docs/tool-schemas.json) —— 同源 JSON Schema
- [`docs/DETAIL.md`](./docs/DETAIL.md) —— 模块设计与安全细节
- [`docs/index.json`](./docs/index.json) —— DSH format-1 市场索引
- [`docs/manual-notes/`](./docs/manual-notes/) —— 基于《DaVinci Resolve 21.1 Reference Manual》（4351 页）整理的带页码笔记

This project authorizes [DSH Plugin](https://dsh-plugin.org/) to list this repository and display its plugin information.

---

<div align="center">

有时候我们也会问自己：如果工具和 AI 越来越强，那人类创作者的意义是什么？

我想，答案其实很简单——技术能帮我们省下整理素材、对齐轨道、反复导出的成百上千个小时；但镜头里那一瞬间的呼吸、双眼看到的温度、以及你为什么想把这个故事讲给世界听，**永远属于你。**

如果 `dsh-davinci-qing` 能帮你多留出哪怕一个不用熬夜点导出的夜晚，那这一次重构就值了。

**把繁琐留给工具，把时间留给创作。无限进步。**

</div>
