#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""校验我们的官方 MCP 封装层与 DaVinci Resolve 官方 MCP 的接口定义一致。

官方 MCP（Resolve 21.1+）是外部契约，不属于我们的代码。它一旦升级，我们的
``qing_official_*`` 封装就可能悄悄漂移：参数少了、类型变了、注解标错了。
这个脚本把两份 ``inputSchema`` 拿来逐项比对，让漂移在 CI 里就暴露。

比对四层内容：

* 工具覆盖 —— 官方每个工具都要有对应封装；
* 参数结构 —— 参数名、类型（含 ``anyOf`` 联合）、枚举、默认值、数组元素类型；
* 必填项 —— ``required`` 集合必须一致；
* 注解 —— readOnly / destructive / idempotent / openWorld 四项。

判定分三档：**差异**（失败）、**更严格**（通过，我们额外写了 min/max）、
**信息**（通过，我们额外提供的参数，如 ``out_dir``/``tag``）。

官方 MCP 未安装时（例如 CI 容器）脚本以退出码 0 跳过，并说明原因——这是
可选增强层，不该让缺 Resolve 的环境红掉。

用法::

    python scripts/check_official_parity.py
    python scripts/check_official_parity.py --json
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from lib.modules import official_mcp  # noqa: E402
from lib.modules.console_text import use_utf8_console  # noqa: E402

use_utf8_console()

from lib.resolve_bridge import list_tools  # noqa: E402

#: 官方工具名 → 我们的工具名。没列出的默认加 ``qing_official_`` 前缀。
NAME_MAP = {
    "get_resolve_status": "qing_official_status",
    "search_scripting_api": "qing_official_search_api",
    "list_extras_packages": "qing_official_list_extras",
    "install_extras_package": "qing_official_install_extras",
    "get_whats_new": "qing_official_whats_new",
    "get_scripting_api": "qing_official_scripting_api",
    "get_docs": "qing_official_scripting_docs",
    "get_scripting_docs": "qing_official_scripting_docs",
}

#: 允许我们比官方多出来的参数（本插件自己的扩展）
ALLOWED_EXTRA_PARAMS = {"out_dir", "tag"}

ANNOTATION_PAIRS = (
    ("readOnlyHint", "read_only"),
    ("destructiveHint", "destructive"),
    ("idempotentHint", "idempotent"),
    ("openWorldHint", "open_world"),
)


