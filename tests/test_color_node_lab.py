#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Focused stdlib unittest suite for v2.1.0 Color Node Lab (A + B + C) & Resolve 21.2.2 APIs."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

os.environ["QING_DAVINCI_FAKE"] = "1"

from lib.modules import dctl_nodes, drx_utils, gui_nodes  # noqa: E402
from lib.resolve_bridge import call_tool  # noqa: E402


SAMPLE_DRX_A = """<?xml version="1.0" encoding="utf-8"?>
<GradeRoot version="1">
  <Node id="1">
    <Label>CST_IN</Label>
    <LUTPath>ACES/rec709.cube</LUTPath>
    <EffectFiltersBA>DEADBEEF01020304</EffectFiltersBA>
  </Node>
  <Node id="2">
    <Label>BALANCE</Label>
  </Node>
</GradeRoot>
"""

SAMPLE_DRX_B = """<?xml version="1.0" encoding="utf-8"?>
<GradeRoot version="1">
  <Node id="1">
    <Label>CST_IN</Label>
    <LUTPath>ACES/rec709.cube</LUTPath>
  </Node>
  <Node id="2">
    <Label>LOOK</Label>
    <LUTPath>Film/2383.cube</LUTPath>
  </Node>
</GradeRoot>
"""


class TestColorNodeLab(unittest.TestCase):
    def test_path_a_drx_library_inspect_diff_and_safe_patch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            lib_dir = tdir / "lib"
            drx_a = tdir / "base.drx"
            drx_b = tdir / "look.drx"
            drx_a.write_text(SAMPLE_DRX_A, encoding="utf-8")
            drx_b.write_text(SAMPLE_DRX_B, encoding="utf-8")

            saved = drx_utils.save_template(drx_a, "Six Node Base", description="test", tags=["serial"], custom_dir=str(lib_dir))
            self.assertTrue(saved["ok"])
            self.assertEqual(saved["inspection"]["estimated_node_tags"], 2)
            self.assertIn("CST_IN", saved["inspection"]["labels_found"])
            self.assertTrue(any(f["tag"] == "EffectFiltersBA" for f in saved["inspection"]["proprietary_binary_fields"]))

            listed = drx_utils.list_templates(str(lib_dir))
            self.assertEqual(listed["count"], 1)

            diff = drx_utils.diff_drx_xml(drx_a, drx_b)
            self.assertTrue(diff["ok"])
            self.assertIn("LOOK", diff["labels_added"])
            self.assertIn("Film/2383.cube", diff["luts_added"])

            # Must refuse proprietary binary field
            refused = drx_utils.patch_xml_field(drx_a, tag_name="EffectFiltersBA", new_value="0000")
            self.assertFalse(refused["ok"])
            self.assertEqual(refused["error"], "binary_field_refused")

            # Must safely patch readable XML field with backup + well-formed roundtrip
            patched = drx_utils.patch_xml_field(drx_a, tag_name="Label", occurrence=1, new_value="EXPOSURE")
            self.assertTrue(patched["ok"])
            self.assertEqual(patched["old_value"], "BALANCE")
            self.assertEqual(patched["new_value"], "EXPOSURE")
            self.assertTrue(Path(patched["backup_path"]).is_file())
            self.assertIn("EXPOSURE", drx_utils.inspect_drx(drx_a)["labels_found"])

            deleted = drx_utils.delete_template("Six Node Base", custom_dir=str(lib_dir))
            self.assertTrue(deleted["ok"])
            self.assertEqual(drx_utils.list_templates(str(lib_dir))["count"], 0)

    def test_path_a_set_cdl_and_reset_roundtrip(self) -> None:
        res = call_tool(
            "qing_color_auto",
            {"action": "set_cdl", "item_index": 0, "node_index": 1, "slope": "1.1 1.0 0.9", "offset": "0.01 0.0 -0.01", "power": "1.0 1.0 1.0", "saturation": 1.15},
        )
        self.assertTrue(res["ok"], res)
        got = call_tool("qing_color_auto", {"action": "get_cdl", "item_index": 0, "node_index": 1})
        self.assertTrue(got["ok"], got)
        self.assertEqual(got["cdl"]["Slope"], "1.1 1.0 0.9")
        self.assertAlmostEqual(float(got["cdl"]["Saturation"]), 1.15)

        rst = call_tool("qing_color_auto", {"action": "reset_cdl", "item_index": 0, "node_index": 1})
        self.assertTrue(rst["ok"], rst)
        got2 = call_tool("qing_color_auto", {"action": "get_cdl", "item_index": 0, "node_index": 1})
        self.assertEqual(got2["cdl"]["Slope"], "1.0 1.0 1.0")

    def test_path_b_all_dctl_archetypes_and_tweak_lifecycle(self) -> None:
        for arch in dctl_nodes.ARCHETYPES:
            src_plain, vals = dctl_nodes.render_dctl(arch, include_ui=False)
            self.assertIn("__DEVICE__ float3 transform(", src_plain)
            self.assertNotIn("DEFINE_UI_PARAMS", src_plain)
            src_ui, _ = dctl_nodes.render_dctl(arch, vals, include_ui=True)
            self.assertIn("DEFINE_UI_PARAMS", src_ui)

        with tempfile.TemporaryDirectory() as tmp:
            created = call_tool(
                "qing_color_dctl_node",
                {
                    "action": "create_or_update",
                    "name": "shot01_exp",
                    "archetype": "exposure_wb",
                    "params": {"exposure_ev": 0.4, "temp": 0.2},
                    "include_ui": True,
                    "out_dir": tmp,
                    "mount_node_index": 1,
                },
            )
            self.assertTrue(created["ok"], created)
            self.assertTrue(created["mounted"])
            self.assertTrue(Path(created["dctl_path"]).is_file())
            self.assertTrue(Path(created["sidecar_path"]).is_file())

            tweaked = call_tool(
                "qing_color_dctl_node",
                {"action": "tweak", "name": "shot01_exp", "params": {"exposure_ev": 0.9}, "out_dir": tmp},
            )
            self.assertTrue(tweaked["ok"], tweaked)
            self.assertAlmostEqual(tweaked["params"]["exposure_ev"], 0.9)
            self.assertAlmostEqual(tweaked["params"]["temp"], 0.2)  # preserved

            inspected = call_tool("qing_color_dctl_node", {"action": "inspect", "name": "shot01_exp", "out_dir": tmp})
            self.assertTrue(inspected["ok"], inspected)
            self.assertIn("0.900000", inspected["source"])

            removed = call_tool("qing_color_dctl_node", {"action": "remove", "name": "shot01_exp", "out_dir": tmp})
            self.assertTrue(removed["ok"], removed)
            self.assertEqual(removed["count"], 2)

    def test_path_c_gui_nodes_safety_gates(self) -> None:
        probe = gui_nodes.probe_window()
        self.assertIn("platform", probe)
        self.assertIn("backend", probe)

        # Refuses without confirm_gui=true
        blocked = call_tool("qing_color_gui_nodes", {"action": "add_serial"})
        self.assertFalse(blocked["ok"])
        self.assertEqual(blocked["error"], "preflight_failed")

        # dry_run succeeds without sending any keystroke
        plan = call_tool(
            "qing_color_gui_nodes",
            {"action": "append_node_chain", "labels": ["CST_IN", "EXP", "LOOK", "CST_OUT"], "dry_run": True},
        )
        self.assertTrue(plan["ok"], plan)
        self.assertEqual(len(plan["plan"]), 4)
        self.assertEqual(plan["plan"][1]["hotkey"], "Alt+S")

    def test_resolve_21_2_2_compound_project_tools(self) -> None:
        cur = call_tool("qing_compound_project", {"action": "project_library_current"})
        self.assertTrue(cur["ok"], cur)
        lst = call_tool("qing_compound_project", {"action": "project_library_list"})
        self.assertTrue(lst["ok"], lst)
        self.assertGreaterEqual(len(lst["libraries"]), 1)
        ws = call_tool("qing_compound_project", {"action": "remote_workstations"})
        self.assertTrue(ws["ok"], ws)
        cc = call_tool("qing_compound_project", {"action": "compound_inspect", "item_index": 0})
        self.assertTrue(cc["ok"], cc)
        tr = call_tool("qing_compound_project", {"action": "trim_item", "item_index": 0, "start_frame": 0, "end_frame": 120})
        self.assertTrue(tr["ok"], tr)


if __name__ == "__main__":
    unittest.main()
