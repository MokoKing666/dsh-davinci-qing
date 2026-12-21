#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Color Node Lab tools (v2.1.0): Path A + Path B + Path C.

Gives creators and agents every realistic way to build, inspect, and adjust
independent Color nodes on DaVinci Resolve 21.2.2:

- ``qing_color_drx_library`` (Path A): Manage real user-exported ``.drx`` node
  skeleton templates, inspect/diff readable XML structure, apply templates with
  checkpoints, and safely patch verified XML text/attribute fields (refusing
  undocumented binary blobs).
- ``qing_color_dctl_node`` (Path B): Parametric DCTL GPU shader nodes backed by
  JSON sidecars (6 archetypes + optional ``DEFINE_UI_PARAMS`` sliders).
  Uses Official MCP ``write_dctl`` when available so Resolve 21.2.2 nodes bound
  to ``MCP/<name>.dctl`` hot-reload automatically on the next frame!
- ``qing_color_gui_nodes`` (Path C): Opt-in Color Page hotkey node builder
  (``Alt+S`` / ``Alt+P`` / ``Alt+L`` / ``Shift+S`` / ``Alt+O``) with strict
  foreground-window guard, ``GetNumNodes()`` before/after verification, and
  immediate API labeling/coloring after creation.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field

from . import dctl_nodes as _dctl
from . import drx_utils as _drx
from . import gui_nodes as _gui
from .errors import ApiFailureError, PreflightError, UnsupportedError
from .safety_guard import record_mutation, resolve_checkpoint
from .tools_common import SideEffect, find_item_by_index, ok, qing_tool, session


def _timeline_of(project: Any, name: str | None) -> Any:
    from .timeline_tools import _pick_timeline

    return _pick_timeline(project, name)


def _graph_of(item: Any) -> Any:
    fn = getattr(item, "GetNodeGraph", None)
    if not callable(fn):
        raise UnsupportedError("当前片段不支持 GetNodeGraph（需要 Resolve 19+）。")
    graph = fn()
    if graph is None:
        raise ApiFailureError("片段返回了空的节点图。")
    return graph


def _write_dctl_file(name: str, source: str, out_dir: Path | None = None) -> dict[str, Any]:
    """Write DCTL via Official MCP write_dctl (compile + hot-reload) if available, else local disk."""

    filename = name if name.lower().endswith(".dctl") else f"{name}.dctl"
    if out_dir is None:
        try:
            from . import official_mcp

            if official_mcp.availability().get("available"):
                res = official_mcp.call_once("write_dctl", {"path": filename, "content": source}, timeout=30.0)
                if not res.get("is_error"):
                    local_path = _dctl.default_mcp_lut_dir() / filename
                    return {
                        "backend": "official_mcp/write_dctl",
                        "lut_ref": f"MCP/{filename}",
                        "dctl_path": str(local_path),
                        "official_response": res.get("text") or "",
                    }
        except Exception:  # noqa: BLE001 - fall back to local disk write
            pass

    target_dir = out_dir or _dctl.default_mcp_lut_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    dest = target_dir / filename
    dest.write_text(source, encoding="utf-8", newline="\n")
    return {
        "backend": "local_disk",
        "lut_ref": f"MCP/{filename}" if out_dir is None else str(dest.resolve()),
        "dctl_path": str(dest.resolve()),
    }


