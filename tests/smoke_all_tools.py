#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全工具冒烟测试：对 76 个工具各打一次最小调用，确保没有"未预期崩溃"。

判定标准：
* ``ok=true``            → 工具正常工作；
* ``ok=false`` + 已知错误码 → 预期内的业务错误（参数不全/环境不满足）；
* ``error=unexpected_error`` → **失败**，说明代码有 bug。
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

os.environ["QING_DAVINCI_FAKE"] = "1"

from lib.modules.console_text import use_utf8_console  # noqa: E402

use_utf8_console()
_TMP = Path(tempfile.mkdtemp(prefix="qing_smoke_"))
os.environ["QING_STATE_DIR"] = str(_TMP / "state")
os.environ["QING_TEMP_DIR"] = str(_TMP / "previews")

# 造夹具素材
MEDIA = _TMP / "media"
MEDIA.mkdir()
(MEDIA / "A001C003_20240315_0001.mov").write_bytes(b"\0" * 8)
(MEDIA / "CAM_B_20240316_0001.mp4").write_bytes(b"\0" * 8)
CUBE = _TMP / "look.cube"
CUBE.write_text("TITLE \"t\"\nLUT_3D_SIZE 2\n" + "0 0 0\n1 0 0\n0 1 0\n1 1 0\n0 0 1\n1 0 1\n0 1 1\n1 1 1\n", encoding="utf-8")
DRX = _TMP / "look.drx"
DRX.write_text("<xml/>", encoding="utf-8")
SRT = _TMP / "sub.srt"
SRT.write_text("1\n00:00:01,000 --> 00:00:02,000\n青青\n", encoding="utf-8")
EXPORT_DIR = _TMP / "exports"
EXPORT_DIR.mkdir()

KNOWN_ERRORS = {
    "preflight_failed", "api_failure", "unsupported", "no_project", "no_timeline",
    "resolve_not_connected", "resolve_not_installed", "backup_failed",
    "resolve_free_version", "unexpected_error",
    # 模拟器模式刻意禁用官方 MCP（避免读到真实工程），依赖它的参数会报这个码
    "official_mcp_unavailable",
}

