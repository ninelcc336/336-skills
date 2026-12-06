---
name: download-video
description: 当用户要下载、保存或获取 B 站、抖音或 X 的公开单条视频文件时使用。匿名下载为本地 MP4，返回绝对路径和来源。视频总结或转写由对应工作流负责，需要原视频时可调用本 Skill。
---

# Download Video

从任务工作区运行安装目录内的脚本。使用 Python 3.10+ 和 PATH 中已有的 FFmpeg。把分享文案里的视频 URL 单独传入。

```powershell
python "<skill-dir>/scripts/download_video.py" "<video-url>"
```

- 目录按以下顺序选择。单次指定时追加 `--output-dir "<保存目录>"`，否则读取用户配置里的 `output_dir`。配置文件不存在时保存到当前工作区的 `downloads/`。下载时会创建缺失的目录。
- MP4 命名为 `《视频标题》 - 作者（平台-视频ID）.mp4`。B 站分 P 和 X 视频序号保留在 ID 后。抖音优先使用作品标题，X 使用帖子首行。平台未返回作者时，文件名显示「未知作者」。在同一目录再次提交原链接时，旧版 `直连-平台-视频ID.mp4` 会改用新文件名并复用原视频。
- 成功时读取标准输出 JSON，把 `path` 和 `canonical_url` 交付给用户。下游任务直接使用 `path`。JSON 还包含 `title`、`author`、`platform`、`video_id`、`part`、`source_url`、实际渠道与访问方式。
- B 站支持 BV、av、`b23.tv` 和 `?p=2` 等分 P，默认第一 P。抖音支持视频长链和 `v.douyin.com` 分享短链。X 支持帖子自带的公开 MP4，默认第一段，`/video/2` 等后缀可指定序号。
- 使用脚本的匿名公开请求。失败时读取标准错误 JSON 的 `stage` 和 `reason`。遇到验证码、限流或平台限制时，按 `blocked` 或 `restricted` 停止该平台请求，保留失败原因。

## 默认下载目录

用户要求以后都保存到指定目录时，在 `~/.336/download-video/config.json` 里保存 `output_dir` 的绝对路径。首次设置时创建文件和上级目录。Windows 路径可以使用正斜杠。

```json
{"output_dir": "D:/视频下载"}
```