def register(server: Any) -> None:
    """Register the 3 Color Node Lab tools (A + B + C)."""

    # -- Path A: qing_color_drx_library ---------------------------------------
    @qing_tool(
        server,
        name="qing_color_drx_library",
        title="DRX 节点骨架库与 XML 检查（A 路线）",
        summary=(
            "管理真实导出的 `.drx` 节点树骨架模板：`list` / `inspect` / `save_template` / "
            "`apply_template` / `delete_template` / `diff_xml` / `patch_xml_field`。"
            "诚实边界：绝不凭空伪造未公开的二进制 `.drx` payload；`patch_xml_field` 仅修改可读 XML 字段并拒绝触碰 "
            "`Body`/`EffectFiltersBA` 等私有二进制块，改动前自动生成 `.bak` 并做 XML 合法性回读。"
        ),
        side_effect=SideEffect(
            effect="list / inspect / diff_xml 只读；save/delete/patch 会写模板库文件；apply_template 修改调色前自动建检查点备份。",
            when="复用多套多节点骨架（串行/并行/图层）、检查 .drx 节点结构或对比两个版本的差异时。",
        ),
        read_only=False,
        idempotent=False,
    )
    def qing_color_drx_library(
        action: Annotated[
            Literal["list", "inspect", "save_template", "apply_template", "delete_template", "diff_xml", "patch_xml_field"],
            Field(description="操作类型。"),
        ] = "list",
        name: Annotated[str | None, Field(description="模板名称或 slug。")] = None,
        drx_path: Annotated[str | None, Field(description="源 .drx 文件路径（inspect / save_template / patch_xml_field / apply_template）。")] = None,
        compare_path: Annotated[str | None, Field(description="diff_xml 的第二个 .drx 文件路径。")] = None,
        description: Annotated[str, Field(description="save_template 模板说明。")] = "",
        tags: Annotated[list[str] | None, Field(description="save_template 标签列表。")] = None,
        node_map: Annotated[list[dict[str, Any]] | None, Field(description="可选：记录每颗节点职责，如 [{index:1, label:'CST_IN'}]。")] = None,
        tag_name: Annotated[str | None, Field(description="patch_xml_field 目标 XML 标签名。")] = None,
        attribute: Annotated[str | None, Field(description="patch_xml_field 目标属性名；留空改元素文本。")] = None,
        new_value: Annotated[str | None, Field(description="patch_xml_field 写入的新值。")] = None,
        occurrence: Annotated[int, Field(description="patch_xml_field 匹配序号（0 基）。", ge=0)] = 0,
        output_path: Annotated[str | None, Field(description="patch_xml_field 输出路径；留空原地改写并自动备份 .bak。")] = None,
        grade_mode: Annotated[int, Field(description="apply_template 的 gradeMode：0 无关键帧 / 1 源时间码 / 2 起始帧。", ge=0, le=2)] = 0,
        item_index: Annotated[int, Field(description="apply_template 视频片段序号（0 基）。", ge=0)] = 0,
        timeline_name: Annotated[str | None, Field(description="时间线名称；留空为当前时间线。")] = None,
        library_dir: Annotated[str | None, Field(description="可选：自定义模板库目录。")] = None,
        overwrite: Annotated[bool, Field(description="是否允许覆盖同名模板。")] = False,
        allow_without_backup: Annotated[bool, Field(description="跳过时间线检查点备份。")] = False,
    ) -> dict[str, Any]:
        if action == "list":
            return ok(_drx.list_templates(library_dir))
        if action == "inspect":
            target = drx_path or (_drx.resolve_template_path(name, library_dir) if name else None)
            if not target:
                raise PreflightError("inspect 需要传入 drx_path 或已存在的模板 name。")
            res = _drx.inspect_drx(target)
            if not res.get("ok"):
                raise ApiFailureError(res.get("message") or "DRX inspect failed", detail=res)
            return ok(res)
        if action == "save_template":
            if not drx_path or not name:
                raise PreflightError("save_template 需要同时传入 drx_path 与 name。")
            res = _drx.save_template(drx_path, name, description=description, tags=tags, node_map=node_map, custom_dir=library_dir, overwrite=overwrite)
            if not res.get("ok"):
                raise ApiFailureError(res.get("message") or "save_template failed", detail=res)
            return ok(res)
        if action == "delete_template":
            if not name:
                raise PreflightError("delete_template 需要传入 name。")
            res = _drx.delete_template(name, custom_dir=library_dir)
            if not res.get("ok"):
                raise ApiFailureError(res.get("message") or "delete_template failed", detail=res)
            return ok(res)
        if action == "diff_xml":
            if not drx_path or not compare_path:
                raise PreflightError("diff_xml 需要同时传入 drx_path 与 compare_path。")
            res = _drx.diff_drx_xml(drx_path, compare_path)
            if not res.get("ok"):
                raise ApiFailureError(res.get("message") or "diff_xml failed", detail=res)
            return ok(res)
        if action == "patch_xml_field":
            target = drx_path or (_drx.resolve_template_path(name, library_dir) if name else None)
            if not target or not tag_name or new_value is None:
                raise PreflightError("patch_xml_field 需要传入 drx_path/name、tag_name 与 new_value。")
            res = _drx.patch_xml_field(target, tag_name=tag_name, new_value=new_value, occurrence=occurrence, attribute=attribute, output_path=output_path)
            if not res.get("ok"):
                raise ApiFailureError(res.get("message") or "patch_xml_field failed", detail=res)
            return ok(res)

        # apply_template
        target = _drx.resolve_template_path(name or drx_path or "", library_dir)
        if target is None:
            raise PreflightError("未找到指定的 DRX 模板或文件路径。")
        sess = session()
        project = sess.project()
        timeline = _timeline_of(project, timeline_name)
        item = find_item_by_index(timeline, item_index, track_type="video")
        graph = _graph_of(item)
        checkpoint = resolve_checkpoint(project, timeline, reason=f"drx_library:apply:{target.stem}", allow_without_backup=allow_without_backup)
        applied = bool(graph.ApplyGradeFromDRX(str(target), grade_mode))
        if not applied:
            raise ApiFailureError(f"ApplyGradeFromDRX({target}) 返回 False。")
        record_mutation("color_drx_apply_template", {"path": str(target), "item_index": item_index, "backup": checkpoint.backup_name})
        return ok({"applied": True, "drx_path": str(target), "item_index": item_index, "grade_mode": grade_mode, "checkpoint": checkpoint.as_dict()})

    # -- Path B: qing_color_dctl_node -----------------------------------------
    @qing_tool(
        server,
        name="qing_color_dctl_node",
        title="参数化 DCTL 着色器节点（B 路线）",
        summary=(
            "把每颗调色节点变成**可读、可单独微调参数、非烘焙 LUT** 的 GPU DCTL 着色器节点（6 套原型："
            "`exposure_wb` / `contrast_pivot` / `primary_cdl` / `split_tone` / `vignette` / `film_curve`）。"
            "伴随 `.params.json` sidecar 记录精确数值，支持 `tweak` 只改单个参数；"
            "官方 MCP 可用时走 `write_dctl`（Resolve 21.2.2 官方确认已挂载 `MCP/<name>.dctl` 的节点会自动热更新），"
            "否则写本地目录并调用 `ValidateDCTL` + `RefreshLUTList`。"
        ),
        side_effect=SideEffect(
            effect="catalog / inspect 只读；create_or_update / tweak / remove 会写或删 DCTL 文件；mount 会改节点 LUT 并先建检查点备份。",
            when="需要给不同节点分配独立、可反复微调的参数化调色模块（而不是一次性死 LUT）时。",
        ),
        read_only=False,
        idempotent=False,
    )
    def qing_color_dctl_node(
        action: Annotated[
            Literal["catalog", "create_or_update", "inspect", "tweak", "mount", "remove"],
            Field(description="操作类型。"),
        ] = "catalog",
        name: Annotated[str | None, Field(description="DCTL 节点名（如 'exp_shot01'，自动补 .dctl）。")] = None,
        archetype: Annotated[
            Literal["exposure_wb", "contrast_pivot", "primary_cdl", "split_tone", "vignette", "film_curve"],
            Field(description="着色器原型。"),
        ] = "exposure_wb",
        params: Annotated[dict[str, float] | None, Field(description="要写入或微调的参数键值对。")] = None,
        include_ui: Annotated[bool, Field(description="是否输出 DEFINE_UI_PARAMS 滑块（ResolveFX DCTL 插件界面可手拖）。")] = False,
        mount_node_index: Annotated[int | None, Field(description="可选：创建后立即挂载到该 1 基节点序号。", ge=1)] = None,
        item_index: Annotated[int, Field(description="目标视频片段序号（0 基）。", ge=0)] = 0,
        timeline_name: Annotated[str | None, Field(description="时间线名称；留空为当前时间线。")] = None,
        out_dir: Annotated[str | None, Field(description="可选：自定义 DCTL 输出目录（测试/离线模式常用）。")] = None,
        allow_without_backup: Annotated[bool, Field(description="跳过时间线检查点备份。")] = False,
    ) -> dict[str, Any]:
        custom_dir = Path(out_dir).expanduser().resolve() if out_dir else None

        if action == "catalog":
            return ok({"archetypes": _dctl.ARCHETYPES, "default_dir": str(_dctl.default_mcp_lut_dir())})

        if not name:
            raise PreflightError(f"{action} 需要传入 name（如 'node_exp_01'）。")

        if action == "inspect":
            sc = _dctl.load_sidecar(name, custom_dir)
            if not sc:
                raise ApiFailureError(f"未找到 DCTL 节点 sidecar：{name}")
            dctl_p = Path(sc["dctl_path"])
            source = dctl_p.read_text(encoding="utf-8", errors="replace") if dctl_p.is_file() else ""
            return ok({"sidecar": sc, "source": source})

        if action == "remove":
            dctl_p = _dctl.dctl_path_for(name, custom_dir)
            sc_p = _dctl.sidecar_path_for(name, custom_dir)
            removed: list[str] = []
            for p in (dctl_p, sc_p):
                if p.is_file():
                    p.unlink()
                    removed.append(str(p))
            return ok({"removed": removed, "count": len(removed)})

        if action == "tweak":
            sc = _dctl.load_sidecar(name, custom_dir)
            if not sc:
                raise PreflightError(f"tweak 未找到现有节点 {name!r}，请先调用 create_or_update。")
            archetype = sc["archetype"]
            merged = _dctl.merge_params(archetype, params, base=sc.get("params"))
            include_ui = bool(sc.get("include_ui", include_ui))
            source, final_params = _dctl.render_dctl(archetype, merged, include_ui=include_ui)
        elif action == "create_or_update":
            source, final_params = _dctl.render_dctl(archetype, params, include_ui=include_ui)
        else:  # mount
            sc = _dctl.load_sidecar(name, custom_dir)
            if not sc:
                raise PreflightError(f"mount 未找到现有节点 {name!r}，请先调用 create_or_update。")
            sess = session()
            project = sess.project()
            timeline = _timeline_of(project, timeline_name)
            item = find_item_by_index(timeline, item_index, track_type="video")
            graph = _graph_of(item)
            node_idx = mount_node_index or 1
            checkpoint = resolve_checkpoint(project, timeline, reason=f"dctl_node:mount:{name}", allow_without_backup=allow_without_backup)
            refresh_fn = getattr(project, "RefreshLUTList", None)
            if callable(refresh_fn):
                try:
                    refresh_fn()
                except Exception:  # noqa: BLE001
                    pass
            lut_ref = sc.get("lut_ref") or f"MCP/{Path(sc['dctl_path']).name}"
            previous_lut = None
            try:
                previous_lut = graph.GetLUT(node_idx)
            except Exception:  # noqa: BLE001
                pass
            if not graph.SetLUT(node_idx, lut_ref):
                raise ApiFailureError(f"SetLUT({node_idx}, {lut_ref!r}) 返回 False。")
            record_mutation("color_dctl_node_mount", {"name": name, "node_index": node_idx, "lut_ref": lut_ref, "replaced": previous_lut, "backup": checkpoint.backup_name})
            return ok({"mounted": True, "node_index": node_idx, "lut_ref": lut_ref, "replaced_lut": previous_lut, "checkpoint": checkpoint.as_dict()})

        # Optional native ValidateDCTL when connected
        validation_error: str | None = None
        validation_checked = False
        try:
            sess = session()
            if sess.is_connected():
                val_fn = getattr(sess.resolve, "ValidateDCTL", None)
                if callable(val_fn):
                    validation_checked = True
                    err = val_fn(source)
                    if err not in (None, ""):
                        validation_error = str(err)
        except Exception:  # noqa: BLE001
            pass

        if validation_error:
            raise ApiFailureError(f"ValidateDCTL 校验失败：{validation_error}", detail={"source": source})

        written = _write_dctl_file(name, source, out_dir=custom_dir)
        dctl_file = Path(written["dctl_path"])
        sc_path = _dctl.save_sidecar(name, archetype, final_params, dctl_path=dctl_file, include_ui=include_ui, out_dir=custom_dir)

        payload: dict[str, Any] = {
            "action": action,
            "name": name,
            "archetype": archetype,
            "params": final_params,
            "include_ui": include_ui,
            "validation_checked": validation_checked,
            "sidecar_path": str(sc_path),
            **written,
        }

        if mount_node_index is not None:
            sess = session()
            project = sess.project()
            timeline = _timeline_of(project, timeline_name)
            item = find_item_by_index(timeline, item_index, track_type="video")
            graph = _graph_of(item)
            checkpoint = resolve_checkpoint(project, timeline, reason=f"dctl_node:mount:{name}", allow_without_backup=allow_without_backup)
            refresh_fn = getattr(project, "RefreshLUTList", None)
            if callable(refresh_fn):
                try:
                    refresh_fn()
                except Exception:  # noqa: BLE001
                    pass
            ok_flag = bool(graph.SetLUT(mount_node_index, written["lut_ref"]))
            if not ok_flag:
                raise ApiFailureError(f"挂载 {written['lut_ref']} 到节点 {mount_node_index} 失败。")
            payload["mounted"] = True
            payload["mount_node_index"] = mount_node_index
            payload["checkpoint"] = checkpoint.as_dict()
            record_mutation("color_dctl_node_mount", {"name": name, "node_index": mount_node_index, "lut_ref": written["lut_ref"], "backup": checkpoint.backup_name})

        return ok(payload)

    # -- Path C: qing_color_gui_nodes -----------------------------------------
    @qing_tool(
        server,
        name="qing_color_gui_nodes",
        title="调色页热键建节点宏（C 路线 · 显式确认）",
        summary=(
            "通过本机操作系统热键（Windows 零依赖 `ctypes` / macOS `osascript` / Linux `xdotool`）"
            "在 DaVinci Resolve 调色页**真实创建空白节点**（`Alt+S` 串行 / `Alt+P` 并行 / `Alt+L` 图层 / "
            "`Shift+S` 前插 / `Alt+O` 外部），并支持 `append_node_chain` 一次建出多颗节点后**立刻调用原生 API 打标签和色标**。"
            "安全守卫：必须显式传 `confirm_gui=true`（或 `dry_run=true`）；发键前强校验前台窗口是 DaVinci Resolve。"
        ),
        side_effect=SideEffect(
            effect="probe_window 只读；其余操作会向 DaVinci Resolve 窗口发送真实键盘快捷键，可能打断焦点。",
            when="需要从零动态新建空白 Color 节点（且官方 API 尚未开放 AddSerialNode）时。",
        ),
        read_only=False,
        idempotent=False,
    )
    def qing_color_gui_nodes(
        action: Annotated[
            Literal["probe_window", "add_serial", "add_parallel", "add_layer", "add_before", "add_outside", "append_node_chain", "undo_last_ui_step"],
            Field(description="操作类型。"),
        ] = "probe_window",
        labels: Annotated[
            list[str] | None,
            Field(description="append_node_chain 的节点标签序列，如 ['CST_IN', 'BALANCE', 'EXP', 'LOOK', 'CST_OUT']（依次建串行节点并打标签）。"),
        ] = None,
        colors: Annotated[list[str] | None, Field(description="可选：append_node_chain 对应的节点色标列表。")] = None,
        auto_focus: Annotated[bool, Field(description="Windows 上若 Resolve 未在前台，是否尝试自动前置窗口。")] = True,
        confirm_gui: Annotated[bool, Field(description="显式确认允许发送真实键盘热键（防误触）。")] = False,
        dry_run: Annotated[bool, Field(description="仅预演将要发送的热键与节点标签计划，不触发真实按键。")] = False,
        item_index: Annotated[int, Field(description="验证节点数与打标签的目标视频片段序号（0 基）。", ge=0)] = 0,
        timeline_name: Annotated[str | None, Field(description="时间线名称；留空为当前时间线。")] = None,
    ) -> dict[str, Any]:
        if action == "probe_window":
            return ok(_gui.probe_window())

        if os.environ.get("QING_ENABLE_GUI_AUTOMATION", "1").strip().lower() in {"0", "false", "no", "off"}:
            raise PreflightError(
                "调色页 GUI 热键宏已在插件配置中关闭（enableGuiAutomation=false）。",
                hint="如需使用，请在配置里将 enableGuiAutomation 设为 true。",
            )

        if not dry_run and not confirm_gui:
            raise PreflightError(
                "为避免误触键盘焦点，发送热键前必须显式传 confirm_gui=true（或先传 dry_run=true 预演）。",
                hint="先确保 Resolve 停在 Color 页节点图上，再带 confirm_gui=true 调用。",
            )

        if action == "append_node_chain":
            chain = [str(x).strip() for x in (labels or []) if str(x).strip()]
            if not chain:
                raise PreflightError("append_node_chain 需要非空的 labels 列表。")
            if dry_run:
                plan = [{"index": i + 1, "label": lbl, "color": (colors[i] if colors and i < len(colors) else None), "hotkey": None if i == 0 else "Alt+S"} for i, lbl in enumerate(chain)]
                return ok({"dry_run": True, "plan": plan, "note": "Index 1 reuses existing base node; subsequent items send Alt+S then label via API."})
            sess = session()
            project = sess.project()
            timeline = _timeline_of(project, timeline_name)
            try:
                sess.ensure_page("color")
            except Exception:  # noqa: BLE001
                pass
            item = find_item_by_index(timeline, item_index, track_type="video")
            graph = _graph_of(item)
            before_count = int(graph.GetNumNodes() or 0)
            steps_log: list[dict[str, Any]] = []
            for idx, lbl in enumerate(chain, start=1):
                if idx > before_count:
                    sent = _gui.send_hotkey("add_serial", auto_focus=auto_focus, dry_run=False)
                    if not sent.get("ok"):
                        raise ApiFailureError(sent.get("message") or "hotkey failed", detail={"step": idx, "sent": sent})
                    steps_log.append({"index": idx, "hotkey": "Alt+S", "ok": True})
                try:
                    graph.SetNodeLabel(idx, lbl)
                except Exception:  # noqa: BLE001
                    pass
                if colors and idx - 1 < len(colors) and colors[idx - 1]:
                    try:
                        graph.SetNodeColor(idx, str(colors[idx - 1]))
                    except Exception:  # noqa: BLE001
                        pass
            after_count = int(graph.GetNumNodes() or 0)
            record_mutation("color_gui_append_node_chain", {"before": before_count, "after": after_count, "labels": chain})
            return ok({"before_nodes": before_count, "after_nodes": after_count, "labels": chain, "hotkeys_sent": steps_log})

        hotkey_action = "undo" if action == "undo_last_ui_step" else action
        if dry_run:
            return ok(_gui.send_hotkey(hotkey_action, auto_focus=auto_focus, dry_run=True))

        # Best-effort node count verification when connected
        before_count: int | None = None
        graph = None
        try:
            sess = session()
            if sess.is_connected():
                sess.ensure_page("color")
                item = find_item_by_index(_timeline_of(sess.project(), timeline_name), item_index, track_type="video")
                graph = _graph_of(item)
                before_count = int(graph.GetNumNodes() or 0)
        except Exception:  # noqa: BLE001
            pass

        sent = _gui.send_hotkey(hotkey_action, auto_focus=auto_focus, dry_run=False)
        if not sent.get("ok"):
            raise ApiFailureError(sent.get("message") or "hotkey failed", detail=sent)

        after_count: int | None = None
        if graph is not None:
            try:
                after_count = int(graph.GetNumNodes() or 0)
            except Exception:  # noqa: BLE001
                pass
        return ok({**sent, "before_nodes": before_count, "after_nodes": after_count, "node_delta": (after_count - before_count) if (before_count is not None and after_count is not None) else None})


__all__ = ["register"]
