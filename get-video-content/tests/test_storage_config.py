"""通过正常命令入口验证首次设置、共用依赖和产物路径覆盖。"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
RUNTIME_DIR = "VIDEO_SUMMARY_RADAR_RUNTIME_DIR"
OUTPUT_DIR = "VIDEO_SUMMARY_RADAR_OUTPUT_DIR"


@pytest.fixture
def run_cli(tmp_path):
    """让子进程使用隔离的用户目录和两个独立的调用目录。"""
    environment = os.environ.copy()
    environment["USERPROFILE" if sys.platform == "win32" else "HOME"] = str(tmp_path / "user")
    environment["PYTHONUTF8"] = "1"
    for variable in (RUNTIME_DIR, OUTPUT_DIR):
        environment.pop(variable, None)
    first, second = (tmp_path / name for name in ("first", "second"))
    first.mkdir()
    second.mkdir()

    def run(script, *args, cwd=first, **overrides):
        """运行子命令并返回输出、退出状态和错误。"""
        return subprocess.run(
            [sys.executable, str(SCRIPTS / script), *args],
            cwd=cwd,
            env=environment | overrides,
            capture_output=True,
            encoding="utf-8",
        )

    return run, second


def test_runtime_is_configured_once_and_reused_across_working_directories(tmp_path, run_cli):
    """检查命令跨目录读取同一配置，沿用运行时环境变量的优先级。"""
    run, second = run_cli
    suggestion = tmp_path / "user" / ".336" / "get-video-content"
    first = json.loads(run("storage_config.py").stdout)
    assert not first["runtime"]["configured"]
    assert Path(first["runtime"]["path"]) == suggestion / "runtime"
    assert not suggestion.exists()
    install = run("check_env.py", "--install")
    assert install.returncode != 0 and RUNTIME_DIR in install.stderr
    assert not suggestion.exists()

    existing = tmp_path / "已有 环境"
    saved = json.loads(run("storage_config.py", "--runtime-dir", str(existing)).stdout)
    assert not saved["outputs"]["configured"]
    assert not existing.exists()
    report = json.loads(run("check_env.py", "--json", cwd=second).stdout)
    assert Path(report["python_environment"]["home"]) == existing
    updated = json.loads(run("storage_config.py", "--output-dir", "default", cwd=second).stdout)
    assert Path(updated["runtime"]["path"]) == existing
    assert Path(updated["outputs"]["path"]) == suggestion / "outputs"
    override = run("storage_config.py", cwd=second, **{RUNTIME_DIR: str(tmp_path / "override")})
    assert json.loads(override.stdout)["runtime"]["source"] == "environment"


def test_legacy_settings_are_reused_when_saving_new_config(tmp_path, run_cli):
    """首次保存新配置时保留旧配置中已经设置的产物路径。"""
    run, _ = run_cli
    legacy = tmp_path / "user" / ".336" / "video-content" / ".env"
    legacy.parent.mkdir(parents=True)
    existing_output = tmp_path / "已有产物"
    original = f'{OUTPUT_DIR}="{existing_output.as_posix()}"\n'
    legacy.write_text(original, encoding="utf-8")

    before_save = json.loads(run("storage_config.py").stdout)
    assert Path(before_save["outputs"]["path"]) == existing_output
    assert not Path(before_save["config_file"]).exists()
    updated = json.loads(run("storage_config.py", "--runtime-dir", "default").stdout)
    assert Path(updated["outputs"]["path"]) == existing_output
    assert Path(updated["config_file"]).is_file()
    assert legacy.read_text(encoding="utf-8") == original


def test_output_override_bypasses_setup_and_preserves_saved_default(tmp_path, run_cli):
    """产物配置可单独修改，本次目录用于准备和索引，且跳过首次设置。"""
    run, second = run_cli
    video = ("--title", "示例", "--platform", "douyin", "--video-id", "123")
    missing = run("prepare_output.py", *video)
    assert missing.returncode != 0 and OUTPUT_DIR in missing.stderr
    first = json.loads(run("storage_config.py").stdout)
    assert not Path(first["config_file"]).exists()
    one_off = tmp_path / "本次 产物"
    explicit = run("prepare_output.py", *video, "--output-root", str(one_off))
    assert Path(json.loads(explicit.stdout)["directory"]).parent == one_off
    assert not Path(first["config_file"]).exists()

    default = tmp_path / "默认 产物"
    run("storage_config.py", "--output-dir", "default").check_returncode()
    run("storage_config.py", "--output-dir", str(default), cwd=second).check_returncode()
    explicit = run("prepare_output.py", *video, "--output-root", str(one_off), cwd=second)
    assert Path(json.loads(explicit.stdout)["directory"]).parent == one_off
    prepared = run("prepare_output.py", *video, cwd=second)
    assert Path(json.loads(prepared.stdout)["directory"]).parent == default
    run("index_outputs.py", "--output-root", str(one_off), cwd=second).check_returncode()
    run("index_outputs.py", cwd=second).check_returncode()
    assert (one_off / "产物索引.md").exists()
    assert (default / "产物索引.md").exists()
    assert not json.loads(run("storage_config.py").stdout)["runtime"]["configured"]
