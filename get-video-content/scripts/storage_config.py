#!/usr/bin/env python3
"""查看或修改 get-video-content 的用户级目录配置。"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


RUNTIME_DIR = "VIDEO_SUMMARY_RADAR_RUNTIME_DIR"
OUTPUT_DIR = "VIDEO_SUMMARY_RADAR_OUTPUT_DIR"
DIRECTORIES = {RUNTIME_DIR: "runtime", OUTPUT_DIR: "outputs"}


def config_file() -> Path:
    """返回当前用户的路径配置文件。"""
    return Path.home() / ".336" / "get-video-content" / ".env"


def config_lines() -> list[str]:
    """读取新配置，首次迁移时兼容旧 Skill 的目录设置。"""
    target = config_file()
    if not target.is_file():
        target = target.parent.with_name("video-content") / target.name
    try:
        return target.read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        return []


def configured_directory(variable: str) -> Path | None:
    """优先读取进程环境，再读取配置文件中的指定路径。"""
    if value := os.environ.get(variable):
        return Path(value).expanduser().resolve()

    value = ""
    for line in config_lines():
        key, separator, entry = line.partition("=")
        if separator and key.strip() == variable:
            value = entry.strip()
    if len(value) >= 2 and value[0] in {"'", '"'} and value.endswith(value[0]):
        value = value[1:-1]
    if not value:
        return None
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise ValueError(f"{config_file()} 中的 {variable} 必须使用绝对路径或以 ~/ 开头")
    return path.resolve()


def directory_path(variable: str, *, require_config: bool = False) -> Path:
    """返回已配置路径，或给出首次设置时的建议路径。"""
    configured = configured_directory(variable)
    if configured is not None:
        return configured
    suggested = config_file().parent / DIRECTORIES[variable]
    if require_config:
        option = "--runtime-dir" if variable == RUNTIME_DIR else "--output-dir"
        raise ValueError(f"尚未设置 {variable}。建议目录：{suggested}。"
                         f"请运行 storage_config.py {option} default，或指定其他路径。")
    return suggested


def output_root(override: Path | None = None, *, require_config: bool = True) -> Path:
    """单次指定的产物路径优先，其次使用用户的默认产物路径。"""
    if override is not None:
        return override.expanduser().resolve()
    return directory_path(OUTPUT_DIR, require_config=require_config)


def main() -> int:
    """只读查看配置，或保存明确指定的一个或两个目录。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-dir", help="共用依赖目录，default 采用建议路径")
    parser.add_argument("--output-dir", help="默认产物目录，default 采用建议路径")
    args = parser.parse_args()
    updates = {}
    for variable, value in ((RUNTIME_DIR, args.runtime_dir), (OUTPUT_DIR, args.output_dir)):
        if value is None:
            continue
        if not value.strip() or "\n" in value or "\r" in value:
            parser.error("目录必须是非空的单行路径")
        path = config_file().parent / DIRECTORIES[variable] if value == "default" else Path(value)
        updates[variable] = path.expanduser().resolve()

    target = config_file()
    if updates:
        lines = [line for line in config_lines() if line.partition("=")[0].strip() not in updates]
        lines.extend(f'{key}="{path.as_posix()}"' for key, path in updates.items())
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("\n".join(lines) + "\n", encoding="utf-8")

    report = {"config_file": str(target)}
    for variable, name in DIRECTORIES.items():
        configured = configured_directory(variable)
        report[name] = {
            "path": str(configured or target.parent / name),
            "configured": configured is not None,
            "source": "environment" if os.environ.get(variable) else ".env" if configured else "suggested",
        }
        if variable in updates:
            report[name]["saved_path"] = str(updates[variable])
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())
