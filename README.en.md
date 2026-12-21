# dsh-davinci-qing v2.0.0

[简体中文](README.md) · [English](README.en.md) · [Tool Catalog](docs/TOOLS.md) · [Releases](https://github.com/MokoKing666/dsh-davinci-qing/releases)

Tri-Mode DeepSeek Harness (DSH) plugin for **DaVinci Resolve Studio 21.2**, compatible with DSH **`0.2.1-rc.2` through `0.3.0-rc.4`** (`>=0.2.1-rc.2 <0.4.0-0`).

## Architecture (71 Tools)

Requests are routed in strict priority order so each layer does only what it does best:

1. **Tier 1 — Official Resolve MCP (`qing_official_*`, 19 tools)**: Primary path for single-frame rendering (`get_image` with optional `roi_*`), thumbnail grids (`get_thumbnails`), actual single-clip grade & ASC CDL inspection (`describe_grade`), LUT/DCTL management, sandboxed/unsafe scripts, live `.pyi` API search, and developer docs.
2. **Tier 2 — CLI-Anything (`qing_toolchain`, `qing_preview_bundle`, 2 tools + `agent-harness`)**: Allowlisted executable discovery (`Resolve`, `ResolveMCP`, `ffmpeg`, `ffprobe`, `uv`), preset-based FFmpeg transcoding/probing, batch render dispatch, `preview-bundle/v1` caching, 8-bit pixel stats, MAE/RMSE/PSNR diff images, and reusable recipes. Also installable standalone as `cli-anything-davinci-resolve` / `dsh-qing`.
3. **Tier 3 — Native Resolve Scripting API (50 tools)**: Full project, media-pool, timeline, color, Fusion, and Deliver control, including 9 cohesive Resolve `21.0–21.2` tools (`qing_color_auto`, `qing_edit_ops`, `qing_audio_ai`, `qing_transcription`, `qing_multicam`, `qing_effects`, `qing_media_ai`, `qing_photo_album`, `qing_dctl_presets`).

### Deduplicated in v2.0.0
- Removed `qing_resolve_version` (covered by `qing_resolve_health` / `qing_official_status`).
- Removed `qing_color_grab_frame` (replaced by `qing_official_get_image` / `qing_official_get_thumbnails` and `qing_preview_bundle` with Resolve 21.2 native `ExportFrame` fallback).
- Narrowed `qing_color_inspect_nodes` to cross-clip node label/color/LUT consistency audits (single-clip grade/CDL inspection routes to `qing_official_describe_grade`).

## Key DSH 0.3.0-rc.4 Improvements

- `engines.dsh`: `">=0.2.1-rc.2 <0.4.0-0"`, `peerDependencies["@deepseek-ai/dsh-tools"]`: `">=0.1.0 <0.4.0-0"`.
- Zero DSH strict JSON Schema subset violations across all 71 tools (`lib/resolve_bridge.py` folds bounds into `description` and converts `anyOf` to compliant `oneOf`).
- Native `ImageBlock` preview inlining via `ctx.get('attachments').saveImage` and `ctx.get('llm').resolveModelInfo`, with graceful text-only fallback.
- `ctx.systemPrompt.section` registered with `interpolate: false`, optional `SKILL.md` registration via `ctx.get('skills')`, pure `presentCall(args)` metadata, and format-1 market index `docs/index.json`.

## Quick Start

```bash
git clone https://github.com/MokoKing666/dsh-davinci-qing.git
cd dsh-davinci-qing

python scripts/setup_venv.py
python -m pip install -e agent-harness

# Simulator check (no Resolve GUI required)
python check_env.py --simulate

# Standalone CLI-Anything usage
cli-anything-davinci-resolve --json toolchain discover
cli-anything-davinci-resolve --json media probe path/to/clip.mov
cli-anything-davinci-resolve --json preview diff before.png after.png --out diff.png
```

Enable **External scripting using → Local** inside DaVinci Resolve Studio Preferences and restart Resolve. Note that starting with Resolve 21.1, external Python scripting requires Studio.

## Safety & Honest Limits

- Destructive tools run `SaveProject()` + `[Backup_HHMMSS]_<timeline>` checkpoints, preflight checks, readback, and append-only audit logs (`~/.dsh-davinci-qing/audit.jsonl`).
- `qing_official_run_script` and `qing_official_run_script_unsafe` bypass checkpoints by design; obtain user consent first.
- Pixel stats and MAE/RMSE/PSNR diffs are computed on **8-bit display-reference exports**, not broadcast IRE or 10-bit scope readouts.
- `qing_toolchain` strictly allowlists `ffmpeg`, `ffprobe`, and `ResolveMCP` using argv lists (no shell string execution).
- Official MCP is intentionally disabled when `QING_DAVINCI_FAKE=1`.

## License

MIT