CASES: list[tuple[str, dict]] = [
    ("qing_resolve_health", {}),
    ("qing_project_overview", {"include_timeline_items": True}),
    ("qing_open_page", {"page": "color"}),
    ("qing_media_scan_folder", {"folder": str(MEDIA)}),
    ("qing_media_import_folder", {"folder": str(MEDIA), "bin_path": "Master/Smoke"}),
    ("qing_media_list_bins", {"max_depth": 4}),
    ("qing_media_search", {"query": "A001"}),
    ("qing_media_auto_bin", {"rule": "by_kind", "source_bin": "Master/Smoke"}),
    ("qing_media_set_metadata", {"metadata": {"Scene": "1"}, "bin_path": "Master"}),
    ("qing_media_export_metadata", {"target_path": str(_TMP / "metadata.csv")}),
    ("qing_timeline_inspect", {}),
    ("qing_timeline_create", {"name": "Smoke_TL", "fps": "25"}),
    ("qing_timeline_add_clips", {"placements": [
        {"clip_name": "A001C003_20240315_0001", "track_type": "video", "track_index": 1},
        {"clip_name": "CAM_B_20240316_0001", "track_type": "video", "track_index": 1, "record_frame": 30},
    ]}),
    ("qing_timeline_get_clip_properties", {"item_index": 0}),
    ("qing_timeline_set_clip_properties", {"properties": {"ZoomX": 1.1}, "item_indexes": [0]}),
    ("qing_timeline_add_markers", {"markers": [{"frame": 5, "color": "Red", "name": "m1"}]}),
    ("qing_timeline_read_markers", {}),
    # 入出点：Deliver 的 MarkIn/MarkOut 就取这里，所以放在导出与交付之前
    ("qing_timeline_mark_inout", {"action": "set", "mark_in": 0, "mark_out": 48, "mark_type": "all"}),
    ("qing_timeline_mark_inout", {"action": "get"}),
    ("qing_timeline_export", {"target_path": str(EXPORT_DIR / "smoke.aaf"), "export_type": "aaf", "export_subtype": "aaf_new"}),
    ("qing_timeline_delete_markers", {"mode": "by_color", "color": "Red"}),
    ("qing_timeline_import_srt", {"srt_path": str(SRT)}),
    ("qing_timeline_set_track_state", {"track_type": "video", "track_index": 2, "locked": False}),
    ("qing_color_inspect_nodes", {}),
    # 官方 MCP 增强项：模拟器模式下刻意禁用，此处应正常返回 ok（grade_detail.available=false）
    ("qing_color_inspect_nodes", {"include_grade_detail": True}),
    ("qing_color_label_nodes", {"node_index": 1, "label": "BALANCE", "color": "Orange"}),
    # 用 label 定位，覆盖「删节点后序号会重排」的稳定寻址路径
    ("qing_color_set_lut", {"lut_path": str(CUBE), "node_label": "BALANCE"}),
    ("qing_color_set_node_enabled", {"node_label": "BALANCE", "enabled": True}),
    # copy_grade 放在 delete_clips 之前，保证时间线上仍有多个片段
    ("qing_color_copy_grade", {"whole_timeline": True}),
    ("qing_color_apply_drx", {"drx_path": str(DRX), "scope": "whole_timeline"}),
    # Tier 2 CLI-Anything 工具
    ("qing_toolchain", {"action": "discover"}),
    ("qing_preview_bundle", {"action": "capture", "recipe": "smoke-bundle", "root_dir": str(_TMP / "bundles"), "prefer_native": True}),
    ("qing_preview_bundle", {"action": "list", "root_dir": str(_TMP / "bundles")}),
    ("qing_preview_bundle", {"action": "latest", "recipe": "smoke-bundle", "root_dir": str(_TMP / "bundles")}),
    # Tier 3 Resolve 21.0–21.2 工具（9 个）
    ("qing_color_auto", {"action": "get_enabled", "item_index": 0}),
    ("qing_color_auto", {"action": "get_cdl", "item_index": 0, "node_index": 1}),
    ("qing_color_auto", {"action": "set_cdl", "item_index": 0, "node_index": 1, "slope": "1.05 1.0 0.96", "saturation": 1.05}),
    # Color Node Lab (v2.1.0: Path A + B + C)
    ("qing_color_drx_library", {"action": "list", "library_dir": str(_TMP / "drx_lib")}),
    ("qing_color_dctl_node", {"action": "catalog"}),
    ("qing_color_dctl_node", {"action": "create_or_update", "name": "smoke_exp", "archetype": "exposure_wb", "params": {"exposure_ev": 0.5, "temp": 0.1}, "out_dir": str(_TMP / "dctls"), "mount_node_index": 1}),
    ("qing_color_dctl_node", {"action": "tweak", "name": "smoke_exp", "params": {"exposure_ev": 0.8}, "out_dir": str(_TMP / "dctls")}),
    ("qing_color_dctl_node", {"action": "inspect", "name": "smoke_exp", "out_dir": str(_TMP / "dctls")}),
    ("qing_color_gui_nodes", {"action": "probe_window"}),
    ("qing_color_gui_nodes", {"action": "append_node_chain", "labels": ["CST_IN", "BALANCE", "LOOK"], "dry_run": True}),
    # Resolve 21.2.1–21.2.2
    ("qing_compound_project", {"action": "project_library_current"}),
    ("qing_compound_project", {"action": "project_library_list"}),
    ("qing_compound_project", {"action": "remote_workstations"}),
    ("qing_compound_project", {"action": "compound_inspect", "item_index": 0}),
    ("qing_compound_project", {"action": "trim_item", "item_index": 0, "start_frame": 0, "end_frame": 100}),
    ("qing_edit_ops", {"action": "get_blanking"}),
    ("qing_edit_ops", {"action": "delete_gaps"}),
    ("qing_audio_ai", {"action": "normalize_modes"}),
    ("qing_audio_ai", {"action": "analyze_levels", "item_index": 0}),
    ("qing_transcription", {"action": "get"}),
    ("qing_transcription", {"action": "subtitles_status"}),
    ("qing_multicam", {"action": "smart_switch", "options": {}}),
    ("qing_effects", {"action": "list", "media_type": "video"}),
    ("qing_media_ai", {"action": "selected_clips", "scope": "media_pool"}),
    ("qing_photo_album", {"action": "count"}),
    ("qing_dctl_presets", {"action": "validate_dctl", "dctl_source": "__DEVICE__ float3 transform(int p_Width, int p_Height, int p_X, int p_Y, float p_R, float p_G, float p_B){ return make_float3(p_R,p_G,p_B); }"}),
    ("qing_dctl_presets", {"action": "audio_render_formats"}),
    ("qing_fusion_inspect", {}),
    ("qing_fusion_add_tool", {"tool_type": "TextPlus", "inputs": [{"name": "StyledText", "value": "青青"}]}),
    ("qing_fusion_set_input", {"tool_name": "TextPlus1", "inputs": [{"name": "Size", "value": 0.07}]}),
    # 子剪辑用例放在最后：前面已给素材池片段打好标记（setup_media_markers）
    ("qing_media_markers_to_subclips", {"clip_name": "A001C003_20240315_0001"}),
    ("qing_timeline_delete_clips", {"item_indexes": [0]}),
    ("qing_deliver_list_presets", {}),
    ("qing_deliver_formats", {"format_name": "MP4"}),
    ("qing_deliver_render_settings", {"target_dir": str(_TMP / "render"), "frame_rate": 25, "use_unique_filenames": True}),
    ("qing_deliver_setup_job", {"jobs": [{"target_dir": str(_TMP / "render"), "preset": "H.264 Master", "on_existing": "unique"}]}),
    ("qing_deliver_queue_status", {}),
    ("qing_deliver_start", {"wait_seconds": 0}),
    ("qing_deliver_stop", {}),
    ("qing_deliver_delete_jobs", {}),
    # --- 官方 MCP 层（19 个）：模拟器下全部预期 official_mcp_unavailable ---
    # 这条红线保证模拟测试绝不会读到用户真实工程；真实环境下的验证见 README。
    ("qing_official_tools", {}),
    ("qing_official_launch_resolve", {}),
    ("qing_official_status", {}),
    ("qing_official_whats_new", {"since": "19.0"}),
    ("qing_official_scripting_api", {"api": "DaVinciResolveScript.pyi", "outline": True}),
    ("qing_official_search_api", {"pattern": "marker"}),
    ("qing_official_scripting_docs", {"document": "README.md", "section": "TOC"}),
    ("qing_official_run_script", {"script": "result = 1"}),
    ("qing_official_run_script_unsafe", {"script": "result = 1"}),
    ("qing_official_list_luts", {"kind": "all"}),
    ("qing_official_read_dctl", {"path": "MCP/x.dctl"}),
    ("qing_official_write_dctl", {"path": "x.dctl", "content": "__DEVICE__ float3 t(float3 c){return c;}"}),
    ("qing_official_delete_lut_file", {"path": "x.cube"}),
    ("qing_official_generate_lut", {"path": "x.cube", "size": 17, "transform": "return r, g, b"}),
    ("qing_official_list_extras", {}),
    ("qing_official_install_extras", {"names": ["AI Slate ID"]}),
    ("qing_official_describe_grade", {"source": "timeline_item"}),
    ("qing_official_describe_timeline", {}),
    ("qing_official_get_image", {"source": "timeline"}),
    ("qing_official_get_thumbnails", {"source": "timeline", "count": 4}),
]


