#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""DRX template library manager, XML inspector, and safe field patcher (Path A).

Honesty invariant:
- Blackmagic does not publish an open specification for internal binary blobs
  inside ``.drx`` files (e.g. ``Body`` / ``EffectFiltersBA``).
- This module **never fabricates fake binary .drx files**. Users export real
  node-graph skeletons once from DaVinci Resolve (Gallery -> Export), register
  them in the library, inspect/diff their readable XML structure, and
  optionally patch verified text/attribute fields with automatic backup and
  strict XML well-formedness verification.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def library_dir(custom_dir: str | None = None) -> Path:
    if custom_dir:
        d = Path(custom_dir).expanduser().resolve()
    else:
        override = os.environ.get("QING_DRX_LIBRARY_DIR")
        d = Path(override).expanduser().resolve() if override else (Path.home() / ".dsh-davinci-qing" / "drx-library")
    d.mkdir(parents=True, exist_ok=True)
    return d


def _manifest_path(lib_dir: Path) -> Path:
    return lib_dir / "library.json"


def _load_manifest(lib_dir: Path) -> dict[str, Any]:
    mp = _manifest_path(lib_dir)
    if not mp.is_file():
        return {"schema": "dsh-qing-drx-library/v1", "templates": {}}
    try:
        data = json.loads(mp.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("templates"), dict):
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return {"schema": "dsh-qing-drx-library/v1", "templates": {}}


def _save_manifest(lib_dir: Path, data: dict[str, Any]) -> None:
    mp = _manifest_path(lib_dir)
    tmp = mp.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, mp)


def _slug(name: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_-]+", "-", (name or "").strip()).strip("-").lower()
    return clean or "template"


def inspect_drx(path: str | Path) -> dict[str, Any]:
    """Parse readable XML structure and summarize binary payloads of a .drx file."""

    target = Path(path).expanduser().resolve()
    if not target.is_file():
        return {"ok": False, "error": "file_not_found", "message": f"DRX file not found: {target}"}

    raw = target.read_bytes()
    size = len(raw)
    xml_ok = False
    parse_error: str | None = None
    root_tag: str | None = None
    tag_counts: Counter[str] = Counter()
    labels: list[str] = []
    lut_refs: list[str] = []
    binary_fields: list[dict[str, Any]] = []
    node_tag_hits = 0

    try:
        text = raw.decode("utf-8", errors="replace")
        root = ET.fromstring(text)
        xml_ok = True
        root_tag = root.tag
        for elem in root.iter():
            tag_counts[elem.tag] += 1
            if "node" in elem.tag.lower() or "corrector" in elem.tag.lower():
                node_tag_hits += 1
            val = (elem.text or "").strip()
            low = elem.tag.lower()
            if val:
                if "label" in low or "name" in low:
                    if len(val) <= 80 and val not in labels:
                        labels.append(val)
                if ".cube" in val.lower() or ".dctl" in val.lower() or "lut" in low:
                    if len(val) <= 200 and val not in lut_refs:
                        lut_refs.append(val)
                if low in {"body", "effectfiltersba", "data", "blob", "payload"} or len(val) > 512:
                    if re.fullmatch(r"[0-9a-fA-F\s+/=]+", val[: min(len(val), 256)]):
                        binary_fields.append({"tag": elem.tag, "text_length": len(val), "editable": False})
    except ET.ParseError as exc:
        parse_error = str(exc)

    return {
        "ok": True,
        "path": str(target),
        "size_bytes": size,
        "xml_parsed": xml_ok,
        "parse_error": parse_error,
        "root_tag": root_tag,
        "estimated_node_tags": node_tag_hits,
        "top_tags": dict(tag_counts.most_common(20)),
        "labels_found": labels[:40],
        "lut_references": lut_refs[:30],
        "proprietary_binary_fields": binary_fields[:20],
        "honest_note": (
            "Blackmagic does not document internal binary blobs inside .drx files. "
            "Only readable XML text/attributes should be patched; for per-node color math "
            "use SetCDL or parametric DCTL nodes."
        ),
    }


