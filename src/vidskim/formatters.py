"""Compact Markdown and full-fidelity metadata for skim bundles."""

from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.parse import quote

from .types import SkimResult


def format_ts(sec: float) -> str:
    minutes, seconds = divmod(max(0, int(sec)), 60)
    hours, minutes = divmod(minutes, 60)
    prefix = f"{hours}:" if hours else ""
    return f"{prefix}{minutes:02d}:{seconds:02d}"


def _fold(text: str) -> str:
    return " ".join(text.split())


def render_context_markdown(result: SkimResult, max_chars: int = 12000) -> str:
    media = result.media
    lines = [
        f"# {_fold(result.title)}",
        "",
        f"Duration: {format_ts(media.duration_sec)} | Resolution: {media.width}x{media.height} "
        f"| ASR: {result.asr_engine} | OCR: {result.ocr_engine}",
        f"Source: {_fold(result.source_input)}",
        "",
        "## Transcript",
        "",
    ]
    for segment in result.segments:
        text = _fold(segment.text)
        if text:
            start, end = format_ts(segment.start_sec), format_ts(segment.end_sec)
            lines.append(f"[{start} - {end}] {text}")

    lines.extend(["", "## Keyframes & On-Screen Text", ""])
    for frame in result.keyframes:
        line = f"- [{format_ts(frame.timestamp_sec)}] `{frame.path}`"
        text = _fold(frame.ocr_text)
        if text and not frame.ocr_deduped:
            line += f" — {text}"
        lines.append(line)

    markdown = "\n".join(lines).rstrip() + "\n"
    if len(markdown) <= max_chars:
        return markdown
    marker = "\n\n[truncated]\n"
    if max_chars < len(marker):
        return "[truncated]" if max_chars >= 11 else "…"[:max(0, max_chars)]
    return markdown[:max_chars - len(marker)].rstrip() + marker


def write_bundle_outputs(
    result: SkimResult, bundle_dir: Path, max_chars: int = 12000
) -> SkimResult:
    bundle_dir.mkdir(parents=True, exist_ok=True)
    context = bundle_dir / "context.md"
    meta = bundle_dir / "meta.json"
    result.bundle_dir = str(bundle_dir)
    result.context_md_path = str(context)
    result.meta_json_path = str(meta)
    context.write_text(render_context_markdown(result, max_chars), encoding="utf-8")
    meta.write_text(json.dumps(result.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def _cell(text: str) -> str:
    return _fold(text).replace("|", r"\|")


def write_batch_index(results: list[SkimResult], out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Batch index",
        "",
        "| # | Title | Duration | Keyframes | Transcript preview | Context |",
        "|---:|---|---:|---:|---|---|",
    ]
    for idx, result in enumerate(results, 1):
        preview = _fold(" ".join(segment.text for segment in result.segments))[:120]
        context = result.context_md_path or Path(result.bundle_dir) / "context.md"
        link = quote(os.path.relpath(context, out_dir))
        lines.append(
            f"| {idx} | {_cell(result.title)} | {format_ts(result.media.duration_sec)} "
            f"| {len(result.keyframes)} | {_cell(preview)} | [context.md]({link}) |"
        )
    index = out_dir / "batch_index.md"
    index.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return index
