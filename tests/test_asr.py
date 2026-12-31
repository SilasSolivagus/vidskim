from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from vidskim import asr


@pytest.mark.parametrize("offset, expected", [(100, 0), (3000, 440)])
def test_vad_pre_roll(tmp_path, monkeypatch, offset, expected):
    samples = np.arange(4096, dtype=np.float32)
    vad = Mock()
    vad.empty.side_effect = lambda: not vad.flush.called
    vad.front = SimpleNamespace(start=offset, samples=samples[offset:])
    monkeypatch.setattr(
        asr.sherpa_onnx, "VoiceActivityDetector", Mock(return_value=vad)
    )
    start, audio = next(asr._speech_segments(samples, 16000, tmp_path / "vad.onnx"))
    assert start == expected
    np.testing.assert_array_equal(audio, samples[expected:])


@pytest.mark.parametrize(
    "text, expected",
    [
        (" The. ", True),
        ("A!", True),
        ("Uh?,", True),
        ("...", True),
        ("Four.", False),
        ("I am", False),
        ("你好", False),
        ("123", False),
    ],
)
def test_bgm_filter(text, expected):
    assert asr.is_likely_bgm_hallucination(text, 1.19) is expected
    assert not asr.is_likely_bgm_hallucination(text, 1.2)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (".", False),
        ("。", False),
        ("... ？！，", False),
        ("继续。", True),
        ("最後で。", True),
        ("Slide 2", True),
        ("123", True),
    ],
)
def test_has_lexical_content(text, expected):
    assert asr.has_lexical_content(text) is expected
