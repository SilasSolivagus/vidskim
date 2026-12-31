"""Media probing and mono PCM audio preparation."""

import json
import subprocess
import wave
from pathlib import Path

import numpy as np

from .types import MediaInfo


def _run(command: list[str], path: Path) -> str:
    try:
        return subprocess.run(
            command, check=True, capture_output=True, text=True
        ).stdout
    except subprocess.CalledProcessError as exc:
        detail = exc.stderr.strip() or f"exit code {exc.returncode}"
        raise RuntimeError(f"{command[0]} failed for {path}: {detail}") from exc
    except OSError as exc:
        raise RuntimeError(f"Cannot run {command[0]} for {path}: {exc}") from exc


def probe_media(path: Path) -> MediaInfo:
    output = _run(
        [
            "ffprobe",
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(path),
        ],
        path,
    )
    try:
        data = json.loads(output)
        fmt = data.get("format", {})
        streams = data.get("streams", [])
        video = next((s for s in streams if s.get("codec_type") == "video"), {})
        audio = next((s for s in streams if s.get("codec_type") == "audio"), {})
        duration = fmt.get("duration")
        if duration in (None, "N/A"):
            duration = max(
                (
                    float(s["duration"])
                    for s in streams
                    if s.get("duration") not in (None, "N/A")
                ),
                default=0.0,
            )
        return MediaInfo(
            duration_sec=float(duration),
            width=int(video.get("width", 0)),
            height=int(video.get("height", 0)),
            has_video=bool(video),
            has_audio=bool(audio),
            codec_video=video.get("codec_name", ""),
            codec_audio=audio.get("codec_name", ""),
            file_size_bytes=int(fmt.get("size") or path.stat().st_size),
        )
    except (ValueError, TypeError, AttributeError, OSError) as exc:
        raise RuntimeError(f"Invalid ffprobe output for {path}: {exc}") from exc


def extract_wav_16k(input_path: Path, output_wav: Path) -> Path:
    output_wav.parent.mkdir(parents=True, exist_ok=True)
    _run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(input_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(output_wav),
        ],
        input_path,
    )
    return output_wav


def read_wav_float32(wav_path: Path) -> tuple[np.ndarray, int]:
    """Read PCM16, averaging channels to mono when necessary."""
    with wave.open(str(wav_path), "rb") as wav:
        if wav.getsampwidth() != 2 or wav.getcomptype() != "NONE":
            raise ValueError(f"Expected 16-bit PCM WAV: {wav_path}")
        frames = wav.readframes(wav.getnframes())
        samples = np.frombuffer(frames, dtype="<i2").astype(np.float32)
        if wav.getnchannels() > 1:
            samples = samples.reshape(-1, wav.getnchannels()).mean(axis=1)
        samples /= 32768.0
        return samples, wav.getframerate()