def setup_media_markers() -> None:
    """给媒体池里的素材打标记，让子剪辑用例走通正常分支。

    真实场景里这些标记来自源监视器；模拟器直接对 MediaPoolItem 调 AddMarker。
    """

    from lib.modules.resolve_connector import get_session

    session = get_session()
    pool = session.media_pool()
    root = pool.GetRootFolder()
    for _, clip in _walk_clips(root):
        if clip.GetName() == "A001C003_20240315_0001":
            clip.AddMarker(0, "Red", "take1", "", 48)
            clip.AddMarker(60, "Blue", "take2", "", 36)
            return


def _walk_clips(folder):
    for clip in folder.GetClipList() or []:
        yield folder, clip
    for sub in folder.GetSubFolderList() or []:
        yield from _walk_clips(sub)


async def main() -> int:
    from lib.server import build_server

    server = build_server()
    registered = {tool.name for tool in await server.list_tools()}
    covered = {name for name, _ in CASES}

    print(f"已注册 {len(registered)} 个工具，冒烟用例 {len(CASES)} 个")
    missing = registered - covered
    extra = covered - registered
    if missing:
        print(f"  ! 未被冒烟覆盖：{sorted(missing)}")
    if extra:
        print(f"  ! 冒烟里写了不存在的工具：{sorted(extra)}")

    crashes = []
    prepared = False
    for name, args in CASES:
        # 子剪辑用例之前先把源素材的标记准备出来
        if name == "qing_media_markers_to_subclips" and not prepared:
            setup_media_markers()
            prepared = True
        result = await server.call_tool(name, args)
        blocks = result.content
        text = next((b.text for b in blocks if getattr(b, "type", "") == "text"), "")
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            print(f"  ~ {name}: 非 JSON 结果（可能是图片块），bloccks={[b.type for b in blocks]}")
            continue

        if payload.get("ok") is True:
            print(f"  OK   {name}")
        elif payload.get("error") in KNOWN_ERRORS and payload.get("error") != "unexpected_error":
            print(f"  ERR  {name}: {payload['error']} — {payload.get('message', '')[:70]}")
        else:
            print(f"  FAIL {name}: {payload.get('error')} — {payload.get('message', '')[:120]}")
            crashes.append((name, payload))

    print()
    if crashes:
        print(f"❌ {len(crashes)} 个工具出现未预期错误：")
        for name, payload in crashes:
            print(f"   {name}: {json.dumps(payload, ensure_ascii=False)[:300]}")
        return 1

    print(f"✅ 全部 {len(CASES)} 个工具冒烟通过（无未预期错误）")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
