#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""DaVinci Resolve 21.0–21.2 native Scripting API tools (9 cohesive tools).

Every method name and signature matches Blackmagic's official
``DaVinciResolveScript.pyi`` (21.2.0.5). Older Resolve builds without a given
method raise :class:`UnsupportedError` with a clear upgrade hint.
Mutating actions reuse ``resolve_checkpoint`` and ``record_mutation`` so the
4-gate safety model applies uniformly.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field

from .errors import ApiFailureError, PreflightError, UnsupportedError
from .safety_guard import record_mutation, resolve_checkpoint
from .tools_common import SideEffect, find_item_by_index, ok, qing_tool, session


def _require_method(obj: Any, name: str, *, min_version: str = "21.0") -> Any:
    fn = getattr(obj, name, None)
    if not callable(fn):
        raise UnsupportedError(
            f"当前 DaVinci Resolve 对象不支持 {name}（需要 Resolve {min_version}+ Studio）。",
            hint=f"请升级至 DaVinci Resolve Studio {min_version} 或更新版本后重试。",
        )
    return fn


def _safe_items(timeline: Any, track_type: str, track_index: int, item_indices: list[int] | None) -> list[Any]:
    if item_indices:
        return [find_item_by_index(timeline, idx, track_type=track_type) for idx in item_indices]
    get_items = getattr(timeline, "GetItemListInTrack", None)
    if callable(get_items):
        return list(get_items(track_type, track_index) or [])
    return []


def _find_pool_clips(media_pool: Any, clip_names: list[str] | None) -> list[Any]:
    root = media_pool.GetRootFolder()
    collected: list[Any] = []
    wanted = {n.strip().lower() for n in (clip_names or []) if n.strip()}

    def _walk(folder: Any) -> None:
        if folder is None:
            return
        for clip in folder.GetClipList() or []:
            cname = str(clip.GetName() or "")
            if not wanted or cname.strip().lower() in wanted:
                collected.append(clip)
        for sub in folder.GetSubFolderList() or []:
            _walk(sub)

    _walk(root)
    return collected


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


