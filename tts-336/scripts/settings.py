"""Read the shared TTS 336 dotenv configuration."""

from pathlib import Path


ENV_FILE = Path.home() / '.336' / 'tts-336' / '.env'
ENV_TEMPLATE = Path(__file__).resolve().parents[1] / '.env.example'


def read_settings():
    settings = {}
    paths = [ENV_TEMPLATE]
    if ENV_FILE.exists():
        paths.append(ENV_FILE)
    for path in paths:
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            key, separator, value = line.partition('=')
            if not separator:
                raise ValueError(f'{path} 应使用 KEY=VALUE 格式')
            value = value.strip()
            if len(value) >= 2 and value[0] in ('"', "'") and value[-1] == value[0]:
                value = value[1:-1]
            settings[key.strip()] = value
    return settings
