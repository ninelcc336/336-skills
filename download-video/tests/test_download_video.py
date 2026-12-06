import json
import sys
from contextlib import contextmanager
from email.message import Message
from io import BytesIO
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import download_video as downloader


@pytest.mark.parametrize(("short_url", "redirect_url", "expected"), [
    ("https://b23.tv/example?p=2", "https://www.bilibili.com/video/BV1wD4y1o7AS",
     ("bilibili", "BV1wD4y1o7AS", "2")),
    ("https://v.douyin.com/example/", "https://www.iesdouyin.com/share/video/123456/",
     ("douyin", "123456", "")),
])
def test_resolve_short_url(monkeypatch, short_url, redirect_url, expected):
    """短链保留原链接的分 P，普通视频标题可以包含验证码字样。"""
    @contextmanager
    def redirect(*args):
        with BytesIO("<title>验证码背后的技术</title>".encode()) as page:
            page.url = redirect_url
            page.headers = Message()
            page.headers["Content-Type"] = "text/html; charset=utf-8"
            yield page

    monkeypatch.setattr(downloader, "open_resource", redirect)
    assert downloader.resolve_url(short_url) == expected


def test_short_url_stops_on_http_200_challenge(monkeypatch):
    """页面 URL 中已有视频 ID 时，仍需识别返回 200 的安全验证页。"""
    @contextmanager
    def redirect(*args):
        with BytesIO("<html><head><title>安全验证</title></head></html>".encode()) as page:
            page.url = "https://www.douyin.com/video/123456"
            page.headers = Message()
            page.headers["Content-Type"] = "text/html; charset=utf-8"
            yield page

    monkeypatch.setattr(downloader, "open_resource", redirect)
    with pytest.raises(downloader.DownloadError) as caught:
        downloader.resolve_url("https://v.douyin.com/example/")
    assert caught.value.status == "blocked"
    assert caught.value.stage == "resolve_url"


def test_bilibili_selects_requested_part_and_compatible_tracks(monkeypatch):
    """请求 P2 对应的 CID，按清晰度及编码选择视频，并获取音轨。"""
    def get_json(url, referer, stage):
        assert referer == downloader.BILI_REFERER
        if stage == "metadata":
            return {"code": 0, "data": {"title": "示例", "bvid": "BV1wD4y1o7AS",
                    "pages": [{"page": 1, "cid": 10}, {"page": 2, "cid": 20}]}}
        assert parse_qs(urlsplit(url).query)["cid"] == ["20"]
        return {"code": 0, "data": {"dash": {
            "video": [
                {"id": 80, "codecid": 7, "baseUrl": "https://example.test/1080"},
                {"id": 64, "codecid": 12, "baseUrl": "https://example.test/hevc"},
                {"id": 64, "codecid": 7, "base_url": "https://example.test/avc"},
            ],
            "audio": [{"bandwidth": 10, "baseUrl": "https://example.test/audio"}],
        }}}

    monkeypatch.setattr(downloader, "get_json", get_json)
    source = downloader.bilibili_source("BV1wD4y1o7AS", "2")
    assert source.part == "2"
    assert source.canonical_url.endswith("?p=2")
    assert source.video_url == "https://example.test/avc"
    assert source.audio_url == "https://example.test/audio"


def test_douyin_stops_on_challenge(monkeypatch):
    """明确要求验证码时，返回风控状态供后续流程停止请求。"""
    monkeypatch.setattr(downloader, "get_json", lambda *args, **kwargs: {
        "status_code": 1, "status_msg": "请输入验证码",
    })
    with pytest.raises(downloader.DownloadError) as caught:
        downloader.douyin_source("123456")
    assert caught.value.status == "blocked"
    assert caught.value.stage == "playback"


