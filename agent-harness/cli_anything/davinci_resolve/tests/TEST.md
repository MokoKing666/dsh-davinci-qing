# Test Plan — `cli-anything-davinci-resolve`

1. `test_core.py` (unit):
   - Toolchain discovery returns expected keys and strict allowlist.
   - `resolve_executable` rejects non-allowlisted tools.
   - `ffmpeg_export --dry-run` builds safe argv without executing or failing on missing inputs.
   - `preview_bundle` capture/cache/list/latest/diff/recipe roundtrip with synthetic PIL PNGs.
   - Click CLI `--json` subcommands (`toolchain discover`, `preview capture/list/latest/diff`, `session show/clear`).
   - Resolve bridge delegation under `--fake`.
2. `test_e2e.py` (installed CLI / subprocess):
   - Uses `cli-anything-davinci-resolve` from `PATH` when `CLI_ANYTHING_FORCE_INSTALLED=1`,
     otherwise `python -m cli_anything.davinci_resolve`.
   - Verifies JSON output from arbitrary `cwd` (temp dir).
   - Verifies real `ffprobe` / `ffmpeg` roundtrip when installed on host (creates a 1s color bar test clip, probes, exports PNG, diffs).
