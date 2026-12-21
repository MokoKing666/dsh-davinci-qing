#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for cli-anything-davinci-resolve (stdlib unittest)."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]
HARNESS_ROOT = REPO_ROOT / "agent-harness"
for p in (str(REPO_ROOT), str(HARNESS_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from click.testing import CliRunner  # noqa: E402
from PIL import Image  # noqa: E402

from cli_anything.davinci_resolve.core import batch, preview_bundle, toolchain  # noqa: E402
from cli_anything.davinci_resolve.davinci_resolve_cli import cli  # noqa: E402


class TestCliAnythingCore(unittest.TestCase):
    def test_toolchain_discover_and_allowlist(self) -> None:
        info = toolchain.discover_toolchain(include_versions=False)
        self.assertIn("resolve", info)
        self.assertIn("resolve_mcp", info)
        self.assertIn("ffmpeg", info)
        self.assertIn("ffprobe", info)
        self.assertEqual(info["allowlist"], ["ffmpeg", "ffprobe", "resolve_mcp"])
        with self.assertRaises(ValueError):
            toolchain.resolve_executable("cmd.exe")

    def test_ffmpeg_export_dry_run_rejects_bad_preset(self) -> None:
        bad = batch.ffmpeg_export("a.mov", "b.mp4", preset="not_a_preset", dry_run=True)
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["error"], "unknown_preset")

        bad_scale = batch.ffmpeg_export("a.mov", "b.mp4", preset="h264_review", scale="1280;rm", dry_run=True)
        self.assertFalse(bad_scale["ok"])
        self.assertEqual(bad_scale["error"], "invalid_scale")

    def test_preview_bundle_roundtrip_and_diff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "bundles"
            img_a = Path(tmp) / "before.png"
            img_b = Path(tmp) / "after.png"
            diff_png = Path(tmp) / "diff.png"
            Image.new("RGB", (64, 36), (40, 80, 120)).save(img_a)
            Image.new("RGB", (64, 36), (80, 80, 160)).save(img_b)

            cap1 = preview_bundle.capture_bundle(recipe="grade-check", source_image_path=img_a, root_dir=str(root))
            self.assertTrue(cap1["ok"])
            self.assertFalse(cap1["cached"])
            self.assertTrue(Path(cap1["image_path"]).is_file())
            self.assertIsNotNone(cap1["measured_from_export"])

            cap1_cached = preview_bundle.capture_bundle(recipe="grade-check", source_image_path=img_a, root_dir=str(root))
            self.assertTrue(cap1_cached["cached"])
            self.assertEqual(cap1_cached["bundle_id"], cap1["bundle_id"])

            cap2 = preview_bundle.capture_bundle(recipe="grade-check", source_image_path=img_b, root_dir=str(root))
            self.assertTrue(cap2["ok"])
            self.assertNotEqual(cap2["bundle_id"], cap1["bundle_id"])

            listed = preview_bundle.list_bundles(recipe="grade-check", root_dir=str(root))
            self.assertEqual(listed["count"], 2)

            latest = preview_bundle.latest_bundle(recipe="grade-check", root_dir=str(root))
            self.assertTrue(latest["ok"])

            diff = preview_bundle.diff_bundles(cap1["manifest_path"], cap2["manifest_path"], diff_out=diff_png)
            self.assertTrue(diff["ok"])
            self.assertFalse(diff["identical"])
            self.assertGreater(diff["mae"], 0.0)
            self.assertTrue(diff_png.is_file())

            saved = preview_bundle.save_recipe("warm-rec709", {"source": "timeline", "max_dimension": 1024}, root_dir=str(root))
            self.assertTrue(saved["ok"])
            loaded = preview_bundle.load_recipe("warm-rec709", root_dir=str(root))
            self.assertEqual(loaded["spec"]["max_dimension"], 1024)

    def test_click_cli_json_commands(self) -> None:
        runner = CliRunner()
        res = runner.invoke(cli, ["--json", "toolchain", "discover", "--no-versions"])
        self.assertEqual(res.exit_code, 0, res.output)
        payload = json.loads(res.output)
        self.assertTrue(payload["ok"])

        with tempfile.TemporaryDirectory() as tmp:
            img = Path(tmp) / "shot.png"
            Image.new("RGB", (32, 24), (10, 20, 30)).save(img)
            root = Path(tmp) / "bundles"
            cap = runner.invoke(cli, ["--json", "preview", "capture", "--image", str(img), "--root-dir", str(root)])
            self.assertEqual(cap.exit_code, 0, cap.output)
            self.assertTrue(json.loads(cap.output)["ok"])

            lst = runner.invoke(cli, ["--json", "preview", "list", "--root-dir", str(root)])
            self.assertEqual(lst.exit_code, 0, lst.output)
            self.assertEqual(json.loads(lst.output)["count"], 1)

        prev_fake = os.environ.get("QING_DAVINCI_FAKE")
        try:
            health = runner.invoke(cli, ["--json", "resolve", "health", "--fake"])
            self.assertEqual(health.exit_code, 0, health.output)
            self.assertTrue(json.loads(health.output)["simulator"])
        finally:
            if prev_fake is None:
                os.environ.pop("QING_DAVINCI_FAKE", None)
            else:
                os.environ["QING_DAVINCI_FAKE"] = prev_fake


if __name__ == "__main__":
    unittest.main()
