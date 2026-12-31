"""Local SenseVoice (int8) and Silero VAD model cache."""

import os
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

_SENSEVOICE = "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17"
_HF_BASE = f"https://huggingface.co/csukuangfj/{_SENSEVOICE}/resolve/main"
SENSEVOICE_MODEL_URL = f"{_HF_BASE}/model.int8.onnx"
SENSEVOICE_TOKENS_URL = f"{_HF_BASE}/tokens.txt"
SILERO_VAD_URL = (
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx"
)


@dataclass(frozen=True)
class ModelPaths:
    sensevoice_model: Path
    sensevoice_tokens: Path
    silero_vad: Path


def _paths(models_dir: Path) -> ModelPaths:
    voice = models_dir / _SENSEVOICE
    return ModelPaths(
        voice / "model.int8.onnx", voice / "tokens.txt", models_dir / "silero_vad.onnx"
    )


def _size(path: Path) -> int:
    return path.stat().st_size if path.is_file() else 0


def get_model_status(models_dir: Path) -> dict[str, object]:
    paths = asdict(_paths(models_dir))
    sizes = {key: _size(path) for key, path in paths.items()}
    return {
        "ready": all(sizes.values()),
        "present": {key: size > 0 for key, size in sizes.items()},
        "paths": {key: str(path) for key, path in paths.items()},
        "total_size_mb": round(sum(sizes.values()) / (1024 * 1024), 2),
    }


def _resolve_url(url: str) -> str:
    mirror = os.environ.get("VIDSKIM_MODEL_MIRROR", "").strip().rstrip("/")
    if not mirror:
        return url
    if "huggingface.co" in url:
        return url.replace("https://huggingface.co", mirror, 1)
    return url


def _download(url: str, destination: Path) -> None:
    resolved = _resolve_url(url)
    curl_bin = shutil.which("curl")
    if curl_bin:
        proc = subprocess.run(
            [curl_bin, "-fL", "--retry", "3", "--connect-timeout", "30", "-o", str(destination), resolved],
            check=False,
        )
        if proc.returncode == 0 and _size(destination) > 0:
            return
        if destination.exists():
            destination.unlink()
    with urlopen(resolved, timeout=120) as response, destination.open("wb") as out:
        shutil.copyfileobj(response, out)
        expected = response.headers.get("Content-Length")
        if not out.tell() or (expected is not None and out.tell() != int(expected)):
            raise RuntimeError(f"Incomplete model download: {resolved}")


def ensure_models(models_dir: Path, download: bool = True) -> ModelPaths:
    paths = _paths(models_dir)
    url_map = {
        paths.sensevoice_model: SENSEVOICE_MODEL_URL,
        paths.sensevoice_tokens: SENSEVOICE_TOKENS_URL,
        paths.silero_vad: SILERO_VAD_URL,
    }
    missing = [path for path in url_map if not _size(path)]
    if not missing:
        return paths
    if not download:
        raise FileNotFoundError("Missing models: " + ", ".join(map(str, missing)))

    models_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=models_dir) as tmp:
        staging = Path(tmp)
        for path in missing:
            staged = staging / path.name
            _download(url_map[path], staged)
            path.parent.mkdir(parents=True, exist_ok=True)
            staged.replace(path)
    return paths


def clean_models(models_dir: Path) -> int:
    """Remove only managed files, preserving unrelated cache entries."""
    paths = _paths(models_dir)
    freed = 0
    for path in asdict(paths).values():
        if path.is_file():
            size = path.stat().st_size
            path.unlink()
            freed += size
    voice = paths.sensevoice_model.parent
    if voice.is_dir() and not any(voice.iterdir()):
        voice.rmdir()
    return freed
