from functools import partial
from unittest.mock import Mock

import pytest

from vidskim import pipeline
from vidskim.config import AppConfig
from vidskim.types import IngestedSource, MediaInfo, TranscriptSegment


@pytest.fixture
def skim(tmp_path, monkeypatch):
    video = tmp_path / "slides.mp4"
    video.touch()
    config = AppConfig(tmp_path, tmp_path, tmp_path, [], default_ocr=False)
    monkeypatch.setattr(pipeline, "probe_media", lambda path: MediaInfo(15))
    monkeypatch.setattr(pipeline, "extract_wav_16k", Mock())
    monkeypatch.setattr(pipeline, "transcribe_audio", Mock(return_value=[]))
    monkeypatch.setattr(pipeline, "extract_keyframes", Mock(return_value=[]))
    monkeypatch.setattr(
        pipeline, "run_ocr_on_keyframes", Mock(return_value=([], "mock"))
    )
    return partial(pipeline.skim_one, str(video), config)


@pytest.mark.parametrize(
    "options", [{"max_frames": 12}, {"ocr": True}, {"audio_only": True}]
)
def test_option_cache(skim, options):
    assert not skim().from_cache
    assert skim(ocr=False).from_cache
    assert not skim(**options).from_cache
    assert skim(**options).from_cache


def test_silent_slide_boost(skim):
    skim()
    assert [c.kwargs for c in pipeline.extract_keyframes.call_args_list] == [
        {"max_frames": 12, "scene_threshold": 0.28},
        {"max_frames": 24, "scene_threshold": 0.18, "gap_fill_sec": 6.0},
    ]


def test_low_speech_boost_threshold_and_explicit_limit(skim):
    # Explicit max_frames never triggers second pass
    skim(max_frames=5)
    assert pipeline.extract_keyframes.call_count == 1

    # Low speech (< 15%: 1.5s / 15s = 10%) triggers adaptive slide boost
    pipeline.transcribe_audio.return_value = [TranscriptSegment(0, 1.5, "Intro")]
    skim(no_cache=True)
    assert pipeline.extract_keyframes.call_count == 3

    # Normal speech (>= 15%: 3.0s / 15s = 20%) does NOT trigger boost
    pipeline.transcribe_audio.return_value = [TranscriptSegment(0, 3.0, "Full narration")]
    skim(no_cache=True)
    assert pipeline.extract_keyframes.call_count == 4


def test_corrupted_cached_url_download_recovers(tmp_path, monkeypatch):
    bad = tmp_path / "bad.mp4"
    good = tmp_path / "good.mp4"
    bad.write_bytes(b"corrupt")
    good.write_bytes(b"valid")
    cfg = AppConfig(tmp_path, tmp_path, tmp_path, [], default_ocr=False)

    sources = iter(
        [
            IngestedSource("https://example.com/v", "url", bad, "Bad", "k1"),
            IngestedSource("https://example.com/v", "url", good, "Good", "k1"),
        ]
    )
    monkeypatch.setattr(pipeline, "ingest_source", lambda *a, **kw: next(sources))
    invalidated = []
    monkeypatch.setattr(
        pipeline, "invalidate_download_cache", lambda cdir, key: invalidated.append(key)
    )

    def fake_probe(path):
        if path == bad:
            raise RuntimeError("ffprobe failed")
        return MediaInfo(10, has_audio=False, has_video=False)

    monkeypatch.setattr(pipeline, "probe_media", fake_probe)
    res = pipeline.skim_one("https://example.com/v", cfg, no_cache=True)
    assert res.title == "Good"
    assert invalidated == ["k1"]
