# DaVinci Resolve CLI-Anything Harness — Architecture SOP

This document describes the design of `cli-anything-davinci-resolve` (`dsh-qing`), the
Tier 2 CLI-Anything harness inside `dsh-davinci-qing` v2.0.0.

## Tri-Mode Delegation Rule

`dsh-davinci-qing` follows a strict three-tier routing hierarchy:

1. **Official MCP (`ResolveMCP.exe`)** — Primary path for single-frame rendering (`get_image`),
   thumbnail grids (`get_thumbnails`), actual grade/CDL inspection (`describe_grade`),
   DCTL/LUT file management, sandboxed scripting, and official API docs.
2. **CLI-Anything (`cli-anything-davinci-resolve` / `dsh-qing`)** — Fills repeatable batch,
   preview-bundle caching, pixel diffing, FFmpeg/FFprobe media probing & transcoding,
   and cross-session recipe workflows that Official MCP does not provide.
3. **Native Resolve Scripting API (`DaVinciResolveScript`)** — Fills direct project,
   media-pool, timeline, Resolve 21.0–21.2 AI/multicam/effects/photo-album, Fusion,
   and Deliver queue control.

## Package Layout (PEP 420 Namespace)

```text
agent-harness/
├── DAVINCI_RESOLVE.md
├── setup.py
└── cli_anything/                 # NO __init__.py (PEP 420 namespace package)
    └── davinci_resolve/
        ├── __init__.py
        ├── __main__.py
        ├── README.md
        ├── davinci_resolve_cli.py
        ├── core/
        │   ├── __init__.py
        │   ├── batch.py          # Multi-file FFmpeg probe/transcode & job batching
        │   ├── preview_bundle.py # preview-bundle/v1 capture, list, latest, diff, recipes
        │   ├── resolve_client.py # Safe bridge into lib.resolve_bridge / QING_DAVINCI_FAKE
        │   └── toolchain.py      # Allowlisted tool discovery (Resolve/MCP/ffmpeg/ffprobe/uv)
        ├── utils/
        │   ├── __init__.py
        │   ├── preview_bundle.py # Vendored preview-bundle/v1 protocol helpers
        │   └── repl_skin.py      # Vendored CLI-Anything ReplSkin
        └── tests/
            ├── TEST.md
            ├── test_core.py
            └── test_e2e.py
```

## Safety & Invariants

- **No arbitrary shell execution**: external executables are invoked via argv lists with
  strict allowlisting (`ffmpeg`, `ffprobe`, `ResolveMCP`).
- **Session state**: locked atomic JSON writes under `~/.cli-anything-davinci-resolve/session.json`.
- **Same safety rails**: Resolve mutations always pass through `dsh-davinci-qing`'s
  checkpoint (`SaveProject` + `[Backup_HHMMSS]_...`) and preflight layers.
- **Honest pixel metrics**: 8-bit image stats and MAE/RMSE/PSNR diffs are explicitly labeled
  as display-reference metrics, never broadcast IRE or 10-bit scope readings.
