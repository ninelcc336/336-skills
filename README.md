# 336 Skills

一组可在 Codex 中使用的 Agent Skills，用于生成图片、制作配音、总结和下载视频，以及在对话中整理个人项目近况。

## Skills

| Skill | 用途 | 使用条件 |
| --- | --- | --- |
| [`get-video-content`](get-video-content/SKILL.md) | 获取视频内容，交付中文视频总结、口播稿与来源证据。 | 使用公开字幕或本地素材。本地转写可配置并复用已有 Python 环境与 FunASR 模型。 |
| [`image-gen-336`](image-gen-336/README.md) | 用文字或参考图生成和编辑图片，支持批量任务和 Katuai 历史查询。 | Python 3.10+。需配置 OpenAI Images API 或兼容中转服务的 API key。 |
| [`tts-336`](tts-336/SKILL.md) | 将口播、旁白和角色台词生成 WAV。Breeze Blue 支持选角试听、字幕和词级时间戳。 | Python 3。Voice Studio 和线上服务共用 `~/.336/tts-336/.env`。 |
| [`download-video`](download-video/SKILL.md) | 下载 B 站、抖音和 X 的公开单条视频为本地 MP4。 | Python 3.10+，PATH 中已有 FFmpeg。 |
| [`who-am-i`](who-am-i/SKILL.md) | 根据你登记的项目和最近提交，为当前对话整理个人项目背景。 | Python 3.9+。查询本地仓库的提交需要 Git。 |

## 安装到 Codex

准备 Node.js 22.20.0 或更高版本（自带 `npx`）和 Git。命令中的 `-a codex` 指定安装到 Codex，`--full-depth` 让 CLI 也能找到嵌套目录里的 `image-gen-336`。

### 全部安装到当前项目

在目标项目的根目录运行，Skills 会安装到该项目的 `.agents/skills/`。

```bash
npx skills@latest add ninelcc336/336-skills --full-depth --skill '*' -a codex -y
```

### 全部安装到全局

在任意目录运行。`-g` 表示安装到当前用户目录，可在多个项目中使用。

```bash
npx skills@latest add ninelcc336/336-skills --full-depth --skill '*' -a codex -g -y
```

### 按名称安装

下面以 `image-gen-336` 为例。在项目根目录执行第一条可安装到当前项目，执行第二条可全局安装。可以把 `--skill` 后的名字换成上表中的任意 Skill，也可以用空格指定多个名字。

```bash
npx skills@latest add ninelcc336/336-skills --full-depth --skill image-gen-336 -a codex -y
npx skills@latest add ninelcc336/336-skills --full-depth --skill image-gen-336 -a codex -g -y
```

### 查看安装结果

在项目根目录执行第一条可查看该项目已安装的 Skills，第二条查看当前用户全局已安装的 Skills。

```bash
npx skills@latest list -a codex
npx skills@latest list -a codex -g
```

安装后，在对话里指定 Skill 和任务。例如「用 `image-gen-336` 生成一张 16:9 封面」「用 `tts-336` 把 `口播稿.txt` 合成为 WAV」「用 `who-am-i` 看看我登记的项目最近有哪些更新」。

## 开源许可证

本仓库采用 [MIT 许可证](LICENSE)。
