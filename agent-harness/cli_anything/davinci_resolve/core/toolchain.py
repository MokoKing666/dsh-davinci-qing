#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Allowlisted external toolchain discovery and safe execution.

Zero arbitrary shell execution: only explicitly allowlisted binaries
(``ffmpeg``, ``ffprobe``, ``ResolveMCP``) may be executed via argv lists.
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
from pathlib import Path
from typing import Any, Sequence


ALLOWLISTED_BINARIES = frozenset({"ffmpeg", "ffprobe", "resolve_mcp"})


def _version_of(exe: str, args: Sequence[str] = ("-version",)) -> str | None:
    try:
        proc = subprocess.run(
            [exe, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    text = (proc.stdout or proc.stderr or "").strip()
    if not text:
        return None
    return text.splitlines()[0].strip()[:160]


def _resolve_install_paths() -> dict[str, str | None]:
    system = platform.system()
    resolve_exe: str | None = None
    resolve_mcp: str | None = None

    env_mcp = os.environ.get("RESOLVE_MCP_PATH")
    if env_mcp and Path(env_mcp).is_file():
        resolve_mcp = str(Path(env_mcp).resolve())

    if system == "Windows":
        base = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Blackmagic Design" / "DaVinci Resolve"
        for name in ("Resolve.exe",):
            p = base / name
            if p.is_file():
                resolve_exe = str(p)
        if not resolve_mcp:
            p = base / "ResolveMCP.exe"
            if p.is_file():
                resolve_mcp = str(p)
    elif system == "Darwin":
        base = Path("/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents")
        p = base / "MacOS" / "Resolve"
        if p.is_file():
            resolve_exe = str(p)
        if not resolve_mcp:
            mcp_p = base / "Applications" / "ResolveMCP"
            if mcp_p.is_file():
                resolve_mcp = str(mcp_p)
            else:
                mcp_p2 = base / "MacOS" / "ResolveMCP"
                if mcp_p2.is_file():
                    resolve_mcp = str(mcp_p2)
    else:
        for p in (Path("/opt/resolve/bin/resolve"), Path("/usr/local/bin/resolve")):
            if p.is_file():
                resolve_exe = str(p)
                break
        if not resolve_mcp:
            for p in (Path("/opt/resolve/bin/ResolveMCP"), Path("/opt/resolve/libs/ResolveMCP")):
                if p.is_file():
                    resolve_mcp = str(p)
                    break

    return {"resolve_exe": resolve_exe, "resolve_mcp": resolve_mcp}


def _find_binary(name: str, env_override: str | None = None) -> str | None:
    if env_override and Path(env_override).is_file():
        return str(Path(env_override).resolve())
    return shutil.which(name)


def discover_toolchain(
    *,
    ffmpeg_path: str | None = None,
    ffprobe_path: str | None = None,
    include_versions: bool = True,
) -> dict[str, Any]:
    """Locate Resolve, Official MCP, ffmpeg, ffprobe, uv, and Python tooling."""

    paths = _resolve_install_paths()
    ffmpeg = _find_binary("ffmpeg", ffmpeg_path or os.environ.get("QING_FFMPEG_PATH"))
    ffprobe = _find_binary("ffprobe", ffprobe_path or os.environ.get("QING_FFPROBE_PATH"))
    uv = _find_binary("uv")
    cli_exe = shutil.which("cli-anything-davinci-resolve")
    dsh_qing_exe = shutil.which("dsh-qing")

    def _entry(path: str | None, *, version_args: Sequence[str] | None = None) -> dict[str, Any]:
        info: dict[str, Any] = {"available": bool(path), "path": path}
        if path and include_versions and version_args is not None:
            info["version"] = _version_of(path, version_args)
        return info

    return {
        "platform": platform.system(),
        "resolve": _entry(paths["resolve_exe"]),
        "resolve_mcp": _entry(paths["resolve_mcp"]),
        "ffmpeg": _entry(ffmpeg, version_args=("-version",)),
        "ffprobe": _entry(ffprobe, version_args=("-version",)),
        "uv": _entry(uv, version_args=("--version",)),
        "cli_anything_davinci_resolve": _entry(cli_exe),
        "dsh_qing": _entry(dsh_qing_exe),
        "python": {
            "executable": os.sys.executable,
            "version": platform.python_version(),
        },
        "allowlist": sorted(ALLOWLISTED_BINARIES),
    }


def resolve_executable(
    tool: str,
    *,
    ffmpeg_path: str | None = None,
    ffprobe_path: str | None = None,
) -> str:
    """Validate tool name against the strict allowlist and return its path."""

    key = (tool or "").strip().lower()
    if key not in ALLOWLISTED_BINARIES:
        raise ValueError(
            f"Executable {tool!r} is not in allowlist: {', '.join(sorted(ALLOWLISTED_BINARIES))}"
        )
    tc = discover_toolchain(
        ffmpeg_path=ffmpeg_path,
        ffprobe_path=ffprobe_path,
        include_versions=False,
    )
    info = tc.get(key) or {}
    path = info.get("path")
    if not path:
        raise FileNotFoundError(f"Allowlisted tool {key!r} is not installed or not found on PATH.")
    return str(path)


def run_allowlisted(
    tool: str,
    args: Sequence[str],
    *,
    timeout: float = 120.0,
    cwd: str | None = None,
    ffmpeg_path: str | None = None,
    ffprobe_path: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Run an allowlisted executable safely with an argv list (never shell=True)."""

    exe = resolve_executable(tool, ffmpeg_path=ffmpeg_path, ffprobe_path=ffprobe_path)
    argv = [exe, *[str(a) for a in args]]
    if dry_run:
        return {"ok": True, "dry_run": True, "tool": tool, "argv": argv}

    proc = subprocess.run(
        argv,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=cwd,
        timeout=timeout,
    )
    return {
        "ok": proc.returncode == 0,
        "tool": tool,
        "returncode": proc.returncode,
        "argv": argv,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
    }


__all__ = [
    "ALLOWLISTED_BINARIES",
    "discover_toolchain",
    "resolve_executable",
    "run_allowlisted",
]
