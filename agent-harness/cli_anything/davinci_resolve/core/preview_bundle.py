#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CLI-Anything preview-bundle/v1 manager for DaVinci Resolve."""

from __future__ import annotations

import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..utils.preview_bundle import (
    PROTOCOL_VERSION,
    artifact_record,
    finalize_bundle,
    find_latest_manifest,
    fingerprint_data,
    prepare_bundle,
    write_json,
)

SOFTWARE = "davinci-resolve"
HARNESS_VERSION = "2.0.0"


def _default_root() -> str:
    override = os.environ.get("QING_PREVIEW_BUNDLE_ROOT")
    if override:
        return str(Path(override).expanduser().resolve())
    return str((Path.home() / ".dsh-davinci-qing" / "preview-bundles").resolve())


def _recipes_dir(root_dir: str | None = None) -> Path:
    base = Path(root_dir).expanduser().resolve() if root_dir else Path(_default_root())
    d = base / "recipes"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _measure_stats(path: Path) -> dict[str, Any] | None:
    try:
        from lib.modules.image_utils import frame_stats

        return frame_stats(path)
    except Exception:  # noqa: BLE001
        return None


def _diff_images(before: Path, after: Path, diff_out: Path | None = None) -> dict[str, Any]:
    try:
        from lib.modules.image_utils import image_diff

        return image_diff(before, after, diff_out=diff_out)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "diff_unavailable", "message": str(exc)}


def _slug_name(name: str) -> str:
    clean = "".join(ch if ch.isalnum() or ch in ("-", "_") else "-" for ch in (name or "default").strip().lower())
    return clean.strip("-") or "default"


