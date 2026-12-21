<div align="center">

<img src="docs/preview.svg" alt="dsh-davinci-qing preview" width="840" />

# 快乐青青 · `dsh-davinci-qing` v2.0.0

**让青青住进你的 dsh。**

把 DeepSeek Harness 接到 DaVinci Resolve Studio 21.2——从素材入库、精剪整理、调色审片到批量交付，尽量把重复操作留在后台，让你把注意力留给画面本身。

[简体中文](README.md) · [English](README.en.md) · [工具目录](docs/TOOLS.md) · [更新日志 / Release](https://github.com/MokoKing666/dsh-davinci-qing/releases)

</div>

---

## 为什么做 v2.0.0

上一版（`v1.0.6`）已经能帮创作者跑通不少重复活，但在实际使用里我们遇到了三个挺具体的问题：

1. **DSH `0.3.0-rc` 兼容卡住了**：旧版 `engines.dsh` 停在 `<0.3.0-0`，且工具入参里带着 101 处不被 DSH 严格 JSON Schema 子集接受的关键词（`minimum` / `maximum` / `anyOf` 等）。
2. **模型其实“看不见”自己导出的帧**：旧桥接层在读取 MCP 结果时只留了文本块，把 `get_image` 和 `get_thumbnails` 返回的图像直接丢了；TS 壳也没有接通 DSH 原生附件内联。
3. **三条通道混在一起，职责不够清晰**：官方 Resolve MCP（`ResolveMCP.exe`）已经提供了高质量的单帧渲染、缩略图网格和调色参数读取，但旧版同时留着功能重叠的包装；而 Resolve 21.0–21.2 新增的一批实用能力（Auto Color、原生 CDL、精剪删空隙/静音、音频 AI、转写字幕、多机位、照片相册、DCTL 校验），以及 FFmpeg/FFprobe 批处理、预览包缓存与前后像素对比，还没有统一进同一套流程。

所以在 **v2.0.0**，我们老老实实重做了分工：能交给官方的交给官方，官方做不到的交给 CLI-Anything，这两层覆盖不到的再由原生脚本 API 补上。

## 三模架构：谁最擅长，就交给谁

`dsh-davinci-qing` 现在按一条明确的优先级来路由，共 **71 个工具**（并保留去重后的清晰边界）：

| 层级 | 通道 | 数量 | 负责什么 |
| --- | --- | --- | --- |
| **Tier 1 · 官方优先** | 官方 Resolve MCP（`qing_official_*`） | 19 | 覆盖官方 18 项能力：不移动播放头渲染单帧（支持 `roi_*` 局部放大）、缩略图网格、单镜头实际调色参数与 ASC CDL（`describe_grade`）、LUT/DCTL 读写与生成、沙箱/完全权限脚本、实时 API 存根与文档、Extras 包 |
| **Tier 2 · CLI-Anything** | `qing_toolchain` / `qing_preview_bundle` + `agent-harness`（`dsh-qing` / `cli-anything-davinci-resolve`） | 2 | 白名单化探测 Resolve / FFmpeg / FFprobe / uv；预设式 FFmpeg 转码抽帧与批量渲染投递；`preview-bundle/v1` 指纹缓存、8-bit 像素统计、MAE/RMSE/PSNR 前后对比差分图与可复用配方 |
| **Tier 3 · 原生脚本 API** | 其余 `qing_*`（含 9 个 Resolve 21.0–21.2 新工具） | 50 | 工程总览、媒体池智能分箱/元数据/子剪辑、时间线精剪（`qing_edit_ops`）、多机位（`qing_multicam`）、效果栈（`qing_effects`）、音频 AI（`qing_audio_ai`）、转写与自动字幕（`qing_transcription`）、素材 AI 与选中项（`qing_media_ai`）、照片相册（`qing_photo_album`）、DCTL 校验与快导（`qing_dctl_presets`）、Auto Color 与原生 CDL（`qing_color_auto`）、跨镜头节点一致性检查、Fusion 与 Deliver 队列 |

### 这次减掉了什么

为了不让模型在两个差不多的工具之间反复犹豫，我们主动删掉了两个冗余工具：

- 删除 `qing_resolve_version` → 由 `qing_resolve_health` / `qing_official_status` 统一给出。
- 删除 `qing_color_grab_frame` → 单帧与缩略图网格走官方 `qing_official_get_image` / `qing_official_get_thumbnails`；前后对比、缓存与配方走 `qing_preview_bundle`（官方 MCP 不可用时自动退回 Resolve 21.2 原生 `ExportFrame`）。
- 保留 `qing_color_inspect_nodes`，但定位收窄为**跨时间线批量检查节点标签/色标/LUT 一致性**；单镜头实际参数与 CDL 优先走 `qing_official_describe_grade`。

## 为创作者守住的几件事

- **四重安全护栏**：所有批量写入/覆盖类工具在执行前都会先 `SaveProject()` 并复制 `[Backup_HHMMSS]_原时间线名` 作为检查点；预检拦截越界轨道、锁定轨道与缺失文件；覆盖前尽量回读原值；所有变异操作写入 `~/.dsh-davinci-qing/audit.jsonl`。
- **把图片真正递到模型眼前**：在支持视觉输入且提供 `attachments` 服务的 DSH `0.3.x` 宿主中，`qing_official_get_image`、`qing_official_get_thumbnails` 与 `qing_preview_bundle` 会把图片原生内联为 `ImageBlock`；如果是纯文本模型或关闭了 `inlinePreviewImages`，则安静退回文本和文件路径。
- **不说大话的像素统计**：导出帧附带的死白/死黑占比、亮度分位、饱和度与 MAE/RMSE/PSNR 差分都来自 **8-bit 显示参考图**。它们适合帮你快速判断方向和变化幅度，**不是广播级示波器 IRE 或 10-bit 码值**；最终曝光判断请一定回到 Resolve 的波形图与 Parade。
- **零任意 Shell 注入**：`qing_toolchain` 只允许白名单里的 `ffmpeg`、`ffprobe`、`ResolveMCP` 与固定子命令前缀，用 argv 列表执行，不拼 Shell 字符串。
- **老版本友好降级**：DSH 侧 `failOnStartupError` 默认 `false`，缺 Python 依赖时只告警不拖垮宿主；Resolve 低于 21.2 的接口会返回清晰的 `unsupported` 中文提示。

## DSH `0.3.0-rc` 兼容细节

- `engines.dsh`: `">=0.2.1-rc.2 <0.4.0-0"`（同时兼容 `0.2.2-rc.5` 与 `0.3.0-rc.4`，排除 `0.4.0-rc.1`）
- `peerDependencies["@deepseek-ai/dsh-tools"]`: `">=0.1.0 <0.4.0-0"`
- 全量 71 个工具的 `input_schema` 均由 `lib/resolve_bridge.py` 清洗为 DSH 严格 JSON Schema 子集（`minimum`/`maximum`/`minLength` 等折入 `description`，`anyOf` 转为合规 `oneOf`），`npm run check:spec` 自动门禁校验为 0 违规。
- `systemPrompt.section` 显式设置 `interpolate: false`，防止模板变量扫描误伤；`SKILL.md` 通过可选的 `ctx.get('skills')` 注册；每个工具都带有安全的 `presentCall(args)` 视图描述。
- 新增 format-1 市场索引 [`docs/index.json`](docs/index.json)。

## 快速开始

### 1. 获取仓库与安装依赖

```bash
git clone https://github.com/MokoKing666/dsh-davinci-qing.git
cd dsh-davinci-qing

# 推荐建立独立 .venv 并安装 Python 依赖
python scripts/setup_venv.py

# 或直接安装到当前解释器
python -m pip install -r requirements.txt

# 安装 Tier 2 CLI-Anything 命令行（dsh-qing / cli-anything-davinci-resolve）
python -m pip install -e agent-harness
```

### 2. 在 DaVinci Resolve Studio 中开启外部脚本

打开 `首选项 → 系统 → 常规 → External scripting using`，设为 **Local**，然后**重启 Resolve**。

> 注意：从 Resolve 21.1 起，Blackmagic 仅在 **DaVinci Resolve Studio** 上支持外部 Python 脚本（免费版仅限内置控制台 Lua）。

### 3. 自检与 CLI 使用

```bash
# 离线模拟器自检（不需要打开真实 Resolve）
python check_env.py --simulate

# 连接本机 Resolve 自检
python check_env.py

# CLI-Anything 命令行（交互 REPL 或结构化 JSON）
cli-anything-davinci-resolve
cli-anything-davinci-resolve --json toolchain discover
cli-anything-davinci-resolve --json media probe path/to/clip.mov
cli-anything-davinci-resolve --json preview diff before.png after.png --out diff.png
```

Node 侧也提供了轻量入口 `dsh-qing` 与 `cli-anything-davinci-resolve`（见 `package.json` `bin` 字段）。

## 坦白说，这些限制依然存在

1. **`qing_official_run_script` 与 `run_script_unsafe` 会绕过检查点**：它们是官方 MCP 提供的直通脚本通道，调用前请确认自己清楚影响范围。
2. **模拟器模式下禁用官方 MCP**：设置 `QING_DAVINCI_FAKE=1` 时插件承诺不触碰真实 Resolve，因此官方 MCP 通道会自动关闭。
3. **没有撤销栈**：Resolve 脚本 API 无法像界面那样 `Ctrl+Z` 回滚，所以请尽量不要关闭自动检查点备份。
4. **Fusion 节点连线与限定器/跟踪**：脚本 API 目前依然无法自动把新加的 Fusion 节点连到 `MediaOut`，也无法直接操作 HSL Qualifier 或 Power Window 跟踪；插件会在返回里诚实标出 `connected_to_output`。

## 常用配置项（`cordis.patch.yml`）

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `pythonPath` | `''` | Python 解释器路径；留空按 `.venv` → `python` → `python3` 自动探测 |
| `toolTimeoutMs` | `180000` | 单次工具调用超时（毫秒） |
| `startupTimeoutMs` | `60000` | Python 桥启动超时（毫秒） |
| `failOnStartupError` | `false` | 桥启动失败时是否阻断 DSH 加载 |
| `inlinePreviewImages` | `true` | 是否在视觉模型下通过 DSH `attachments` 自动内联预览图 |
| `enableCliEscalation` | `true` | 是否允许 FFmpeg 导出、批量渲染与 `cli_anything_exec` |
| `ffmpegPath` / `ffprobePath` | `''` | 可选覆盖路径；留空从 `PATH` 自动探测 |
| `env` | `{}` | 透传环境变量（例如 `{ QING_DAVINCI_FAKE: '1' }` 使用模拟器） |

## 仓库结构

- `src/index.ts` / `dist/index.js` —— Cordis 插件壳、DSH `0.3.x` 集成与原生 `ImageBlock` 内联
- `lib/resolve_bridge.py` / `lib/server.py` —— 常驻 JSON-RPC 桥与独立 MCP 服务端
- `lib/modules/` —— 三模业务模块（含 `official_tools.py`、`toolchain_tools.py`、`preview_bundle_tools.py`、`resolve21_tools.py`、`image_utils.py`）
- `agent-harness/` —— PEP 420 标准 CLI-Anything 包（`cli_anything.davinci_resolve`）
- `bin/dsh-qing.mjs` —— Node CLI 转发入口
- `docs/` —— [`TOOLS.md`](docs/TOOLS.md)、[`tool-schemas.json`](docs/tool-schemas.json)、[`DETAIL.md`](docs/DETAIL.md)、[`index.json`](docs/index.json) 与手册笔记

---

<div align="center">

如果它帮你省下了哪怕半小时整理素材、比对调色或者反复点导出的时间，那就是它存在的意义。

**把繁琐留给工具，把时间留给创作。无限进步。**

</div>
