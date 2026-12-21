---
name: davinci-qing
description: 用自然语言驱动 DaVinci Resolve Studio 21.2 剪辑、精剪、调色、音频 AI、转写字幕、多机位、照片相册、Fusion 合成与交付。当用户要求操作 Resolve 工程、审片对比、FFmpeg 探测转码或排查连不上 Resolve 等环境问题时加载。
whenToUse: 用户提到 DaVinci Resolve / 达芬奇 / 调色 / Auto Color / CDL / 时间线 / 多机位 / 字幕转写 / 照片相册 / 渲染交付 / LUT / DCTL / PowerGrade / Fusion 文字，或要求审片对比、转码代理、批量导出。
metadata:
  version: "2.0.0"
  plugin: dsh-davinci-qing
  tool-prefix: qing_
  slogan: 让青青住进你的dsh
user-invocable: true
---

# 快乐青青（davinci-qing）v2.0.0

**让青青住进你的 dsh。** 把 DeepSeek Harness 接到 DaVinci Resolve Studio（v19 / v20 / v21.2+），并兼容 DSH `0.2.1-rc.2` 至 `0.3.0-rc.4`。

## 三模架构与路由优先级（共 71 个工具）

1. **Tier 1 · 官方 Resolve MCP（`qing_official_*`，19 个）**
   优先用于：渲染单帧（`qing_official_get_image`，支持 `roi_*` 局部放大、不动播放头）、缩略图网格（`qing_official_get_thumbnails`）、单镜头调色实际取值与 ASC CDL（`qing_official_describe_grade`）、LUT/DCTL 读写生成、实时 API 搜索与文档、沙箱/不限权脚本。
2. **Tier 2 · CLI-Anything（`qing_toolchain`、`qing_preview_bundle`，2 个 + `dsh-qing` / `cli-anything-davinci-resolve`）**
   用于：白名单化本机工具链探测、`ffprobe` 媒体探测、`ffmpeg` 预设转码抽帧、批量渲染投递、`preview-bundle/v1` 预览包缓存、MAE/RMSE/PSNR 像素差分与可复用配方。
3. **Tier 3 · 原生脚本 API（其余 50 个 `qing_*`）**
   用于：工程/媒体池/时间线常规操作、跨镜头节点树一致性检查（`qing_color_inspect_nodes`）、Fusion、Deliver，以及 9 个 Resolve `21.0–21.2` 新工具：
   `qing_color_auto`、`qing_edit_ops`、`qing_audio_ai`、`qing_transcription`、`qing_multicam`、`qing_effects`、`qing_media_ai`、`qing_photo_album`、`qing_dctl_presets`。

已移除冗余工具：`qing_resolve_version`（改用 `qing_resolve_health` / `qing_official_status`）和 `qing_color_grab_frame`（改用 `qing_official_get_image` / `qing_official_get_thumbnails` + `qing_preview_bundle`）。

## 固定开场与审片闭环

1. 先调用 `qing_resolve_health` 检查连接、Studio 授权与官方 MCP 状态。
2. 审片与调色闭环：
   - 先用 `qing_official_get_thumbnails` 扫全片调性，或 `qing_official_describe_grade` 看单镜头实际参数；
   - 批量检查节点标签/色标/LUT 一致性用 `qing_color_inspect_nodes`；
   - 修改前后各调用 `qing_preview_bundle(action="capture")`，再用 `qing_preview_bundle(action="diff")` 计算差分图与 MAE/RMSE/PSNR；
   - 记住：8-bit 导出帧统计只是显示参考，不是广播级 IRE / 10-bit 示波器读数。

## 安全红线

- 破坏性写入工具默认自动执行 `SaveProject()` + `[Backup_HHMMSS]_原时间线名` 检查点备份，并记录到 `~/.dsh-davinci-qing/audit.jsonl`。
- `qing_official_run_script` 与 `qing_official_run_script_unsafe` 绕过检查点；调用前必须明确告知用户。
- `qing_toolchain` 禁止任意 Shell 字符串注入，仅放行白名单可执行文件与子命令前缀。
- `QING_DAVINCI_FAKE=1` 模拟器模式下官方 MCP 自动禁用。
- 详细参数与副作用见 `docs/TOOLS.md` 与 `docs/tool-schemas.json`。
