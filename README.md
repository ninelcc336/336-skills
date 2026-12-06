# 336 Skills

336 Skills 可安装到支持 Agent Skills 的 Agent，用于生成图片、制作配音、总结和下载视频，以及整理个人项目近况。

## Skills

| Skill | 用途 | 使用条件 |
| --- | --- | --- |
| [`get-video-content`](get-video-content/SKILL.md) | 获取视频内容，交付中文视频总结、口播稿与来源证据。 | 使用公开字幕或本地素材。本地转写可配置并复用已有 Python 环境与 FunASR 模型。 |
| [`image-gen-336`](image-gen-336/README.md) | 用文字或参考图生成和编辑图片，支持批量任务和 Katuai 历史查询。 | Python 3.10+。需配置 OpenAI Images API 或兼容中转服务的 API key。 |
| [`tts-336`](tts-336/SKILL.md) | 将口播、旁白和角色台词生成 WAV。Breeze Blue 支持选角试听、字幕和词级时间戳。 | Python 3。Voice Studio 和线上服务共用 `~/.336/tts-336/.env`。 |
| [`download-video`](download-video/SKILL.md) | 下载 B 站、抖音和 X 的公开单条视频为本地 MP4。 | Python 3.10+，PATH 中已有 FFmpeg。 |
| [`who-am-i`](who-am-i/SKILL.md) | 根据你登记的项目和最近提交，为当前对话整理个人项目背景。 | Python 3.9+。查询本地仓库的提交需要 Git。 |

## 安装到 Agent

需要 Node.js 22.20.0 或更高版本（自带 `npx`）和 Git。运行命令后按提示选择目标 Agent。项目级安装请在目标项目根目录运行。

```bash
# 全局安装，按提示选择 Skill
npx skills@latest add ninelcc336/336-skills --full-depth -g

# 安装全部 Skill
npx skills@latest add ninelcc336/336-skills --full-depth --skill '*'

# 按名称安装
npx skills@latest add ninelcc336/336-skills --full-depth --skill image-gen-336

# 安装到当前项目，按提示选择 Skill
npx skills@latest add ninelcc336/336-skills --full-depth
```

全部安装和按名称安装默认写入当前项目，加 `-g` 可改为全局安装。

## 开源许可证

本仓库采用 [MIT 许可证](LICENSE)。