def _dump_official_tools() -> dict[str, dict[str, Any]] | None:
    """调 ``ResolveMCP.exe --dump-tools`` 拿官方工具定义；找不到 exe 返回 None。"""

    exe = official_mcp.find_resolve_mcp()
    if exe is None:
        return None

    env = dict(os.environ)
    env["BMD_IS_MCPB"] = "1"
    try:
        completed = subprocess.run(
            [str(exe), "--dump-tools"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return None

    if completed.returncode != 0 or not completed.stdout.strip():
        return None
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError:
        return None
    return {tool["name"]: tool for tool in payload.get("tools", [])}


def _types_of(node: dict[str, Any]) -> tuple[str, ...]:
    """把 ``type`` / ``anyOf`` / ``oneOf`` 归一成类型元组（忽略 null）。"""

    collected: list[str] = []

    def absorb(part: dict[str, Any]) -> None:
        kind = part.get("type")
        if isinstance(kind, str):
            if kind != "null":
                collected.append(kind)
        elif isinstance(kind, list):
            collected.extend(item for item in kind if item != "null")

    absorb(node)
    for key in ("anyOf", "oneOf"):
        for option in node.get(key) or []:
            if isinstance(option, dict):
                absorb(option)
    return tuple(sorted(set(collected))) or ("any",)


def _signature(node: dict[str, Any]) -> dict[str, Any]:
    items = node.get("items")
    item_types = _types_of(items) if isinstance(items, dict) else None
    return {
        "types": _types_of(node),
        "enum": tuple(node["enum"]) if isinstance(node.get("enum"), list) else None,
        "default": node.get("default", "<none>"),
        "minimum": node.get("minimum"),
        "maximum": node.get("maximum"),
        "items": item_types,
    }


def compare() -> dict[str, Any]:
    """返回 ``{available, reason, problems, stricter, infos, official_count, our_count}``。"""

    official = _dump_official_tools()
    ours = {tool["name"]: tool for tool in list_tools(use_mcp_sdk=False)}
    our_official_names = {name for name in ours if name.startswith("qing_official_")}

    if official is None:
        return {
            "available": False,
            "reason": "未找到 ResolveMCP.exe，或它无法输出工具定义；跳过官方接口一致性校验。",
            "problems": [],
            "stricter": [],
            "infos": [],
            "official_count": 0,
            "our_count": len(our_official_names),
        }

    problems: list[str] = []
    stricter: list[str] = []
    infos: list[str] = []

    for off_name, off_tool in official.items():
        our_name = NAME_MAP.get(off_name, f"qing_official_{off_name}")
        our_tool = ours.get(our_name)
        if our_tool is None:
            problems.append(f"[缺失] {off_name} → {our_name}：没有对应封装")
            continue

        off_schema = off_tool.get("inputSchema") or {}
        off_props = off_schema.get("properties") or {}
        off_required = set(off_schema.get("required") or [])
        our_schema = our_tool.get("parameters") or {}
        our_props = our_schema.get("properties") or {}
        our_required = set(our_schema.get("required") or [])

        for param, off_node in off_props.items():
            if param not in our_props:
                problems.append(f"[缺参数] {our_name}.{param}")
                continue
            off_sig = _signature(off_node)
            our_sig = _signature(our_props[param])
            for key in ("types", "enum", "default", "items"):
                if off_sig[key] != our_sig[key]:
                    problems.append(
                        f"[参数不符] {our_name}.{param}.{key}：官方={off_sig[key]!r} 我们={our_sig[key]!r}"
                    )
            for key in ("minimum", "maximum"):
                if off_sig[key] is None and our_sig[key] is not None:
                    stricter.append(f"{our_name}.{param} 额外约束 {key}={our_sig[key]}")
                elif off_sig[key] is not None and our_sig[key] != off_sig[key]:
                    problems.append(
                        f"[参数不符] {our_name}.{param}.{key}：官方={off_sig[key]!r} 我们={our_sig[key]!r}"
                    )

        extra = sorted(set(our_props) - set(off_props))
        unexpected = [name for name in extra if name not in ALLOWED_EXTRA_PARAMS]
        if unexpected:
            problems.append(f"[多余参数] {our_name}：{unexpected}（未登记为允许的扩展参数）")
        if extra:
            infos.append(f"{our_name} 额外参数：{extra}")

        if off_required != our_required:
            problems.append(
                f"[必填不符] {our_name}：官方={sorted(off_required)} 我们={sorted(our_required)}"
            )

        off_ann = off_tool.get("annotations") or {}
        our_ann = our_tool.get("annotations") or {}
        for off_key, our_key in ANNOTATION_PAIRS:
            if bool(off_ann.get(off_key, False)) != bool(our_ann.get(our_key, False)):
                problems.append(
                    f"[注解不符] {our_name}.{off_key}："
                    f"官方={off_ann.get(off_key, False)} 我们={our_ann.get(our_key)}"
                )

    return {
        "available": True,
        "reason": "",
        "problems": problems,
        "stricter": stricter,
        "infos": infos,
        "official_count": len(official),
        "our_count": len(our_official_names),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="校验官方 MCP 封装层与官方接口定义一致")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出结果")
    args = parser.parse_args(argv)

    result = compare()

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1 if result["problems"] else 0

    if not result["available"]:
        print(f"⏭  跳过：{result['reason']}")
        return 0

    print("官方 MCP 接口一致性校验")
    print("=" * 60)
    print(f"官方工具数：{result['official_count']}")
    print(f"我们的官方层工具数：{result['our_count']}")
    print()

    if result["infos"]:
        print(f"信息项（{len(result['infos'])}，允许的扩展）：")
        for line in result["infos"]:
            print(f"  · {line}")
        print()

    if result["stricter"]:
        print(f"更严格（{len(result['stricter'])} 处，官方描述里的范围落进了 JSON Schema）：")
        for line in result["stricter"]:
            print(f"  + {line}")
        print()

    if result["problems"]:
        print(f"❌ 发现 {len(result['problems'])} 处差异：")
        for line in result["problems"]:
            print(f"  ✗ {line}")
        return 1

    print("✅ 与官方接口定义完全一致")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