def list_templates(custom_dir: str | None = None) -> dict[str, Any]:
    lib = library_dir(custom_dir)
    manifest = _load_manifest(lib)
    items: list[dict[str, Any]] = []
    for slug, entry in sorted(manifest["templates"].items()):
        p = Path(entry.get("path", ""))
        items.append({**entry, "slug": slug, "exists": p.is_file()})
    # Also surface unmanaged .drx files placed directly in the library folder
    known_paths = {str(Path(e.get("path", "")).resolve()) for e in manifest["templates"].values() if e.get("path")}
    for drx_file in sorted(lib.glob("*.drx")):
        if str(drx_file.resolve()) not in known_paths:
            items.append(
                {
                    "slug": _slug(drx_file.stem),
                    "name": drx_file.stem,
                    "path": str(drx_file.resolve()),
                    "exists": True,
                    "managed": False,
                    "description": "Unregistered .drx file found in library folder",
                }
            )
    return {"ok": True, "library_dir": str(lib), "count": len(items), "templates": items}


def save_template(
    source_path: str | Path,
    name: str,
    *,
    description: str = "",
    tags: list[str] | None = None,
    node_map: list[dict[str, Any]] | None = None,
    custom_dir: str | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    src = Path(source_path).expanduser().resolve()
    if not src.is_file():
        return {"ok": False, "error": "file_not_found", "message": f"Source DRX not found: {src}"}
    if src.suffix.lower() != ".drx":
        return {"ok": False, "error": "bad_extension", "message": f"Expected a .drx file, got: {src.name}"}

    lib = library_dir(custom_dir)
    slug = _slug(name)
    dest = lib / f"{slug}.drx"
    if dest.exists() and not overwrite:
        return {
            "ok": False,
            "error": "template_exists",
            "message": f"Template {slug!r} already exists. Pass overwrite=true to replace it.",
        }

    shutil.copy2(src, dest)
    # Also copy matching sidecar still if present (.dpx/.tif/.jpg/.png)
    sidecar_copied: str | None = None
    for ext in (".dpx", ".tif", ".tiff", ".png", ".jpg"):
        sc = src.with_suffix(ext)
        if sc.is_file():
            sc_dest = dest.with_suffix(ext)
            shutil.copy2(sc, sc_dest)
            sidecar_copied = str(sc_dest)
            break

    info = inspect_drx(dest)
    manifest = _load_manifest(lib)
    entry = {
        "slug": slug,
        "name": name,
        "path": str(dest.resolve()),
        "sidecar": sidecar_copied,
        "description": description,
        "tags": list(tags or []),
        "node_map": list(node_map or []),
        "estimated_node_tags": info.get("estimated_node_tags", 0),
        "saved_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "managed": True,
    }
    manifest["templates"][slug] = entry
    _save_manifest(lib, manifest)
    return {"ok": True, "template": entry, "inspection": info}


def resolve_template_path(name_or_path: str, custom_dir: str | None = None) -> Path | None:
    candidate = Path(name_or_path).expanduser()
    if candidate.is_file() and candidate.suffix.lower() == ".drx":
        return candidate.resolve()
    lib = library_dir(custom_dir)
    manifest = _load_manifest(lib)
    slug = _slug(name_or_path)
    entry = manifest["templates"].get(slug)
    if entry and entry.get("path") and Path(entry["path"]).is_file():
        return Path(entry["path"]).resolve()
    direct = lib / f"{slug}.drx"
    if direct.is_file():
        return direct.resolve()
    return None


def delete_template(name: str, *, custom_dir: str | None = None) -> dict[str, Any]:
    lib = library_dir(custom_dir)
    manifest = _load_manifest(lib)
    slug = _slug(name)
    entry = manifest["templates"].pop(slug, None)
    removed_files: list[str] = []
    if entry and entry.get("path"):
        p = Path(entry["path"])
        if p.is_file() and p.parent.resolve() == lib.resolve():
            p.unlink()
            removed_files.append(str(p))
        if entry.get("sidecar"):
            sc = Path(entry["sidecar"])
            if sc.is_file() and sc.parent.resolve() == lib.resolve():
                sc.unlink()
                removed_files.append(str(sc))
    _save_manifest(lib, manifest)
    if not entry and not removed_files:
        return {"ok": False, "error": "not_found", "message": f"Template {name!r} not found in {lib}"}
    return {"ok": True, "deleted": slug, "removed_files": removed_files}


def diff_drx_xml(path_a: str | Path, path_b: str | Path) -> dict[str, Any]:
    """Compare readable XML tags, labels, and LUT references between two .drx files."""

    info_a = inspect_drx(path_a)
    info_b = inspect_drx(path_b)
    if not info_a.get("ok"):
        return info_a
    if not info_b.get("ok"):
        return info_b

    tags_a = set(info_a.get("top_tags", {}).keys())
    tags_b = set(info_b.get("top_tags", {}).keys())
    labels_a = set(info_a.get("labels_found", []))
    labels_b = set(info_b.get("labels_found", []))
    luts_a = set(info_a.get("lut_references", []))
    luts_b = set(info_b.get("lut_references", []))
    return {
        "ok": True,
        "a": {"path": info_a["path"], "size_bytes": info_a["size_bytes"], "estimated_node_tags": info_a["estimated_node_tags"]},
        "b": {"path": info_b["path"], "size_bytes": info_b["size_bytes"], "estimated_node_tags": info_b["estimated_node_tags"]},
        "tags_added": sorted(tags_b - tags_a),
        "tags_removed": sorted(tags_a - tags_b),
        "labels_added": sorted(labels_b - labels_a),
        "labels_removed": sorted(labels_a - labels_b),
        "luts_added": sorted(luts_b - luts_a),
        "luts_removed": sorted(luts_a - luts_b),
    }


def patch_xml_field(
    drx_path: str | Path,
    *,
    tag_name: str,
    new_value: str,
    occurrence: int = 0,
    attribute: str | None = None,
    output_path: str | Path | None = None,
) -> dict[str, Any]:
    """Safely patch a readable XML element text or attribute inside a .drx file.

    Refuses to patch binary blob elements (e.g. ``Body`` / ``EffectFiltersBA``),
    creates a ``.bak`` backup when editing in-place, and re-parses the written
    XML to guarantee well-formedness.
    """

    src = Path(drx_path).expanduser().resolve()
    if not src.is_file():
        return {"ok": False, "error": "file_not_found", "message": f"DRX file not found: {src}"}
    if tag_name.strip().lower() in {"body", "effectfiltersba", "data", "blob", "payload"}:
        return {
            "ok": False,
            "error": "binary_field_refused",
            "message": f"Refusing to patch proprietary binary field {tag_name!r}.",
        }

    try:
        tree = ET.parse(src)
    except ET.ParseError as exc:
        return {"ok": False, "error": "xml_parse_failed", "message": f"Cannot parse DRX XML: {exc}"}

    root = tree.getroot()
    matches = [el for el in root.iter() if el.tag == tag_name]
    if occurrence < 0 or occurrence >= len(matches):
        return {
            "ok": False,
            "error": "field_not_found",
            "message": f"Tag {tag_name!r} occurrence {occurrence} not found (total matches: {len(matches)}).",
        }

    el = matches[occurrence]
    if attribute:
        old_value = el.attrib.get(attribute)
        el.attrib[attribute] = str(new_value)
    else:
        old_value = el.text
        el.text = str(new_value)

    dest = Path(output_path).expanduser().resolve() if output_path else src
    backup_path: str | None = None
    if dest == src:
        bak = src.with_suffix(src.suffix + ".bak")
        shutil.copy2(src, bak)
        backup_path = str(bak)
    else:
        dest.parent.mkdir(parents=True, exist_ok=True)

    tree.write(dest, encoding="utf-8", xml_declaration=True)
    # Verify round-trip well-formedness
    ET.parse(dest)

    return {
        "ok": True,
        "experimental": True,
        "path": str(dest),
        "backup_path": backup_path,
        "tag_name": tag_name,
        "attribute": attribute,
        "occurrence": occurrence,
        "old_value": old_value,
        "new_value": str(new_value),
        "warning": "Experimental XML patch: always verify the patched .drx loads cleanly inside Resolve on a backup timeline.",
    }


__all__ = [
    "delete_template",
    "diff_drx_xml",
    "inspect_drx",
    "library_dir",
    "list_templates",
    "patch_xml_field",
    "resolve_template_path",
    "save_template",
]
