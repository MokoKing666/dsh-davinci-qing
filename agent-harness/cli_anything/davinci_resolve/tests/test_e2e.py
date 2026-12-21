#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Subprocess E2E tests for cli-anything-davinci-resolve."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


def _cli_cmd() -> list[str]:
    exe = shutil.which("cli-anything-davinci-resolve")
    if os.environ.get("CLI_ANYTHING_FORCE_INSTALLED") == "1":
        if not exe:
            raise AssertionError("CLI_ANYTHING_FORCE_INSTALLED=1 but cli-anything-davinci-resolve not found on PATH")
        return [exe]
    if exe:
        return [exe]
    return [sys.executable, "-m", "cli_anything.davinci_resolve"]


class TestCliAnythingE2E(unittest.TestCase):
    def test_installed_cli_runs_from_arbitrary_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as cwd:
            proc = subprocess.run(
                [*_cli_cmd(), "--json", "toolchain", "discover", "--no-versions"],
                cwd=cwd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            data = json.loads(proc.stdout)
            self.assertTrue(data["ok"])
            self.assertIn("allowlist", data)

    def test_real_ffmpeg_probe_and_export_roundtrip(self) -> None:
        ffmpeg = shutil.which("ffmpeg")
        ffprobe = shutil.which("ffprobe")
        if not ffmpeg or not ffprobe:
            self.skipTest("ffmpeg/ffprobe not installed")

        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "bars.mp4"
            out = Path(tmp) / "review.mp4"
            still = Path(tmp) / "frame.png"
            gen = subprocess.run(
                [ffmpeg, "-y", "-f", "lavfi", "-i", "testsrc=duration=1:size=320x180:rate=24", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(src)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
            )
            self.assertEqual(gen.returncode, 0, gen.stderr)

            probe = subprocess.run(
                [*_cli_cmd(), "--json", "media", "probe", str(src)],
                cwd=tmp,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
            )
            self.assertEqual(probe.returncode, 0, probe.stderr + probe.stdout)
            pdata = json.loads(probe.stdout)
            self.assertTrue(pdata["ok"])
            self.assertEqual(pdata["video"]["width"], 320)

            exp = subprocess.run(
                [*_cli_cmd(), "--json", "media", "export", str(src), str(out), "--preset", "h264_review", "--overwrite"],
                cwd=tmp,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
            )
            self.assertEqual(exp.returncode, 0, exp.stderr + exp.stdout)
            self.assertTrue(out.is_file())
            self.assertGreater(out.stat().st_size, 0)

            ex_png = subprocess.run(
                [*_cli_cmd(), "--json", "media", "export", str(src), str(still), "--preset", "still_png", "--overwrite"],
                cwd=tmp,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
            )
            self.assertEqual(ex_png.returncode, 0, ex_png.stderr + ex_png.stdout)
            self.assertTrue(still.is_file())


if __name__ == "__main__":
    unittest.main()
