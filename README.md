# 336 Skills

一组可在 Codex 中使用的 Agent Skills，用于生成图片、制作配音、下载公开视频，以及在对话中整理个人项目近况。

## Skills

| Skill | 用途 | 使用条件 |
| --- | --- | --- |
| [`get-video-content`](get-video-content/SKILL.md) | 获取视频内容，交付中文视频总结、口播稿与来源证据。 | 使用公开字幕或本地素材。本地转写可配置并复用已有 Python 环境与 FunASR 模型。 |
| [`image-gen-336`](image-gen-336/README.md) | 用文字或参考图生成和编辑图片，支持批量任务和 Katuai 历史查询。 | Python 3.10+。需配置 OpenAI Images API 或兼容中转服务的 API key。 |
| [`tts-336`](tts-336/SKILL.md) | 将口播、旁白和角色台词生成 WAV。Breeze Blue 支持选角试听、字幕和词级时间戳。 | Python 3。Voice Studio 和线上服务共用 `~/.336/tts-336/.env`。 |
| [`download-video`](download-video/SKILL.md) | 下载 B 站、抖音和 X 的公开单条视频为本地 MP4。 | Python 3.10+，PATH 中已有 FFmpeg。 |
| [`who-am-i`](who-am-i/SKILL.md) | 根据你登记的项目和最近提交，为当前对话整理个人项目背景。 | Python 3.9+。查询本地仓库的提交需要 Git。 |

## 安装到 Codex

先安装带 `npx` 的 Node.js。按需运行下面的命令。`-g` 表示全局安装，去掉它可安装到当前项目。

```bash
npx skills add ninelcc336/336-skills -g -a codex -s get-video-content
npx skills add https://github.com/ninelcc336/336-skills/tree/main/image-gen-336/skills/image-gen-336 -g -a codex -s image-gen-336
npx skills add ninelcc336/336-skills -g -a codex -s tts-336
npx skills add ninelcc336/336-skills -g -a codex -s download-video
npx skills add ninelcc336/336-skills -g -a codex -s who-am-i
```

安装后，在对话里指定 Skill 和任务。例如「用 `image-gen-336` 生成一张 16:9 封面」「用 `tts-336` 把 `口播稿.txt` 合成为 WAV」「用 `who-am-i` 看看我登记的项目最近有哪些更新」。

## 开源许可证

本仓库采用 [MIT 许可证](LICENSE)。
