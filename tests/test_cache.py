import os
from dataclasses import replace

import pytest

from vidskim.cache import compute_file_hash, compute_url_hash, has_valid_cache, load_cached_result
from vidskim.formatters import write_bundle_outputs
from vidskim.types import KeyframeItem, MediaInfo, SkimResult, TranscriptSegment


@pytest.mark.parametrize("offset", [0, -1])
def test_file_hash_detects_content_changes(tmp_path, offset):
    path = tmp_path / "clip.mp4"
    data = bytearray(150_000)
    path.write_bytes(data)
    stat = path.stat()
    original = compute_file_hash(path)
    assert compute_file_hash(path) == original

    # Hold size and mtime fixed to isolate the two sampled regions.
    data[offset] = 1
    path.write_bytes(data)
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    assert compute_file_hash(path) != original


def test_url_hash_normalization():
    url = "https://User@EXAMPLE.org/Clip?sig=AbC"
    key = compute_url_hash(url)
    assert compute_url_hash("  https://User@example.org/Clip?sig=AbC#t=5 ") == key
    for part in ("User", "Clip", "AbC"):
        assert compute_url_hash(url.replace(part, part.lower())) != key


@pytest.mark.parametrize("filename", ["meta.json", "context.md"])
def test_missing_or_empty_bundle_file(tmp_path, filename):
    for name in ("meta.json", "context.md"):
        (tmp_path / name).write_text("content")
    assert has_valid_cache(tmp_path)
    path = tmp_path / filename
    path.write_bytes(b"")
    assert not has_valid_cache(tmp_path)
    path.unlink()
    assert not has_valid_cache(tmp_path)
    assert load_cached_result(tmp_path) is None


def test_cache_round_trip(tmp_path):
    result = SkimResult(
        "abc", "clip.mp4", "file", "课程", MediaInfo(6, 1280, 720),
        segments=[TranscriptSegment(1, 3, "Welcome", "en")],
        keyframes=[KeyframeItem(2, "keyframes/a.jpg", "课程", True)],
        source_meta={"speaker": "Lin"},
    )
    write_bundle_outputs(result, tmp_path)
    assert load_cached_result(tmp_path) == replace(result, from_cache=True)
    (tmp_path / "meta.json").write_text("{")
    assert load_cached_result(tmp_path) is None
