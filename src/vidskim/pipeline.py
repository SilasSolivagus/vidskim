"""Coordinate media ingestion, analysis, and bundle output."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from .asr import transcribe_audio
from .audio import extract_wav_16k, probe_media
from .cache import compute_url_hash, get_bundle_dir, load_cached_result
from .config import AppConfig, load_config
from .formatters import write_batch_index, write_bundle_outputs
from .ingest import (
    collect_inputs,
    extract_url,
    ingest_source,
    invalidate_download_cache,
)
from .keyframes import extract_keyframes
from .ocr import run_ocr_on_keyframes
from .types import KeyframeItem, SkimResult, TranscriptSegment


def skim_one(
    source_input: str,
    config: AppConfig | None = None,
    *,
    ocr: bool | None = None,
    max_frames: int | None = None,
    max_chars: int = 12000,
    no_cache: bool = False,
    audio_only: bool = False,
    out_dir: Path | None = None,
) -> SkimResult:
    started = perf_counter()
    if config is None:
        config = load_config()
    use_ocr = config.default_ocr if ocr is None else ocr
    requested_options = {
        "ocr": use_ocr,
        "max_frames": max_frames,
        "audio_only": audio_only,
    }
    frame_limit = config.default_max_frames if max_frames is None else max_frames

    def bundle_for(key: str) -> Path:
        return (
            out_dir / key
            if out_dir is not None
            else get_bundle_dir(config.cache_dir, key)
        )

    def cached(bundle: Path) -> SkimResult | None:
        if not no_cache and (hit := load_cached_result(bundle)):
            if hit.skim_options == requested_options:
                return hit
        return None

    url = None if no_cache else extract_url(source_input)
    if url and (hit := cached(bundle_for(compute_url_hash(url)))):
        return hit

    with TemporaryDirectory(prefix="vidskim-") as tmp:
        work_dir = Path(tmp)
        source = ingest_source(source_input, config, work_dir, audio_only=audio_only)
        bundle_dir = bundle_for(source.cache_key)
        if hit := cached(bundle_dir):
            return hit

        try:
            media = probe_media(source.local_path)
        except RuntimeError:
            if source.source_type != "url":
                raise
            invalidate_download_cache(config.cache_dir, source.cache_key)
            source = ingest_source(
                source_input, config, work_dir, audio_only=audio_only
            )
            media = probe_media(source.local_path)
        result = SkimResult(
            cache_key=source.cache_key,
            source_input=source.source_input,
            source_type=source.source_type,
            title=source.title,
            media=media,
            source_meta=source.source_meta,
            skim_options=requested_options,
        )
        if not media.has_audio:
            result.asr_engine = "none"

        def audio() -> list[TranscriptSegment]:
            wav = extract_wav_16k(source.local_path, work_dir / "speech.wav")
            return transcribe_audio(
                wav, config.models_dir, num_threads=config.num_threads
            )

        def video(
            max_frames: int = frame_limit,
            scene_threshold: float = 0.28,
            gap_fill_sec: float | None = None,
        ) -> tuple[list[KeyframeItem], str]:
            extract_kwargs: dict[str, int | float] = {
                "max_frames": max_frames,
                "scene_threshold": scene_threshold,
            }
            if gap_fill_sec is not None:
                extract_kwargs["gap_fill_sec"] = gap_fill_sec
            frames = extract_keyframes(
                source.local_path,
                bundle_dir,
                media.duration_sec,
                **extract_kwargs,
            )
            return (
                run_ocr_on_keyframes(
                    frames, bundle_dir, max_workers=config.num_threads
                )
                if use_ocr
                else (frames, "none")
            )

        include_video = media.has_video and not audio_only
        if media.has_audio and include_video:
            with ThreadPoolExecutor(max_workers=2) as pool:
                speech = pool.submit(audio)
                visuals = pool.submit(video)
                result.segments = speech.result()
                result.keyframes, result.ocr_engine = visuals.result()
        elif media.has_audio:
            result.segments = audio()
        elif include_video:
            result.keyframes, result.ocr_engine = video()

        speech_sec = sum(
            max(0.0, seg.end_sec - seg.start_sec) for seg in result.segments
        )
        speech_ratio = (
            speech_sec / media.duration_sec if media.duration_sec > 0 else 1.0
        )
        if (
            include_video
            and max_frames is None
            and media.duration_sec >= 15.0
            and speech_ratio < 0.15
        ):
            result.keyframes, result.ocr_engine = video(
                max_frames=24, scene_threshold=0.18, gap_fill_sec=6.0
            )

    result.elapsed_sec = round(perf_counter() - started, 3)
    return write_bundle_outputs(result, bundle_dir, max_chars=max_chars)


def skim_batch(
    target: str,
    config: AppConfig | None = None,
    *,
    concurrency: int = 3,
    out_dir: Path | None = None,
    ocr: bool | None = None,
    max_frames: int | None = None,
    no_cache: bool = False,
    audio_only: bool = False,
) -> tuple[list[SkimResult], Path, list[dict[str, str]]]:
    if config is None:
        config = load_config()
    inputs = collect_inputs(target)
    results = []
    errors = []
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [
            pool.submit(
                skim_one,
                item,
                config,
                out_dir=out_dir,
                ocr=ocr,
                max_frames=max_frames,
                no_cache=no_cache,
                audio_only=audio_only,
            )
            for item in inputs
        ]
        # Consume in input order so the index stays stable across runs.
        for item, future in zip(inputs, futures):
            exc = future.exception()
            if exc is not None:
                errors.append({"source": item, "error": str(exc)})
            else:
                results.append(future.result())

    batch_out_dir = out_dir if out_dir is not None else config.cache_dir
    return results, write_batch_index(results, batch_out_dir), errors
