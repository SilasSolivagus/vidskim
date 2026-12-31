import subprocess

import pytest

from vidskim.audio import probe_media
from vidskim.clip import clip_media, parse_timestamp
from vidskim.config import AppConfig


def _make_av(path, duration=6, video=True):
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-y"]
    if video:
        cmd.extend(["-f", "lavfi", "-i", f"testsrc=size=320x180:rate=10:duration={duration}"])
    cmd.extend(["-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}"])
    if video:
        cmd.extend(["-c:v", "libx264", "-g", "10", "-pix_fmt", "yuv420p", "-c:a", "aac"])
    else:
        cmd.extend(["-c:a", "aac"])
    cmd.append(str(path))
    subprocess.run(cmd, check=True)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("34.5", 34.5), ("00:34", 34.0), ("01:20.5", 80.5), ("01:02:03", 3723.0), (12, 12.0)],
)
def test_parse_timestamp_valid(raw, expected):
    assert parse_timestamp(raw) == pytest.approx(expected)


@pytest.mark.parametrize("bad", ["", "-5", "01:60", "60:00", "1:2:3:4", True, float("nan")])
def test_parse_timestamp_invalid(bad):
    with pytest.raises(ValueError):
        parse_timestamp(bad)


@pytest.mark.parametrize("exact", [False, True])
def test_clip_media_video_and_audio(tmp_path, exact):
    src = tmp_path / "sample.mp4"
    _make_av(src, duration=6, video=True)
    out = tmp_path / f"cut_{exact}.mp4"
    info = clip_media(str(src), "00:01", "00:04", out_path=out, exact=exact)
    assert info["output_path"] == str(out)
    assert info["exact"] is exact
    probed = probe_media(out)
    assert probed.has_video and probed.has_audio
    assert probed.duration_sec == pytest.approx(3.0, abs=1.2 if not exact else 0.25)


def test_clip_media_audio_only_and_cached_url(tmp_path, monkeypatch):
    audio_src = tmp_path / "voice.m4a"
    _make_av(audio_src, duration=5, video=False)
    audio_out = tmp_path / "voice_cut.m4a"
    clip_media(str(audio_src), 1, 3, out_path=audio_out, exact=True)
    probed = probe_media(audio_out)
    assert not probed.has_video and probed.has_audio
    assert probed.duration_sec == pytest.approx(2.0, abs=0.3)

    # Verify cached URL reuse without hitting network
    cache_dir = tmp_path / "cache"
    cfg = AppConfig(cache_dir, cache_dir / "models", tmp_path / "cfg.toml", [])
    video_src = tmp_path / "remote.mp4"
    _make_av(video_src, duration=5, video=True)
    calls = []

    def fake_download(url, work_dir, audio_only):
        calls.append(url)
        return video_src, {"title": "Remote Video"}

    monkeypatch.setattr("vidskim.ingest._download", fake_download)
    out1 = tmp_path / "u1.mp4"
    out2 = tmp_path / "u2.mp4"
    clip_media("Check https://example.com/watch/9 now", "00:01", "00:03", out_path=out1, config=cfg)
    clip_media("https://example.com/watch/9", "00:02", "00:04", out_path=out2, config=cfg)
    assert len(calls) == 1
    assert out1.is_file() and out2.is_file()
