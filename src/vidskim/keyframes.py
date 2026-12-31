"""Scene-based keyframe extraction with a uniform sampling fallback."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from .types import KeyframeItem


def compute_dhash(img: Image.Image, hash_size: int = 8) -> int:
    small = img.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
    pixels = small.load()
    value = 0
    for y in range(hash_size):
        for x in range(hash_size):
            value = (value << 1) | (pixels[x, y] > pixels[x + 1, y])
    return value


def hamming_distance(h1: int, h2: int) -> int:
    return (h1 ^ h2).bit_count()


def _ffmpeg(*args: str) -> str:
    proc = subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", *args],
        stderr=subprocess.PIPE, text=True, errors="replace",
    )
    if proc.returncode:
        raise RuntimeError(f"ffmpeg failed: {proc.stderr[-1500:]}")
    return proc.stderr


def _positions(last: float, count: int):
    for i in range(count):
        yield last * i / max(1, count - 1)


def extract_keyframes(
    video_path: Path,
    bundle_dir: Path,
    duration_sec: float,
    max_frames: int = 12,
    scene_threshold: float = 0.28,
    max_edge: int = 1024,
    gap_fill_sec: float | None = None,
    gap_step_sec: float = 4.0,
) -> list[KeyframeItem]:
    output = bundle_dir / "keyframes"
    output.mkdir(parents=True, exist_ok=True)
    for stale in output.glob("frame_*.jpg"):
        if stale.is_file():
            stale.unlink()
    if max_frames <= 0:
        return []

    frames = []
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        log = _ffmpeg(
            "-i", str(video_path), "-vf", f"select='gt(scene,{scene_threshold})',showinfo",
            "-fps_mode", "vfr", str(work / "scene_%09d.png"),
        )
        times = map(float, re.findall(r"pts_time:([0-9.]+)", log))
        candidates = list(zip(times, sorted(work.glob("scene_*.png"))))
        if len(candidates) < 2 and duration_sec > 0:
            count = min(max_frames, max(2, int(duration_sec // 5) + 1))
            candidates = []
            # Keep seeks in bounds and chronological even for sub-second clips.
            start = 0.2 if duration_sec >= 0.4 else 0.0
            end = max(start, duration_sec - 0.2)
            for i, offset in enumerate(_positions(end - start, count)):
                timestamp = start + offset
                path = work / f"sample_{i}.png"
                _ffmpeg("-ss", f"{timestamp:.6f}", "-i", str(video_path),
                        "-frames:v", "1", str(path))
                if path.is_file():
                    candidates.append((timestamp, path))

        if (
            gap_fill_sec is not None
            and gap_fill_sec > 0
            and gap_step_sec > 0
            and duration_sec > 0
        ):
            candidates.sort(key=lambda item: item[0])
            start_bound = 0.5 if duration_sec >= 1.0 else 0.0
            end_bound = max(start_bound, duration_sec - 0.5)
            points = [
                start_bound,
                *[t for t, _ in candidates if start_bound < t < end_bound],
                end_bound,
            ]
            gap_idx = 0
            for t_prev, t_next in zip(points, points[1:]):
                if t_next - t_prev <= gap_fill_sec:
                    continue
                t = t_prev + gap_step_sec
                while t <= t_next - 1.5:
                    gap_path = work / f"gap_{gap_idx:04d}.png"
                    gap_idx += 1
                    _ffmpeg(
                        "-ss",
                        f"{t:.6f}",
                        "-i",
                        str(video_path),
                        "-frames:v",
                        "1",
                        str(gap_path),
                    )
                    if gap_path.is_file():
                        candidates.append((t, gap_path))
                    t += gap_step_sec
            candidates.sort(key=lambda item: item[0])

        unique = []
        previous = None
        for timestamp, path in candidates:
            with Image.open(path) as img:
                current = compute_dhash(img)
            if previous is not None and hamming_distance(previous, current) <= 6:
                continue
            unique.append((timestamp, path))
            previous = current

        if len(unique) > max_frames:
            unique = [unique[round(i)] for i in _positions(len(unique) - 1, max_frames)]

        for idx, (timestamp, path) in enumerate(unique, 1):
            mm, ss = divmod(int(timestamp), 60)
            target = output / f"frame_{idx:03d}_{mm:02d}m{ss:02d}s.jpg"
            with Image.open(path) as img:
                img.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
                img.convert("RGB").save(target, quality=85)
            frames.append(KeyframeItem(timestamp, target.relative_to(bundle_dir).as_posix()))
    return frames
