# cli-anything-davinci-resolve (`dsh-qing`)

Tier 2 CLI-Anything harness bundled with [`dsh-davinci-qing`](../../../README.md) v2.0.0.

## Install (editable)

```bash
python -m pip install -e agent-harness
```

## Usage

```bash
# Interactive REPL (with ReplSkin banner & history)
cli-anything-davinci-resolve
dsh-qing

# Structured machine-readable commands
cli-anything-davinci-resolve --json toolchain discover
cli-anything-davinci-resolve --json media probe path/to/clip.mov
cli-anything-davinci-resolve --json media export in.mov out.mp4 --preset h264_review --dry-run
cli-anything-davinci-resolve --json preview list
cli-anything-davinci-resolve --json preview diff before.png after.png --out diff.png
cli-anything-davinci-resolve --json resolve health --fake
cli-anything-davinci-resolve --json resolve call qing_project_overview '{}' --fake
```
