#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dsh-davinci-qing 的 MCP 服务端入口。

用法
----
stdio（DSH / Claude Desktop 等客户端拉起子进程）::

    python -m dsh_davinci_qing.server

streamable-http（本机常驻服务，供 DSH 的 mcp-client 用 url 连接）::

    python -m dsh_davinci_qing.server --transport streamable-http --host 127.0.0.1 --port 8770

只想知道能不能连上 Resolve，不做服务::

    python -m dsh_davinci_qing.server --health

环境变量
--------
``QING_DAVINCI_FAKE=1``     使用内置 Resolve 模拟器（无真实 Resolve 也能演示/测试）
``RESOLVE_SCRIPT_API``      覆盖脚本 API 目录
``RESOLVE_SCRIPT_LIB``      覆盖 fusionscript 动态库路径
``QING_TEMP_DIR``           截图/临时字幕输出目录
``QING_STATE_DIR``          审计日志目录（默认 ~/.dsh-davinci-qing）
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

from . import __slogan__, __version__
from .modules.mcp_compat import create_server, server_implementation
from .modules.color_node_lab_tools import register as register_color_node_lab
from .modules.color_tools import register as register_color
from .modules.fusion_deliver_tools import register as register_fusion_deliver
from .modules.media_pool_tools import register as register_media_pool
from .modules.official_tools import register as register_official
from .modules.preview_bundle_tools import register as register_preview_bundle
from .modules.resolve21_tools import register as register_resolve21
from .modules.resolve_tools import register as register_resolve
from .modules.timeline_tools import register as register_timeline
from .modules.toolchain_tools import register as register_toolchain

SERVER_NAME = "dsh-davinci-qing"

INSTRUCTIONS = f"""dsh-davinci-qing v{__version__} —— {__slogan__}

这是 DeepSeek Harness 与 DaVinci Resolve Studio（v19/v20/v21.2.2+）之间的三模桥接服务（共 76 个工具）。
路由优先级：官方 Resolve MCP（20 个 qing_official_*，含 get_docs / describe_timeline）→ CLI-Anything（qing_toolchain / qing_preview_bundle）→ 原生脚本 API 与 Color Node Lab（A+B+C）。

分层：
1. 环境与工程：qing_resolve_health / qing_project_overview / qing_open_page
2. 官方 MCP（20 个）：qing_official_*（单帧 get_image、缩略图网格、describe_grade、describe_timeline、get_docs、DCTL/LUT、沙箱脚本）
3. CLI-Anything 工具链（2 个）：qing_toolchain / qing_preview_bundle
4. 媒体池与 AI：qing_media_*（含 qing_media_ai）
5. 时间线与精剪：qing_timeline_* / qing_edit_ops / qing_multicam / qing_effects / qing_transcription / qing_compound_project
6. 调色与 Color Node Lab：qing_color_*（批量一致性、SetCDL/Auto Color、DRX 骨架库、参数化 DCTL 节点、可选热键建节点宏）
7. 音频 AI、照片相册、Fusion 与交付：qing_audio_ai / qing_photo_album / qing_dctl_presets / qing_fusion_* / qing_deliver_*

使用约定：
- 会话开头先调用 qing_resolve_health；失败时按 hints 排查。
- 任何批量删改或调色覆盖前默认先建检查点（SaveProject + [Backup_HHMMSS]_原时间线名）。
- 单镜头看图优先 qing_official_get_image；前后对比、缓存与配方用 qing_preview_bundle。
- 单镜头调色读值优先 qing_official_describe_grade；跨镜头节点结构一致性用 qing_color_inspect_nodes。
"""


def build_server() -> Any:
    """组装完整的 MCP 服务器（注册全部工具）。"""

    server = create_server(SERVER_NAME, instructions=INSTRUCTIONS)
    register_resolve(server)
    register_media_pool(server)
    register_timeline(server)
    register_color(server)
    register_color_node_lab(server)
    register_fusion_deliver(server)
    register_official(server)
    register_toolchain(server)
    register_preview_bundle(server)
    register_resolve21(server)
    return server


def _print_health() -> int:
    """命令行自检输出（不启动 MCP 服务）。"""

    from .resolve_connector import get_session

    sess = get_session()
    report = sess.health()
    payload = report.as_dict()
    payload["server_implementation"] = server_implementation()
    payload["simulator"] = os.environ.get("QING_DAVINCI_FAKE", "").strip().lower() in {"1", "true", "yes", "on"}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if report.ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="dsh-davinci-qing",
        description=f"{SERVER_NAME} v{__version__} —— {__slogan__}",
    )
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http", "sse"],
        default=os.environ.get("QING_TRANSPORT", "stdio"),
        help="传输方式（默认 stdio；http 服务用 streamable-http）。",
    )
    parser.add_argument("--host", default=os.environ.get("QING_HOST", "127.0.0.1"), help="HTTP 监听地址。")
    parser.add_argument("--port", type=int, default=int(os.environ.get("QING_PORT", "8770")), help="HTTP 监听端口。")
    parser.add_argument("--health", action="store_true", help="只做环境自检并打印 JSON，不启动服务。")
    parser.add_argument("--version", action="store_true", help="打印版本后退出。")
    args = parser.parse_args(argv)

    if args.version:
        print(f"{SERVER_NAME} {__version__} —— {__slogan__}")
        return 0

    if args.health:
        return _print_health()

    server = build_server()

    if args.transport == "stdio":
        # stdio 模式下 stdout 是协议通道，绝不能污染：所有人类可读日志走 stderr。
        # 注意不能把 sys.stdout 换成 sys.stderr —— MCP SDK 的 stdio_server 会用
        # sys.stdout.buffer 建立协议流，替换后协议输出会跑到 stderr 上。
        print(
            f"[{SERVER_NAME}] stdio 就绪（MCP SDK: {server_implementation()}）",
            file=sys.stderr,
            flush=True,
        )
        server.run(transport="stdio")
        return 0

    if args.transport == "sse":
        server.run(transport="sse", host=args.host, port=args.port)
        return 0

    server.run(transport="streamable-http", host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
