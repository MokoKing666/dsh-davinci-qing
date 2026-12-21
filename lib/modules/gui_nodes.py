#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Opt-in Color Page hotkey node builder (Path C).

Design invariants:
- **Zero extra dependencies** on Windows (uses stdlib ``ctypes`` ``user32.SendInput``).
- On macOS uses ``osascript`` (requires Accessibility permission); on Linux uses ``xdotool``.
- **Strict foreground guard**: refuses to emit ANY keystroke unless the active
  foreground window title contains ``"DaVinci Resolve"``.
- Supports ``dry_run=True`` so users and agents can always inspect exact
  keystrokes before executing them.
- Default Resolve hotkeys (Windows / Linux / macOS Option mapped to Alt):
    * ``add_serial``   -> ``Alt+S``
    * ``add_before``   -> ``Shift+S``
    * ``add_parallel`` -> ``Alt+P``
    * ``add_layer``    -> ``Alt+L``
    * ``add_outside``  -> ``Alt+O``
    * ``undo``         -> ``Ctrl+Z`` (macOS ``Cmd+Z``)
"""

from __future__ import annotations

import platform
import shutil
import subprocess
import time
from typing import Any

HOTKEY_MAP: dict[str, tuple[str, str]] = {
    "add_serial": ("alt", "s"),
    "add_before": ("shift", "s"),
    "add_parallel": ("alt", "p"),
    "add_layer": ("alt", "l"),
    "add_outside": ("alt", "o"),
    "undo": ("ctrl", "z"),
}

_WIN_VK = {
    "alt": 0x12,    # VK_MENU
    "shift": 0x10,  # VK_SHIFT
    "ctrl": 0x11,   # VK_CONTROL
    "s": 0x53,
    "p": 0x50,
    "l": 0x4C,
    "o": 0x4F,
    "z": 0x5A,
}


def probe_window() -> dict[str, Any]:
    """Read-only probe for the DaVinci Resolve window & OS hotkey capability."""

    system = platform.system()
    if system == "Windows":
        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            found: list[dict[str, Any]] = []

            @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            def _enum(hwnd: int, _lparam: int) -> bool:
                if not user32.IsWindowVisible(hwnd):
                    return True
                length = user32.GetWindowTextLengthW(hwnd)
                if length <= 0:
                    return True
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                title = buf.value
                if "davinci resolve" in title.lower():
                    rect = wintypes.RECT()
                    user32.GetWindowRect(hwnd, ctypes.byref(rect))
                    found.append(
                        {
                            "hwnd": int(hwnd),
                            "title": title,
                            "rect": {
                                "left": rect.left,
                                "top": rect.top,
                                "right": rect.right,
                                "bottom": rect.bottom,
                                "width": rect.right - rect.left,
                                "height": rect.bottom - rect.top,
                            },
                        }
                    )
                return True

            user32.EnumWindows(_enum, 0)
            fg = user32.GetForegroundWindow()
            fg_len = user32.GetWindowTextLengthW(fg) if fg else 0
            fg_buf = ctypes.create_unicode_buffer(fg_len + 1)
            if fg and fg_len > 0:
                user32.GetWindowTextW(fg, fg_buf, fg_len + 1)
            fg_title = fg_buf.value
            return {
                "ok": True,
                "platform": system,
                "backend": "windows_sendinput_ctypes",
                "available": True,
                "resolve_windows": found,
                "resolve_running": len(found) > 0,
                "foreground_title": fg_title,
                "foreground_is_resolve": "davinci resolve" in fg_title.lower(),
            }
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "platform": system, "backend": "windows_sendinput_ctypes", "available": False, "error": str(exc)}

    if system == "Darwin":
        osa = shutil.which("osascript")
        if not osa:
            return {"ok": False, "platform": system, "backend": "osascript", "available": False, "error": "osascript not found"}
        try:
            proc = subprocess.run(
                [osa, "-e", 'tell application "System Events" to get name of first application process whose frontmost is true'],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5,
            )
            fg = (proc.stdout or "").strip()
            return {
                "ok": True,
                "platform": system,
                "backend": "osascript",
                "available": True,
                "foreground_title": fg,
                "foreground_is_resolve": "resolve" in fg.lower(),
                "note": "Requires macOS Accessibility permission for your terminal/DSH host.",
            }
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "platform": system, "backend": "osascript", "available": False, "error": str(exc)}

    xdotool = shutil.which("xdotool")
    if not xdotool:
        return {"ok": False, "platform": system, "backend": "xdotool", "available": False, "error": "xdotool not installed"}
    try:
        proc = subprocess.run([xdotool, "getactivewindow", "getwindowname"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5)
        fg = (proc.stdout or "").strip()
        return {
            "ok": True,
            "platform": system,
            "backend": "xdotool",
            "available": True,
            "foreground_title": fg,
            "foreground_is_resolve": "davinci resolve" in fg.lower(),
        }
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "platform": system, "backend": "xdotool", "available": False, "error": str(exc)}


def _focus_resolve_windows(hwnd: int) -> None:
    import ctypes

    user32 = ctypes.windll.user32
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.15)


def _send_windows_combo(mod: str, key: str) -> None:
    import ctypes

    user32 = ctypes.windll.user32
    KEYEVENTF_KEYUP = 0x0002
    vk_mod = _WIN_VK[mod]
    vk_key = _WIN_VK[key]
    user32.keybd_event(vk_mod, 0, 0, 0)
    time.sleep(0.03)
    user32.keybd_event(vk_key, 0, 0, 0)
    time.sleep(0.03)
    user32.keybd_event(vk_key, 0, KEYEVENTF_KEYUP, 0)
    time.sleep(0.03)
    user32.keybd_event(vk_mod, 0, KEYEVENTF_KEYUP, 0)


def send_hotkey(action: str, *, auto_focus: bool = True, dry_run: bool = False) -> dict[str, Any]:
    """Send one documented Resolve Color Page node hotkey after strict focus check."""

    if action not in HOTKEY_MAP:
        return {"ok": False, "error": "unknown_hotkey", "message": f"Unknown hotkey action {action!r}"}

    mod, key = HOTKEY_MAP[action]
    label = f"{mod.title()}+{key.upper()}"
    if dry_run:
        return {"ok": True, "dry_run": True, "action": action, "hotkey": label}

    info = probe_window()
    if not info.get("available"):
        return {"ok": False, "error": "gui_unavailable", "message": info.get("error") or "GUI backend unavailable", "probe": info}

    system = platform.system()
    if system == "Windows":
        if not info.get("foreground_is_resolve"):
            windows = info.get("resolve_windows") or []
            if auto_focus and windows:
                _focus_resolve_windows(int(windows[0]["hwnd"]))
                info = probe_window()
        if not info.get("foreground_is_resolve"):
            return {
                "ok": False,
                "error": "resolve_not_foreground",
                "message": f"Refused to send {label}: active window is {info.get('foreground_title')!r}, not DaVinci Resolve.",
                "hint": "Click inside DaVinci Resolve's Color Page node graph first, then retry.",
            }
        _send_windows_combo(mod, key)
        return {"ok": True, "action": action, "hotkey": label, "backend": "windows_sendinput_ctypes"}

    if not info.get("foreground_is_resolve"):
        return {
            "ok": False,
            "error": "resolve_not_foreground",
            "message": f"Refused to send {label}: foreground app is {info.get('foreground_title')!r}, not DaVinci Resolve.",
        }

    if system == "Darwin":
        mac_mod = "command down" if mod == "ctrl" else ("option down" if mod == "alt" else "shift down")
        script = f'tell application "System Events" to keystroke "{key}" using {mac_mod}'
        proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10)
        if proc.returncode != 0:
            return {"ok": False, "error": "osascript_failed", "message": (proc.stderr or proc.stdout)[:400]}
        return {"ok": True, "action": action, "hotkey": label, "backend": "osascript"}

    xdotool_mod = {"alt": "Alt", "shift": "Shift", "ctrl": "ctrl"}[mod]
    proc = subprocess.run(["xdotool", "key", f"{xdotool_mod}+{key}"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10)
    if proc.returncode != 0:
        return {"ok": False, "error": "xdotool_failed", "message": (proc.stderr or proc.stdout)[:400]}
    return {"ok": True, "action": action, "hotkey": label, "backend": "xdotool"}


__all__ = ["HOTKEY_MAP", "probe_window", "send_hotkey"]
