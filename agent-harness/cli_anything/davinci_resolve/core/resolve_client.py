#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Bridge helper allowing CLI-Anything to call dsh-davinci-qing safely."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any


def _ensure_repo_on_path() -> Path | None:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "lib" / "resolve_bridge.py").is_file():
            if str(parent) not in sys.path:
                sys.path.insert(0, str(parent))
            return parent
    return None


def call_bridge(tool_name: str, arguments: dict[str, Any] | None = None, *, fake: bool | None = None) -> dict[str, Any]:
    """Invoke a ``qing_*`` tool via ``lib.resolve_bridge.call_tool``."""

    repo = _ensure_repo_on_path()
    if repo is None:
        return {
            "ok": False,
            "error": "bridge_not_found",
            "message": "Could not locate dsh-davinci-qing/lib/resolve_bridge.py in parent directories.",
        }

    prev = os.environ.get("QING_DAVINCI_FAKE")
    if fake is True:
        os.environ["QING_DAVINCI_FAKE"] = "1"
    elif fake is False:
        os.environ.pop("QING_DAVINCI_FAKE", None)

    try:
        from lib.resolve_bridge import call_tool

        return call_tool(tool_name, arguments or {})
    finally:
        if fake is not None:
            if prev is None:
                os.environ.pop("QING_DAVINCI_FAKE", None)
            else:
                os.environ["QING_DAVINCI_FAKE"] = prev


def bridge_health(*, fake: bool | None = None) -> dict[str, Any]:
    """Return ``lib.resolve_bridge.health()``."""

    repo = _ensure_repo_on_path()
    if repo is None:
        return {"ok": False, "error": "bridge_not_found"}

    prev = os.environ.get("QING_DAVINCI_FAKE")
    if fake is True:
        os.environ["QING_DAVINCI_FAKE"] = "1"
    elif fake is False:
        os.environ.pop("QING_DAVINCI_FAKE", None)

    try:
        from lib.resolve_bridge import health

        return health()
    finally:
        if fake is not None:
            if prev is None:
                os.environ.pop("QING_DAVINCI_FAKE", None)
            else:
                os.environ["QING_DAVINCI_FAKE"] = prev


__all__ = ["bridge_health", "call_bridge"]
