#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tier 2 CLI-Anything toolchain tool (``qing_toolchain``).

Provides strictly allowlisted external tooling:
- ``discover``: locate Resolve, ResolveMCP, ffmpeg, ffprobe, uv, and CLI entrypoints.
- ``probe_media``: structured ffprobe JSON summary for any local media file.
- ``ffmpeg_export``: preset-based safe FFmpeg transcoding / frame extraction.
- ``batch_render``: queue multiple Resolve Deliver jobs or run FFmpeg batch exports.
- ``cli_anything_exec``: execute an allowlisted ``cli-anything-davinci-resolve`` subcommand.

No arbitrary shell execution is allowed anywhere in this module.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field

from .errors import ApiFailureError, PreflightError
from .tools_common import SideEffect, ok, qing_tool, session

_HARNESS_DIR = Path(__file__).resolve().parents[2] / "agent-harness"
if _HARNESS_DIR.is_dir() and str(_HARNESS_DIR) not in sys.path:
    sys.path.insert(0, str(_HARNESS_DIR))

from cli_anything.davinci_resolve.core import batch as _batch  # noqa: E402
from cli_anything.davinci_resolve.core import toolchain as _toolchain  # noqa: E402

#: Allowed subcommand prefixes for ``cli_anything_exec`` (strict allowlist)
_ALLOWED_CLI_COMMANDS: tuple[tuple[str, ...], ...] = (
    ("toolchain", "discover"),
    ("media", "probe"),
    ("media", "export"),
    ("preview", "list"),
    ("preview", "latest"),
    ("preview", "diff"),
    ("resolve", "health"),
    ("session", "show"),
)


def _is_allowed_cli(argv: list[str]) -> bool:
    if not argv or any("\x00" in token for token in argv):
        return False
    for prefix in _ALLOWED_CLI_COMMANDS:
        if len(argv) >= len(prefix) and tuple(argv[: len(prefix)]) == prefix:
            return True
    return False


