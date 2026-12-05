"""Browse Breeze voices and generate editable WAV narration."""

import argparse
import base64
import io
import json
import os
from pathlib import Path
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
import wave


# python -I 不会将脚本目录加入模块搜索路径。
sys.path.insert(0, str(Path(__file__).resolve().parent))
from settings import ENV_FILE, ENV_TEMPLATE, read_settings


API_URL = 'https://api.breeze.blue'
SENTENCE_END = re.compile(r'[。！？!?；;…]+[」』”’）】"]*|\.(?=\s|$)|\n+')
PHRASE_END = re.compile(r'[，、：,:]|\s+')


def api_request(path, *, query=None, body=None):
    key = os.environ.get('BREEZE_API_KEY', '').strip()
    if not key:
        key = read_settings().get('BREEZE_API_KEY', '').strip()
    if not key:
        raise ValueError(f'请在 {ENV_FILE} 中填写 BREEZE_API_KEY=你的密钥，或设置同名环境变量')
    url = API_URL + path
    if query:
        url += '?' + urlencode(query)
    headers = {'xi-api-key': key}
    data = None
    if body is not None:
        headers['Content-Type'] = 'application/json'
        data = json.dumps(body, ensure_ascii=False).encode('utf-8')
    with urlopen(Request(url, data=data, headers=headers), timeout=300) as response:
        return response.read()


def split_text(text, limit):
    """Keep the original text and prefer boundaries near the end of a chunk."""
    while text:
        if len(text) <= limit:
            yield text
            return
        window = text[:limit]
        if text[limit].isalnum() and window[-1] == '.':
            window = window[:-1]
        ends = [match.end() for match in SENTENCE_END.finditer(window)]
        if not ends or ends[-1] < limit // 2:
            ends += [match.end() for match in PHRASE_END.finditer(window)]
        cut = max(ends, default=limit)
        yield text[:cut]
        text = text[cut:]


def timing_path(output, timing):
    suffix = '.timestamps.json' if timing == 'json' else '.srt'
    return output.with_suffix(suffix)


def check_output(output, timing):
    if output.suffix.lower() != '.wav':
        raise ValueError('输出文件必须使用 .wav 扩展名')
    targets = [output]
    if timing:
        targets.append(timing_path(output, timing))
    for target in targets:
        if target.exists():
            raise FileExistsError(f'输出已存在，请指定新路径：{target}')


def join_audio(parts):
    """Combine PCM WAVs and shift word times by the actual preceding frames."""
    pcm = bytearray()
    words = []
    index_offset = 0
    params = None
    frames = 0
    for audio, timestamps in parts:
        with wave.open(io.BytesIO(audio), 'rb') as source:
            current = (source.getnchannels(), source.getsampwidth(), source.getframerate())
            chunk_frames = source.getnframes()
            data = source.readframes(chunk_frames)
        if not chunk_frames or len(data) != chunk_frames * current[0] * current[1]:
            raise ValueError('收到空白或截断的 WAV')
        if params is None:
            params = current
        if current != params:
            raise ValueError('待拼接的 WAV 必须有相同的声道数、位深和采样率')
        offset = frames / current[2]
        for word in timestamps:
            words.append({
                **word,
                'index': word['index'] + index_offset,
                'start': round(word['start'] + offset, 6),
                'end': round(word['end'] + offset, 6),
            })
        if timestamps:
            index_offset += max(word['index'] for word in timestamps) + 1
        pcm.extend(data)
        frames += chunk_frames
    result = io.BytesIO()
    with wave.open(result, 'wb') as output:
        channels, sample_width, rate = params
        output.setnchannels(channels)
        output.setsampwidth(sample_width)
        output.setframerate(rate)
        output.writeframes(pcm)
    return result.getvalue(), words


def srt_time(seconds):
    minutes, milliseconds = divmod(round(seconds * 1000), 60000)
    hours, minutes = divmod(minutes, 60)
    seconds, milliseconds = divmod(milliseconds, 1000)
    return f'{hours:02}:{minutes:02}:{seconds:02},{milliseconds:03}'


def make_srt(words):
    cues = []
    caption = ''
    for word in words:
        token = word['word']
        if not token.strip():
            continue
        if caption and word['index'] != previous_index and (
            len(caption) + len(token) > 42
            or word['end'] - start > 5
            or word['start'] - end >= 0.6
            or caption.rstrip().endswith(('。', '！', '？', '!', '?', '.'))
        ):
            cues.append((start, end, caption.strip()))
            caption = ''
        if not caption:
            start = word['start']
        elif (word['index'] != previous_index and re.search(r'[A-Za-z0-9,.!?]$', caption)
              and re.match(r'[A-Za-z0-9]', token)):
            caption += ' '
        caption += token
        end = word['end']
        previous_index = word['index']
    if caption:
        cues.append((start, end, caption.strip()))
    return '\n'.join(
        f'{index}\n{srt_time(start)} --> {srt_time(max(end, start + 0.001))}\n{text}\n'
        for index, (start, end, text) in enumerate(cues, 1)
    )


def save_audio(output, parts, timing):
    audio, words = join_audio(parts)
    if timing and not words:
        raise ValueError('Breeze 没有返回可用的时间戳')
    if timing == 'srt':
        contents = make_srt(words)
        if not contents:
            raise ValueError('Breeze 没有返回可用的字幕文本')
    elif timing == 'json':
        contents = json.dumps({'word_timestamps': words}, ensure_ascii=False, indent=2)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('xb') as file:
        file.write(audio)
    print(output)
    if timing:
        sidecar = timing_path(output, timing)
        with sidecar.open('x', encoding='utf-8') as file:
            file.write(contents)
        print(sidecar)


