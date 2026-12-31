---
name: vidskim
description: 需要筛选一批短视频、整理本地会议录音或课程录像、查看幻灯片或教程视频，或在本地按时间点剪出精彩片段时使用，无需常驻 MCP，token 开销为 0。
---

# vidskim

在本地提取带时间戳的转写、关键帧和画面文字。先读索引，再按需查看相关部分。

## 常用命令

```sh
vidskim doctor
vidskim read "./meeting.mp4" --print
vidskim batch "./clips/"
vidskim batch "./sources.txt"
vidskim clip "./meeting.mp4" 00:34 00:45
```

- `doctor`：检查 ffmpeg 和模型环境。
- `read`：处理单个视频并打印摘要。
- `batch`：处理一个文件夹，或每行一个路径或网址的文本清单。
- `clip`：按时间范围剪出片段。加上 `--exact` 可进行帧级精确的 H.264 重编码；2 小时内初筛过的链接会直接复用缓存，无需重新下载。

## 读取规则

1. 批量任务先读 `batch_index.md`，只打开标题或转写预览匹配的 `context.md`。
2. 长视频的 `context.md` 若包含 `## Chapters`，先看章节表，只打开相关的 5 分钟分段文件 `chunks/chunk_XX_*.md`；只有需要结构化 JSON 时才回退到 `meta.json`。
3. 涉及图表、幻灯片或代码细节时，查看 `keyframes/*.jpg`，并在回答中标注 `[MM:SS]` 时间戳。