def register(server: Any) -> None:
    """Register ``qing_toolchain``."""

    @qing_tool(
        server,
        name="qing_toolchain",
        title="本机工具链与安全批处理",
        summary=(
            "CLI-Anything（Tier 2）工具链入口：探测本机 Resolve / ResolveMCP / ffmpeg / ffprobe / uv，"
            "执行结构化 ffprobe 探测、安全预设 FFmpeg 转码抽帧、批量渲染队列投递，"
            "或调用严格白名单化的 `cli-anything-davinci-resolve` 子命令。"
            "禁止任意 Shell 命令注入。"
        ),
        side_effect=SideEffect(
            effect="discover / probe_media 为只读；ffmpeg_export / batch_render 会写输出文件或投递渲染任务。",
            when="需要探测素材编码色彩空间、做代理转码/抽帧、或批量编排 Resolve 与 FFmpeg 任务时。",
        ),
        read_only=False,
        idempotent=False,
    )
    def qing_toolchain(
        action: Annotated[
            Literal["discover", "probe_media", "ffmpeg_export", "batch_render", "cli_anything_exec"],
            Field(description="操作类型：discover / probe_media / ffmpeg_export / batch_render / cli_anything_exec。"),
        ] = "discover",
        input_path: Annotated[str | None, Field(description="probe_media 或 ffmpeg_export 的输入文件路径。")] = None,
        output_path: Annotated[str | None, Field(description="ffmpeg_export 的输出文件路径。")] = None,
        preset: Annotated[
            str,
            Field(description="ffmpeg_export 预设名（h264_review / h264_master / prores_proxy / prores_422 / dnxhr_lb / audio_wav / still_png）。"),
        ] = "h264_review",
        start_s: Annotated[float | None, Field(description="ffmpeg_export 起始秒数。", ge=0.0)] = None,
        duration_s: Annotated[float | None, Field(description="ffmpeg_export 截取时长（秒）。", gt=0.0)] = None,
        scale: Annotated[str | None, Field(description="ffmpeg_export 目标分辨率，如 1280:720。")] = None,
        overwrite: Annotated[bool, Field(description="是否允许覆盖已存在的输出文件。")] = False,
        dry_run: Annotated[bool, Field(description="仅返回即将执行的白名单参数，不实际写入。")] = False,
        jobs: Annotated[
            list[dict[str, Any]] | None,
            Field(description="batch_render 的任务列表：FFmpeg 模式传 {input_path, output_path, preset?}；Resolve 模式传 {preset_name?, target_dir?, custom_name?}。"),
        ] = None,
        batch_mode: Annotated[
            Literal["ffmpeg", "resolve_deliver"],
            Field(description="batch_render 执行后端：ffmpeg（默认）或 resolve_deliver。"),
        ] = "ffmpeg",
        cli_args: Annotated[
            list[str] | None,
            Field(description="cli_anything_exec 的参数数组（仅允许白名单前缀，如 ['toolchain', 'discover']）。"),
        ] = None,
        ffmpeg_path: Annotated[str | None, Field(description="可选：显式指定 ffmpeg 可执行文件路径。")] = None,
        ffprobe_path: Annotated[str | None, Field(description="可选：显式指定 ffprobe 可执行文件路径。")] = None,
    ) -> dict[str, Any]:
        """Run allowlisted toolchain action."""

        if os.environ.get("QING_ENABLE_CLI_ESCALATION", "1").strip().lower() in {"0", "false", "no", "off"}:
            if action in {"ffmpeg_export", "batch_render", "cli_anything_exec"}:
                raise PreflightError(
                    "CLI-Anything 外部工具升级已在配置中禁用（enableCliEscalation=false）。",
                    hint="如需使用 ffmpeg_export / batch_render / cli_anything_exec，请在插件配置里开启 enableCliEscalation。",
                )

        if action == "discover":
            return ok(_toolchain.discover_toolchain(ffmpeg_path=ffmpeg_path, ffprobe_path=ffprobe_path))

        if action == "probe_media":
            if not input_path:
                raise PreflightError("probe_media 需要传入 input_path。", hint="提供本地音视频文件的绝对路径。")
            res = _batch.probe_media(input_path, ffprobe_path=ffprobe_path)
            if not res.get("ok"):
                raise ApiFailureError(res.get("message") or "ffprobe failed", detail=res)
            return ok(res)

        if action == "ffmpeg_export":
            if not input_path or not output_path:
                raise PreflightError(
                    "ffmpeg_export 需要同时传入 input_path 与 output_path。",
                    hint="例如 preset='h264_review' 或 'still_png'；先传 dry_run=true 可预演参数。",
                )
            res = _batch.ffmpeg_export(
                input_path,
                output_path,
                preset=preset,
                start_s=start_s,
                duration_s=duration_s,
                scale=scale,
                overwrite=overwrite,
                dry_run=dry_run,
                ffmpeg_path=ffmpeg_path,
            )
            if not res.get("ok"):
                raise ApiFailureError(res.get("message") or res.get("error") or "ffmpeg_export failed", detail=res)
            return ok(res)

        if action == "batch_render":
            job_list = jobs or []
            if not job_list:
                raise PreflightError("batch_render 需要非空的 jobs 列表。")
            results: list[dict[str, Any]] = []
            if batch_mode == "ffmpeg":
                for idx, job in enumerate(job_list):
                    src = job.get("input_path")
                    dst = job.get("output_path")
                    if not src or not dst:
                        results.append({"index": idx, "ok": False, "error": "missing_paths"})
                        continue
                    r = _batch.ffmpeg_export(
                        src,
                        dst,
                        preset=str(job.get("preset") or preset),
                        start_s=job.get("start_s"),
                        duration_s=job.get("duration_s"),
                        scale=job.get("scale"),
                        overwrite=bool(job.get("overwrite", overwrite)),
                        dry_run=dry_run,
                        ffmpeg_path=ffmpeg_path,
                    )
                    results.append({"index": idx, **r})
            else:
                project = session().project()
                for idx, job in enumerate(job_list):
                    if dry_run:
                        results.append({"index": idx, "ok": True, "dry_run": True, "job": job})
                        continue
                    try:
                        pname = job.get("preset_name")
                        if pname:
                            project.LoadRenderPreset(str(pname))
                        settings = {}
                        if job.get("target_dir"):
                            settings["TargetDir"] = str(job["target_dir"])
                        if job.get("custom_name"):
                            settings["CustomName"] = str(job["custom_name"])
                        if settings:
                            project.SetRenderSettings(settings)
                        job_id = project.AddRenderJob()
                        results.append({"index": idx, "ok": bool(job_id), "job_id": job_id})
                    except Exception as exc:  # noqa: BLE001
                        results.append({"index": idx, "ok": False, "error": f"{exc.__class__.__name__}: {exc}"})

            ok_count = sum(1 for item in results if item.get("ok"))
            return ok(
                {
                    "batch_mode": batch_mode,
                    "dry_run": dry_run,
                    "total": len(results),
                    "succeeded": ok_count,
                    "failed": len(results) - ok_count,
                    "results": results,
                }
            )

        # cli_anything_exec
        argv = [str(x) for x in (cli_args or [])]
        if not _is_allowed_cli(argv):
            allowed = [" ".join(p) for p in _ALLOWED_CLI_COMMANDS]
            raise PreflightError(
                f"cli_args 不在白名单内：{argv}",
                hint="允许的子命令前缀：" + " / ".join(allowed),
            )
        if dry_run:
            return ok({"dry_run": True, "argv": [sys.executable, "-m", "cli_anything.davinci_resolve", "--json", *argv]})

        env = dict(os.environ)
        repo_root = str(Path(__file__).resolve().parents[2])
        parts = [repo_root, str(_HARNESS_DIR)]
        if env.get("PYTHONPATH"):
            parts.append(env["PYTHONPATH"])
        env["PYTHONPATH"] = os.pathsep.join(parts)

        proc = subprocess.run(
            [sys.executable, "-m", "cli_anything.davinci_resolve", "--json", *argv],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=120,
        )
        try:
            parsed = json.loads(proc.stdout) if proc.stdout.strip() else {}
        except json.JSONDecodeError:
            parsed = {"raw_stdout": proc.stdout[-2000:]}
        if proc.returncode != 0:
            raise ApiFailureError(
                f"cli-anything exited with {proc.returncode}",
                detail={"stdout": parsed, "stderr": (proc.stderr or "")[-1000:]},
            )
        return ok({"cli_args": argv, "output": parsed})


__all__ = ["register"]