def test_x_uses_post_attachment_number_and_mp4_bitrate(monkeypatch):
    """按帖子附带的序号选素材，并在这段素材内选码率最高的 MP4。"""
    post_id = "2126107363191234774"

    def video(part):
        return {
            "type": "video",
            "expanded_url": f"https://x.com/example/status/{post_id}/video/{part}",
            "video_info": {"variants": [
                {"content_type": "video/mp4", "bitrate": 256000, "url": f"https://video.twimg.com/{part}-low.mp4"},
                {"content_type": "application/x-mpegURL", "url": f"https://video.twimg.com/{part}.m3u8"},
                {"content_type": "video/mp4", "bitrate": 832000, "url": f"https://video.twimg.com/{part}-high.mp4"},
            ]},
        }

    def get_json(url, referer, stage):
        assert parse_qs(urlsplit(url).query) == {"id": [post_id], "lang": ["en"], "token": ["55jd2sv1ta"]}
        return {"id_str": post_id, "user": {"screen_name": "example"},
                "mediaDetails": [video(2), {"type": "photo"}, video(1)]}

    monkeypatch.setattr(downloader, "get_json", get_json)
    platform, video_id, part = downloader.resolve_url(f"https://twitter.com/example/status/{post_id}/video/2?s=20")
    assert platform == "x"
    source = downloader.x_source(video_id, part)
    assert source.video_url == "https://video.twimg.com/2-high.mp4"
    assert source.canonical_url == f"https://x.com/example/status/{post_id}/video/2"
    assert downloader.x_source(video_id, "").part == "1"


def test_x_restricted_attachment_is_not_replaced(monkeypatch):
    """所选视频被限制时保留失败原因，不改选其他附件。"""
    monkeypatch.setattr(downloader, "get_json", lambda *args: {
        "id_str": "123", "mediaDetails": [
            {"type": "video", "ext_media_availability": {"status": "Unavailable"}},
            {"type": "video"},
        ],
    })
    with pytest.raises(downloader.DownloadError) as caught:
        downloader.x_source("123", "1")
    assert caught.value.status == "restricted"


def test_truncated_download_does_not_publish_mp4(monkeypatch, tmp_path):
    """媒体中断后清除临时下载，最终路径不会留下一份坏文件。"""
    @contextmanager
    def response(*args):
        with BytesIO(b"part") as body:
            body.status = 200
            body.headers = Message()
            body.headers["Content-Type"] = "video/mp4"
            body.headers["Content-Length"] = "8"
            yield body

    monkeypatch.setattr(downloader, "open_resource", response)
    source = downloader.MediaSource("douyin", "123456", "示例", "https://www.douyin.com/video/123456",
                                    downloader.DOUYIN_REFERER, "https://example.test/video")
    with pytest.raises(downloader.DownloadError, match="未下载完整"):
        downloader.save_media(source, tmp_path / "source.mp4", "ffmpeg")
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    ("cli_dir", "use_config", "directory"),
    [
        (None, False, "downloads"),
        ("批次/处理资料", False, "批次/处理资料"),
        (None, True, "默认 视频"),
        ("批次/处理资料", True, "批次/处理资料"),
    ],
)
def test_cli_writes_only_media_to_requested_directory(monkeypatch, tmp_path, capsys, cli_dir, use_config, directory):
    """按参数、用户配置和内置默认值选择目录，并返回 MP4 的绝对路径。"""
    monkeypatch.chdir(tmp_path)
    user_home = tmp_path / "user"
    monkeypatch.setattr(Path, "home", lambda: user_home)
    if use_config:
        config_dir = user_home / ".336" / "download-video"
        config_dir.mkdir(parents=True)
        config = {"output_dir": str(tmp_path / "默认 视频")}
        (config_dir / "config.json").write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8-sig")
    url = "https://www.douyin.com/video/123456"
    args = ["download_video.py", url]
    if cli_dir is not None:
        args.extend(["--output-dir", cli_dir])
    monkeypatch.setattr(sys, "argv", args)
    monkeypatch.setattr(downloader.shutil, "which", lambda name: name)
    source = downloader.MediaSource("douyin", "123456", "示例", url,
                                    downloader.DOUYIN_REFERER, "https://example.test/video")
    monkeypatch.setattr(downloader, "douyin_source", lambda video_id: source)
    monkeypatch.setattr(downloader, "save_media", lambda source, path, ffmpeg: path.write_bytes(b"media"))

    assert downloader.main() == 0
    result = json.loads(capsys.readouterr().out)
    path = tmp_path / directory / "直连-douyin-123456.mp4"
    assert Path(result["path"]) == path
    assert result["canonical_url"] == url
    assert list(path.parent.iterdir()) == [path]