def synthesize(args):
    voice = args.voice or read_settings().get('BREEZE_DEFAULT_VOICE', '').strip()
    if not voice:
        raise ValueError('请用 --voice 指定音色，或先运行 set-default-voice')
    if not 1 <= args.max_chars <= 2000:
        raise ValueError('--max-chars 需要在 1–2000 之间，默认 500')
    if args.speed is not None and not 0.5 <= args.speed <= 2.0:
        raise ValueError('--speed 需要在 0.5–2.0 之间')
    text = args.script.read_text(encoding='utf-8-sig').strip()
    if not text:
        raise ValueError('稿件正文为空')
    output = (args.output or args.script.with_suffix('.wav')).resolve()
    check_output(output, args.timing)

    path = '/v1/text-to-speech/' + quote(voice, safe='')
    if args.timing:
        path += '/with-timestamps'
    body = {}
    for field in ('model_id', 'language_code', 'instructions'):
        value = getattr(args, field)
        if value:
            body[field] = value
    if args.speed is not None:
        body['voice_settings'] = {'speed': args.speed}
    parts = []
    for chunk in split_text(text, args.max_chars):
        if not chunk.strip():
            continue
        body['text'] = chunk
        response = api_request(path, query={'output_format': 'wav_24000'}, body=body)
        if args.timing:
            timed = json.loads(response)
            if not timed['word_timestamps']:
                raise ValueError('Breeze 有一段音频缺少时间戳')
            parts.append((base64.b64decode(timed['audio_base64'], validate=True),
                          timed['word_timestamps']))
        else:
            parts.append((response, []))
    save_audio(output, parts, args.timing)


def main():
    parser = argparse.ArgumentParser(description='查找 Breeze Blue 音色并生成 WAV')
    commands = parser.add_subparsers(dest='command', required=True)
    voices = commands.add_parser('voices', help='查询可用音色和试听链接')
    voices.add_argument('--search')
    voices.add_argument('--language', dest='language_code')
    voices.add_argument('--scope', choices=('public', 'personal', 'all'), default='all')
    voices.add_argument('--page', type=int, default=1)

    default = commands.add_parser('set-default-voice', help='保存口播默认音色')
    default.add_argument('voice')

    synth = commands.add_parser('synth', help='将一个交付单位的 UTF-8 稿件生成 WAV')
    synth.add_argument('script', type=Path)
    synth.add_argument('--output', type=Path)
    synth.add_argument('--voice')
    synth.add_argument('--language', dest='language_code')
    synth.add_argument('--model', dest='model_id')
    synth.add_argument('--instructions')
    synth.add_argument('--speed', type=float)
    synth.add_argument('--max-chars', type=int, default=500)
    synth.add_argument('--timing', choices=('json', 'srt'))

    join = commands.add_parser('join', help='依次拼接 WAV，可合并词级时间戳')
    join.add_argument('inputs', type=Path, nargs='+')
    join.add_argument('--output', type=Path, required=True)
    join.add_argument('--timing', choices=('json', 'srt'))
    args = parser.parse_args()

    if args.command == 'voices':
        scope = 'default' if args.scope == 'public' else args.scope
        query = {'voice_type': scope, 'page': args.page, 'page_size': 15}
        if args.search:
            query['search'] = args.search
        elif scope == 'default':
            query['sort'] = 'trend'
        if args.language_code:
            query['language_code'] = args.language_code
        result = json.loads(api_request('/v1/voices', query=query))
        fields = ('voice_id', 'name', 'language_code', 'accent', 'description', 'preview_url')
        print(json.dumps({
            'voices': [{field: voice.get(field) for field in fields} for voice in result['voices']],
            'has_more': result['has_more'],
        }, ensure_ascii=False, indent=2))
    elif args.command == 'set-default-voice':
        voice = args.voice.strip()
        if not voice or any(character.isspace() for character in voice):
            raise ValueError('请提供有效的 Breeze voice_id')
        api_request('/v1/voices/' + quote(voice, safe=''))
        source = ENV_FILE if ENV_FILE.exists() else ENV_TEMPLATE
        config = source.read_text(encoding='utf-8-sig')
        assignment = f'BREEZE_DEFAULT_VOICE={voice}'
        pattern = r'(?m)^[ \t]*BREEZE_DEFAULT_VOICE[ \t]*=.*$'
        config, replaced = re.subn(pattern, lambda match: assignment, config)
        if not replaced:
            config = config.rstrip('\n') + '\n' + assignment + '\n'
        ENV_FILE.parent.mkdir(parents=True, exist_ok=True)
        ENV_FILE.write_text(config, encoding='utf-8')
        print(ENV_FILE)
    elif args.command == 'synth':
        synthesize(args)
    else:
        output = args.output.resolve()
        check_output(output, args.timing)
        parts = []
        for source in args.inputs:
            words = []
            if args.timing:
                sidecar = timing_path(source, 'json')
                words = json.loads(sidecar.read_text(encoding='utf-8-sig'))['word_timestamps']
            parts.append((source.read_bytes(), words))
        save_audio(output, parts, args.timing)


if __name__ == '__main__':
    try:
        main()
    except HTTPError as error:
        detail = error.read(2048).decode('utf-8', errors='replace').strip()
        sys.exit(f'Breeze 返回 HTTP {error.code}：{detail}')
    except URLError as error:
        sys.exit(f'无法连接 Breeze：{error.reason}')
    except (OSError, EOFError, KeyError, ValueError, wave.Error) as error:
        sys.exit(f'Breeze 操作失败：{error}')
