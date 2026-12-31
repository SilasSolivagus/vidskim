"""Optional local OCR engines and adjacent text deduplication."""

from __future__ import annotations

import sys
import unicodedata
from difflib import SequenceMatcher
from functools import cache
from importlib import import_module
from pathlib import Path

from .types import KeyframeItem


def detect_ocr_engine() -> str:
    engines = [("rapidocr_onnxruntime", "rapidocr")]
    if sys.platform == "darwin":
        engines.insert(0, ("Vision", "apple-vision"))
    for module, engine in engines:
        try:
            import_module(module)
        except Exception:
            # Optional native dependencies can also fail during initialization.
            continue
        return engine
    return "none"


def ocr_image_apple_vision(image_path: Path) -> str:
    import Vision
    from Foundation import NSURL

    handler = Vision.VNImageRequestHandler.alloc().initWithURL_options_(
        NSURL.fileURLWithPath_(str(image_path)), None
    )
    request = Vision.VNRecognizeTextRequest.alloc().init()
    request.setRecognitionLevel_(0)
    request.setRecognitionLanguages_(["zh-Hans", "en-US"])
    request.setUsesLanguageCorrection_(True)
    ok, error = handler.performRequests_error_([request], None)
    if not ok:
        raise RuntimeError(f"Vision OCR failed: {error}")

    lines = []
    for observation in request.results() or []:
        candidates = observation.topCandidates_(1)
        if candidates:
            box = observation.boundingBox()
            # Vision measures y from the bottom of the image.
            lines.append((-(box.origin.y + box.size.height), box.origin.x, candidates[0].string()))
    return "\n".join(text for _, _, text in sorted(lines))


@cache
def _rapidocr():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR()


def ocr_image_rapidocr(image_path: Path) -> str:
    results, _ = _rapidocr()(str(image_path))
    return "\n".join(row[1] for row in results or [])


def run_ocr_on_keyframes(
    keyframes: list[KeyframeItem], bundle_dir: Path, engine: str = "auto"
) -> tuple[list[KeyframeItem], str]:
    actual = detect_ocr_engine() if engine == "auto" else engine
    if actual == "none":
        return keyframes, actual
    readers = {"apple-vision": ocr_image_apple_vision, "rapidocr": ocr_image_rapidocr}
    if actual not in readers:
        raise ValueError(f"Unknown OCR engine: {actual}")

    previous = ""
    for kf in keyframes:
        kf.ocr_text = readers[actual](bundle_dir / kf.path).strip()
        normalized = unicodedata.normalize("NFKC", kf.ocr_text).casefold()
        current = "".join(normalized.split())
        kf.ocr_deduped = bool(previous and current) and (
            SequenceMatcher(None, previous, current, autojunk=False).ratio() >= 0.85
        )
        if current:
            previous = current
    return keyframes, actual