def capture_bundle(
    *,
    recipe: str = "timeline-review",
    source_image_path: str | Path | None = None,
    source_fingerprint: str | None = None,
    options: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
    bundle_kind: str = "single-frame",
    root_dir: str | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Store an exported frame (or metadata-only preview) as a preview-bundle/v1."""

    resolved_root = root_dir or _default_root()
    opts = dict(options or {})
    meta = dict(metadata or {})

    img_src = Path(source_image_path).expanduser().resolve() if source_image_path else None
    fp = source_fingerprint or (
        fingerprint_data(
            {
                "recipe": recipe,
                "path": str(img_src),
                "size": img_src.stat().st_size if img_src and img_src.is_file() else 0,
                "mtime_ns": img_src.stat().st_mtime_ns if img_src and img_src.is_file() else 0,
                "meta": meta,
            }
        )
    )

    prep = prepare_bundle(
        software=SOFTWARE,
        recipe=recipe,
        bundle_kind=bundle_kind,
        source_fingerprint=fp,
        options=opts,
        harness_version=HARNESS_VERSION,
        root_dir=resolved_root,
        force=force,
    )
    if prep["cached"]:
        manifest = prep["manifest"]
        art_path = _primary_image_path(manifest)
        return {
            "ok": True,
            "cached": True,
            "protocol_version": PROTOCOL_VERSION,
            "bundle_id": prep["bundle_id"],
            "bundle_dir": prep["bundle_dir"],
            "manifest_path": prep["manifest_path"],
            "file_path": art_path,
            "image_path": art_path,
            "manifest": manifest,
        }

    bundle_dir = Path(prep["bundle_dir"])
    artifacts_dir = Path(prep["artifacts_dir"])
    artifacts: list[dict[str, Any]] = []
    primary_path: str | None = None
    stats: dict[str, Any] | None = None

    if img_src and img_src.is_file():
        suffix = img_src.suffix.lower() or ".png"
        dest = artifacts_dir / f"frame{suffix}"
        shutil.copy2(img_src, dest)
        primary_path = str(dest.resolve())
        stats = _measure_stats(dest)
        artifacts.append(
            artifact_record(
                bundle_dir=str(bundle_dir),
                path=str(dest),
                artifact_id="primary-frame",
                role="primary",
                kind="image",
                label=recipe,
            )
        )

    summary = {
        "recipe": recipe,
        "bundle_kind": bundle_kind,
        "captured_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "metadata": meta,
        "measured_from_export": stats,
        "measurement_caveat": (
            "8-bit display-reference pixel statistics computed from exported image; "
            "not broadcast IRE or 10-bit scope readouts."
        ),
    }

    manifest = finalize_bundle(
        bundle_dir=str(bundle_dir),
        bundle_id=prep["bundle_id"],
        bundle_kind=bundle_kind,
        software=SOFTWARE,
        recipe=recipe,
        source={"fingerprint": fp, **meta},
        artifacts=artifacts,
        summary=summary,
        cache_key=prep["cache_key"],
        generator={"name": "dsh-davinci-qing", "version": HARNESS_VERSION},
        status="ok" if artifacts else "partial",
        context=opts or None,
    )

    return {
        "ok": True,
        "cached": False,
        "protocol_version": PROTOCOL_VERSION,
        "bundle_id": manifest["bundle_id"],
        "bundle_dir": manifest["_bundle_dir"],
        "manifest_path": manifest["_manifest_path"],
        "summary_path": manifest["_summary_path"],
        "file_path": primary_path,
        "image_path": primary_path,
        "measured_from_export": stats,
        "manifest": manifest,
    }


def _primary_image_path(manifest: dict[str, Any]) -> str | None:
    bundle_dir = Path(manifest.get("_bundle_dir") or "")
    for art in manifest.get("artifacts") or []:
        if art.get("kind") == "image":
            candidate = bundle_dir / str(art.get("path") or "")
            if candidate.is_file():
                return str(candidate.resolve())
    return None


def latest_bundle(
    *,
    recipe: str | None = None,
    bundle_kind: str | None = None,
    root_dir: str | None = None,
) -> dict[str, Any]:
    resolved_root = root_dir or _default_root()
    manifest = find_latest_manifest(
        software=SOFTWARE,
        recipe=recipe,
        bundle_kind=bundle_kind,
        root_dir=resolved_root,
    )
    if not manifest:
        return {"ok": False, "error": "not_found", "message": f"No preview bundles found under {resolved_root}"}
    primary = _primary_image_path(manifest)
    return {
        "ok": True,
        "bundle_id": manifest.get("bundle_id"),
        "recipe": manifest.get("recipe"),
        "bundle_dir": manifest.get("_bundle_dir"),
        "manifest_path": manifest.get("_manifest_path"),
        "file_path": primary,
        "image_path": primary,
        "manifest": manifest,
    }


def list_bundles(
    *,
    recipe: str | None = None,
    limit: int = 20,
    root_dir: str | None = None,
) -> dict[str, Any]:
    base = Path(root_dir or _default_root()).expanduser().resolve() / SOFTWARE
    if recipe:
        base = base / _slug_name(recipe)
    if not base.exists():
        return {"ok": True, "count": 0, "bundles": []}

    manifests = sorted(base.rglob("manifest.json"), reverse=True)[: max(1, int(limit))]
    items: list[dict[str, Any]] = []
    for mp in manifests:
        try:
            data = json.loads(mp.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        data["_bundle_dir"] = str(mp.parent.resolve())
        primary = _primary_image_path(data)
        items.append(
            {
                "bundle_id": data.get("bundle_id"),
                "recipe": data.get("recipe"),
                "bundle_kind": data.get("bundle_kind"),
                "status": data.get("status"),
                "created_at": data.get("created_at"),
                "bundle_dir": str(mp.parent.resolve()),
                "manifest_path": str(mp.resolve()),
                "image_path": primary,
            }
        )
    return {"ok": True, "count": len(items), "bundles": items}


def diff_bundles(
    before: str | Path,
    after: str | Path,
    *,
    diff_out: str | Path | None = None,
) -> dict[str, Any]:
    """Diff two preview bundles (manifest/dir paths) or raw image files."""

    p_before = _resolve_image_arg(before)
    p_after = _resolve_image_arg(after)
    if p_before is None:
        return {"ok": False, "error": "invalid_before", "message": f"No image found for {before}"}
    if p_after is None:
        return {"ok": False, "error": "invalid_after", "message": f"No image found for {after}"}

    result = _diff_images(p_before, p_after, diff_out=Path(diff_out) if diff_out else None)
    if result.get("ok") and result.get("diff_image_path"):
        result["file_path"] = result["diff_image_path"]
        result["image_path"] = result["diff_image_path"]
    return result


def _resolve_image_arg(arg: str | Path) -> Path | None:
    p = Path(arg).expanduser().resolve()
    if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}:
        return p
    manifest_path = p / "manifest.json" if p.is_dir() else p
    if manifest_path.is_file() and manifest_path.name == "manifest.json":
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        data["_bundle_dir"] = str(manifest_path.parent.resolve())
        primary = _primary_image_path(data)
        return Path(primary) if primary else None
    return None


def save_recipe(name: str, spec: dict[str, Any], *, root_dir: str | None = None) -> dict[str, Any]:
    slug = _slug_name(name)
    path = _recipes_dir(root_dir) / f"{slug}.json"
    payload = {
        "name": name,
        "slug": slug,
        "saved_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "spec": spec,
    }
    write_json(str(path), payload)
    return {"ok": True, "name": name, "slug": slug, "path": str(path), "spec": spec}


def load_recipe(name: str, *, root_dir: str | None = None) -> dict[str, Any]:
    slug = _slug_name(name)
    path = _recipes_dir(root_dir) / f"{slug}.json"
    if not path.is_file():
        return {"ok": False, "error": "recipe_not_found", "message": f"Recipe {name!r} not found at {path}"}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {"ok": True, "path": str(path), **data}


__all__ = [
    "HARNESS_VERSION",
    "PROTOCOL_VERSION",
    "SOFTWARE",
    "capture_bundle",
    "diff_bundles",
    "latest_bundle",
    "list_bundles",
    "load_recipe",
    "save_recipe",
]
