"""Collect local inputs and materialize remote media."""

from __future__ import annotations

import json
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

import yt_dlp

from .cache import compute_file_hash, compute_url_hash
from .config import AppConfig, FetcherRule, match_fetcher
from .types import IngestedSource

MEDIA_EXTENSIONS = {
    ".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v",
    ".mp3", ".m4a", ".wav", ".flac",
}


def extract_url(text: str) -> str | None:
    match = re.search(r"""https?://[^\s<>"‘’“”，。！？、；：）】》]+""", text, re.I)
    if not match:
        return None
    url = match.group().rstrip(".,!?;:'")
    for left, right in [("(", ")"), ("[", "]")]:
        while url.endswith(right) and url.count(right) > url.count(left):
            url = url[:-1]
    return url


def _local_path(value: str) -> Path | None:
    # Share text can exceed the filesystem's maximum filename length.
    try:
        path = Path(value).expanduser()
        return path if path.exists() else None
    except (OSError, RuntimeError):
        return None


def collect_inputs(target: str) -> list[str]:
    path = _local_path(target)
    if path and path.is_file() and path.suffix.lower() == ".txt":
        return [
            line for raw in path.read_text(encoding="utf-8-sig").splitlines()
            if (line := raw.strip()) and not line.startswith("#")
        ]
    if path and path.is_dir():
        return sorted(
            str(p) for p in path.rglob("*")
            if p.suffix.lower() in MEDIA_EXTENSIONS and p.is_file()
        )
    return [target]


def _fetch(rule: FetcherRule, raw: str, url: str, out_dir: Path) -> tuple[Path, dict]:
    args = [
        arg.format(input=raw, url=url, out_dir=str(out_dir))
        for arg in shlex.split(rule.command)
    ]
    attempts = 2
    for attempt in range(attempts):
        try:
            subprocess.run(args, stdout=sys.stderr, check=True)
            break
        except subprocess.CalledProcessError:
            if attempt == attempts - 1:
                raise
            time.sleep(1)
    files = [
        p for p in out_dir.rglob(rule.media_glob)
        if p.is_file() and p.suffix.lower() in MEDIA_EXTENSIONS
    ]
    if not files:
        raise FileNotFoundError(f"No media matching {rule.media_glob} under {out_dir}")
    media = max(files, key=lambda p: (p.suffix.lower() == ".mp4", p.stat().st_mtime_ns))
    meta = media.with_name("meta.json")
    if not meta.is_file():
        meta = next(out_dir.rglob("meta.json"), None)
    return media, json.loads(meta.read_text(encoding="utf-8")) if meta else {}


def _download(url: str, work_dir: Path, audio_only: bool) -> tuple[Path, dict]:
    options = {
        "outtmpl": str(work_dir / "%(id)s.%(ext)s"),
        "format": "bestaudio" if audio_only else "bestvideo[height<=720]+bestaudio/best[height<=720]/best",
        "merge_output_format": "mp4",
        "noplaylist": True,
        "quiet": True,
    }
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(url, download=True)
        if not info:
            raise ValueError(f"No media information for {url}")
        paths = [item.get("filepath") for item in info.get("requested_downloads", [])]
        prepared = Path(ydl.prepare_filename(info))
        paths.append(info.get("filepath"))
        if not audio_only:
            paths.append(prepared.with_suffix(".mp4"))
        paths.append(prepared)
        for candidate in paths:
            if candidate and Path(candidate).is_file():
                return Path(candidate), ydl.sanitize_info(info)
    raise FileNotFoundError(f"Could not locate downloaded media for {url}")


def ingest_source(
    source_input: str, config: AppConfig, work_dir: Path, audio_only: bool = False
) -> IngestedSource:
    path = _local_path(source_input)
    if path and path.is_file():
        return IngestedSource(source_input, "file", path, path.stem, compute_file_hash(path))

    url = extract_url(source_input)
    if not url:
        raise FileNotFoundError(f"No local file or HTTP URL found in {source_input!r}")
    key = compute_url_hash(url)
    work_dir.mkdir(parents=True, exist_ok=True)
    rule = match_fetcher(url, config)
    if rule:
        path, meta = _fetch(rule, source_input, url, work_dir)
    else:
        path, meta = _download(url, work_dir, audio_only)
    return IngestedSource(source_input, "url", path, meta.get("title") or path.stem, key, meta)
