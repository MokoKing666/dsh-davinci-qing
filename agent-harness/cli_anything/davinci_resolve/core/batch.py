#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Media probing, safe FFmpeg preset exports, and batch job execution."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Sequence

from .toolchain import run_allowlisted

#: Preset-based FFmpeg transcoding recipes (no raw untrusted shell strings)
EXPORT_PRESETS: dict[str, list[str]] = {
    "h264_review": ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart"],
    "h264_master": ["-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart"],
    "prores_proxy": ["-c:v", "prores_ks", "-profile:v", "0", "-pix_fmt", "yuv422p10le", "-c:a", "pcm_s16le"],
    "prores_422": ["-c:v", "prores_ks", "-profile:v", "2", "-pix_fmt", "yuv422p10le", "-c:a", "pcm_s24le"],
    "dnxhr_lb": ["-c:v", "dnxhd", "-profile:v", "dnxhr_lb", "-pix_fmt", "yuv422p", "-c:a", "pcm_s16le"],
    "audio_wav": ["-vn", "-c:a", "pcm_s24le", "-ar", "48000"],
    "still_png": ["-frames:v", "1", "-f", "image2"],
}


def probe_media(
    path: str | Path,
    *,
    ffprobe_path: str | None = None,
    timeout: float = 30.0,
) -> dict[str, Any]:
    """Run ``ffprobe`` on a media file and return parsed JSON streams & format."""

    target = Path(path).expanduser().resolve()
    if not target.is_file():
        return {"ok": False, "error": "file_not_found", "message": f"File not found: {target}"}

    res = run_allowlisted(
        "ffprobe",
        ["-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(target)],
        timeout=timeout,
        ffprobe_path=ffprobe_path,
    )
    if not res["ok"]:
        return {
            "ok": False,
            "error": "ffprobe_failed",
            "message": (res.get("stderr") or "").strip()[:500] or "ffprobe returned non-zero exit code",
            "returncode": res.get("returncode"),
        }
    try:
        parsed = json.loads(res["stdout"])
    except json.JSONDecodeError as exc:
        return {"ok": False, "error": "bad_ffprobe_json", "message": str(exc)}

    streams = parsed.get("streams") or []
    fmt = parsed.get("format") or {}
    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    return {
        "ok": True,
        "path": str(target),
        "format_name": fmt.get("format_name"),
        "duration_s": _as_float(fmt.get("duration")),
        "size_bytes": int(fmt["size"]) if str(fmt.get("size", "")).isdigit() else None,
        "bit_rate": int(fmt["bit_rate"]) if str(fmt.get("bit_rate", "")).isdigit() else None,
        "video": (
            {
                "codec": video_stream.get("codec_name"),
                "width": video_stream.get("width"),
                "height": video_stream.get("height"),
                "pix_fmt": video_stream.get("pix_fmt"),
                "avg_frame_rate": video_stream.get("avg_frame_rate"),
                "color_space": video_stream.get("color_space"),
                "color_transfer": video_stream.get("color_transfer"),
                "color_primaries": video_stream.get("color_primaries"),
            }
            if video_stream
            else None
        ),
        "audio": (
            {
                "codec": audio_stream.get("codec_name"),
                "sample_rate": audio_stream.get("sample_rate"),
                "channels": audio_stream.get("channels"),
                "channel_layout": audio_stream.get("channel_layout"),
            }
            if audio_stream
            else None
        ),
        "stream_count": len(streams),
        "raw": parsed,
    }


def ffmpeg_export(
    input_path: str | Path,
    output_path: str | Path,
    *,
    preset: str = "h264_review",
    start_s: float | None = None,
    duration_s: float | None = None,
    scale: str | None = None,
    overwrite: bool = False,
    dry_run: bool = False,
    ffmpeg_path: str | None = None,
    timeout: float = 300.0,
) -> dict[str, Any]:
    """Transcode or extract a frame using a safe allowlisted FFmpeg preset."""

    if preset not in EXPORT_PRESETS:
        return {
            "ok": False,
            "error": "unknown_preset",
            "message": f"Unknown preset {preset!r}. Choose one of: {', '.join(sorted(EXPORT_PRESETS))}",
        }

    src = Path(input_path).expanduser().resolve()
    dst = Path(output_path).expanduser().resolve()
    if not src.is_file() and not dry_run:
        return {"ok": False, "error": "file_not_found", "message": f"Input not found: {src}"}
    if dst.exists() and not overwrite and not dry_run:
        return {
            "ok": False,
            "error": "output_exists",
            "message": f"Output already exists: {dst}. Pass overwrite=true to replace it.",
        }

    if not dry_run:
        dst.parent.mkdir(parents=True, exist_ok=True)

    args: list[str] = ["-y" if overwrite else "-n"]
    if start_s is not None and start_s >= 0:
        args += ["-ss", f"{start_s:.3f}"]
    args += ["-i", str(src)]
    if duration_s is not None and duration_s > 0:
        args += ["-t", f"{duration_s:.3f}"]
    if scale:
        # Validate simple W:H or WxH scale expression
        clean_scale = scale.replace("x", ":").replace("X", ":")
        if not all(part.isdigit() or part in ("-1", "-2") for part in clean_scale.split(":")):
            return {"ok": False, "error": "invalid_scale", "message": f"Invalid scale {scale!r}; expected e.g. 1280:720"}
        args += ["-vf", f"scale={clean_scale}"]
    args += EXPORT_PRESETS[preset]
    args.append(str(dst))

    res = run_allowlisted("ffmpeg", args, timeout=timeout, ffmpeg_path=ffmpeg_path, dry_run=dry_run)
    if dry_run:
        return {**res, "preset": preset, "output_path": str(dst)}
    if not res["ok"]:
        return {
            "ok": False,
            "error": "ffmpeg_failed",
            "preset": preset,
            "returncode": res.get("returncode"),
            "stderr_tail": (res.get("stderr") or "")[-1000:],
        }
    return {
        "ok": True,
        "preset": preset,
        "input_path": str(src),
        "output_path": str(dst),
        "size_bytes": dst.stat().st_size if dst.is_file() else 0,
    }


def batch_probe(
    paths: Sequence[str | Path],
    *,
    ffprobe_path: str | None = None,
) -> dict[str, Any]:
    """Probe multiple files and summarize failures without aborting the batch."""

    results = [probe_media(p, ffprobe_path=ffprobe_path) for p in paths]
    ok_count = sum(1 for r in results if r.get("ok"))
    return {
        "ok": ok_count == len(results),
        "total": len(results),
        "succeeded": ok_count,
        "failed": len(results) - ok_count,
        "items": results,
    }


def _as_float(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


__all__ = ["EXPORT_PRESETS", "batch_probe", "ffmpeg_export", "probe_media"]
