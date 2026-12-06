"""覆盖蒸馏与独立下载器之间的命令行交接。"""

import json
import subprocess
import sys
from pathlib import Path

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "download_video.py"
URL = "https://www.bilibili.com/video/BV1wD4y1o7AS?p=2"


@pytest.fixture
def downloader(tmp_path):
    """用本地脚本模拟独立 Skill 的 CLI 与 JSON 契约。"""
    script = tmp_path / ".agents/skills/download-video/scripts/download_video.py"
    script.parent.mkdir(parents=True)
    script.write_text(
        '''
import argparse
import json
import sys
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("url")
parser.add_argument("--output-dir", type=Path, required=True)
args = parser.parse_args()

if args.url.endswith("blocked"):
    print(json.dumps({"status": "blocked", "stage": "playback", "reason": "HTTP 429"}), file=sys.stderr)
    sys.exit(1)

path = args.output_dir.resolve() / "sample-p2.mp4"
path.parent.mkdir(parents=True, exist_ok=True)
if not path.exists():
    path.write_bytes(b"fixture media")
print(json.dumps({
    "status": "downloaded", "platform": "bilibili", "video_id": "BV1wD4y1o7AS",
    "part": "2", "title": "示例", "source_url": args.url, "canonical_url": args.url,
    "path": str(path), "channel": "platform-direct", "access": "anonymous-http", "reused": False,
}))
''',
        encoding="utf-8",
    )
    return script


@pytest.mark.parametrize("use_default", [True, False])
def test_single_download_archives_by_video_identity(tmp_path, monkeypatch, downloader, use_default):
    """默认目录和显式产物根目录都复用已有身份目录及其媒体。"""
    root = tmp_path / ("默认产物" if use_default else "本次产物")
    monkeypatch.setenv("VIDEO_SUMMARY_RADAR_OUTPUT_DIR", str(tmp_path / "默认产物"))
    materials = root / "原标题__bilibili-BV1wD4y1o7AS-p2" / "处理资料"
    materials.mkdir(parents=True)
    marker = materials / "视频信息.json"
    marker.write_text('{"identity": "bilibili:BV1wD4y1o7AS:2"}', encoding="utf-8")
    command = [sys.executable, str(SCRIPT), URL, "--downloader", str(downloader)]
    if not use_default:
        command.extend(["--output-root", str(root)])
    first = subprocess.run(command, cwd=tmp_path, capture_output=True, encoding="utf-8", check=True)
    result = json.loads(first.stdout)
    media = materials / "sample-p2.mp4"
    assert Path(result["path"]) == media
    assert media.read_bytes() == b"fixture media"
    assert not result["reused"]
    media.write_bytes(b"existing media")
    again = subprocess.run(command, cwd=tmp_path, capture_output=True, encoding="utf-8", check=True)
    assert json.loads(again.stdout)["reused"]
    assert media.read_bytes() == b"existing media"
    assert not list(root.parent.glob(".download-video-*"))


def test_batch_download_uses_materials_path(tmp_path, monkeypatch, downloader):
    """批量入口把指定目录原样交给下载器，且转发它的绝对路径。"""
    monkeypatch.setenv("USERPROFILE" if sys.platform == "win32" else "HOME", str(tmp_path))
    materials = tmp_path / "批次" / "处理资料"
    result = subprocess.run(
        [sys.executable, str(SCRIPT), URL, "--materials", str(materials)],
        cwd=tmp_path, capture_output=True, encoding="utf-8", check=True,
    )
    path = Path(json.loads(result.stdout)["path"])
    assert path == materials / "sample-p2.mp4"
    assert path.is_file()
    assert not (tmp_path / ".video-summary-radar").exists()


def test_downloader_failure_keeps_status_and_stage(tmp_path, monkeypatch, downloader):
    """下载器遇到限流时，上游获得原始错误且不输出媒体路径。"""
    root = tmp_path / "产物"
    monkeypatch.setenv("VIDEO_SUMMARY_RADAR_OUTPUT_DIR", str(root))
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "https://example.test/blocked", "--downloader", str(downloader)],
        cwd=tmp_path, capture_output=True, encoding="utf-8",
    )
    assert result.returncode == 1
    assert result.stdout == ""
    assert json.loads(result.stderr) == {"status": "blocked", "stage": "playback", "reason": "HTTP 429"}
    assert not root.exists()
    assert not list(root.parent.glob(".download-video-*"))


def test_missing_downloader_reports_dependency(tmp_path):
    """未安装独立下载器时提供可操作的环境错误。"""
    result = subprocess.run(
        [sys.executable, str(SCRIPT), URL, "--downloader", str(tmp_path / "missing.py")],
        cwd=tmp_path, capture_output=True, encoding="utf-8",
    )
    assert result.returncode == 1
    error = json.loads(result.stderr)
    assert error["stage"] == "environment"
    assert "--downloader" in error["reason"]
