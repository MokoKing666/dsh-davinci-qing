#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared image measurement, diffing, and contact-sheet utilities.

Used by:
- ``official_tools.py`` (``qing_official_get_image`` / ``qing_official_get_thumbnails``)
- ``preview_bundle_tools.py`` (``qing_preview_bundle``)
- ``agent-harness`` CLI-Anything helpers

All pixel statistics are computed on **8-bit exported reference images**, not
broadcast IRE or 10-bit scope readouts. Always surface that caveat to users
and models.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Sequence


def frame_stats(path: Path | str) -> dict[str, Any] | None:
    """Measure reproducible 8-bit pixel statistics from an exported image.

    Returns clipping ratios, luminance percentiles (p05/p50/p95), and mean HSV
    saturation, or ``None`` if Pillow is unavailable or the file cannot be read.
    """

    try:
        from PIL import Image as _PILImage  # Lazy import keeps non-image paths light
    except Exception:  # noqa: BLE001
        return None

    target = Path(path)
    if not target.is_file():
        return None

    try:
        with _PILImage.open(target) as handle:
            rgb = handle.convert("RGB")
            width, height = rgb.size
            histogram = rgb.histogram()
            total = float(width * height) or 1.0

            def _ratio(channel: int, low: int, high: int) -> float:
                offset = channel * 256
                count = sum(histogram[offset + low : offset + high + 1])
                return round(count / total, 4)

            luma = rgb.convert("L")
            luma_hist = luma.histogram()
            cumulative = 0
            percentiles: dict[str, int] = {}
            targets = [(5, "p05"), (50, "p50"), (95, "p95")]
            index = 0
            for value, count in enumerate(luma_hist):
                cumulative += count
                while index < len(targets) and cumulative >= total * targets[index][0] / 100.0:
                    percentiles[targets[index][1]] = value
                    index += 1
            while index < len(targets):
                percentiles[targets[index][1]] = 255
                index += 1

            small = rgb.resize((160, 90)).convert("HSV")
            saturation_hist = small.histogram()
            sat_offset = 256 * 2
            sat_total = float(sum(saturation_hist[sat_offset : sat_offset + 256])) or 1.0
            sat_sum = sum(
                value * count
                for value, count in enumerate(saturation_hist[sat_offset : sat_offset + 256])
            )
            mean_saturation = round(sat_sum / sat_total / 255.0, 3)

            return {
                "source": "导出静帧 8bit 像素统计（非示波器 IRE 读数）",
                "resolution": f"{width}x{height}",
                "clip_high_ratio": _ratio(0, 250, 255),
                "clip_low_ratio": _ratio(0, 0, 5),
                "per_channel_clip_high": {
                    "R": _ratio(0, 250, 255),
                    "G": _ratio(1, 250, 255),
                    "B": _ratio(2, 250, 255),
                },
                "per_channel_clip_low": {
                    "R": _ratio(0, 0, 5),
                    "G": _ratio(1, 0, 5),
                    "B": _ratio(2, 0, 5),
                },
                "luma_percentiles": percentiles,
                "mean_saturation": mean_saturation,
            }
    except Exception:  # noqa: BLE001 - stats failure must not block image inspection
        return None


