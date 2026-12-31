---
name: vidskim
description: Use when triaging folders of short videos, summarizing local meetings or lectures, reading slide or tutorial videos, or clipping timestamped highlights locally with zero always-on MCP token overhead.
---

# vidskim

Extract timestamped transcripts, keyframes, and on-screen text locally. Skim the index first, then open only the parts you need.

## Commands

```sh
vidskim doctor
vidskim read "./meeting.mp4" --print
vidskim batch "./clips/"
vidskim batch "./sources.txt"
vidskim clip "./meeting.mp4" 00:34 00:45
```

- `doctor`: check ffmpeg and model setup.
- `read`: process one video and print the summary.
- `batch`: process a folder or a text file with one path or URL per line.
- `clip`: extract a time range. Add `--exact` for frame-accurate H.264 re-encode. Cached URLs skimmed within the last 2 hours are reused instantly.

## Reading rules

1. For batches, read `batch_index.md` first and open only matching `context.md` files.
2. For long recordings where `context.md` contains `## Chapters`, scan the chapter table and open only the relevant 5-minute `chunks/chunk_XX_*.md` files. Fall back to `meta.json` only when structured JSON is needed.
3. Inspect `keyframes/*.jpg` when charts, slides, or code details matter, and cite `[MM:SS]` timestamps in answers.
