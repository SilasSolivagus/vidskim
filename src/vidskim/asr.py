"""Offline speech segmentation and SenseVoice transcription."""

import re
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import sherpa_onnx

from .audio import read_wav_float32
from .models import ensure_models
from .types import TranscriptSegment

_TAG = re.compile(r"<\|([^|<>]+)\|>")
_LANGUAGES = {"zh", "en", "ja", "ko", "yue"}
_WINDOW = 512


def clean_sensevoice_text(raw: str) -> tuple[str, str]:
    lang = next((tag for tag in _TAG.findall(raw) if tag in _LANGUAGES), "")
    return _TAG.sub("", raw).strip(), lang


def has_lexical_content(text: str) -> bool:
    return any(ch.isalnum() for ch in text)


def is_likely_bgm_hallucination(text: str, duration_sec: float) -> bool:
    word = text.strip().rstrip(".?!,").strip()
    return duration_sec < 1.2 and (
        not word or bool(re.fullmatch(r"[A-Za-z]{1,3}", word))
    )


def _speech_segments(
    samples: np.ndarray, sample_rate: int, model: Path
) -> Iterator[tuple[int, np.ndarray]]:
    config = sherpa_onnx.VadModelConfig(
        silero_vad=sherpa_onnx.SileroVadModelConfig(
            model=str(model),
            window_size=_WINDOW,
            min_silence_duration=0.4,
            min_speech_duration=0.25,
            max_speech_duration=25.0,
        ),
        sample_rate=sample_rate,
    )
    vad = sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=60)
    pre_roll = int(0.16 * sample_rate)
    found = False
    for offset in range(0, len(samples), _WINDOW):
        vad.accept_waveform(samples[offset : offset + _WINDOW])
        if offset + _WINDOW >= len(samples):
            vad.flush()
        while not vad.empty():
            segment = vad.front
            start = max(0, segment.start - pre_roll)
            audio = np.concatenate(
                (samples[start : segment.start], segment.samples), dtype=np.float32
            )
            vad.pop()
            found = True
            yield start, audio

    if not found and len(samples) < 30 * sample_rate and np.any(samples):
        yield 0, samples


def transcribe_audio(
    wav_path: Path, models_dir: Path, num_threads: int = 4, language: str = "auto"
) -> list[TranscriptSegment]:
    paths = ensure_models(models_dir)
    samples, sample_rate = read_wav_float32(wav_path)
    if sample_rate != 16000:
        raise ValueError(
            "Expected a 16 kHz WAV. Convert it with extract_wav_16k first."
        )

    recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(
        model=str(paths.sensevoice_model),
        tokens=str(paths.sensevoice_tokens),
        num_threads=num_threads,
        language=language,
        use_itn=True,
    )
    segments = []
    for start, audio in _speech_segments(samples, sample_rate, paths.silero_vad):
        stream = recognizer.create_stream()
        stream.accept_waveform(sample_rate, audio)
        recognizer.decode_stream(stream)
        result = stream.result
        text, lang = clean_sensevoice_text(result.text)
        if (
            not text
            or not has_lexical_content(text)
            or is_likely_bgm_hallucination(text, len(audio) / sample_rate)
        ):
            continue
        if not lang:
            lang = (getattr(result, "lang", "") or "").strip("<|>")
        segments.append(
            TranscriptSegment(
                start / sample_rate, (start + len(audio)) / sample_rate, text, lang
            )
        )
    return sorted(segments, key=lambda segment: segment.start_sec)
