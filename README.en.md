<div align="center">

<img src="docs/preview.svg" alt="dsh-davinci-qing preview" width="860" />

# Happy Qingqing · `dsh-davinci-qing`

<p>
  <a href="https://github.com/MokoKing666/dsh-davinci-qing/releases/tag/v2.1.1"><img src="https://img.shields.io/badge/release-v2.1.1-0ea5e9?style=flat-square" alt="Release v2.1.1" /></a>
  <img src="https://img.shields.io/badge/DSH-0.2.1%E2%80%930.4.0--rc.1-22c55e?style=flat-square" alt="DSH compatibility" />
  <img src="https://img.shields.io/badge/DaVinci%20Resolve-Studio%2021.2.2-f97316?style=flat-square" alt="DaVinci Resolve Studio 21.2.2" />
  <img src="https://img.shields.io/badge/tools-76%20(Tri--Mode%20%2B%20Node%20Lab)-6366f1?style=flat-square" alt="76 Tools" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MITNC--1.0-64748b?style=flat-square" alt="MITNC-1.0 License" /></a>
</p>

**[简体中文](README.md) · [English](README.en.md) · [Tool Catalog](docs/TOOLS.md) · [Details](docs/DETAIL.md) · [Releases](https://github.com/MokoKing666/dsh-davinci-qing/releases)**

</div>

---

Tri-Mode + **Color Node Lab** DeepSeek Harness (DSH) plugin for **DaVinci Resolve Studio `21.2.2.9`**, compatible with DSH **`0.2.1-rc.2` through `0.4.0-rc.1`** (`>=0.2.1-rc.2 <0.5.0-0`).

## Color Node Lab (v2.1.0): Paths A + B + C

DaVinci Resolve `21.2.2.9`'s official `Graph` API still does not expose `AddSerialNode` / `AddParallelNode` / `AddLayerNode`. Rather than limiting users to baked `.cube` LUTs, `v2.1.0` ships all three viable paths and lets creators choose:

1. **Path A — Per-Node `SetCDL` + DRX Skeleton Library**:
   - `qing_color_auto` adds `set_cdl` / `batch_set_cdl` / `reset_cdl` using Resolve `21.2.2`'s exact `CDL` TypedDict (`NodeIndex` int, `Slope`/`Offset`/`Power` strings, `Saturation` float) with readback.
   - `qing_color_drx_library` manages real user-exported `.drx` templates (`list`, `inspect`, `save_template`, `apply_template`, `delete_template`, `diff_xml`, and backed-up `patch_xml_field` that refuses proprietary binary blobs like `Body` / `EffectFiltersBA`).
2. **Path B — Parametric Live-Updating DCTL Shader Nodes (`qing_color_dctl_node`)**:
   - 6 readable GPU shader archetypes (`exposure_wb`, `contrast_pivot`, `primary_cdl`, `split_tone`, `vignette`, `film_curve`) with optional `DEFINE_UI_PARAMS` sliders and `.params.json` sidecars for surgical `tweak` updates.
   - Backed by Resolve `21.2.2`'s official `write_dctl` hot-reload behavior (`Graph.SetLUT(nodeIndex, "MCP/name.dctl")` updates automatically on subsequent writes), plus `ValidateDCTL` and `RefreshLUTList`.
3. **Path C — Opt-In Color Page Hotkey Node Builder (`qing_color_gui_nodes`)**:
   - Zero-dep Windows `ctypes` `SendInput` (macOS `osascript`, Linux `xdotool`) sending `Alt+S`/`Alt+P`/`Alt+L`/`Shift+S`/`Alt+O` and `append_node_chain` (creates blank nodes, verifies `GetNumNodes()`, then labels/colors via native API).
   - Guarded by `enableGuiAutomation`, mandatory per-call `confirm_gui=true` (or `dry_run=true`), and strict foreground-window verification (`DaVinci Resolve`).

## Full DaVinci Resolve `21.2.2.9` Parity (76 Tools)

- **Tier 1 — Official Resolve MCP (`qing_official_*`, 20 tools / 19-of-19 parity)**: Updated `get_scripting_docs` → `get_docs` (adds `SKILLS.md`), added `qing_official_describe_timeline`, `describe_grade(layer=...)`, and Python 3.14 script descriptions.
- **Tier 2 — CLI-Anything (2 tools + `agent-harness` / `dsh-qing` / `cli-anything-davinci-resolve`)**: Allowlisted discovery, FFprobe/FFmpeg presets, batch render dispatch, `preview-bundle/v1` caching, and pixel diffing.
- **Tier 3 — Native API + Color Node Lab (54 tools)**: Includes `qing_compound_project` (`CompoundClip`, `ProjectLibrary`, `DecomposeInPlace`, `SetStart`/`SetEnd`, `Folder.SetName`, UniqueId lookups, remote render workstations).

## Quick Start

```bash
dsh plugin --profile web add github:MokoKing666/dsh-davinci-qing
```

Or from source:

```bash
git clone https://github.com/MokoKing666/dsh-davinci-qing.git
cd dsh-davinci-qing
python scripts/setup_venv.py
python -m pip install -e agent-harness
python check_env.py --simulate
```

## Safety & Honest Limits

- Automated verification ran against `QING_DAVINCI_FAKE=1`, real `ResolveMCP.exe 21.2.2.9 --dump-tools`, real `ffmpeg`/`ffprobe`, and real `@deepseek-ai/cordis@4.3.0` + `@deepseek-ai/dsh-tools@0.4.0-rc.1` + `@deepseek-ai/dsh-system-prompt@0.4.0-rc.1` + `@deepseek-ai/dsh-skill@0.4.0-rc.1`. Live DaVinci Resolve GUI writes and live hotkey dispatches were not executed in this round.
- Destructive tools run `SaveProject()` + `[Backup_HHMMSS]_<timeline>` checkpoints, preflight checks, readback, and `~/.dsh-davinci-qing/audit.jsonl`.
- 8-bit preview pixel stats and MAE/RMSE/PSNR diffs are display references, not broadcast IRE or 10-bit scope readouts.

## Marketplace Listing Authorization

This project authorizes [DSH Plugin](https://dsh-plugin.org/) to list this repository and display its plugin information.

## License

[MIT + NO CLAUDE License (MITNC-1.0)](LICENSE) (`LicenseRef-MITNC-1.0`, source-available)