def register(server: Any) -> None:
    """Register the 9 Resolve 21.0–21.2 cohesive tools."""

    # 1. qing_color_auto ------------------------------------------------------
    @qing_tool(
        server,
        name="qing_color_auto",
        title="Auto Color 与原生 CDL（21.2）",
        summary=(
            "调用 DaVinci Resolve 21.2 新增的 Auto Color 与节点原生 CDL 读取能力："
            "`apply` / `set_enabled` / `get_enabled` / `clear` / `get_cdl`。"
            "写入动作前自动执行工程保存与时间线检查点备份。"
        ),
        side_effect=SideEffect(
            effect="get_enabled / get_cdl 只读；apply / set_enabled / clear 会修改目标片段调色并先建立检查点备份。",
            when="批量做 Auto Color 预平衡或直接读取节点 ASC CDL 时。",
        ),
        read_only=False,
        idempotent=False,
    )
    def qing_color_auto(
        action: Annotated[
            Literal["apply", "set_enabled", "get_enabled", "clear", "get_cdl"],
            Field(description="操作类型。"),
        ] = "get_enabled",
        item_index: Annotated[int, Field(description="视频轨片段序号（0 基）。", ge=0)] = 0,
        track_index: Annotated[int, Field(description="视频轨号（1 基）。", ge=1)] = 1,
        node_index: Annotated[int, Field(description="get_cdl 的节点序号（1 基）。", ge=1)] = 1,
        enabled: Annotated[bool, Field(description="set_enabled 的开关值。")] = True,
        timeline_name: Annotated[str | None, Field(description="时间线名称；留空为当前时间线。")] = None,
        allow_without_backup: Annotated[bool, Field(description="跳过备份直接写入。")] = False,
    ) -> dict[str, Any]:
        sess = session()
        project = sess.project()
        timeline = _timeline_of(project, timeline_name)
        item = find_item_by_index(timeline, item_index, track_type="video")

        if action == "get_enabled":
            fn = _require_method(item, "GetAutoColorEnabled", min_version="21.2")
            return ok({"action": action, "item_index": item_index, "enabled": fn()})

        if action == "get_cdl":
            graph = _graph_of(item)
            fn = _require_method(graph, "GetCDL", min_version="21.2")
            return ok({"action": action, "item_index": item_index, "node_index": node_index, "cdl": fn(node_index)})

        checkpoint = resolve_checkpoint(
            project,
            timeline,
            reason=f"color_auto:{action}",
            allow_without_backup=allow_without_backup,
        )
        if action == "apply":
            ok_flag = bool(_require_method(item, "ApplyAutoColor", min_version="21.2")())
        elif action == "set_enabled":
            ok_flag = bool(_require_method(item, "SetAutoColorEnabled", min_version="21.2")(enabled))
        else:
            ok_flag = bool(_require_method(item, "ClearAutoColor", min_version="21.2")())

        if not ok_flag:
            raise ApiFailureError(f"Auto Color 操作 {action} 返回 False。")
        record_mutation(f"color_auto_{action}", {"item_index": item_index, "backup": checkpoint.backup_name})
        return ok({"action": action, "item_index": item_index, "success": True, "checkpoint": checkpoint.as_dict()})

    # 2. qing_edit_ops --------------------------------------------------------
    @qing_tool(
        server,
        name="qing_edit_ops",
        title="时间线精剪操作（21.1–21.1.2）",
        summary=(
            "覆盖 Resolve 21.1–21.1.2 原生精剪 API：`delete_gaps`、`move_items`、"
            "`ripple_delete_silence`、`add_transition`、`get_fades`/`set_fades`、"
            "`get_speed`/`set_speed`、`copy_attributes`、`get_blanking`/`set_blanking`。"
        ),
        side_effect=SideEffect(
            effect="get_* 为只读；其余操作会修改时间线或片段属性，并先建立检查点备份。",
            when="删空隙、波纹删静音、加转场、设淡入淡出/变速、复制属性或遮幅时。",
        ),
        read_only=False,
        idempotent=False,
    )
    def qing_edit_ops(
        action: Annotated[
            Literal[
                "delete_gaps",
                "move_items",
                "ripple_delete_silence",
                "add_transition",
                "get_fades",
                "set_fades",
                "get_speed",
                "set_speed",
                "copy_attributes",
                "get_blanking",
                "set_blanking",
            ],
            Field(description="精剪操作类型。"),
        ],
        track_type: Annotated[Literal["video", "audio"], Field(description="目标轨道类型。")] = "video",
        track_index: Annotated[int, Field(description="目标轨道序号（1 基）。", ge=1)] = 1,
        item_index: Annotated[int, Field(description="单片段操作的片段序号（0 基）。", ge=0)] = 0,
        item_indices: Annotated[list[int] | None, Field(description="多片段操作的片段序号列表（0 基）。")] = None,
        options: Annotated[dict[str, Any] | None, Field(description="透传给官方 API 的字典参数（如 position/fades/speedOptions/transitionOptions）。")] = None,
        move_linked: Annotated[bool, Field(description="move_items 是否联动移动链接片段。")] = True,
        subframe_precision: Annotated[bool, Field(description="move_items 是否启用子帧精度。")] = False,
        timeline_name: Annotated[str | None, Field(description="时间线名称；留空为当前时间线。")] = None,
        allow_without_backup: Annotated[bool, Field(description="跳过备份直接写入。")] = False,
    ) -> dict[str, Any]:
        sess = session()
        project = sess.project()
        timeline = _timeline_of(project, timeline_name)
        opts = dict(options or {})

        if action == "get_fades":
            item = find_item_by_index(timeline, item_index, track_type=track_type)
            return ok({"action": action, "fades": _require_method(item, "GetFades", min_version="21.1")()})
        if action == "get_speed":
            item = find_item_by_index(timeline, item_index, track_type=track_type)
            return ok({"action": action, "speed": _require_method(item, "GetSpeed", min_version="21.1")()})
        if action == "get_blanking":
            return ok({"action": action, "output_blanking": _require_method(timeline, "GetOutputBlanking", min_version="21.1")()})

        checkpoint = resolve_checkpoint(
            project,
            timeline,
            reason=f"edit_ops:{action}",
            allow_without_backup=allow_without_backup,
        )
        result_data: dict[str, Any] = {"action": action, "checkpoint": checkpoint.as_dict()}
        if action == "delete_gaps":
            res = bool(_require_method(timeline, "DeleteGaps", min_version="21.1.2")())
        elif action == "move_items":
            items = _safe_items(timeline, track_type, track_index, item_indices)
            if not items:
                raise PreflightError("move_items 没有找到目标片段。")
            res = bool(_require_method(timeline, "MoveItems", min_version="21.1.2")(items, opts, move_linked, subframe_precision))
        elif action == "ripple_delete_silence":
            res = bool(_require_method(timeline, "RippleDeleteSilence", min_version="21.1.2")(opts or None))
        elif action == "add_transition":
            tr = _require_method(timeline, "AddTransition", min_version="21.1")(opts)
            res = tr is not None
            result_data["transition_name"] = getattr(tr, "GetName", lambda: None)() if tr else None
        elif action == "set_fades":
            item = find_item_by_index(timeline, item_index, track_type=track_type)
            res = bool(_require_method(item, "SetFades", min_version="21.1")(opts))
        elif action == "set_speed":
            item = find_item_by_index(timeline, item_index, track_type=track_type)
            res = bool(_require_method(item, "SetSpeed", min_version="21.1")(opts))
        elif action == "copy_attributes":
            src = find_item_by_index(timeline, item_index, track_type=track_type)
            targets = _safe_items(timeline, track_type, track_index, item_indices)
            if not targets:
                raise PreflightError("copy_attributes 需要传入目标片段 item_indices。")
            res = bool(_require_method(src, "CopyAttributes", min_version="21.1.2")(targets, opts))
        else:  # set_blanking
            res = bool(_require_method(timeline, "SetOutputBlanking", min_version="21.1")(opts))

        if not res:
            raise ApiFailureError(f"edit_ops.{action} 返回失败。", detail={"options": opts})
        record_mutation(f"edit_ops_{action}", {"backup": checkpoint.backup_name, "options": opts})
        result_data["success"] = True
        return ok(result_data)

    # 3. qing_audio_ai --------------------------------------------------------
    @qing_tool(
        server,
        name="qing_audio_ai",
        title="音频 AI 与响度处理（21.0–21.1.2）",
        summary=(
            "覆盖 Resolve 21.0–21.1.2 音频能力：`normalize`、`normalize_modes`、`analyze_levels`、"
            "`get_voice_isolation`/`set_voice_isolation`（支持轨道级或片段级）、"
            "`classify`/`clear_classification` 与 `generate_speech`。"
        ),
        side_effect=SideEffect(
            effect="normalize_modes / analyze_levels / get_voice_isolation 只读；写入动作会修改音轨/片段或生成语音素材并先备份。",
            when="做响度标准化、AI 人声隔离、音频分类或语音生成时。",
        ),
        read_only=False,
        idempotent=False,
    )
    def qing_audio_ai(
        action: Annotated[
            Literal[
                "normalize",
                "normalize_modes",
                "analyze_levels",
                "get_voice_isolation",
                "set_voice_isolation",
                "classify",
                "clear_classification",
                "generate_speech",
            ],
            Field(description="音频操作类型。"),
        ],
        scope: Annotated[Literal["track", "item", "clip"], Field(description="作用域：track / item / clip。")] = "track",
        track_index: Annotated[int, Field(description="音轨号（1 基）。", ge=1)] = 1,
        item_index: Annotated[int | None, Field(description="音频片段序号（0 基）。", ge=0)] = None,
        item_indices: Annotated[list[int] | None, Field(description="normalize 片段序号列表（0 基）。")] = None,
        standard: Annotated[str, Field(description="analyze_levels 标准名（如 BS.1770-4 / EBU R128）。")] = "EBU R128",
        timecode: Annotated[str | None, Field(description="generate_speech 插入时间码。")] = None,
        options: Annotated[dict[str, Any] | None, Field(description="透传给官方 API 的字典参数（voiceIsolationState / normalizeAudioOptions / speechSettings）。")] = None,
        timeline_name: Annotated[str | None, Field(description="时间线名称；留空为当前时间线。")] = None,
        allow_without_backup: Annotated[bool, Field(description="跳过备份直接写入。")] = False,
    ) -> dict[str, Any]:
        sess = session()
        project = sess.project()
        timeline = _timeline_of(project, timeline_name)
        opts = dict(options or {})

        if action == "normalize_modes":
            return ok({"modes": _require_method(timeline, "GetNormalizeAudioModes", min_version="21.1")()})
        if action == "analyze_levels":
            item = find_item_by_index(timeline, item_index or 0, track_type="audio")
            return ok({"levels": _require_method(item, "AnalyzeAudioLevels", min_version="21.1.2")(standard)})
        if action == "get_voice_isolation":
            if scope == "item":
                item = find_item_by_index(timeline, item_index or 0, track_type="audio")
                return ok({"scope": "item", "state": _require_method(item, "GetVoiceIsolationState", min_version="21.1")()})
            return ok({"scope": "track", "track_index": track_index, "state": _require_method(timeline, "GetVoiceIsolationState", min_version="21.1")(track_index)})

        checkpoint = resolve_checkpoint(
            project,
            timeline,
            reason=f"audio_ai:{action}",
            allow_without_backup=allow_without_backup,
        )
        if action == "normalize":
            items = _safe_items(timeline, "audio", track_index, item_indices)
            if not items:
                raise PreflightError("normalize 没有找到目标音频片段。")
            res = bool(_require_method(timeline, "NormalizeAudioLevel", min_version="21.1")(items, opts or None))
        elif action == "set_voice_isolation":
            if scope == "item":
                item = find_item_by_index(timeline, item_index or 0, track_type="audio")
                res = bool(_require_method(item, "SetVoiceIsolationState", min_version="21.1")(opts))
            else:
                res = bool(_require_method(timeline, "SetVoiceIsolationState", min_version="21.1")(track_index, opts))
        elif action == "classify":
            if scope == "item":
                clip = find_item_by_index(timeline, item_index or 0, track_type="audio")
            else:
                pool_clips = _find_pool_clips(project.GetMediaPool(), None)
                if not pool_clips:
                    raise PreflightError("媒体池里没有可分类的素材。")
                clip = pool_clips[0]
            res = bool(_require_method(clip, "PerformAudioClassification", min_version="21.0")())
        elif action == "clear_classification":
            if scope == "item":
                clip = find_item_by_index(timeline, item_index or 0, track_type="audio")
            else:
                pool_clips = _find_pool_clips(project.GetMediaPool(), None)
                if not pool_clips:
                    raise PreflightError("媒体池里没有可清除分类的素材。")
                clip = pool_clips[0]
            res = bool(_require_method(clip, "ClearAudioClassification", min_version="21.0")())
        else:  # generate_speech
            created = _require_method(timeline, "GenerateSpeech", min_version="21.0")(opts, timecode)
            if created is None:
                raise ApiFailureError("GenerateSpeech 返回 None。")
            record_mutation("audio_ai_generate_speech", {"backup": checkpoint.backup_name})
            return ok({"action": action, "clip_name": getattr(created, "GetName", lambda: None)(), "checkpoint": checkpoint.as_dict()})

        if not res:
            raise ApiFailureError(f"audio_ai.{action} 返回 False。")
        record_mutation(f"audio_ai_{action}", {"backup": checkpoint.backup_name})
        return ok({"action": action, "success": True, "checkpoint": checkpoint.as_dict()})

    # 4. qing_transcription ---------------------------------------------------
    @qing_tool(
        server,
        name="qing_transcription",
        title="音频转写与自动字幕（21.0–21.1.2）",
        summary=(
            "覆盖 Resolve 21.0–21.1.2 转写与字幕 API：`transcribe`、`get`、`set`、"
            "`clear`、`create_subtitles`、`subtitles_status`。"
        ),
        side_effect=SideEffect(
            effect="get / subtitles_status 只读；其余操作会生成或改写转写与字幕轨，并先建立检查点备份。",
            when="做语音转文字、回写校对文本或一键生成字幕轨时。",
        ),
        read_only=False,
        idempotent=False,
    )
    def qing_transcription(
        action: Annotated[
            Literal["transcribe", "get", "set", "clear", "create_subtitles", "subtitles_status"],
            Field(description="转写/字幕操作类型。"),
        ] = "get",
        clip_name: Annotated[str | None, Field(description="可选：指定媒体池素材名；留空则作用于当前时间线。")] = None,
        use_speaker_detection: Annotated[bool | None, Field(description="transcribe 是否启用说话人检测。")] = None,
        use_nested: Annotated[bool, Field(description="是否操作嵌套片段转写。")] = False,
        transcription: Annotated[dict[str, Any] | None, Field(description="set 操作传入的转写结构。")] = None,
        caption_settings: Annotated[dict[str, Any] | None, Field(description="create_subtitles 参数（autoCaptionSettings）。")] = None,
        timeline_name: Annotated[str | None, Field(description="时间线名称；留空为当前时间线。")] = None,
        allow_without_backup: Annotated[bool, Field(description="跳过备份直接写入。")] = False,
    ) -> dict[str, Any]:
        sess = session()
        project = sess.project()
        timeline = _timeline_of(project, timeline_name)
        target: Any = timeline
        if clip_name:
            found = _find_pool_clips(project.GetMediaPool(), [clip_name])
            if not found:
                raise PreflightError(f"媒体池里未找到素材：{clip_name}")
            target = found[0]

        if action == "get":
            return ok({"action": action, "transcription": _require_method(target, "GetTranscription", min_version="21.1")(use_nested)})
        if action == "subtitles_status":
            return ok({"action": action, "status": _require_method(timeline, "GetCreateSubtitlesFromAudioStatus", min_version="21.0")()})

        checkpoint = resolve_checkpoint(
            project,
            timeline,
            reason=f"transcription:{action}",
            allow_without_backup=allow_without_backup,
        )
        if action == "transcribe":
            res = bool(_require_method(target, "TranscribeAudio", min_version="21.0")(use_speaker_detection, use_nested))
        elif action == "set":
            if not transcription:
                raise PreflightError("set 需要传入 transcription 对象。")
            res = bool(_require_method(target, "SetTranscription", min_version="21.1.2")(transcription))
        elif action == "clear":
            res = bool(_require_method(target, "ClearTranscription", min_version="21.1")(use_nested))
        else:  # create_subtitles
            res = bool(_require_method(timeline, "CreateSubtitlesFromAudio", min_version="21.0")(caption_settings or None))

        if not res:
            raise ApiFailureError(f"transcription.{action} 返回 False。")
        record_mutation(f"transcription_{action}", {"backup": checkpoint.backup_name})
        return ok({"action": action, "success": True, "checkpoint": checkpoint.as_dict()})

    # 5. qing_multicam --------------------------------------------------------
    @qing_tool(
        server,
        name="qing_multicam",
        title="多机位剪辑与自动对齐（21.1）",
        summary="覆盖 Resolve 21.1 多机位 API：`create`、`flatten`、`smart_switch`、`auto_align`。",
        side_effect=SideEffect(
            effect="会新建多机位素材或修改时间线片段，执行前自动建立检查点备份。",
            when="同步多机位、智能切镜、展平多机位或波形/时间码对齐片段时。",
        ),
        read_only=False,
        idempotent=False,
    )
    def qing_multicam(
        action: Annotated[Literal["create", "flatten", "smart_switch", "auto_align"], Field(description="多机位操作类型。")],
        clip_names: Annotated[list[str] | None, Field(description="create 的媒体池素材名列表。")] = None,
        item_index: Annotated[int, Field(description="flatten 的视频片段序号（0 基）。", ge=0)] = 0,
        item_indices: Annotated[list[int] | None, Field(description="auto_align 的视频片段序号列表（0 基）。")] = None,
        grade_option: Annotated[int, Field(description="flatten 的调色保留选项（见官方文档 FlattenMulticamGrade）。")] = 0,
        options: Annotated[dict[str, Any] | None, Field(description="透传选项（multicamOptions / smartSwitchSettings / autoAlignOptions）。")] = None,
        timeline_name: Annotated[str | None, Field(description="时间线名称；留空为当前时间线。")] = None,
        allow_without_backup: Annotated[bool, Field(description="跳过备份直接写入。")] = False,
    ) -> dict[str, Any]:
        sess = session()
        project = sess.project()
        timeline = _timeline_of(project, timeline_name)
        pool = project.GetMediaPool()
        opts = dict(options or {})

        checkpoint = resolve_checkpoint(
            project,
            timeline,
            reason=f"multicam:{action}",
            allow_without_backup=allow_without_backup,
        )
        if action == "create":
            clips = _find_pool_clips(pool, clip_names)
            if not clips:
                raise PreflightError("create 未找到可用于创建多机位的媒体池素材。")
            created = _require_method(pool, "CreateMulticamClip", min_version="21.1")(clips, opts)
            names = [getattr(c, "GetName", lambda: "")() for c in (created or [])]
            record_mutation("multicam_create", {"clips": names, "backup": checkpoint.backup_name})
            return ok({"action": action, "created": names, "checkpoint": checkpoint.as_dict()})

        if action == "flatten":
            item = find_item_by_index(timeline, item_index, track_type="video")
            res = bool(_require_method(item, "FlattenMulticam", min_version="21.1")(grade_option))
        elif action == "smart_switch":
            res = bool(_require_method(timeline, "PerformMulticamSmartSwitch", min_version="21.1")(opts))
        else:
            items = _safe_items(timeline, "video", 1, item_indices)
            if len(items) < 2:
                raise PreflightError("auto_align 至少需要 2 个片段。")
            res = bool(_require_method(timeline, "AutoAlignClips", min_version="21.1")(items, opts or None))

        if not res:
            raise ApiFailureError(f"multicam.{action} 返回 False。")
        record_mutation(f"multicam_{action}", {"backup": checkpoint.backup_name})
        return ok({"action": action, "success": True, "checkpoint": checkpoint.as_dict()})

    # 6. qing_effects ---------------------------------------------------------
    @qing_tool(
        server,
        name="qing_effects",
        title="原生效果列表与增删（21.1.2）",
        summary="覆盖 Resolve 21.1.2 效果 API：`list`、`add`、`get`、`delete`。",
        side_effect=SideEffect(
            effect="list / get 只读；add / delete 会修改片段效果栈，并先建立检查点备份。",
            when="查询可用 ResolveFX/音频效果并批量挂载或清理片段效果时。",
        ),
        read_only=False,
        idempotent=False,
    )
    def qing_effects(
        action: Annotated[Literal["list", "add", "get", "delete"], Field(description="效果操作类型。")] = "list",
        media_type: Annotated[str | None, Field(description="list 的媒体类型筛选（如 video / audio）。")] = None,
        category: Annotated[str, Field(description="效果分类（如 ResolveFX / Audio）。")] = "ResolveFX",
        effect_id: Annotated[str | None, Field(description="add 的效果 id。")] = None,
        track_type: Annotated[Literal["video", "audio"], Field(description="轨道类型。")] = "video",
        item_index: Annotated[int, Field(description="片段序号（0 基）。", ge=0)] = 0,
        effect_indices: Annotated[list[int] | None, Field(description="delete 要删除的效果序号列表（0 基）。")] = None,
        timeline_name: Annotated[str | None, Field(description="时间线名称；留空为当前时间线。")] = None,
        allow_without_backup: Annotated[bool, Field(description="跳过备份直接写入。")] = False,
    ) -> dict[str, Any]:
        sess = session()
        project = sess.project()
        if action == "list":
            fn = _require_method(project, "GetEffectsList", min_version="21.1.2")
            return ok({"effects": fn(media_type) if media_type else fn()})

        timeline = _timeline_of(project, timeline_name)
        item = find_item_by_index(timeline, item_index, track_type=track_type)
        if action == "get":
            return ok({"category": category, "effects": _require_method(item, "GetEffects", min_version="21.1.2")(category)})

        checkpoint = resolve_checkpoint(
            project,
            timeline,
            reason=f"effects:{action}",
            allow_without_backup=allow_without_backup,
        )
        if action == "add":
            if not effect_id:
                raise PreflightError("add 需要传入 effect_id。", hint="先调 action='list' 查可用的 id。")
            added = _require_method(item, "AddEffect", min_version="21.1.2")(category, effect_id)
            if added is None:
                raise ApiFailureError(f"AddEffect({category}, {effect_id}) 返回 None。")
            record_mutation("effects_add", {"category": category, "effect_id": effect_id, "backup": checkpoint.backup_name})
            return ok({"action": action, "added": str(added), "checkpoint": checkpoint.as_dict()})

        existing = list(_require_method(item, "GetEffects", min_version="21.1.2")(category) or [])
        targets = [existing[i] for i in (effect_indices or []) if 0 <= i < len(existing)]
        if not targets:
            raise PreflightError("delete 未匹配到任何效果序号。")
        res = bool(_require_method(item, "DeleteEffects", min_version="21.1.2")(targets))
        if not res:
            raise ApiFailureError("DeleteEffects 返回 False。")
        record_mutation("effects_delete", {"count": len(targets), "backup": checkpoint.backup_name})
        return ok({"action": action, "deleted_count": len(targets), "checkpoint": checkpoint.as_dict()})

    # 7. qing_media_ai --------------------------------------------------------
    @qing_tool(
        server,
        name="qing_media_ai",
        title="素材 AI 分析与选中项（21.0–21.0.4）",
        summary="覆盖 Resolve 21.0–21.0.4 素材分析与选择 API：`remove_motion_blur`、`intellisearch`、`analyze_slate`、`selected_clips`。",
        side_effect=SideEffect(
            effect="selected_clips 只读；其余操作会触发 AI 分析或生成去模糊素材。",
            when="查询当前选中的素材、去运动模糊、建立智能检索索引或自动识别场记板时。",
        ),
        read_only=False,
        idempotent=False,
    )
    def qing_media_ai(
        action: Annotated[Literal["remove_motion_blur", "intellisearch", "analyze_slate", "selected_clips"], Field(description="操作类型。")] = "selected_clips",
        scope: Annotated[Literal["media_pool", "timeline"], Field(description="selected_clips 查询来源。")] = "media_pool",
        clip_name: Annotated[str | None, Field(description="remove_motion_blur 目标素材名。")] = None,
        identify_faces: Annotated[bool, Field(description="intellisearch 是否识别人脸。")] = True,
        better_mode: Annotated[bool, Field(description="intellisearch 是否启用高精度模式。")] = False,
        marker_color: Annotated[str, Field(description="analyze_slate 场记板标记颜色。")] = "Blue",
        options: Annotated[dict[str, Any] | None, Field(description="remove_motion_blur 的 deblurOption 参数。")] = None,
    ) -> dict[str, Any]:
        sess = session()
        project = sess.project()
        pool = project.GetMediaPool()

        if action == "selected_clips":
            target = pool if scope == "media_pool" else sess.timeline(required=True)
            clips = _require_method(target, "GetSelectedClips", min_version="21.0")() or []
            return ok({"scope": scope, "count": len(clips), "clips": [getattr(c, "GetName", lambda: "")() for c in clips]})
        if action == "intellisearch":
            res = bool(_require_method(pool, "AnalyzeForIntellisearch", min_version="21.0")(identify_faces, better_mode))
            if not res:
                raise ApiFailureError("AnalyzeForIntellisearch 返回 False。")
            record_mutation("media_ai_intellisearch", {"identify_faces": identify_faces, "better_mode": better_mode})
            return ok({"action": action, "success": True})
        if action == "analyze_slate":
            clips = _find_pool_clips(pool, [clip_name] if clip_name else None)
            if not clips:
                raise PreflightError("analyze_slate 未找到目标素材。")
            res = bool(_require_method(clips[0], "AnalyzeForSlate", min_version="21.0")(marker_color))
            if not res:
                raise ApiFailureError("AnalyzeForSlate 返回 False。")
            record_mutation("media_ai_slate", {"clip": clip_name, "marker_color": marker_color})
            return ok({"action": action, "success": True})

        clips = _find_pool_clips(pool, [clip_name] if clip_name else None)
        if not clips:
            raise PreflightError("remove_motion_blur 未找到目标素材。")
        out_clip = _require_method(clips[0], "RemoveMotionBlur", min_version="21.0.4")(dict(options or {}))
        if out_clip is None:
            raise ApiFailureError("RemoveMotionBlur 返回 None。")
        record_mutation("media_ai_deblur", {"clip": clip_name})
        return ok({"action": action, "output_clip": getattr(out_clip, "GetName", lambda: None)()})

    # 8. qing_photo_album -----------------------------------------------------
    @qing_tool(
        server,
        name="qing_photo_album",
        title="照片相册工作流（21.1.2）",
        summary=(
            "覆盖 Resolve 21.1.2 Photo Album API：`count`、`current`、`create_empty`、"
            "`create_from_photos`、`delete`、`add_photos`、`set_render_settings`、`quick_export`。"
        ),
        side_effect=SideEffect(
            effect="count / current 只读；其余操作会创建/删除相册、添加照片或触发快速导出。",
            when="在 Resolve 21.1.2+ 里管理照片相册与批量导出静帧时。",
        ),
        read_only=False,
        idempotent=False,
    )
    def qing_photo_album(
        action: Annotated[
            Literal[
                "count",
                "current",
                "create_empty",
                "create_from_photos",
                "delete",
                "add_photos",
                "set_render_settings",
                "quick_export",
            ],
            Field(description="相册操作类型。"),
        ] = "count",
        name: Annotated[str | None, Field(description="新建相册名称。")] = None,
        photo_names: Annotated[list[str] | None, Field(description="媒体池照片素材名列表。")] = None,
        preset_name: Annotated[str | None, Field(description="quick_export 的预设名。")] = None,
        options: Annotated[dict[str, Any] | None, Field(description="渲染设置字典（PhotoRenderSettings / PhotoQuickExportRenderSettings）。")] = None,
    ) -> dict[str, Any]:
        sess = session()
        project = sess.project()
        pool = project.GetMediaPool()
        opts = dict(options or {})

        if action == "count":
            return ok({"count": int(_require_method(project, "GetPhotoAlbumCount", min_version="21.1.2")() or 0)})
        if action == "current":
            alb = _require_method(project, "GetCurrentPhotoAlbum", min_version="21.1.2")()
            return ok({"album": getattr(alb, "GetName", lambda: None)() if alb else None})
        if action == "create_empty":
            alb = _require_method(pool, "CreateEmptyPhotoAlbum", min_version="21.1.2")(name or "Untitled Album")
            record_mutation("photo_album_create_empty", {"name": name})
            return ok({"album": getattr(alb, "GetName", lambda: name)()})
        if action == "create_from_photos":
            photos = _find_pool_clips(pool, photo_names)
            alb = _require_method(pool, "CreatePhotoAlbumFromPhotos", min_version="21.1.2")(name or "Photos", photos)
            record_mutation("photo_album_create_from_photos", {"name": name, "count": len(photos)})
            return ok({"album": getattr(alb, "GetName", lambda: name)(), "photo_count": len(photos)})
        if action == "delete":
            alb = _require_method(project, "GetCurrentPhotoAlbum", min_version="21.1.2")()
            if alb is None:
                raise PreflightError("当前没有选中的照片相册。")
            res = bool(_require_method(pool, "DeletePhotoAlbums", min_version="21.1.2")([alb]))
            record_mutation("photo_album_delete", {"success": res})
            return ok({"success": res})
        if action == "add_photos":
            alb = _require_method(project, "GetCurrentPhotoAlbum", min_version="21.1.2")()
            if alb is None:
                raise PreflightError("当前没有选中的照片相册。")
            photos = _find_pool_clips(pool, photo_names)
            added = _require_method(alb, "AddToPhotoAlbum", min_version="21.1.2")(photos) or []
            record_mutation("photo_album_add_photos", {"count": len(added)})
            return ok({"added_count": len(added)})
        if action == "set_render_settings":
            res = bool(_require_method(project, "SetPhotoRenderSettings", min_version="21.1.2")(opts))
            return ok({"success": res})

        status = _require_method(project, "RenderPhotosWithQuickExport", min_version="21.1.2")(preset_name or "", opts)
        return ok({"action": action, "status": status})

    # 9. qing_dctl_presets ----------------------------------------------------
    @qing_tool(
        server,
        name="qing_dctl_presets",
        title="DCTL 校验加密与渲染预设/快导（21.1）",
        summary=(
            "覆盖 Resolve 21.1 DCTL 与交付增强 API：`validate_dctl`、`encrypt_dctl`、"
            "`update_render_preset`、`set_quick_export_enabled`、`audio_render_formats`、"
            "`audio_render_codecs`、`quick_export`、`quick_export_status`。"
        ),
        side_effect=SideEffect(
            effect="validate_dctl / audio_render_* / quick_export_status 只读；其余操作会加密 DCTL、改预设或启动快速导出。",
            when="在写入 DCTL 后做原生语法校验、管理快导预设或查询纯音频导出编码时。",
        ),
        read_only=False,
        idempotent=False,
    )
    def qing_dctl_presets(
        action: Annotated[
            Literal[
                "validate_dctl",
                "encrypt_dctl",
                "update_render_preset",
                "set_quick_export_enabled",
                "audio_render_formats",
                "audio_render_codecs",
                "quick_export",
                "quick_export_status",
            ],
            Field(description="操作类型。"),
        ],
        dctl_source: Annotated[str | None, Field(description="validate_dctl 的 DCTL 源码文本。")] = None,
        input_path: Annotated[str | None, Field(description="encrypt_dctl 的源 DCTL 文件路径。")] = None,
        preset_name: Annotated[str | None, Field(description="渲染/快导预设名。")] = None,
        enabled: Annotated[bool, Field(description="set_quick_export_enabled 的开关。")] = True,
        format_ext: Annotated[str | None, Field(description="audio_render_codecs 的格式扩展名（如 wav / mp3）。")] = None,
        options: Annotated[dict[str, Any] | None, Field(description="透传字典参数（encryptDCTLOptions / presetInfo）。")] = None,
    ) -> dict[str, Any]:
        sess = session()
        resolve_obj = sess.resolve
        project = sess.project()
        opts = dict(options or {})

        if action == "validate_dctl":
            if dctl_source is None:
                raise PreflightError("validate_dctl 需要传入 dctl_source。")
            err = _require_method(resolve_obj, "ValidateDCTL", min_version="21.1")(dctl_source)
            return ok({"valid": err in (None, ""), "error_message": err or None})
        if action == "encrypt_dctl":
            if not input_path:
                raise PreflightError("encrypt_dctl 需要传入 input_path。")
            res = bool(_require_method(resolve_obj, "EncryptDCTL", min_version="21.1")(input_path, opts or None))
            return ok({"success": res, "input_path": input_path})
        if action == "update_render_preset":
            if not preset_name:
                raise PreflightError("update_render_preset 需要传入 preset_name。")
            res = bool(_require_method(project, "UpdateRenderPreset", min_version="21.1")(preset_name))
            return ok({"success": res, "preset_name": preset_name})
        if action == "set_quick_export_enabled":
            if not preset_name:
                raise PreflightError("set_quick_export_enabled 需要传入 preset_name。")
            res = bool(_require_method(project, "SetQuickExportEnabledForRenderPreset", min_version="21.1")(preset_name, enabled))
            return ok({"success": res, "preset_name": preset_name, "enabled": enabled})
        if action == "audio_render_formats":
            return ok({"formats": _require_method(project, "GetAudioRenderFormats", min_version="21.1")()})
        if action == "audio_render_codecs":
            if not format_ext:
                raise PreflightError("audio_render_codecs 需要传入 format_ext（如 'wav'）。")
            return ok({"format_ext": format_ext, "codecs": _require_method(project, "GetAudioRenderCodecs", min_version="21.1")(format_ext)})
        if action == "quick_export":
            if not preset_name:
                raise PreflightError("quick_export 需要传入 preset_name。")
            status = _require_method(project, "RenderWithQuickExport", min_version="21.1")(preset_name, opts)
            return ok({"preset_name": preset_name, "status": status})

        return ok({"status": _require_method(project, "GetRenderWithQuickExportStatus", min_version="21.1")()})


__all__ = ["register"]
