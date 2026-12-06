#!/usr/bin/env python3
"""调用已安装的 download-video，并保留蒸馏的媒体目录和旧命令参数。"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from prepare_output import prepare_output
from storage_config import output_root


DEFAULT_DOWNLOADER = Path.home() / ".agents/skills/download-video/scripts/download_video.py"


def main() -> int:
    """将下载器的结果交给蒸馏目录，或原样写入批量作业指定的目录。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="B 站、抖音或 X 单视频 URL")
    destination = parser.add_mutually_exclusive_group()
    destination.add_argument("--output-root", type=Path, help="覆盖本次任务的产物根目录")
    destination.add_argument("--materials", type=Path, help="写入已指定的处理资料目录（例如批量作业）")
    parser.add_argument("--downloader", type=Path, default=DEFAULT_DOWNLOADER, help="download-video 脚本的路径")
    args = parser.parse_args()

    downloader = args.downloader.expanduser().resolve()
    if not downloader.is_file():
        print(json.dumps({
            "status": "failed", "stage": "environment",
            "reason": f"未找到 download-video 下载脚本：{downloader}。请安装该 Skill 或用 --downloader 指定路径。",
        }, ensure_ascii=False), file=sys.stderr)
        return 1

    command = [sys.executable, str(downloader), args.url, "--output-dir"]
    try:
        if args.materials is not None:
            return subprocess.run([*command, str(args.materials)], check=False).returncode

        root = output_root(args.output_root)
        root.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".download-video-", dir=root.parent) as scratch:
            completed = subprocess.run([*command, scratch], stdout=subprocess.PIPE, check=False)
            if completed.returncode:
                return completed.returncode
            result = json.loads(completed.stdout)
            directory = prepare_output(root, result["title"], result["platform"], result["video_id"],
                                       result["canonical_url"], result["part"])
            downloaded = Path(result["path"])
            path = directory / "处理资料" / downloaded.name
            result["reused"] = path.is_file() and path.stat().st_size > 0
            if not result["reused"]:
                downloaded.replace(path)
            result["path"] = str(path)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"status": "failed", "stage": "output", "reason": str(exc)}, ensure_ascii=False),
              file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    raise SystemExit(main())