def image_diff(
    before_path: Path | str,
    after_path: Path | str,
    *,
    diff_out: Path | str | None = None,
    amplify: float = 4.0,
) -> dict[str, Any]:
    """Compare two images and return MAE, RMSE, PSNR, and changed-pixel ratio.

    Optionally writes an amplified absolute-difference PNG to ``diff_out``.
    Images with different dimensions are resized to the smaller common size so
    comparisons stay reproducible across preview resolutions.
    """

    try:
        from PIL import Image as _PILImage, ImageChops
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "error": "missing_dependency",
            "message": f"Pillow is required for pixel diffing: {exc}",
        }

    p_before = Path(before_path)
    p_after = Path(after_path)
    if not p_before.is_file():
        return {"ok": False, "error": "file_not_found", "message": f"Missing before image: {p_before}"}
    if not p_after.is_file():
        return {"ok": False, "error": "file_not_found", "message": f"Missing after image: {p_after}"}

    with _PILImage.open(p_before) as img_a, _PILImage.open(p_after) as img_b:
        rgb_a = img_a.convert("RGB")
        rgb_b = img_b.convert("RGB")
        size_a = rgb_a.size
        size_b = rgb_b.size
        resized = False
        if size_a != size_b:
            target = (min(size_a[0], size_b[0]), min(size_a[1], size_b[1]))
            rgb_a = rgb_a.resize(target)
            rgb_b = rgb_b.resize(target)
            resized = True

        diff = ImageChops.difference(rgb_a, rgb_b)
        width, height = diff.size
        total_pixels = max(1, width * height)
        total_samples = total_pixels * 3
        hist = diff.histogram()

        abs_sum = 0.0
        sq_sum = 0.0
        for ch in range(3):
            offset = ch * 256
            for delta, count in enumerate(hist[offset : offset + 256]):
                abs_sum += delta * count
                sq_sum += (delta * delta) * count

        mae = abs_sum / total_samples
        mse = sq_sum / total_samples
        rmse = math.sqrt(mse)
        psnr = 99.0 if mse == 0 else round(20.0 * math.log10(255.0 / rmse), 2)

        # Changed-pixel ratio computed on grayscale diff > 2
        gray_diff = diff.convert("L")
        g_hist = gray_diff.histogram()
        unchanged = sum(g_hist[0:3])
        changed_ratio = round(max(0.0, (total_pixels - unchanged) / total_pixels), 4)

        written_diff: str | None = None
        if diff_out:
            out_path = Path(diff_out)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            gain = max(1.0, float(amplify))
            amplified = diff.point(lambda px: min(255, int(round(px * gain))))
            amplified.save(out_path, format="PNG")
            written_diff = str(out_path.resolve())

    return {
        "ok": True,
        "before_path": str(p_before.resolve()),
        "after_path": str(p_after.resolve()),
        "before_size": f"{size_a[0]}x{size_a[1]}",
        "after_size": f"{size_b[0]}x{size_b[1]}",
        "compared_size": f"{width}x{height}",
        "resized_to_common": resized,
        "mae": round(mae, 4),
        "rmse": round(rmse, 4),
        "psnr_db": psnr,
        "changed_pixel_ratio": changed_ratio,
        "identical": mae == 0.0,
        "diff_image_path": written_diff,
        "before_stats": frame_stats(p_before),
        "after_stats": frame_stats(p_after),
    }


def make_contact_sheet(
    image_paths: Sequence[Path | str],
    out_path: Path | str,
    *,
    columns: int = 3,
    thumb_width: int = 384,
    padding: int = 8,
    bg_color: tuple[int, int, int] = (20, 22, 26),
) -> Path | None:
    """Stitch multiple images into a simple contact sheet PNG."""

    try:
        from PIL import Image as _PILImage
    except Exception:  # noqa: BLE001
        return None

    opened = []
    for raw in image_paths:
        path = Path(raw)
        if not path.is_file():
            continue
        with _PILImage.open(path) as handle:
            rgb = handle.convert("RGB")
            w, h = rgb.size
            scale = thumb_width / float(w or 1)
            th = max(1, int(round(h * scale)))
            opened.append(rgb.resize((thumb_width, th)))

    if not opened:
        return None

    cols = max(1, min(int(columns), len(opened)))
    rows = (len(opened) + cols - 1) // cols
    cell_h = max(im.size[1] for im in opened)
    canvas_w = cols * thumb_width + (cols + 1) * padding
    canvas_h = rows * cell_h + (rows + 1) * padding
    sheet = _PILImage.new("RGB", (canvas_w, canvas_h), bg_color)

    for idx, im in enumerate(opened):
        r, c = divmod(idx, cols)
        x = padding + c * (thumb_width + padding)
        y = padding + r * (cell_h + padding)
        sheet.paste(im, (x, y))

    dest = Path(out_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(dest, format="PNG")
    return dest.resolve()


__all__ = ["frame_stats", "image_diff", "make_contact_sheet"]
