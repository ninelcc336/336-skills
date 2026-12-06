# 依赖管理

## 支持平台

支持 Windows 和 macOS。Linux 作为 Python 运行时和 `ffmpeg` 命令的尽力支持平台。

引导 Python 必须为 3.10 或更高版本。本 skill 不会自动安装 Python。

## 运行时位置

同一用户共用一套依赖。建议运行目录如下：

```text
~/.336/get-video-content/runtime/
├── venv/          # 隔离的 Python 环境
├── models/        # 用户准备的 FunASR 模型
├── cache/         # 临时下载和处理文件
├── config/        # skill 管理的配置
└── manifest.json  # 运行时清单
```

目录配置在 `~/.336/get-video-content/.env`。从 `video-content-digest` 迁移时，新配置文件尚未创建便沿用 `~/.336/video-content/.env` 中的目录设置。以 UTF-8 保存，支持正斜杠、Windows 反斜杠和含空格的路径。文件示例：

```dotenv
VIDEO_SUMMARY_RADAR_RUNTIME_DIR=~/.336/get-video-content/runtime
VIDEO_SUMMARY_RADAR_OUTPUT_DIR=~/.336/get-video-content/outputs
```

`python <skill-path>/scripts/storage_config.py` 显示实际生效的目录。加 `--runtime-dir "<路径>"` 或 `--output-dir "<路径>"` 保存对应设置，传 `default` 采用建议目录。读取顺序为单次 `--output-root` 或已指定的处理资料路径、同名进程环境变量、用户的 `.env`。没有配置时，目录检查仍可显示建议路径。

已有 `<workspace>/.video-summary-radar/runtime/` 时，将共用依赖目录指向它，即可继续使用原位置的虚拟环境与模型。已有产物目录可以设为默认产物目录，也可以通过 `--output-root` 单独访问。修改设置只更新路径引用。

## 安装行为

`check_env.py` 默认只读。skill 必须先说明缺少的依赖、用途、安装目标和将执行的命令；只有用户明确确认后，才可运行：

```powershell
python scripts/check_env.py --mode chinese --install
```

唯一依赖集合为：

- `yt-dlp`
- `funasr`
- `torch`
- `torchaudio`

安装命令在已配置的依赖目录下创建 `venv/`，并向该虚拟环境安装 Python 包。

`ffmpeg` 是系统依赖，永远不自动安装：

- Windows：`winget install Gyan.FFmpeg`
- macOS：`brew install ffmpeg`

如果缺少 Homebrew，应提示用户先自行安装，不要从 skill 中执行 Homebrew 安装脚本。

## 模型

FunASR 模型文件永远不自动下载。中文转录默认使用：

```text
<依赖目录>/models/SenseVoiceSmall
```

可选模型为：

```text
<依赖目录>/models/FSMN-VAD
<依赖目录>/models/PUNC
```

ASR 模型是必需项；VAD 和标点模型由后端按实际存在情况使用。

## 删除和卸载

当用户要求卸载或删除本 skill 管理的运行时：

- 先报告当前依赖目录下的准确路径。
- 不自动删除虚拟环境、模型、缓存、配置或项目文件。
- 用户确认后，只提供手动删除依赖目录中的 `venv/`、`cache/`、`config/` 和 `manifest.json` 的命令。
- 除非用户另行要求，否则保留模型、用户级 `.env` 和所有视频产物。
- 不删除 `ffmpeg`，只在用户询问时展示系统包管理器命令。

本 skill 没有自动删除脚本。
