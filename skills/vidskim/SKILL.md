---
name: vidskim
description: 批量筛选短视频、整理本地会议录音或课程录像时，用 vidskim 提取带时间戳的转写、关键帧和画面文字。
---

# 用 vidskim 初筛音视频

需要从大量视频中找主题、观点或时间点时，先在本地提取文本。
与把整批视频交给多模态 API 相比，只读索引和相关片段可节省大量输入 token。
按需调用 CLI，无需常驻 MCP 服务，常驻 MCP token 开销为 0。

## 运行

按任务选择命令，把示例路径换成实际输入。首次使用或运行失败时先检查环境。

```sh
vidskim doctor
vidskim read "./会议.mp4" --print
vidskim read "./课程.m4a" --max-chars 4000 --print
vidskim batch "./短视频/"
vidskim batch "./链接.txt"
```

清单每行放一个路径、网址或含网址的分享文本。空行和以 # 开头的行会被忽略。

## 读取结果

1. 批量任务先读 `batch_index.md`，按标题和转写预览筛选，再打开相关的 `context.md`。
2. 回答时标明来源和时间点。遇到 `[truncated]`，从同目录的 `meta.json` 获取完整转写。
3. 需要确认图表或字幕时，按相对路径查看关键帧。涉及连续动作或精确时序时，回看原片对应区间。
