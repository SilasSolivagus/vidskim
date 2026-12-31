from functools import partial
from unittest.mock import Mock

import pytest

from vidskim import pipeline
from vidskim.config import AppConfig
from vidskim.types import MediaInfo, TranscriptSegment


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
        {"max_frames": 24, "scene_threshold": 0.18},
    ]


def test_no_boost_for_explicit_limit_or_speech(skim):
    skim(max_frames=5)
    pipeline.transcribe_audio.return_value = [TranscriptSegment(0, 2, "Hello")]
    skim()
    assert pipeline.extract_keyframes.call_count == 2
