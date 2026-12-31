"""Command-line interface for vidskim."""

import json
import shlex
import shutil
import subprocess
from pathlib import Path
from typing import Annotated

import typer

from .clip import clip_media
from .config import load_config
from .formatters import format_ts
from .models import clean_models, ensure_models, get_model_status
from .ocr import detect_ocr_engine
from .pipeline import skim_batch, skim_one

app = typer.Typer(
    name="vidskim",
    help="Local-first audio/video skimming engine for AI agents.",
    no_args_is_help=True,
)

OcrOption = Annotated[bool | None, typer.Option("--ocr/--no-ocr")]
FramesOption = Annotated[int | None, typer.Option("--max-frames", min=0)]
OutOption = Annotated[Path | None, typer.Option("--out", file_okay=False)]
JsonOption = Annotated[bool, typer.Option("--json")]


def _json(data: dict) -> None:
    typer.echo(json.dumps(data, ensure_ascii=False, indent=2))


@app.command()
def read(
    source: str,
    ocr: OcrOption = None,
    max_frames: FramesOption = None,
    max_chars: Annotated[int, typer.Option(min=1)] = 12000,
    no_cache: Annotated[bool, typer.Option("--no-cache")] = False,
    audio_only: Annotated[bool, typer.Option("--audio-only")] = False,
    out: OutOption = None,
    as_json: JsonOption = False,
    print_context: Annotated[bool, typer.Option("--print")] = False,
) -> None:
    """Skim a local file, URL, or share text."""
    try:
        result = skim_one(
            source,
            ocr=ocr,
            max_frames=max_frames,
            max_chars=max_chars,
            no_cache=no_cache,
            audio_only=audio_only,
            out_dir=out,
        )
    except (
        FileNotFoundError, RuntimeError, ValueError, OSError, subprocess.CalledProcessError
    ) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc
    if as_json:
        _json(result.to_dict())
    elif print_context:
        typer.echo(Path(result.context_md_path).read_text(encoding="utf-8"), nl=False)
    else:
        timing = "cached" if result.from_cache else f"{result.elapsed_sec:.2f}s"
        typer.echo(
            f"{result.title} | {format_ts(result.media.duration_sec)} | "
            f"{len(result.segments)} segments | {len(result.keyframes)} keyframes | {timing}"
        )
        typer.echo(result.context_md_path)


@app.command()
def clip(
    source: str,
    start: str,
    end: str,
    out: Annotated[Path | None, typer.Option("-o", "--out", dir_okay=False)] = None,
    exact: Annotated[bool, typer.Option("--exact")] = False,
    as_json: JsonOption = False,
) -> None:
    """Clip a local file or URL to a time range."""
    try:
        info = clip_media(source, start, end, out, exact=exact)
    except (
        FileNotFoundError, RuntimeError, ValueError, OSError, subprocess.CalledProcessError
    ) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc
    if as_json:
        _json(info)
    else:
        typer.echo(info["output_path"])


@app.command()
def batch(
    target: str,
    concurrency: Annotated[int, typer.Option(min=1)] = 3,
    ocr: OcrOption = None,
    max_frames: FramesOption = None,
    no_cache: Annotated[bool, typer.Option("--no-cache")] = False,
    audio_only: Annotated[bool, typer.Option("--audio-only")] = False,
    out: OutOption = None,
    as_json: JsonOption = False,
) -> None:
    """Skim a directory or list of sources and write a Markdown index."""
    results, index, errors = skim_batch(
        target,
        concurrency=concurrency,
        ocr=ocr,
        max_frames=max_frames,
        no_cache=no_cache,
        audio_only=audio_only,
        out_dir=out,
    )
    if as_json:
        _json(
            {
                "results": [result.to_dict() for result in results],
                "index_path": str(index),
                "errors": errors,
            }
        )
    else:
        for error in errors:
            typer.echo(f"{error['source']}: {error['error']}", err=True)
        typer.echo(f"{len(results)} succeeded, {len(errors)} failed\n{index}")


@app.command()
def models(
    action: Annotated[
        str, typer.Argument(metavar="[status|download|clean]")
    ] = "status",
) -> None:
    """Manage the SenseVoice and Silero VAD model cache."""
    directory = load_config().models_dir
    if action == "clean":
        typer.echo(f"Removed {clean_models(directory)} bytes from {directory}")
        return
    if action == "download":
        ensure_models(directory)
    elif action != "status":
        raise typer.BadParameter("Choose status, download, or clean.")
    _json(get_model_status(directory))


def doctor_report() -> dict:
    config = load_config()
    fetchers = []
    for rule in config.fetchers:
        try:
            args = shlex.split(rule.command)
        except ValueError:
            args = []
        fetchers.append(
            {
                "domains": rule.domains,
                "executable": shutil.which(args[0]) if args else None,
            }
        )
    return {
        "ffmpeg": shutil.which("ffmpeg"),
        "ffprobe": shutil.which("ffprobe"),
        "yt-dlp": shutil.which("yt-dlp"),
        "ocr_engine": detect_ocr_engine(),
        "models": get_model_status(config.models_dir),
        "fetchers": fetchers,
    }


@app.command()
def doctor(as_json: JsonOption = False) -> None:
    """Check dependencies, model readiness, and configured fetchers."""
    report = doctor_report()
    if as_json:
        _json(report)
        return
    for name in ("ffmpeg", "ffprobe", "yt-dlp", "ocr_engine"):
        typer.echo(f"{name}: {report[name] or 'missing'}")
    typer.echo("Models: ready" if report["models"]["ready"] else "Models: missing")
    typer.echo(f"Custom fetchers: {len(report['fetchers'])}")
    for fetcher in report["fetchers"]:
        typer.echo(
            f"  {', '.join(fetcher['domains'])}: {fetcher['executable'] or 'missing'}"
        )


@app.command()
def mcp() -> None:
    """Start the optional MCP server over stdio."""
    from .mcp_server import run_mcp_server

    try:
        run_mcp_server()
    except RuntimeError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
