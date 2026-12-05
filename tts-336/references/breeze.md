# Breeze Blue 配音

使用 [breeze.py](../scripts/breeze.py)。脚本可从任意工作目录运行。

## 首次设置

在 Breeze 控制台创建密钥。在 TTS 336 共用的 `~/.336/tts-336/.env` 中填写 `BREEZE_API_KEY=你的密钥`。也可设置同名环境变量，环境变量优先。[Breeze API Keys](https://breezeblue.ai/app/developer/api-keys)

口播用用户指定的音色。未指定且没有默认音色时，查找候选并提供试听，引导用户选择。用户也可以直接给出 Breeze 的 voice_id。用户确认后，用下面的命令把默认音色保存到同一份 `.env` 的 `BREEZE_DEFAULT_VOICE`。

~~~powershell
$breezeScript = "$HOME/.agents/skills/tts-336/scripts/breeze.py"
python -I -X utf8 $breezeScript voices --language zh --search "自然、沉稳的中文口播"
python -I -X utf8 $breezeScript set-default-voice "voc_..."
~~~

## 剧场和故事选角

1. 根据角色设定、目标语言和口音自主从公共音色库选角。用 voices --scope public --language zh --search "音色描述" 查询，按任务调整筛选。
2. 正式生成前交付角色、候选音色名和试听。优先提供音色库样音。样音缺失或不能体现角色的说话方式时，用代表台词和预期演绎指令生成短样。生成短样会消耗 Breeze 额度。用户觉得不贴合时，为该角色换选并再次提供试听。等用户确认音色后再生成正式台词。
3. 在作品工作目录记录已确认的角色与 voice_id。后续场次和补录沿用对应音色，每段可用不同演绎指令。合成角色台词时为每段传 --voice。

## 生成与交付

- 按稿件主语言传 --language（如 zh）。用户指定语言时优先采用，保留稿件中的外语词、品牌名和缩写。Breeze 可按语言选模型，指定模型时传 --model。
- 可用与正文同语言的 --instructions 描述情绪、节奏或重音，正文照原稿传。用户要求咳嗽、叹气等具体声音时，使用 [官方音频标签](https://docs.breezeblue.ai/guides/audio-tags) 指定位置。
- 按用户的剪辑单位交付 WAV。合成请求按模型指南控制段长，在完整句和自然停顿处拆分，用 --max-chars 调整请求上限。Breeze 同步接口默认上限 1,000 字符。中文以 500 字符为参考上限，遇到音色不稳可缩短。模型缺少段长建议时，保持短句和短段。
- 普通交付只生成 WAV。字幕用 --timing srt，词或文本片段对齐用 --timing json。场次有多个角色时逐段生成 WAV。要合并时间轴时，中间片段保存 JSON，最后 join 时选 srt 或 json。脚本用前面音频的实际帧数移动各段时间戳。生成字幕后对照正文核对专名、标点和分句。
- 核对交付文件数量和 WAV 可读性，按任务试听或检查字幕。遇到请求超时，先核对 Breeze 生成历史，再决定是否重提，避免重复扣费。补录时可只生成受影响的独立片段，再重新拼接。

~~~powershell
python -I -X utf8 $breezeScript synth "口播稿.txt" --language zh
python -I -X utf8 $breezeScript synth "角色台词.txt" --voice "voc_..." --language zh --instructions "语气带着意外，轻声读完" --timing json
python -I -X utf8 $breezeScript join "第一句.wav" "第二句.wav" --output "第一场.wav" --timing srt
~~~

模型指南与接口字段见 [文本转语音](https://docs.breezeblue.ai/guides/text-to-speech)、[音色目录](https://docs.breezeblue.ai/api-reference/voices/list-voices) 和 [时间戳](https://docs.breezeblue.ai/guides/speech-timing)。
