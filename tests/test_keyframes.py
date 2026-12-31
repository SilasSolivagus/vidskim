import subprocess

import pytest
from PIL import Image

from vidskim.keyframes import compute_dhash, extract_keyframes, hamming_distance


def make_video(path, scenes):
    inputs = []
    for color, x in scenes:
        source = f"color=c={color}:s=1280x720:r=10:d=2,drawbox=x={x}:y=0:w=320:h=720:c=black:t=fill"
        inputs.extend(["-f", "lavfi", "-i", source])
    subprocess.run(
        ["ffmpeg", "-v", "error", "-nostdin", *inputs, "-filter_complex",
         f"concat=n={len(scenes)}:v=1:a=0", "-c:v", "mpeg4", str(path)],
        check=True,
    )


def test_scene_keyframes(tmp_path):
    video = tmp_path / "scenes.mp4"
    make_video(video, [("red", 0), ("yellow", 320), ("blue", 960)])
    frames = extract_keyframes(video, tmp_path, duration_sec=6)
    assert len(frames) >= 2
    times = [frame.timestamp_sec for frame in frames]
    assert times == sorted(set(times))
    assert all(0 <= t < 6 for t in times)
    assert times == pytest.approx([2, 4], abs=0.1)

    hashes = []
    for frame in frames:
        with Image.open(tmp_path / frame.path) as image:
            assert image.format == "JPEG"
            assert max(image.size) <= 1024
            hashes.append(compute_dhash(image))
    assert hamming_distance(*hashes) > 6


def test_dhash_collapses_repeated_samples(tmp_path):
    video = tmp_path / "still.mp4"
    make_video(video, [("yellow", 320)])
    # Uniform sampling of a still scene produces two identical candidates.
    frames = extract_keyframes(video, tmp_path, duration_sec=2)
    assert len(frames) == 1
    assert frames[0].timestamp_sec == pytest.approx(0.2)


def test_clear_stale_frames(tmp_path):
    output = tmp_path / "keyframes"
    output.mkdir()
    (output / "frame_001_old.jpg").touch()
    cover = output / "cover.jpg"
    cover.touch()
    extract_keyframes(tmp_path / "video.mp4", tmp_path, 2, max_frames=0)
    assert list(output.iterdir()) == [cover]


def test_gap_fill_captures_subtle_mid_gap_change(tmp_path):
    # Subtle dark change that stays below high scene threshold (0.95) across a 10s span,
    # separated by sharp cuts at 1s and 11s so scene detector leaves a 10s gap.
    video = tmp_path / "dark_slides.mp4"
    parts = [
        "color=c=white:s=640x360:r=10:d=1",
        "color=c=0x101014:s=640x360:r=10:d=4,drawbox=x=20:y=20:w=220:h=300:c=0x282830:t=fill",
        "color=c=0x101014:s=640x360:r=10:d=6,drawbox=x=380:y=20:w=220:h=300:c=0x282830:t=fill",
        "color=c=white:s=640x360:r=10:d=1",
    ]
    inputs = []
    for p in parts:
        inputs.extend(["-f", "lavfi", "-i", p])
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-nostdin", *inputs,
            "-filter_complex", "concat=n=4:v=1:a=0", "-c:v", "mpeg4", str(video),
        ],
        check=True,
    )
    without_gap = extract_keyframes(video, tmp_path / "no_gap", duration_sec=12, scene_threshold=0.35)
    with_gap = extract_keyframes(
        video, tmp_path / "with_gap", duration_sec=12, scene_threshold=0.35, gap_fill_sec=6.0, gap_step_sec=4.0
    )
    assert len(with_gap) > len(without_gap)
    assert any(4.5 <= f.timestamp_sec <= 9.5 for f in with_gap)
