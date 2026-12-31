"""Shared data contracts across vidskim pipeline modules."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class MediaInfo:
    duration_sec: float
    width: int = 0
    height: int = 0
    has_video: bool = True
    has_audio: bool = True
    codec_video: str = ""
    codec_audio: str = ""
    file_size_bytes: int = 0


@dataclass
class TranscriptSegment:
    start_sec: float
    end_sec: float
    text: str
    lang: str = ""


@dataclass
class KeyframeItem:
    timestamp_sec: float
    path: str  # Relative path from output bundle dir, e.g. "keyframes/frame_001_00m05s.jpg"
    ocr_text: str = ""
    ocr_deduped: bool = False


@dataclass
class IngestedSource:
    source_input: str  # Original path or URL/share text
    source_type: str  # "file" | "url"
    local_path: Path
    title: str
    cache_key: str
    source_meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class SkimResult:
    cache_key: str
    source_input: str
    source_type: str
    title: str
    media: MediaInfo
    segments: list[TranscriptSegment] = field(default_factory=list)
    keyframes: list[KeyframeItem] = field(default_factory=list)
    ocr_engine: str = "none"
    asr_engine: str = "sensevoice-small-int8"
    elapsed_sec: float = 0.0
    from_cache: bool = False
    bundle_dir: str = ""
    context_md_path: str = ""
    meta_json_path: str = ""
    source_meta: dict[str, Any] = field(default_factory=dict)
    skim_options: dict[str, Any] = field(default_factory=dict)
    chunk_paths: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
