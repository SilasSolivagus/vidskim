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
