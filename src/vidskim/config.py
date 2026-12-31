"""Load vidskim settings and select domain-specific fetchers."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit


@dataclass
class FetcherRule:
    domains: list[str]
    command: str
    media_glob: str = "*.mp4"


@dataclass
class AppConfig:
    cache_dir: Path
    models_dir: Path
    config_path: Path
    fetchers: list[FetcherRule]
    default_max_frames: int = 12
    default_ocr: bool = True
    num_threads: int = 4
    download_ttl_sec: int = 7200
    download_max_bytes: int = 1_073_741_824


def load_config(config_path: Path | None = None) -> AppConfig:
    path = (config_path or Path("~/.config/vidskim/config.toml")).expanduser()
    settings = {}
    if path.is_file():
        with path.open("rb") as stream:
            settings = tomllib.load(stream)

    cache = os.getenv("VIDSKIM_CACHE_DIR") or settings.get("cache_dir", "~/.cache/vidskim")
    cache_dir = Path(cache).expanduser()
    models = os.getenv("VIDSKIM_MODELS_DIR") or settings.get("models_dir", cache_dir / "models")
    return AppConfig(
        cache_dir=cache_dir,
        models_dir=Path(models).expanduser(),
        config_path=path,
        fetchers=[FetcherRule(**rule) for rule in settings.get("fetchers", [])],
        default_max_frames=settings.get("default_max_frames", 12),
        default_ocr=settings.get("default_ocr", True),
        num_threads=settings.get("num_threads", 4),
        download_ttl_sec=settings.get("download_ttl_sec", 7200),
        download_max_bytes=settings.get("download_max_bytes", 1_073_741_824),
    )


def match_fetcher(url: str, config: AppConfig) -> FetcherRule | None:
    host = (urlsplit(url).hostname or "").rstrip(".")
    for rule in config.fetchers:
        for domain in rule.domains:
            domain = domain.strip().lower().removeprefix("*.").strip(".")
            if domain and (host == domain or host.endswith("." + domain)):
                return rule
    return None
