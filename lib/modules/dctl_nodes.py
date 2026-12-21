#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Parametric DCTL node engine (Path B).

Blackmagic's official ResolveMCP 21.2.2 docs confirm:
    "A DCTL resolves as a node LUT, so `Graph.SetLUT(nodeIndex, "MCP/name.dctl")`
    applies it; a node already set to it updates automatically on the next call."

Each archetype produces clean, readable GPU shader code with
``DEFINE_UI_PARAMS(...)`` sliders so creators can ALSO tweak the node inside
Resolve's DCTL plugin UI, plus baked fallback defaults for ``SetLUT`` node
mounting. A JSON sidecar (``<name>.params.json``) tracks exact current values
so AI can inspect and tweak individual parameters per node without baking a
dead 3D ``.cube`` LUT.
"""

from __future__ import annotations

import json
import os
import platform
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def default_mcp_lut_dir() -> Path:
    override = os.environ.get("QING_DCTL_DIR")
    if override:
        p = Path(override).expanduser().resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p
    system = platform.system()
    if system == "Windows":
        base = Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Blackmagic Design" / "DaVinci Resolve" / "Support" / "LUT" / "MCP"
    elif system == "Darwin":
        base = Path("/Library/Application Support/Blackmagic Design/DaVinci Resolve/LUT/MCP")
    else:
        base = Path("/opt/resolve/LUT/MCP")
    try:
        base.mkdir(parents=True, exist_ok=True)
        return base
    except OSError:
        fallback = Path.home() / ".dsh-davinci-qing" / "dctls"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def _fmt(v: float) -> str:
    return f"{float(v):.6f}f"


def _slug(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "_", (name or "node").strip()).strip("_").lower()
    if s.endswith(".dctl"):
        s = s[:-5]
    return s or "node"


#: 6 parametric DCTL archetypes with defaults, descriptions, and bounds
ARCHETYPES: dict[str, dict[str, Any]] = {
    "exposure_wb": {
        "title": "Exposure + White Balance",
        "description": "EV exposure stop shift, RGB warm/cool temperature, and green/magenta tint.",
        "defaults": {"exposure_ev": 0.0, "temp": 0.0, "tint": 0.0},
        "ranges": {"exposure_ev": (-5.0, 5.0), "temp": (-1.0, 1.0), "tint": (-1.0, 1.0)},
    },
    "contrast_pivot": {
        "title": "Contrast + Pivot + Soft Highlight Rolloff",
        "description": "Log-friendly power contrast around a selectable pivot with smooth shoulder compression.",
        "defaults": {"contrast": 1.0, "pivot": 0.435, "shoulder": 0.0},
        "ranges": {"contrast": (0.2, 3.0), "pivot": (0.05, 0.95), "shoulder": (0.0, 1.0)},
    },
    "primary_cdl": {
        "title": "Parametric CDL (Slope / Offset / Power / Sat)",
        "description": "Independent RGB Slope, Offset, Power, and luma-weighted Saturation shader.",
        "defaults": {
            "slope_r": 1.0, "slope_g": 1.0, "slope_b": 1.0,
            "offset_r": 0.0, "offset_g": 0.0, "offset_b": 0.0,
            "power_r": 1.0, "power_g": 1.0, "power_b": 1.0,
            "saturation": 1.0,
        },
        "ranges": {
            "slope_r": (0.0, 4.0), "slope_g": (0.0, 4.0), "slope_b": (0.0, 4.0),
            "offset_r": (-0.5, 0.5), "offset_g": (-0.5, 0.5), "offset_b": (-0.5, 0.5),
            "power_r": (0.2, 4.0), "power_g": (0.2, 4.0), "power_b": (0.2, 4.0),
            "saturation": (0.0, 3.0),
        },
    },
    "split_tone": {
        "title": "Split Tone (Shadow / Highlight Tint)",
        "description": "Applies independent shadow and highlight RGB tints pivoted around mid-gray balance.",
        "defaults": {
            "shadow_r": 0.0, "shadow_g": 0.0, "shadow_b": 0.0,
            "high_r": 0.0, "high_g": 0.0, "high_b": 0.0,
            "balance": 0.5, "mix": 1.0,
        },
        "ranges": {
            "shadow_r": (-0.3, 0.3), "shadow_g": (-0.3, 0.3), "shadow_b": (-0.3, 0.3),
            "high_r": (-0.3, 0.3), "high_g": (-0.3, 0.3), "high_b": (-0.3, 0.3),
            "balance": (0.1, 0.9), "mix": (0.0, 1.0),
        },
    },
    "vignette": {
        "title": "Smooth Radial Vignette",
        "description": "Aspect-aware smooth radial falloff vignette.",
        "defaults": {"strength": 0.35, "radius": 0.65, "feather": 0.45},
        "ranges": {"strength": (0.0, 1.0), "radius": (0.1, 1.5), "feather": (0.05, 1.0)},
    },
    "film_curve": {
        "title": "Film Toe / Shoulder Curve + Sat Rolloff",
        "description": "Gentle S-curve lift in toe, rolloff in highlights, and optional saturation damping.",
        "defaults": {"toe": 0.0, "shoulder": 0.2, "sat_rolloff": 0.15, "mix": 1.0},
        "ranges": {"toe": (-0.3, 0.3), "shoulder": (0.0, 1.0), "sat_rolloff": (0.0, 1.0), "mix": (0.0, 1.0)},
    },
}


def merge_params(archetype: str, params: dict[str, Any] | None = None, base: dict[str, float] | None = None) -> dict[str, float]:
    if archetype not in ARCHETYPES:
        raise ValueError(f"Unknown DCTL archetype {archetype!r}. Available: {', '.join(sorted(ARCHETYPES))}")
    spec = ARCHETYPES[archetype]
    merged: dict[str, float] = {k: float(v) for k, v in (base or spec["defaults"]).items()}
    for k, raw_val in (params or {}).items():
        if k not in spec["defaults"]:
            raise ValueError(f"Unknown parameter {k!r} for archetype {archetype!r}. Allowed: {', '.join(spec['defaults'])}")
        lo, hi = spec["ranges"][k]
        val = float(raw_val)
        merged[k] = max(lo, min(hi, val))
    return merged


def render_dctl(archetype: str, params: dict[str, Any] | None = None, *, include_ui: bool = False) -> tuple[str, dict[str, float]]:
    """Generate valid Resolve DCTL source code.

    When ``include_ui=False`` (default for ``Graph.SetLUT`` node mounting),
    values are compiled as ``const float`` parameters so live updates work
    identically in both Node LUT mode and ResolveFX DCTL mode.
    When ``include_ui=True``, ``DEFINE_UI_PARAMS`` sliders are emitted so users
    can also drag sliders directly inside ResolveFX DCTL UI.
    """

    vals = merge_params(archetype, params)
    header = [
        f"// Generated by dsh-davinci-qing v2.1.0 | archetype: {archetype}",
        f"// Params: {json.dumps(vals, sort_keys=True)}",
        "",
    ]

    if include_ui:
        spec = ARCHETYPES[archetype]
        for k, v in vals.items():
            lo, hi = spec["ranges"][k]
            step = max(0.001, round((hi - lo) / 200.0, 4))
            label = k.replace("_", " ").title()
            header.append(f"DEFINE_UI_PARAMS({k}, {label}, DCTLUI_SLIDER_FLOAT, {v:.6f}, {lo:.4f}, {hi:.4f}, {step})")
        header.append("")

    def _const(name: str) -> str:
        return f"    const float {name} = {_fmt(vals[name])};"

    body: list[str] = [
        "__DEVICE__ float3 transform(int p_Width, int p_Height, int p_X, int p_Y, float p_R, float p_G, float p_B)",
        "{",
    ]
    if not include_ui:
        for k in vals:
            body.append(_const(k))
        body.append("")

    if archetype == "exposure_wb":
        body += [
            "    const float gain = _exp2f(exposure_ev);",
            "    float r = p_R * gain * (1.0f + temp * 0.25f) * (1.0f + tint * 0.15f);",
            "    float g = p_G * gain * (1.0f - tint * 0.20f);",
            "    float b = p_B * gain * (1.0f - temp * 0.25f) * (1.0f + tint * 0.15f);",
            "    return make_float3(r, g, b);",
        ]
    elif archetype == "contrast_pivot":
        body += [
            "    float3 c = make_float3(p_R, p_G, p_B);",
            "    c.x = (c.x - pivot) * contrast + pivot;",
            "    c.y = (c.y - pivot) * contrast + pivot;",
            "    c.z = (c.z - pivot) * contrast + pivot;",
            "    if (shoulder > 0.0f) {",
            "        const float k = shoulder * 0.6f;",
            "        c.x = c.x > pivot ? pivot + (c.x - pivot) / (1.0f + k * (c.x - pivot)) : c.x;",
            "        c.y = c.y > pivot ? pivot + (c.y - pivot) / (1.0f + k * (c.y - pivot)) : c.y;",
            "        c.z = c.z > pivot ? pivot + (c.z - pivot) / (1.0f + k * (c.z - pivot)) : c.z;",
            "    }",
            "    return c;",
        ]
    elif archetype == "primary_cdl":
        body += [
            "    float r = p_R * slope_r + offset_r;",
            "    float g = p_G * slope_g + offset_g;",
            "    float b = p_B * slope_b + offset_b;",
            "    r = r > 0.0f ? _powf(r, power_r) : r;",
            "    g = g > 0.0f ? _powf(g, power_g) : g;",
            "    b = b > 0.0f ? _powf(b, power_b) : b;",
            "    const float luma = 0.2126f * r + 0.7152f * g + 0.0722f * b;",
            "    r = luma + (r - luma) * saturation;",
            "    g = luma + (g - luma) * saturation;",
            "    b = luma + (b - luma) * saturation;",
            "    return make_float3(r, g, b);",
        ]
    elif archetype == "split_tone":
        body += [
            "    const float luma = _clampf(0.2126f * p_R + 0.7152f * p_G + 0.0722f * p_B, 0.0f, 1.0f);",
            "    const float sh_w = _clampf((balance - luma) / _fmaxf(balance, 0.001f), 0.0f, 1.0f);",
            "    const float hi_w = _clampf((luma - balance) / _fmaxf(1.0f - balance, 0.001f), 0.0f, 1.0f);",
            "    float r = p_R + (sh_w * shadow_r + hi_w * high_r) * mix;",
            "    float g = p_G + (sh_w * shadow_g + hi_w * high_g) * mix;",
            "    float b = p_B + (sh_w * shadow_b + hi_w * high_b) * mix;",
            "    return make_float3(r, g, b);",
        ]
    elif archetype == "vignette":
        body += [
            "    const float nx = (p_Width > 0 ? (float)p_X / (float)p_Width : 0.5f) - 0.5f;",
            "    const float ny = (p_Height > 0 ? (float)p_Y / (float)p_Height : 0.5f) - 0.5f;",
            "    const float dist = _sqrtf(nx * nx + ny * ny) * 2.0f;",
            "    const float t = _clampf((dist - radius) / _fmaxf(feather, 0.001f), 0.0f, 1.0f);",
            "    const float mask = 1.0f - strength * (t * t * (3.0f - 2.0f * t));",
            "    return make_float3(p_R * mask, p_G * mask, p_B * mask);",
        ]
    else:  # film_curve
        body += [
            "    float r = _clampf(p_R, 0.0f, 1.0f);",
            "    float g = _clampf(p_G, 0.0f, 1.0f);",
            "    float b = _clampf(p_B, 0.0f, 1.0f);",
            "    r = r + toe * (1.0f - r) * (1.0f - r);",
            "    g = g + toe * (1.0f - g) * (1.0f - g);",
            "    b = b + toe * (1.0f - b) * (1.0f - b);",
            "    const float k = shoulder * 0.5f;",
            "    r = r / (1.0f + k * r * r);",
            "    g = g / (1.0f + k * g * g);",
            "    b = b / (1.0f + k * b * b);",
            "    const float luma = 0.2126f * r + 0.7152f * g + 0.0722f * b;",
            "    const float sat_k = _clampf(1.0f - sat_rolloff * luma, 0.2f, 1.0f);",
            "    r = p_R + ((luma + (r - luma) * sat_k) - p_R) * mix;",
            "    g = p_G + ((luma + (g - luma) * sat_k) - p_G) * mix;",
            "    b = p_B + ((luma + (b - luma) * sat_k) - p_B) * mix;",
            "    return make_float3(r, g, b);",
        ]

    body.append("}")
    return "\n".join(header + body) + "\n", vals


def sidecar_path_for(name: str, out_dir: Path | None = None) -> Path:
    base = out_dir or default_mcp_lut_dir()
    return base / f"{_slug(name)}.params.json"


def dctl_path_for(name: str, out_dir: Path | None = None) -> Path:
    base = out_dir or default_mcp_lut_dir()
    return base / f"{_slug(name)}.dctl"


def save_sidecar(
    name: str,
    archetype: str,
    params: dict[str, float],
    *,
    dctl_path: Path,
    include_ui: bool = False,
    out_dir: Path | None = None,
) -> Path:
    sc = sidecar_path_for(name, out_dir)
    sc.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema": "dsh-qing-dctl-node/v1",
        "name": _slug(name),
        "archetype": archetype,
        "params": params,
        "include_ui": include_ui,
        "dctl_path": str(dctl_path.resolve()),
        "lut_ref": f"MCP/{dctl_path.name}",
        "updated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    sc.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return sc


def load_sidecar(name: str, out_dir: Path | None = None) -> dict[str, Any] | None:
    sc = sidecar_path_for(name, out_dir)
    if not sc.is_file():
        return None
    try:
        return json.loads(sc.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


__all__ = [
    "ARCHETYPES",
    "dctl_path_for",
    "default_mcp_lut_dir",
    "load_sidecar",
    "merge_params",
    "render_dctl",
    "save_sidecar",
    "sidecar_path_for",
]
