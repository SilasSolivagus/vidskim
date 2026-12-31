import subprocess
import sys
from unittest.mock import call, patch

import pytest

from vidskim.config import AppConfig, FetcherRule
from vidskim.ingest import _fetch, collect_inputs, ingest_source, prune_download_cache


@pytest.mark.parametrize("fails_twice", [False, True])
def test_fetch_redirects_and_retries_once(tmp_path, fails_twice):
    rule = FetcherRule([], "fetch {url}")
    media = tmp_path / "clip.mp4"
    media.touch()
    error = subprocess.CalledProcessError(1, "fetch")
    with (
        patch(
            "subprocess.run", side_effect=[error, error if fails_twice else None]
        ) as run,
        patch("time.sleep") as sleep,
    ):
        if fails_twice:
            with pytest.raises(subprocess.CalledProcessError):
                _fetch(rule, "", "url", tmp_path)
        else:
            assert _fetch(rule, "", "url", tmp_path) == (media, {})
        assert (
            run.call_args_list
            == [call(["fetch", "url"], stdout=sys.stderr, check=True)] * 2
        )
        sleep.assert_called_once_with(1)


def test_download_cache_hit_and_audio_only_isolation(tmp_path):
    cache_dir = tmp_path / "cache"
    work_dir = tmp_path / "work"
    calls = []

    def fake_download(url, out_dir, audio_only):
        calls.append(audio_only)
        ext = ".m4a" if audio_only else ".mp4"
        p = out_dir / f"demo{ext}"
        p.write_bytes(b"media-bytes")
        return p, {"title": "Cached Clip"}

    cfg = AppConfig(cache_dir, cache_dir / "models", tmp_path / "cfg.toml", [])
    with patch("vidskim.ingest._download", side_effect=fake_download):
        # 1) Audio-only download cached first
        first = ingest_source("https://example.com/v/1", cfg, work_dir, audio_only=True)
        assert calls == [True]
        assert first.local_path.is_file()
        # 2) Audio-only request hits cache
        second = ingest_source("https://example.com/v/1", cfg, work_dir, audio_only=True)
        assert calls == [True]
        assert second.local_path == first.local_path
        # 3) Full-video request MUST bypass audio-only cache and upgrade to video
        third = ingest_source("https://example.com/v/1", cfg, work_dir, audio_only=False)
        assert calls == [True, False]
        assert third.local_path.suffix == ".mp4"
        # 4) Both video and audio-only requests now reuse the full-video download
        ingest_source("https://example.com/v/1", cfg, work_dir, audio_only=False)
        ingest_source("https://example.com/v/1", cfg, work_dir, audio_only=True)
        assert calls == [True, False]


def test_prune_download_cache_ttl_and_max_bytes(tmp_path):
    downloads = tmp_path / "downloads"
    for name, age, size in [("old", 100.0, 10), ("mid", 900.0, 60), ("new", 950.0, 60)]:
        d = downloads / name
        d.mkdir(parents=True)
        (d / "clip.mp4").write_bytes(b"x" * size)
        (d / "download_meta.json").write_text(
            f'{{"media_file": "clip.mp4", "fetched_at": {age}}}', encoding="utf-8"
        )
    (downloads / ".tmp-orphan").mkdir()

    # now=1000, ttl=500 -> "old" expires; remaining "mid" (~105B) + "new" (~105B) > max_bytes=150 -> "mid" evicted
    prune_download_cache(downloads, ttl_sec=500, max_bytes=150, now=1000.0)
    assert [p.name for p in downloads.iterdir()] == ["new"]


def test_collect_inputs_natural_directory_order(tmp_path):
    for name in ["10.mp4", "2.mp4", "1.mp4", "12.mp4", "notes.md"]:
        (tmp_path / name).touch()
    got = [
        item.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
        for item in collect_inputs(str(tmp_path))
    ]
    assert got == ["1.mp4", "2.mp4", "10.mp4", "12.mp4"]
