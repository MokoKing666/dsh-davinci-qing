---
name: davinci-qing
description: 用自然语言驱动 DaVinci Resolve Studio 21.2.2 剪辑、调色节点实验室（SetCDL / DRX 骨架库 / 参数化 DCTL 热更新节点 / 可选热键建节点）、音频 AI、转写字幕、多机位、照片相册、复合片段、Fusion 合成与交付。
whenToUse: 用户提到 DaVinci Resolve / 达芬奇 / 调色节点 / SetCDL / DRX / DCTL / Auto Color / 时间线 / CompoundClip / 项目库 / 远程渲染 / 字幕转写 / 交付，或要求审片对比、转码代理、批量导出。
metadata:
  version: "2.1.0"
  plugin: dsh-davinci-qing
  tool-prefix: qing_
  slogan: 让青青住进你的dsh
user-invocable: true
---

# 快乐青青（davinci-qing）v2.1.0

**让青青住进你的 dsh。** 把 DeepSeek Harness 接到 DaVinci Resolve Studio `21.2.2.9`，兼容 DSH `0.2.1-rc.2` 至 `0.3.0-rc.4`。

## 三模架构 + Color Node Lab（共 76 个工具）

1. **Tier 1 · 官方 Resolve MCP（20 个 `qing_official_*`）**
   完整对齐 Resolve `21.2.2.9` 官方 19 项能力：含新增的 `qing_official_describe_timeline`、升级后的 `qing_official_scripting_docs`（对接官方 `get_docs` + `SKILLS.md`）、`qing_official_describe_grade(layer=...)`、`get_image`（含 ROI）、`get_thumbnails`、LUT/DCTL（`MCP/name.dctl` 自动热更新）、Python 3.14 沙箱/完全权限脚本。
2. **Tier 2 · CLI-Anything（2 个工具 + `dsh-qing` / `cli-anything-davinci-resolve`）**
   `qing_toolchain`（白名单化工具链探测、`ffprobe`/`ffmpeg` 预设导出、批量渲染投递）与 `qing_preview_bundle`（`preview-bundle/v1` 缓存、8-bit 像素统计、MAE/RMSE/PSNR 差分与配方）。
3. **Tier 3 · 原生脚本 API + Color Node Lab（54 个）**
   - **A 路线**：`qing_color_auto`（新增 `set_cdl` / `batch_set_cdl` / `reset_cdl` 逐节点数值调色）+ `qing_color_drx_library`（`.drx` 骨架库、XML 检查对比与带 `.bak` 的安全字段补丁）
   - **B 路线**：`qing_color_dctl_node`（6 套参数化 DCTL 原型 + `DEFINE_UI_PARAMS` + `.params.json` sidecar + `ValidateDCTL` + 热更新挂载）
   - **C 路线**：`qing_color_gui_nodes`（显式 `confirm_gui=true` + 强校验前台为 Resolve 的 `Alt+S`/`Alt+P`/`Alt+L`/`Shift+S`/`Alt+O` 热键建节点宏，支持 `append_node_chain` 建完即打标签和色标）
   - **Resolve 21.2.1–21.2.2 新工具**：`qing_compound_project`（`CompoundClip`、`ProjectLibrary`、`SetStart`/`SetEnd`、`DecomposeInPlace`、`Folder.SetName`、UniqueId 检索、远程渲染工作站）
   - 其余 9 个 21.0–21.2 聚合工具 + 媒体池/时间线/跨镜头节点一致性检查（`qing_color_inspect_nodes`）/Fusion/Deliver。

## 诚实边界与安全红线

- Resolve `21.2.2.9` 官方 `Graph` API 仍未开放 `AddSerialNode`；A+B+C 三条路线分别对应原生 `SetCDL`+DRX 骨架、参数化 DCTL 热更新节点、以及显式确认的热键建节点宏。
- 破坏性写入默认自动 `SaveProject()` + `[Backup_HHMMSS]_原时间线名`；`qing_color_gui_nodes` 必须显式传 `confirm_gui=true` 且强校验前台窗口是 DaVinci Resolve。
- `.drx` 的 `Body` / `EffectFiltersBA` 等未公开二进制字段拒绝改写，绝不伪造二进制 `.drx`。
- 8-bit 导出帧统计与 MAE/RMSE/PSNR 仅作显示参考，不是广播级 IRE / 10-bit 示波器读数。
