import json

import pytest

from vidskim.formatters import (
    format_ts,
    render_context_markdown,
    write_batch_index,
    write_bundle_outputs,
)
from vidskim.types import KeyframeItem, MediaInfo, SkimResult, TranscriptSegment


@pytest.mark.parametrize(("seconds", "expected"), [
    (-1, "00:00"), (0, "00:00"), (59.9, "00:59"), (60, "01:00"), (3661, "1:01:01"),
])
def test_format_ts(seconds, expected):
    assert format_ts(seconds) == expected


@pytest.fixture
def result():
    return SkimResult(
        "abc", "talk.mp4", "file", "Talk | 课程", MediaInfo(75, 1280, 720),
        segments=[TranscriptSegment(1, 62, "First\n  topic | details")],
        keyframes=[
            KeyframeItem(2, "keyframes/a.jpg", "Slide 1"),
            KeyframeItem(4, "keyframes/b.jpg", "SLIDE 1", ocr_deduped=True),
        ],
        ocr_engine="rapidocr",
    )


def test_context_markdown(result):
    md = render_context_markdown(result)
    assert md.startswith("# Talk | 课程\n")
    assert "Duration: 01:15 | Resolution: 1280x720" in md
    assert "[00:01 - 01:02] First topic | details" in md
    assert "[00:02] `keyframes/a.jpg` — Slide 1" in md
    assert "[00:04] `keyframes/b.jpg`" in md
    assert "SLIDE 1" not in md


@pytest.mark.parametrize(("limit", "marker"), [(100, "\n\n[truncated]\n"), (11, "[truncated]"), (1, "…")])
def test_context_budget(result, limit, marker):
    md = render_context_markdown(result, max_chars=limit)
    assert len(md) <= limit
    assert md.endswith(marker)


def test_write_bundle_outputs(tmp_path, result):
    bundle = tmp_path / "talk"
    saved = write_bundle_outputs(result, bundle, max_chars=100)
    assert saved.bundle_dir == str(bundle)
    assert saved.context_md_path == str(bundle / "context.md")
    assert saved.meta_json_path == str(bundle / "meta.json")
    assert (bundle / "context.md").read_text(encoding="utf-8") == render_context_markdown(result, 100)
    assert json.loads((bundle / "meta.json").read_text(encoding="utf-8")) == result.to_dict()


def test_write_batch_index(tmp_path, result):
    write_bundle_outputs(result, tmp_path / "talk one")
    second = SkimResult("def", "demo.mp4", "file", "Demo", MediaInfo(10))
    second.bundle_dir = str(tmp_path / "demo")
    index = write_batch_index([result, second], tmp_path / "report")
    assert index == tmp_path / "report" / "batch_index.md"
    rows = index.read_text(encoding="utf-8").splitlines()
    assert rows[-2] == (
        r"| 1 | Talk \| 课程 | 01:15 | 2 | First topic \| details | "
        "[context.md](../talk%20one/context.md) |"
    )
    assert rows[-1] == "| 2 | Demo | 00:10 | 0 |  | [context.md](../demo/context.md) |"
