#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tier 2 CLI-Anything preview bundle tool (``qing_preview_bundle``).

Replaces the removed ``qing_color_grab_frame`` redundant wrapper with a real
``preview-bundle/v1`` workflow:
- ``capture``: prefers Official MCP ``get_image``; falls back to Resolve 21.2
  native ``ExportFrame`` (or ``ExportCurrentFrameAsStill``) when Official MCP
  is unavailable; also accepts an explicit ``image_path`` to bundle an existing frame.
- ``latest`` / ``list``: inspect cached bundles under ``~/.dsh-davinci-qing/preview-bundles``.
- ``diff``: compute MAE/RMSE/PSNR/changed-pixel ratio and optionally write an amplified diff PNG.
- ``save_recipe`` / ``apply_recipe``: store and replay named review recipes.
"""

from __future__ import annotations

import base64
import sys
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field

from .errors import ApiFailureError, PreflightError
from .tools_common import SideEffect, ok, qing_tool, session, temp_dir, timestamp_slug

_HARNESS_DIR = Path(__file__).resolve().parents[2] / "agent-harness"
if _HARNESS_DIR.is_dir() and str(_HARNESS_DIR) not in sys.path:
    sys.path.insert(0, str(_HARNESS_DIR))

from cli_anything.davinci_resolve.core import preview_bundle as _pb  # noqa: E402


def _capture_from_official(
    *,
    source: str,
    timecode: str | None,
    frame_offset: int | None,
    max_dimension: int,
    recipe: str,
) -> tuple[Path, str] | None:
    try:
        from . import official_mcp

        status = official_mcp.availability()
        if not status.get("available"):
            return None
        arguments: dict[str, Any] = {"source": source, "max_dimension": max_dimension}
        if timecode:
            arguments["timecode"] = timecode
        if frame_offset is not None:
            arguments["frame_offset"] = frame_offset
        result = official_mcp.call_once("get_image", arguments, timeout=120.0)
        if result.get("is_error"):
            return None
        images = result.get("images") or []
        if not images:
            return None
        raw = base64.b64decode(images[0].get("data") or "")
        if not raw:
            return None
        suffix = "jpg" if "jpeg" in (images[0].get("mime_type") or "") else "png"
        out = temp_dir() / f"{recipe}_{timestamp_slug()}.{suffix}".replace(" ", "_")
        out.write_bytes(raw)
        return out, "official_mcp/get_image"
    except Exception:  # noqa: BLE001 - fall back to native ExportFrame
        return None


def _capture_from_native(
    *,
    frame_offset: int | None,
    max_dimension: int,
    recipe: str,
) -> tuple[Path, str]:
    sess = session()
    project = sess.project()
    timeline = sess.timeline(required=False)
    out = temp_dir() / f"{recipe}_{timestamp_slug()}.png".replace(" ", "_")

    # Resolve 21.2+ native ExportFrame on timeline (does not move playhead)
    if timeline is not None and callable(getattr(timeline, "ExportFrame", None)):
        offset = int(frame_offset or 0)
        options = {
            "outputPath": str(out),
            "format": "png",
            "maxDimension": int(max_dimension),
        }
        try:
            res = timeline.ExportFrame(offset, options)
            if res and out.is_file():
                return out, "native/timeline.ExportFrame"
        except Exception:  # noqa: BLE001
            pass

    # Fallback to ExportCurrentFrameAsStill on older Resolve / simulator
    try:
        sess.ensure_page("color")
    except Exception:  # noqa: BLE001
        pass
    exported = bool(project.ExportCurrentFrameAsStill(str(out)))
    if not exported or not out.is_file():
        raise ApiFailureError(
            "无法捕获预览帧（官方 MCP 不可用，且原生 ExportFrame / ExportCurrentFrameAsStill 未产出文件）。",
            hint="确认 Resolve 已打开含片段的时间线，或直接传入 image_path 打包已有图片。",
        )
    return out, "native/project.ExportCurrentFrameAsStill"


def register(server: Any) -> None:
    """Register ``qing_preview_bundle``."""

    @qing_tool(
        server,
        name="qing_preview_bundle",
        title="预览包缓存、像素对比与配方",
        summary=(
            "CLI-Anything（Tier 2）`preview-bundle/v1` 工作流：把渲染帧打包成带指纹缓存与 "
            "8-bit 像素统计的预览包，支持 `capture`（优先走官方 MCP `get_image`，"
            "不可用时自动退回 Resolve 21.2 原生 `ExportFrame`）、`latest`、`list`、"
            "`diff`（MAE/RMSE/PSNR + 放大差分图）、`save_recipe` 与 `apply_recipe`。"
            "统计结果明确标注为显示参考，非广播级示波器 IRE 读数。"
        ),
        side_effect=SideEffect(
            effect="latest / list 只读；capture / diff / save_recipe / apply_recipe 会在预览包目录写入文件。",
            when="做调色前后定量对比、跨轮次复用同一审片位置与参数、或为 DSH 附件内联出图时。",
        ),
        read_only=False,
        idempotent=False,
    )
    def qing_preview_bundle(
        action: Annotated[
            Literal["capture", "latest", "list", "diff", "save_recipe", "apply_recipe"],
            Field(description="操作类型：capture / latest / list / diff / save_recipe / apply_recipe。"),
        ] = "latest",
        recipe: Annotated[str, Field(description="配方/预览分组名称。")] = "timeline-review",
        source: Annotated[
            Literal["timeline", "timeline_item", "media_pool_clip", "photo"],
            Field(description="capture 的画面来源。"),
        ] = "timeline",
        timecode: Annotated[str | None, Field(description="capture 指定时间码 HH:MM:SS:FF。")] = None,
        frame_offset: Annotated[int | None, Field(description="capture 指定 0 基帧偏移。", ge=0)] = None,
        max_dimension: Annotated[int, Field(description="长边像素上限（默认 1024，上限 4096）。", ge=64, le=4096)] = 1024,
        image_path: Annotated[str | None, Field(description="可选：直接打包已有本地图片（离线或跨工具导入）。")] = None,
        prefer_native: Annotated[bool, Field(description="为 true 时跳过官方 MCP，直接走原生 ExportFrame/Still。")] = False,
        force: Annotated[bool, Field(description="为 true 时忽略指纹缓存重新生成。")] = False,
        limit: Annotated[int, Field(description="list 返回的最大条数。", ge=1, le=200)] = 20,
        before: Annotated[str | None, Field(description="diff 对比的前图路径或 bundle/manifest 路径。")] = None,
        after: Annotated[str | None, Field(description="diff 对比的后图路径或 bundle/manifest 路径。")] = None,
        diff_out: Annotated[str | None, Field(description="diff 差分图输出路径（留空则自动写入临时目录）。")] = None,
        recipe_spec: Annotated[dict[str, Any] | None, Field(description="save_recipe 保存的参数对象。")] = None,
        root_dir: Annotated[str | None, Field(description="可选：自定义预览包根目录。")] = None,
    ) -> dict[str, Any]:
        """Run preview-bundle/v1 operation."""

        if action == "list":
            return ok(_pb.list_bundles(recipe=recipe if recipe != "timeline-review" else None, limit=limit, root_dir=root_dir))

        if action == "latest":
            res = _pb.latest_bundle(recipe=recipe if recipe else None, root_dir=root_dir)
            if not res.get("ok"):
                raise ApiFailureError(res.get("message") or "no preview bundle found", detail=res)
            return ok(res)

        if action == "diff":
            if not before or not after:
                raise PreflightError("diff 需要同时传入 before 与 after（图片路径或 manifest.json / bundle 目录）。")
            out_path = diff_out or str(temp_dir() / f"diff_{timestamp_slug()}.png")
            res = _pb.diff_bundles(before, after, diff_out=out_path)
            if not res.get("ok"):
                raise ApiFailureError(res.get("message") or "diff failed", detail=res)
            return ok(res)

        if action == "save_recipe":
            spec = recipe_spec or {
                "source": source,
                "timecode": timecode,
                "frame_offset": frame_offset,
                "max_dimension": max_dimension,
                "prefer_native": prefer_native,
            }
            return ok(_pb.save_recipe(recipe, spec, root_dir=root_dir))

        if action == "apply_recipe":
            loaded = _pb.load_recipe(recipe, root_dir=root_dir)
            if not loaded.get("ok"):
                raise ApiFailureError(loaded.get("message") or "recipe not found", detail=loaded)
            spec = loaded.get("spec") or {}
            source = str(spec.get("source") or source)
            timecode = spec.get("timecode", timecode)
            frame_offset = spec.get("frame_offset", frame_offset)
            max_dimension = int(spec.get("max_dimension") or max_dimension)
            prefer_native = bool(spec.get("prefer_native", prefer_native))
            action = "capture"

        # capture (also target of apply_recipe)
        backend = "provided_file"
        captured_path: Path
        if image_path:
            captured_path = Path(image_path).expanduser().resolve()
            if not captured_path.is_file():
                raise PreflightError(f"指定的 image_path 不存在：{captured_path}")
        else:
            picked = None if prefer_native else _capture_from_official(
                source=source,
                timecode=timecode,
                frame_offset=frame_offset,
                max_dimension=max_dimension,
                recipe=recipe,
            )
            if picked is not None:
                captured_path, backend = picked
            else:
                captured_path, backend = _capture_from_native(
                    frame_offset=frame_offset,
                    max_dimension=max_dimension,
                    recipe=recipe,
                )

        bundled = _pb.capture_bundle(
            recipe=recipe,
            source_image_path=captured_path,
            options={"source": source, "timecode": timecode, "frame_offset": frame_offset, "max_dimension": max_dimension},
            metadata={"backend": backend, "source": source, "timecode": timecode, "frame_offset": frame_offset},
            root_dir=root_dir,
            force=force,
        )
        bundled["backend"] = backend
        bundled["measurement_caveat"] = (
            "预览包中的像素统计基于 8 位导出参考图，用于方向性对比；"
            "精确信号判断请结合 DaVinci Resolve 示波器（Waveform / Parade）。"
        )
        return ok(bundled)


__all__ = ["register"]
