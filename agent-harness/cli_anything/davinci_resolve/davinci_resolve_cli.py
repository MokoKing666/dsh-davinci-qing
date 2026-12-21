#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Click CLI + default ReplSkin REPL for DaVinci Resolve Studio (CLI-Anything)."""

from __future__ import annotations

import json
import os
import shlex
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import click

from .core import batch as batch_core
from .core import preview_bundle as pb_core
from .core import resolve_client
from .core import toolchain as tc_core
from .utils.repl_skin import ReplSkin

VERSION = "2.0.0"
SESSION_DIR = Path.home() / ".cli-anything-davinci-resolve"
SESSION_FILE = SESSION_DIR / "session.json"


@contextmanager
def _session_lock() -> Iterator[None]:
    """Best-effort cross-platform file lock for session state."""

    SESSION_DIR.mkdir(parents=True, exist_ok=True)
    lock_path = SESSION_DIR / "session.lock"
    fh = open(lock_path, "a+", encoding="utf-8")
    try:
        if os.name == "nt":
            import msvcrt

            try:
                msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1)
            except OSError:
                pass
        else:
            import fcntl

            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        try:
            if os.name == "nt":
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        fh.close()


def _load_session() -> dict[str, Any]:
    if not SESSION_FILE.is_file():
        return {"project": None, "updated_at": None}
    try:
        return json.loads(SESSION_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"project": None, "updated_at": None}


