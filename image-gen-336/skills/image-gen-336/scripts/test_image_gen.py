from contextlib import redirect_stderr, redirect_stdout
from email.message import Message
from email.parser import BytesParser
from email.policy import default
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from time import sleep
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from config import load_config, load_credentials
from image_api import normalize_relay_url
from image_size import resolve_size, validate_pixel_size, validate_resolution
from main import main


class FakeResponse(BytesIO):
    def __init__(self, body, mime="application/json"):
        super().__init__(body if isinstance(body, bytes) else json.dumps(body).encode())
        self.headers = Message()
        self.headers["Content-Type"] = mime
        self.status = 200


class ImageSkillTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name)
        self.home = self.project / "home"
        self.config_dir = self.project / ".336-image-gen"
        self.config_dir.mkdir()
        environment = {key: value for key, value in os.environ.items()
                       if key not in ("OPENAI_API_KEY", "IMAGE_RELAY_API_KEY")}
        self.enter_patch(patch.dict(os.environ, environment, clear=True))
        self.image = self.project / "out" / "result"

    def enter_patch(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def configure_relay(self, *lines):
        (self.config_dir / ".env").write_text("IMAGE_RELAY_API_KEY='relay-test-secret'\n", encoding="utf-8")
        (self.config_dir / "EXTEND.md").write_text(
            "\n".join(("---", "default_provider: relay", *lines, "relay:", "  base_url: https://www.katuai.cn", "---")),
            encoding="utf-8",
        )

    def invoke(self, *args):
        output, errors = StringIO(), StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            status = main(list(args), cwd=self.project, home=self.home)
        return status, output.getvalue(), errors.getvalue()

    def test_size_matrix_and_validation(self):
        self.assertEqual(validate_pixel_size(" 1024 x 768 "), "1024x768")
        self.assertEqual(validate_resolution("1K"), "1k")
        for bad in ("512", "0.5K", "8K"):
            with self.assertRaises(ValueError):
                validate_resolution(bad)
        self.assertEqual(resolve_size(None, "9:16", "normal", None), "608x1088")
        self.assertEqual(resolve_size(None, "16:9", "2k", "1k"), "1536x864")
        self.assertEqual(resolve_size(None, None, "2k", "4k"), "2880x2880")
        self.assertEqual(resolve_size("800x600", "4:1", "2k", None), "800x600")
        with self.assertRaisesRegex(ValueError, "3:1"):
            resolve_size(None, "4:1", "2k", None)

    def test_legacy_and_current_config_and_credential_priority(self):
        legacy = self.home / ".336-image-gen"
        legacy.mkdir(parents=True)
        (legacy / ".env").write_text("OPENAI_API_KEY=legacy\n", encoding="utf-8")
        (legacy / "EXTEND.md").write_text("---\ndefault_quality: normal\n---\n", encoding="utf-8")
        self.assertEqual(load_config(self.project, self.home)["default_quality"], "normal")
        self.assertEqual(load_credentials(self.project, self.home)["OPENAI_API_KEY"], "legacy")
        current = self.home / ".336" / "image-gen-336"
        current.mkdir(parents=True)
        (current / ".env").write_text("OPENAI_API_KEY=current\n", encoding="utf-8")
        self.assertEqual(load_credentials(self.project, self.home)["OPENAI_API_KEY"], "current")
        (self.config_dir / ".env").write_text('export OPENAI_API_KEY="project"\n', encoding="utf-8")
        self.assertEqual(load_credentials(self.project, self.home)["OPENAI_API_KEY"], "project")
        os.environ["OPENAI_API_KEY"] = "process"
        self.assertEqual(load_credentials(self.project, self.home)["OPENAI_API_KEY"], "process")
        (self.config_dir / "EXTEND.md").write_text("---\nOPENAI_API_KEY: forbidden\n---", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "cannot be stored"):
            load_config(self.project, self.home)

    def test_katuai_default_and_explicit_sizes(self):
        self.configure_relay("default_resolution: 4K", "default_size: 2880x2880")
        requests = []

        def respond(request, timeout):
            requests.append(json.loads(request.data))
            self.assertEqual(request.full_url, "https://www.katuai.cn/v1/images/generations")
            self.assertEqual(request.get_method(), "POST")
            self.assertEqual(request.get_header("Authorization"), "Bearer relay-test-secret")
            return FakeResponse({"data": [{"b64_json": "aW1hZ2U="}]})

        with patch("image_api.urlopen", side_effect=respond):
            for extra in ((), ("--resolution", "1K"), ("--resolution", "2K"),
                          ("--resolution", "4K", "--ar", "16:9"), ("--size", "2160x3840", "--model", "custom")):
                status, output, errors = self.invoke("--prompt", "图片", "--image", str(self.image), "--json", *extra)
                self.assertEqual(status, 0, errors)
                self.assertEqual(json.loads(output)["savedImage"], str(self.image.with_suffix(".png")))
        self.assertEqual([request["size"] for request in requests], [
            "2048x2048", "1024x1024", "2048x2048", "3840x2160", "2160x3840",
        ])
        self.assertEqual(requests[0], {"model": "gpt-image-2.6-sunburst", "prompt": "图片", "size": "2048x2048"})
        self.assertEqual(requests[-1]["model"], "custom")
        self.assertEqual(self.image.with_suffix(".png").read_bytes(), b"image")
        self.assertEqual(list(self.image.parent.glob("*.tmp")), [])

    def test_official_edits_uploads_local_remote_and_data_references(self):
        os.environ["OPENAI_API_KEY"] = "official-secret"
        local = self.project / '商品.png'
        local.write_bytes(b"local-image")
        prompt = self.project / "prompt.txt"
        prompt.write_bytes("两行\r\n文字".encode())
        calls = []

        def respond(request, timeout):
            calls.append(request.full_url)
            if request.full_url == "https://example.test/reference?signature=123":
                self.assertIsNone(request.get_header("Authorization"))
                return FakeResponse(b"remote-image", mime="image/webp")
            if request.full_url == "https://example.test/output.png":
                self.assertIsNone(request.get_header("Authorization"))
                return FakeResponse(b"generated", mime="image/png")
            self.assertEqual(request.full_url, "https://api.openai.com/v1/images/edits")
            self.assertEqual(request.get_header("Authorization"), "Bearer official-secret")
            header = f"Content-Type: {request.get_header('Content-type')}\r\n\r\n".encode()
            form = BytesParser(policy=default).parsebytes(header + request.data)
            data = {}
            images = []
            for part in form.iter_parts():
                name = part.get_param("name", header="content-disposition")
                if name == "image[]":
                    images.append((part.get_content_type(), part.get_payload(decode=True)))
                else:
                    data[name] = part.get_payload(decode=True).decode()
            self.assertEqual(data, {"model": "gpt-image-2", "prompt": "开头\n\n两行\r\n文字", "size": "2048x2048"})
            self.assertEqual(images, [("image/png", b"local-image"), ("image/webp", b"remote-image"), ("image/gif", b"GIF")])
            return FakeResponse({"data": [{"url": "https://example.test/output.png"}]})

        with patch("image_api.urlopen", side_effect=respond):
            status, output, errors = self.invoke(
                "--prompt", "开头", "--promptfiles", str(prompt), "--image", str(self.image),
                "--ref", str(local), "--reference", "https://example.test/reference?signature=123",
                "data:image/gif;base64,R0lG",
            )
        self.assertEqual(status, 0, errors)
        self.assertEqual(len(calls), 3)
        self.assertEqual(self.image.with_suffix(".png").read_bytes(), b"generated")

    def test_input_errors_stay_local(self):
        with patch("image_api.urlopen") as network:
            status, _, error = self.invoke("--prompt", "one", "--image", str(self.image))
            self.assertEqual(status, 1)
            self.assertIn("No image provider credentials", error)
            os.environ["OPENAI_API_KEY"] = "official-secret"
            status, _, error = self.invoke("--prompt", "one", "--image", str(self.image), "--ref", str(self.project / "missing.png"))
            self.assertEqual(status, 1)
            self.assertIn("Reference image not found", error)
            status, _, error = self.invoke("--prompt", "one", "--image", str(self.image), "--ref", "https://user:pass@example.test/a.png")
            self.assertEqual(status, 1)
            self.assertIn("embedded credentials", error)
            network.assert_not_called()
        self.assertEqual(normalize_relay_url("https://example.test/relay/v1/"), "https://example.test/relay/v1")

    def test_reference_rejects_non_image_http_content_type(self):
        os.environ["OPENAI_API_KEY"] = "official-secret"
        with patch("image_api.urlopen", return_value=FakeResponse(b"html", mime="text/html")) as network:
            status, _, error = self.invoke("--prompt", "one", "--image", str(self.image),
                                           "--ref", "https://example.test/reference.png")
        self.assertEqual(status, 1)
        self.assertIn("must return a PNG", error)
        self.assertEqual(network.call_count, 1)

    def test_batch_paths_order_failure_and_concurrency(self):
        self.configure_relay()
        batch = self.project / "jobs"
        batch.mkdir()
        (batch / "idea.txt").write_text("from file", encoding="utf-8")
        (batch / "batch.json").write_text(json.dumps({"jobs": 2, "tasks": [
            {"id": "first", "promptFiles": ["idea.txt"], "image": "out/first"},
            {"id": "bad", "prompt": "bad", "image": "out/bad", "ref": ["missing.png"]},
            {"id": "third", "prompt": "third", "image": "out/third.jpg"},
            {"id": "fourth", "prompt": "fourth", "image": "out/fourth"},
        ]}), encoding="utf-8")
        active, peak = 0, 0
        seen = []
        lock = Lock()

        def respond(request, timeout):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
                seen.append(json.loads(request.data)["prompt"])
            sleep(0.035)
            with lock:
                active -= 1
            return FakeResponse({"data": [{"b64_json": "AA=="}]})

        with patch("image_api.urlopen", side_effect=respond):
            status, output, errors = self.invoke("--batch", "jobs/batch.json", "--json")
        self.assertEqual(status, 1)
        batch_result = json.loads(output)
        self.assertEqual([item["id"] for item in batch_result["results"]], ["first", "bad", "third", "fourth"])
        self.assertEqual([item["attempts"] for item in batch_result["results"]], [1, 0, 1, 1])
        self.assertEqual(batch_result["succeeded"], 3)
        self.assertCountEqual(seen, ["from file", "third", "fourth"])
        self.assertEqual(peak, 2)
        self.assertTrue((batch / "out" / "third.jpg").is_file())
        self.assertIn("- bad:", errors)

    def test_retry_requires_opt_in_and_never_retries_policy_rejection(self):
        self.configure_relay()
        common = ("--prompt", "one", "--image", str(self.image), "--json")
        scenarios = (
            (500, "temporary failure", False, 1, 1),
            (500, "temporary failure", True, 2, 0),
            (429, "slow down", True, 2, 0),
            (500, "content policy unsafe", True, 1, 1),
            (401, "forbidden Bearer relay-test-secret", True, 1, 1),
            (None, "network unavailable", True, 2, 0),
        )
        for status, error, retry, expected_calls, expected_exit in scenarios:
            with self.subTest(status=status, retry=retry, error=error):
                failure = HTTPError("https://www.katuai.cn", status, "", None, BytesIO(error.encode())) if status else URLError(error)
                success = FakeResponse({"data": [{"b64_json": "AA=="}]})
                with patch("image_api.urlopen", side_effect=[failure, success]) as network, patch("main.sleep"):
                    result, output, errors = self.invoke(*common, *(("--retry-once",) if retry else ()))
                self.assertEqual(result, expected_exit)
                self.assertEqual(network.call_count, expected_calls)
                self.assertNotIn("relay-test-secret", errors + output)
                if expected_calls == 2:
                    self.assertIn("可能已经产生费用", errors)
                    self.assertEqual(json.loads(output)["attempts"], 2)
        self.assertEqual(self.image.with_suffix(".png").read_bytes(), b"\x00")

    def test_save_failure_does_not_repeat_generation(self):
        self.configure_relay()
        with patch("image_api.urlopen", return_value=FakeResponse({"data": [{"b64_json": "AA=="}]})) as network:
            with patch("main.Path.replace", side_effect=OSError("cannot replace")):
                status, _, error = self.invoke("--prompt", "one", "--image", str(self.image), "--retry-once")
        self.assertEqual(status, 1)
        self.assertIn("cannot replace", error)
        self.assertEqual(network.call_count, 1)
        self.assertEqual(list(self.image.parent.iterdir()), [])

    def test_history_pagination_and_redaction(self):
        self.configure_relay()
        payload = {
            "page": 2, "page_size": 50, "total": 52, "total_pages": 2, "has_more": False,
            "range": {"days": 3, "since": "2026-11-25"},
            "api_key": {"name": "private-key-name"},
            "data": [{"task_id": "task-1", "status_label": "succeeded",
                      "request": {"model": "gpt-image-2.6-sunburst", "size": "2K", "prompt": "private-prompt"},
                      "result": {"image": {"url": "private-url"}}}],
        }
        with patch("image_api.HISTORY_OPENER.open", side_effect=lambda *a, **k: FakeResponse(payload)) as network:
            status, output, errors = self.invoke("--history", "--page", "2", "--page-size", "50")
            self.assertEqual(status, 0, errors)
            request = network.call_args.args[0]
            self.assertEqual(request.full_url, "https://www.katuai.cn/v1/images/history?page=2&page_size=50")
            self.assertEqual(request.get_method(), "GET")
            self.assertEqual(request.get_header("Authorization"), "Bearer relay-test-secret")
            self.assertNotIn("private-", output)
            self.assertEqual(json.loads(output)["data"][0]["model"], "gpt-image-2.6-sunburst")
            self.invoke("--history")
            self.assertTrue(network.call_args.args[0].full_url.endswith("page=1&page_size=10"))
            with self.assertRaises(SystemExit):
                self.invoke("--history", "--page-size", "51")
            self.assertEqual(network.call_count, 2)


if __name__ == "__main__":
    unittest.main()
