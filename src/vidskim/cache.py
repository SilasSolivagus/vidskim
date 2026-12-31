"""Cache keys and persisted skim bundles."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit

from .types import KeyframeItem, MediaInfo, SkimResult, TranscriptSegment


def compute_file_hash(path: Path) -> str:
    chunk = 64 * 1024
    with path.open("rb") as stream:
        stat = path.stat()
        digest = hashlib.sha256(str(stat.st_size).encode())
        digest.update(stream.read(chunk))
        stream.seek(max(0, stat.st_size - chunk))
        digest.update(stream.read(chunk))
        digest.update(str(stat.st_mtime_ns).encode())
    return digest.hexdigest()[:16]


def compute_url_hash(url: str) -> str:
    parts = urlsplit(url.strip())
    # Preserve case-sensitive credentials, paths and signed query parameters.
    user, sep, host = parts.netloc.rpartition("@")
    normalized = parts._replace(netloc=user + sep + host.lower(), fragment="").geturl()
    return hashlib.sha256(normalized.encode()).hexdigest()[:16]


def get_bundle_dir(cache_dir: Path, cache_key: str) -> Path:
    return cache_dir / "bundles" / cache_key


def has_valid_cache(bundle_dir: Path) -> bool:
    try:
        return all(
            path.is_file() and path.stat().st_size > 0
            for path in (bundle_dir / "meta.json", bundle_dir / "context.md")
        )
    except OSError:
        return False


def load_cached_result(bundle_dir: Path) -> SkimResult | None:
    if not has_valid_cache(bundle_dir):
        return None
    meta = bundle_dir / "meta.json"
    try:
        data = json.loads(meta.read_text(encoding="utf-8"))
        data["media"] = MediaInfo(**data["media"])
        data["segments"] = [TranscriptSegment(**s) for s in data.get("segments", [])]
        data["keyframes"] = [KeyframeItem(**k) for k in data.get("keyframes", [])]
        data.update(
            from_cache=True,
            bundle_dir=str(bundle_dir),
            context_md_path=str(bundle_dir / "context.md"),
            meta_json_path=str(meta),
        )
        return SkimResult(**data)
    except (OSError, ValueError, TypeError, KeyError):
        return None
