import os
from pathlib import Path
import re

from image_size import validate_pixel_size, validate_resolution


CREDENTIAL_NAMES = {"OPENAI_API_KEY", "IMAGE_RELAY_API_KEY"}
OPTIONS = {
    "provider": ("official", "relay"),
    "quality": ("normal", "2k"),
    "retry_policy": ("manual", "once"),
    "dialect": ("openai-images",),
}


def config_paths(cwd, home, filename):
    current = home / ".336" / "image-gen-336" / filename
    user_file = current if current.exists() else home / ".336-image-gen" / filename
    if cwd.resolve() != home.resolve():
        yield cwd / ".336-image-gen" / filename
    yield user_file


def unquote(value):
    if len(value) >= 2 and value[0] in ("'", '"') and value[-1] == value[0]:
        return value[1:-1]
    return value


def load_credentials(cwd, home):
    credentials = {key: os.environ[key] for key in CREDENTIAL_NAMES if key in os.environ}
    for path in config_paths(cwd, home, ".env"):
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            key, separator, value = re.sub(r"^export\s+", "", line).partition("=")
            if not separator or not key.strip():
                continue
            key = key.strip()
            if key not in CREDENTIAL_NAMES:
                raise ValueError(f"Unsupported key in .env: {key}. Put non-sensitive settings in EXTEND.md.")
            credentials.setdefault(key, unquote(value.strip()))
    return {key: value.strip() for key, value in credentials.items()}


def validate_choice(value, option):
    choices = OPTIONS[option]
    if value not in choices:
        raise ValueError(f"Invalid {option}: {value}. Expected {' or '.join(choices)}.")
    return value


def load_config(cwd, home):
    for path in config_paths(cwd, home, "EXTEND.md"):
        if path.exists():
            break
    else:
        return {}
    content = path.read_text(encoding="utf-8-sig")
    front_matter = re.match(r"^---[ \t]*\n(.*?)^---[ \t]*(?:\n|$)", content, re.MULTILINE | re.DOTALL)
    if not front_matter:
        raise ValueError(f"Invalid EXTEND.md: {path} must contain YAML front matter.")

    config = {}
    section = None
    for line in front_matter[1].splitlines():
        trimmed = line.strip()
        if not trimmed or trimmed.startswith("#"):
            continue
        key, separator, raw_value = trimmed.partition(":")
        if not separator:
            continue
        key = key.strip()
        if key.upper() in CREDENTIAL_NAMES:
            raise ValueError(f"{key.upper()} cannot be stored in EXTEND.md.")
        raw_value = unquote(raw_value.strip())
        value = None if raw_value in ("", "null") else raw_value
        indent = len(line) - len(line.lstrip())
        if indent == 0:
            section = None
            if key in ("default_model", "relay"):
                section = key
                config[section] = {}
            elif key == "version":
                if value is not None and (not value.isascii() or not value.isdecimal() or int(value) < 1):
                    raise ValueError(f"Invalid EXTEND.md version: {value}")
            elif key in ("default_provider", "default_quality", "default_retry_policy"):
                config[key] = validate_choice(value, key.removeprefix("default_")) if value is not None else None
            elif key == "default_resolution":
                config[key] = validate_resolution(value) if value is not None else None
            elif key == "default_size":
                config[key] = validate_pixel_size(value) if value is not None else None
            elif key == "default_aspect_ratio":
                config[key] = value
        elif indent >= 2 and section == "default_model" and key in ("official", "relay"):
            config[section][key] = value
        elif indent >= 2 and section == "relay" and key in ("base_url", "dialect"):
            config[section][key] = validate_choice(value, "dialect") if key == "dialect" and value is not None else value
    return config