def _save_session(data: dict[str, Any]) -> None:
    with _session_lock():
        SESSION_DIR.mkdir(parents=True, exist_ok=True)
        data = {**data, "updated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")}
        fd, tmp_name = tempfile.mkstemp(dir=str(SESSION_DIR), prefix="session_", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
            os.replace(tmp_name, SESSION_FILE)
        finally:
            if os.path.exists(tmp_name):
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass


def _emit(payload: dict[str, Any], as_json: bool) -> None:
    if as_json:
        click.echo(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        skin = ReplSkin("davinci_resolve", version=VERSION)
        if payload.get("ok", True):
            skin.success(json.dumps(payload, ensure_ascii=False))
        else:
            skin.error(str(payload.get("message") or payload.get("error") or payload))
    if not payload.get("ok", True):
        raise SystemExit(1)


@click.group(invoke_without_command=True)
@click.option("--json", "as_json", is_flag=True, help="Emit machine-readable JSON output.")
@click.option("--dry-run", "dry_run", is_flag=True, help="Preview commands without writing outputs.")
@click.option("--project", "project_name", default=None, help="Remember active Resolve project in session.")
@click.version_option(VERSION, prog_name="cli-anything-davinci-resolve")
@click.pass_context
def cli(ctx: click.Context, as_json: bool, dry_run: bool, project_name: str | None) -> None:
    """CLI-Anything harness for DaVinci Resolve Studio (dsh-davinci-qing Tier 2)."""

    ctx.ensure_object(dict)
    ctx.obj["json"] = as_json
    ctx.obj["dry_run"] = dry_run
    if project_name is not None:
        sess = _load_session()
        sess["project"] = project_name
        _save_session(sess)
    ctx.obj["project"] = project_name or _load_session().get("project")

    if ctx.invoked_subcommand is None:
        if as_json:
            _emit(
                {
                    "ok": True,
                    "name": "cli-anything-davinci-resolve",
                    "version": VERSION,
                    "project": ctx.obj["project"],
                    "commands": ["toolchain", "media", "preview", "resolve", "session"],
                },
                True,
            )
            return
        _run_repl(ctx)


def _run_repl(ctx: click.Context) -> None:
    skin = ReplSkin("davinci_resolve", version=VERSION)
    skin.print_banner()
    skin.info("Type commands like 'toolchain discover', 'preview list', 'help', or 'exit'.")
    while True:
        try:
            prompt = skin.prompt(project_name=ctx.obj.get("project") or "")
            raw = input(prompt).strip()
        except (EOFError, KeyboardInterrupt):
            click.echo("")
            skin.print_goodbye()
            return
        if not raw:
            continue
        if raw.lower() in {"exit", "quit", "q"}:
            skin.print_goodbye()
            return
        if raw.lower() in {"help", "?"}:
            skin.info("Commands: toolchain discover | media probe <file> | media export <in> <out> | preview list | preview latest | preview diff <a> <b> | resolve health | session show")
            continue
        try:
            tokens = shlex.split(raw)
        except ValueError as exc:
            skin.error(f"Parse error: {exc}")
            continue
        try:
            cli.main(args=tokens, standalone_mode=False, obj=dict(ctx.obj))
        except SystemExit:
            pass
        except click.ClickException as exc:
            skin.error(exc.format_message())
        except Exception as exc:  # noqa: BLE001
            skin.error(f"{exc.__class__.__name__}: {exc}")


# -- toolchain ----------------------------------------------------------------

@cli.group()
def toolchain() -> None:
    """Discover allowlisted Resolve / FFmpeg / Python executables."""


@toolchain.command("discover")
@click.option("--no-versions", is_flag=True, help="Skip invoking binaries for version strings.")
@click.pass_context
def toolchain_discover(ctx: click.Context, no_versions: bool) -> None:
    info = tc_core.discover_toolchain(include_versions=not no_versions)
    _emit({"ok": True, **info}, ctx.obj["json"])


# -- media --------------------------------------------------------------------

@cli.group()
def media() -> None:
    """Probe and transcode media safely via FFprobe / FFmpeg presets."""


@media.command("probe")
@click.argument("path")
@click.pass_context
def media_probe(ctx: click.Context, path: str) -> None:
    _emit(batch_core.probe_media(path), ctx.obj["json"])


@media.command("export")
@click.argument("input_path")
@click.argument("output_path")
@click.option("--preset", default="h264_review", show_default=True, type=click.Choice(sorted(batch_core.EXPORT_PRESETS)))
@click.option("--start", "start_s", type=float, default=None)
@click.option("--duration", "duration_s", type=float, default=None)
@click.option("--scale", default=None, help="Target resolution e.g. 1280:720")
@click.option("--overwrite", is_flag=True)
@click.option("--dry-run", "cmd_dry_run", is_flag=True)
@click.pass_context
def media_export(
    ctx: click.Context,
    input_path: str,
    output_path: str,
    preset: str,
    start_s: float | None,
    duration_s: float | None,
    scale: str | None,
    overwrite: bool,
    cmd_dry_run: bool,
) -> None:
    res = batch_core.ffmpeg_export(
        input_path,
        output_path,
        preset=preset,
        start_s=start_s,
        duration_s=duration_s,
        scale=scale,
        overwrite=overwrite,
        dry_run=bool(ctx.obj.get("dry_run") or cmd_dry_run),
    )
    _emit(res, ctx.obj["json"])


# -- preview ------------------------------------------------------------------

@cli.group()
def preview() -> None:
    """Manage preview-bundle/v1 captures, pixel diffs, and recipes."""


@preview.command("capture")
@click.option("--image", "image_path", required=True, help="Existing PNG/JPG frame to store in a bundle.")
@click.option("--recipe", default="timeline-review", show_default=True)
@click.option("--root-dir", default=None)
@click.option("--force", is_flag=True)
@click.pass_context
def preview_capture(ctx: click.Context, image_path: str, recipe: str, root_dir: str | None, force: bool) -> None:
    res = pb_core.capture_bundle(recipe=recipe, source_image_path=image_path, root_dir=root_dir, force=force)
    _emit(res, ctx.obj["json"])


@preview.command("list")
@click.option("--recipe", default=None)
@click.option("--limit", default=20, type=int)
@click.option("--root-dir", default=None)
@click.pass_context
def preview_list(ctx: click.Context, recipe: str | None, limit: int, root_dir: str | None) -> None:
    _emit(pb_core.list_bundles(recipe=recipe, limit=limit, root_dir=root_dir), ctx.obj["json"])


@preview.command("latest")
@click.option("--recipe", default=None)
@click.option("--root-dir", default=None)
@click.pass_context
def preview_latest(ctx: click.Context, recipe: str | None, root_dir: str | None) -> None:
    _emit(pb_core.latest_bundle(recipe=recipe, root_dir=root_dir), ctx.obj["json"])


@preview.command("diff")
@click.argument("before")
@click.argument("after")
@click.option("--out", "diff_out", default=None, help="Optional PNG path for amplified diff visualization.")
@click.pass_context
def preview_diff(ctx: click.Context, before: str, after: str, diff_out: str | None) -> None:
    _emit(pb_core.diff_bundles(before, after, diff_out=diff_out), ctx.obj["json"])


# -- resolve ------------------------------------------------------------------

@cli.group()
def resolve() -> None:
    """Delegate into dsh-davinci-qing's Python bridge (supports --fake)."""


@resolve.command("health")
@click.option("--fake", is_flag=True, help="Use built-in Resolve simulator.")
@click.pass_context
def resolve_health(ctx: click.Context, fake: bool) -> None:
    _emit(resolve_client.bridge_health(fake=True if fake else None), ctx.obj["json"])


@resolve.command("call")
@click.argument("tool_name")
@click.argument("json_args", default="{}")
@click.option("--fake", is_flag=True, help="Use built-in Resolve simulator.")
@click.pass_context
def resolve_call(ctx: click.Context, tool_name: str, json_args: str, fake: bool) -> None:
    try:
        parsed = json.loads(json_args) if json_args.strip() else {}
    except json.JSONDecodeError as exc:
        _emit({"ok": False, "error": "bad_json", "message": str(exc)}, ctx.obj["json"])
        return
    _emit(resolve_client.call_bridge(tool_name, parsed, fake=True if fake else None), ctx.obj["json"])


# -- session ------------------------------------------------------------------

@cli.group()
def session() -> None:
    """Inspect or clear persisted CLI session state."""


@session.command("show")
@click.pass_context
def session_show(ctx: click.Context) -> None:
    _emit({"ok": True, "session_file": str(SESSION_FILE), **_load_session()}, ctx.obj["json"])


@session.command("clear")
@click.pass_context
def session_clear(ctx: click.Context) -> None:
    _save_session({"project": None})
    _emit({"ok": True, "cleared": True}, ctx.obj["json"])


def main(argv: list[str] | None = None) -> int:
    try:
        cli.main(args=argv, standalone_mode=True)
        return 0
    except SystemExit as exc:
        code = exc.code
        return int(code) if isinstance(code, int) else (0 if code is None else 1)


if __name__ == "__main__":
    raise SystemExit(main())
