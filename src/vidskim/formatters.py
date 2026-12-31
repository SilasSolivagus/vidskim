"""Compact Markdown and full-fidelity metadata for skim bundles."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from urllib.parse import quote

from .types import KeyframeItem, SkimResult, TranscriptSegment

CHUNK_WINDOW_SEC = 300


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


def _truncate_markdown(markdown: str, max_chars: int) -> str:
    if len(markdown) <= max_chars:
        return markdown
    marker = "\n\n[truncated]\n"
    if max_chars < len(marker):
        return "[truncated]" if max_chars >= 11 else "…"[:max(0, max_chars)]
    return markdown[: max_chars - len(marker)].rstrip() + marker


def _render_chunk_markdown(
    title: str,
    win_start: int,
    win_end: int,
    segments: list[TranscriptSegment],
    keyframes: list[KeyframeItem],
) -> str:
    lines = [
        f"# {_fold(title)} [{format_ts(win_start)} - {format_ts(win_end)}]",
        "",
        "## Transcript",
        "",
    ]
    for seg in segments:
        text = _fold(seg.text)
        if text:
            lines.append(f"[{format_ts(seg.start_sec)} - {format_ts(seg.end_sec)}] {text}")
    lines.extend(["", "## Keyframes & On-Screen Text", ""])
    for frame in keyframes:
        line = f"- [{format_ts(frame.timestamp_sec)}] `../{frame.path}`"
        text = _fold(frame.ocr_text)
        if text and not frame.ocr_deduped:
            line += f" — {text}"
        lines.append(line)
    return "\n".join(lines).rstrip() + "\n"


def write_bundle_outputs(
    result: SkimResult, bundle_dir: Path, max_chars: int = 12000
) -> SkimResult:
    bundle_dir.mkdir(parents=True, exist_ok=True)
    context = bundle_dir / "context.md"
    meta = bundle_dir / "meta.json"
    chunks_dir = bundle_dir / "chunks"
    result.bundle_dir = str(bundle_dir)
    result.context_md_path = str(context)
    result.meta_json_path = str(meta)

    full_md = render_context_markdown(result, max_chars=10**9)
    if len(full_md) <= max_chars or max_chars < 400:
        shutil.rmtree(chunks_dir, ignore_errors=True)
        result.chunk_paths = []
        context.write_text(_truncate_markdown(full_md, max_chars), encoding="utf-8")
        meta.write_text(
            json.dumps(result.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return result

    shutil.rmtree(chunks_dir, ignore_errors=True)
    chunks_dir.mkdir(parents=True, exist_ok=True)

    buckets: dict[int, tuple[list[TranscriptSegment], list[KeyframeItem]]] = {}
    for seg in result.segments:
        b = max(0, int(seg.start_sec // CHUNK_WINDOW_SEC))
        buckets.setdefault(b, ([], []))[0].append(seg)
    for frame in result.keyframes:
        b = max(0, int(frame.timestamp_sec // CHUNK_WINDOW_SEC))
        buckets.setdefault(b, ([], []))[1].append(frame)

    media = result.media
    header_lines = [
        f"# {_fold(result.title)}",
        "",
        f"Duration: {format_ts(media.duration_sec)} | Resolution: {media.width}x{media.height} "
        f"| ASR: {result.asr_engine} | OCR: {result.ocr_engine}",
        f"Source: {_fold(result.source_input)}",
        "",
        "## Chapters",
        "",
        "| Window | Chunk | Speech preview | On-screen text |",
        "|---|---|---|---|",
    ]

    chunk_paths: list[str] = []
    for idx, bucket_idx in enumerate(sorted(buckets), 1):
        segs, frames = buckets[bucket_idx]
        win_start = bucket_idx * CHUNK_WINDOW_SEC
        raw_end = win_start + CHUNK_WINDOW_SEC
        win_end = (
            min(int(media.duration_sec), raw_end)
            if media.duration_sec > win_start
            else raw_end
        )
        fname = f"chunk_{idx:02d}_{win_start // 60:02d}m-{raw_end // 60:02d}m.md"
        rel_path = f"chunks/{fname}"
        (chunks_dir / fname).write_text(
            _render_chunk_markdown(result.title, win_start, win_end, segs, frames),
            encoding="utf-8",
        )
        chunk_paths.append(rel_path)

        speech_preview = _fold(" ".join(s.text for s in segs))[:80]
        ocr_preview = _fold(
            " ".join(f.ocr_text for f in frames if f.ocr_text and not f.ocr_deduped)
        )[:60]
        header_lines.append(
            f"| {format_ts(win_start)} - {format_ts(win_end)} | [{fname}]({rel_path}) "
            f"| {_cell(speech_preview)} | {_cell(ocr_preview)} |"
        )

    result.chunk_paths = chunk_paths
    header_lines.extend(
        [
            "",
            f"Full content is split into {len(chunk_paths)} 5-minute files under `chunks/`. "
            "Open the relevant chunk from the table above.",
        ]
    )
    base_md = "\n".join(header_lines) + "\n"
    if len(base_md) >= max_chars:
        context.write_text(_truncate_markdown(base_md, max_chars), encoding="utf-8")
    else:
        excerpt_header = "\n## Opening Excerpt\n\n"
        budget = max_chars - len(base_md) - len(excerpt_header) - 1
        excerpt_lines: list[str] = []
        used = 0
        for seg in result.segments:
            text = _fold(seg.text)
            if not text:
                continue
            line = f"[{format_ts(seg.start_sec)} - {format_ts(seg.end_sec)}] {text}"
            if used + len(line) + 1 > budget:
                break
            excerpt_lines.append(line)
            used += len(line) + 1
        if not excerpt_lines:
            for frame in result.keyframes:
                line = f"- [{format_ts(frame.timestamp_sec)}] `{frame.path}`"
                text = _fold(frame.ocr_text)
                if text and not frame.ocr_deduped:
                    line += f" — {text}"
                if used + len(line) + 1 > budget:
                    break
                excerpt_lines.append(line)
                used += len(line) + 1
        final_md = (
            base_md + excerpt_header + "\n".join(excerpt_lines).rstrip() + "\n"
            if excerpt_lines
            else base_md
        )
        context.write_text(_truncate_markdown(final_md, max_chars), encoding="utf-8")

    meta.write_text(
        json.dumps(result.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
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
