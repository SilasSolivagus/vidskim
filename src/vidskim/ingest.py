"""Collect local inputs and materialize remote media."""

from __future__ import annotations

import json
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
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


def _natural_key(value: str) -> list[int | str]:
    return [
        int(part) if part.isdigit() else part.lower()
        for part in re.split(r"(\d+)", value)
    ]


def collect_inputs(target: str) -> list[str]:
    path = _local_path(target)
    if path and path.is_file() and path.suffix.lower() == ".txt":
        return [
            line for raw in path.read_text(encoding="utf-8-sig").splitlines()
            if (line := raw.strip()) and not line.startswith("#")
        ]
    if path and path.is_dir():
        return sorted(
            (
                str(p) for p in path.rglob("*")
                if p.suffix.lower() in MEDIA_EXTENSIONS and p.is_file()
            ),
            key=_natural_key,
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


def _entry_fetched_at(entry: Path) -> float:
    meta_path = entry / "download_meta.json"
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if isinstance(meta, dict) and meta.get("fetched_at") is not None:
                return float(meta["fetched_at"])
        except (OSError, ValueError, TypeError):
            pass
    try:
        return entry.stat().st_mtime
    except OSError:
        return 0.0


def _dir_size(path: Path) -> int:
    total = 0
    for item in path.rglob("*"):
        try:
            if item.is_file():
                total += item.stat().st_size
        except OSError:
            continue
    return total


def prune_download_cache(
    downloads_dir: Path,
    ttl_sec: int = 7200,
    max_bytes: int = 1_073_741_824,
    *,
    now: float | None = None,
) -> None:
    if not downloads_dir.exists() or not downloads_dir.is_dir():
        return
    ts = time.time() if now is None else now
    remaining: list[tuple[float, Path, int]] = []
    for entry in downloads_dir.iterdir():
        if not entry.is_dir():
            continue
        if entry.name.startswith(".tmp-"):
            shutil.rmtree(entry, ignore_errors=True)
            continue
        fetched_at = _entry_fetched_at(entry)
        if ttl_sec <= 0 or ts - fetched_at > ttl_sec:
            shutil.rmtree(entry, ignore_errors=True)
            continue
        remaining.append((fetched_at, entry, _dir_size(entry)))

    total = sum(size for _, _, size in remaining)
    for _, entry, size in sorted(remaining, key=lambda item: item[0]):
        if total <= max_bytes:
            break
        shutil.rmtree(entry, ignore_errors=True)
        total -= size


def invalidate_download_cache(cache_dir: Path, cache_key: str) -> None:
    shutil.rmtree(cache_dir / "downloads" / cache_key, ignore_errors=True)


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
    downloads_dir = config.cache_dir / "downloads"
    prune_download_cache(downloads_dir, config.download_ttl_sec, config.download_max_bytes)
    entry_dir = downloads_dir / key
    meta_path = entry_dir / "download_meta.json"
    if meta_path.is_file():
        try:
            cached = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            cached = None
        if isinstance(cached, dict):
            media_file = cached.get("media_file")
            if isinstance(media_file, str) and media_file:
                media_path = entry_dir / media_file
                try:
                    usable = (
                        media_path.is_file()
                        and media_path.stat().st_size > 0
                        and (audio_only or not cached.get("audio_only", False))
                    )
                except OSError:
                    usable = False
                if usable:
                    return IngestedSource(
                        source_input,
                        "url",
                        media_path,
                        cached.get("title") or media_path.stem,
                        key,
                        cached.get("source_meta") or {},
                    )
    rule = match_fetcher(url, config)
    if rule:
        path, meta = _fetch(rule, source_input, url, work_dir)
    else:
        path, meta = _download(url, work_dir, audio_only)
    if config.download_ttl_sec > 0 and config.download_max_bytes > 0:
        downloads_dir.mkdir(parents=True, exist_ok=True)
        staging_dir = Path(tempfile.mkdtemp(prefix=".tmp-", dir=downloads_dir))
        try:
            staged_path = staging_dir / path.name
            shutil.copy2(path, staged_path)
            cached_meta = {
                "title": meta.get("title") or path.stem,
                "media_file": path.name,
                "audio_only": bool(audio_only),
                "fetched_at": time.time(),
                "source_meta": meta,
            }
            (staging_dir / "download_meta.json").write_text(
                json.dumps(cached_meta, ensure_ascii=False), encoding="utf-8"
            )
            if entry_dir.is_dir():
                shutil.rmtree(entry_dir, ignore_errors=True)
            elif entry_dir.exists():
                entry_dir.unlink()
            staging_dir.rename(entry_dir)
            path = entry_dir / path.name
        finally:
            shutil.rmtree(staging_dir, ignore_errors=True)
    return IngestedSource(source_input, "url", path, meta.get("title") or path.stem, key, meta)
