"""Clip local or remote media to a time range."""

from __future__ import annotations

import math
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .audio import probe_media
from .config import AppConfig, load_config
from .ingest import ingest_source, invalidate_download_cache


def _parse_float(text: str) -> float:
    try:
        value = float(text)
    except ValueError as exc:
        raise ValueError(f"Invalid timestamp: {text!r}") from exc
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"Invalid timestamp: {text!r}")
    return value


def _parse_int_field(text: str, name: str) -> int:
    if not text.isdigit():
        raise ValueError(f"Invalid {name} field in timestamp: {text!r}")
    return int(text)


def parse_timestamp(value: str | float | int) -> float:
    if isinstance(value, bool):
        raise ValueError(f"Invalid timestamp: {value!r}")
    if isinstance(value, (int, float)):
        number = float(value)
        if not math.isfinite(number) or number < 0:
            raise ValueError(f"Invalid timestamp: {value!r}")
        return number
    if not isinstance(value, str):
        raise ValueError(f"Invalid timestamp: {value!r}")
    text = value.strip()
    if not text:
        raise ValueError("Timestamp cannot be empty")
    if ":" not in text:
        return _parse_float(text)

    parts = text.split(":")
    if len(parts) == 2:
        minutes = _parse_int_field(parts[0], "minute")
        seconds = _parse_float(parts[1])
        if minutes >= 60 or seconds >= 60:
            raise ValueError(f"Invalid timestamp: {value!r}")
        return minutes * 60 + seconds
    if len(parts) == 3:
        hours = _parse_int_field(parts[0], "hour")
        minutes = _parse_int_field(parts[1], "minute")
        seconds = _parse_float(parts[2])
        if minutes >= 60 or seconds >= 60:
            raise ValueError(f"Invalid timestamp: {value!r}")
        return hours * 3600 + minutes * 60 + seconds
    raise ValueError(f"Invalid timestamp: {value!r}")


def clip_media(
    source_input: str,
    start: str | float,
    end: str | float,
    out_path: Path | None = None,
    *,
    exact: bool = False,
    config: AppConfig | None = None,
) -> dict[str, Any]:
    start_sec = parse_timestamp(start)
    end_sec = parse_timestamp(end)
    if not (0 <= start_sec < end_sec):
        raise ValueError("Clip start must be >= 0 and less than end")

    config = config or load_config()
    with tempfile.TemporaryDirectory(prefix="vidskim-clip-") as tmp:
        source = ingest_source(source_input, config, Path(tmp), audio_only=False)
        try:
            media = probe_media(source.local_path)
        except RuntimeError:
            if source.source_type != "url":
                raise
            invalidate_download_cache(config.cache_dir, source.cache_key)
            source = ingest_source(source_input, config, Path(tmp), audio_only=False)
            media = probe_media(source.local_path)

        if media.duration_sec > 0 and start_sec >= media.duration_sec:
            raise ValueError("Clip start exceeds media duration")

        if out_path is None:
            stem = re.sub(r"[^\w.-]+", "_", source.local_path.stem).strip("_") or "clip"
            suffix = ".mp4" if media.has_video else (source.local_path.suffix or ".m4a")
            tag = (
                f"{int(start_sec) // 60:02d}m{int(start_sec) % 60:02d}s-"
                f"{int(end_sec) // 60:02d}m{int(end_sec) % 60:02d}s"
            )
            out_path = Path.cwd() / f"{stem}-{tag}{suffix}"
        else:
            out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        command = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y"]
        if not exact:
            command.extend(
                [
                    "-ss",
                    f"{start_sec:.3f}",
                    "-to",
                    f"{end_sec:.3f}",
                    "-i",
                    str(source.local_path),
                    "-c",
                    "copy",
                    "-avoid_negative_ts",
                    "make_zero",
                ]
            )
            if out_path.suffix.lower() in {".mp4", ".mov", ".m4a"}:
                command.extend(["-movflags", "+faststart"])
            command.append(str(out_path))
        else:
            command.extend(
                [
                    "-i",
                    str(source.local_path),
                    "-ss",
                    f"{start_sec:.3f}",
                    "-to",
                    f"{end_sec:.3f}",
                ]
            )
            if media.has_video:
                command.extend(
                    [
                        "-c:v",
                        "libx264",
                        "-preset",
                        "veryfast",
                        "-crf",
                        "18",
                        "-pix_fmt",
                        "yuv420p",
                    ]
                )
                if media.has_audio:
                    command.extend(["-c:a", "aac", "-b:a", "160k"])
                else:
                    command.append("-an")
                command.extend(["-movflags", "+faststart"])
            else:
                suffix = out_path.suffix.lower()
                if suffix == ".wav":
                    command.extend(["-c:a", "pcm_s16le"])
                elif suffix == ".mp3":
                    command.extend(["-c:a", "libmp3lame"])
                else:
                    command.extend(["-c:a", "aac"])
            command.append(str(out_path))

        try:
            subprocess.run(command, capture_output=True, text=True, check=True)
        except subprocess.CalledProcessError as exc:
            detail = (exc.stderr or "").strip() or f"exit code {exc.returncode}"
            raise RuntimeError(f"ffmpeg failed for {source.local_path}: {detail}") from exc
        except OSError as exc:
            raise RuntimeError(f"Cannot run ffmpeg for {source.local_path}: {exc}") from exc
        if not out_path.is_file() or out_path.stat().st_size <= 0:
            raise RuntimeError(f"ffmpeg did not produce output: {out_path}")

        return {
            "output_path": str(out_path),
            "start_sec": start_sec,
            "end_sec": end_sec,
            "duration_sec": round(end_sec - start_sec, 3),
            "exact": exact,
            "source_type": source.source_type,
        }
