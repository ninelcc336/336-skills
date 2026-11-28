import base64
import binascii
from http.client import IncompleteRead
import json
from pathlib import Path
import re
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen
from uuid import uuid4


OFFICIAL_BASE_URL = "https://api.openai.com/v1"
KATUAI_HOSTS = {"katuai.cn", "www.katuai.cn"}
MAX_REFERENCE_BYTES = 20 * 1024 * 1024
IMAGE_EXTENSIONS = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".webp": "image/webp", ".gif": "image/gif",
}
MIME_EXTENSIONS = {mime: ext for ext, mime in reversed(tuple(IMAGE_EXTENSIONS.items()))}
SAFETY_REJECTION = re.compile(
    r"unsafe|safety|content[\s_-]*policy|policy\s+violation|安全策略|内容违规|不安全", re.IGNORECASE
)


class ApiError(Exception):
    def __init__(self, message, *, retryable=False):
        super().__init__(message)
        self.retryable = retryable


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


HISTORY_OPENER = build_opener(NoRedirect())


def redact(message, secrets=()):
    for secret in secrets:
        if secret:
            message = message.replace(secret, "[REDACTED]")
    message = re.sub(r'"(?:b64_json|base64|data)"\s*:\s*"[^"]*"', '"b64_json":"[REDACTED]"', message, flags=re.I)
    message = re.sub(r'data:image/[^\s"<>]*', "data:image/[REDACTED]", message, flags=re.I)
    message = re.sub(r"Bearer\s+[^\s\"'\x60,}]+", "Bearer [REDACTED]", message, flags=re.I)
    message = re.sub(r"Authorization\s*:\s*[^\r\n,}]+", "Authorization: [REDACTED]", message, flags=re.I)
    message = re.sub(r"[A-Za-z0-9+/]{128,}={0,2}", "[REDACTED_BASE64]", message)
    message = message.strip()
    return message if len(message) <= 1200 else message[:1200] + "...[truncated]"


def http_url(value, label, *, reject_credentials=True):
    try:
        parts = urlsplit(value)
        valid = parts.scheme in ("http", "https") and parts.hostname and parts.port != 0
    except ValueError:
        valid = False
    if not valid:
        raise ValueError(f"{label} must be a valid HTTP(S) URL.")
    if reject_credentials and (parts.username is not None or parts.password is not None):
        raise ValueError(f"{label} must not contain embedded credentials.")
    return parts


def normalize_relay_url(value):
    parts = http_url(value.strip(), "relay.base_url")
    if parts.query or parts.fragment:
        raise ValueError("relay.base_url must not contain query parameters or a hash.")
    path = parts.path.rstrip("/")
    if not path.lower().endswith("/v1"):
        path += "/v1"
    return parts._replace(path=path).geturl()


def open_response(url, label, *, key=None, body=None, content_type=None, history=False):
    request = Request(url, data=body)
    if key:
        request.add_unredirected_header("Authorization", f"Bearer {key}")
    if content_type:
        request.add_header("Content-Type", content_type)
    try:
        opener = HISTORY_OPENER.open if history else urlopen
        return opener(request, timeout=15 if history else 600)
    except HTTPError as error:
        with error:
            message = error.read().decode("utf-8", errors="replace")
        retryable = not SAFETY_REJECTION.search(message) and (error.code == 429 or error.code >= 500)
        raise ApiError(
            f"{label} error ({error.code}): {redact(message, (key,))}",
            retryable=retryable and not history,
        ) from None
    except (URLError, TimeoutError, ConnectionError) as error:
        reason = error.reason if isinstance(error, URLError) else type(error).__name__
        raise ApiError(f"{label} network error: {reason}", retryable=not history) from None


def read_json(response, label, key):
    with response:
        raw = read_body(response, label)
    try:
        value = json.loads(raw)
    except (ValueError, UnicodeError):
        raise ApiError(
            f"{label} returned invalid JSON (HTTP {response.status}): {redact(raw.decode('utf-8', 'replace'), (key,))}"
        ) from None
    if not isinstance(value, dict):
        raise ApiError(f"{label} returned an invalid object (HTTP {response.status}).")
    return value


def read_body(response, label, limit=None):
    try:
        return response.read() if limit is None else response.read(limit)
    except (IncompleteRead, TimeoutError, ConnectionError) as error:
        raise ApiError(f"{label} network error: {type(error).__name__}", retryable=True) from None


def reference_kind(source):
    if not source:
        raise ValueError("Reference image must not be empty.")
    if source.lower().startswith("data:"):
        return "data"
    if source.lower().startswith(("http://", "https://")):
        http_url(source, "Reference image URL")
        return "url"
    if not re.match(r"^[a-z]:[\\/]", source, re.I) and re.match(r"^[a-z][a-z0-9+.-]*:", source, re.I):
        raise ValueError("Reference image URL must use HTTP(S) or a base64 image Data URL.")
    if Path(source).suffix.lower() not in IMAGE_EXTENSIONS:
        raise ValueError("Unsupported reference image extension. Use PNG, JPG, JPEG, WEBP, or GIF.")
    return "local"


def decode_image(value):
    encoded = value.rstrip("=")
    return base64.b64decode(encoded + "=" * (-len(encoded) % 4), validate=True)


def load_reference(source, kind, index):
    if kind == "data":
        match = re.fullmatch(r"data:([^;,]+)(?:;[^,]*)?;base64,(.*)", source, re.I | re.S)
        mime = match[1].strip().lower().replace("image/jpg", "image/jpeg") if match else None
        if mime not in MIME_EXTENSIONS:
            raise ValueError("Reference Data URL must be a base64-encoded PNG, JPEG, WEBP, or GIF image.")
        encoded = re.sub(r"\s+", "", unquote(match[2], errors="strict"))
        if not re.fullmatch(r"[A-Za-z0-9+/]+={0,2}", encoded):
            raise ValueError("Reference Data URL contains invalid base64 data.")
        try:
            data = decode_image(encoded)
        except binascii.Error:
            raise ValueError("Reference Data URL contains invalid base64 data.") from None
        filename = f"reference-{index}{MIME_EXTENSIONS[mime]}"
    elif kind == "url":
        filename = Path(unquote(urlsplit(source).path)).name
        file_mime = IMAGE_EXTENSIONS.get(Path(filename).suffix.lower())
        with open_response(source, "Reference image URL") as response:
            mime = file_mime
            if "Content-Type" in response.headers:
                mime = response.headers.get_content_type().lower().replace("image/jpg", "image/jpeg")
                if mime not in MIME_EXTENSIONS:
                    raise ValueError("Reference image URL must return a PNG, JPEG, WEBP, or GIF image.")
            if mime is None:
                raise ValueError("Reference image URL must include a supported image MIME type or file extension.")
            content_length = response.headers.get("Content-Length", "")
            if content_length.isdecimal() and int(content_length) > MAX_REFERENCE_BYTES:
                raise ValueError("Reference image URL response exceeds the 20 MB limit.")
            data = read_body(response, "Reference image URL", MAX_REFERENCE_BYTES + 1)
        if file_mime != mime:
            filename = f"reference-{index}{MIME_EXTENSIONS[mime]}"
    else:
        path = Path(source)
        filename = path.name
        mime = IMAGE_EXTENSIONS[path.suffix.lower()]
        with path.open("rb") as image:
            data = image.read(MAX_REFERENCE_BYTES + 1)

    if not data:
        raise ValueError("Reference image is empty.")
    if len(data) > MAX_REFERENCE_BYTES:
        raise ValueError("Reference image must not exceed 20 MB.")
    return filename, mime, data


def generate_image(base_url, key, model, prompt, size, references):
    fields = {"model": model, "prompt": prompt, "size": size}
    label = "Official Images API" if base_url == OFFICIAL_BASE_URL else "Relay Images API"
    if references:
        boundary = uuid4().hex
        chunks = [
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
            for name, value in fields.items()
        ]
        for index, (source, kind) in enumerate(references, 1):
            filename, mime, data = load_reference(source, kind, index)
            filename = filename.replace("\r", "%0D").replace("\n", "%0A").replace('"', "%22")
            chunks.extend([
                (f'--{boundary}\r\nContent-Disposition: form-data; name="image[]"; filename="{filename}"\r\n'
                 f"Content-Type: {mime}\r\n\r\n").encode(),
                data, b"\r\n",
            ])
        chunks.append(f"--{boundary}--\r\n".encode())
        body = b"".join(chunks)
        content_type = f"multipart/form-data; boundary={boundary}"
        endpoint = "edits"
    else:
        body = json.dumps(fields, ensure_ascii=False).encode()
        content_type = "application/json"
        endpoint = "generations"

    response = open_response(f"{base_url}/images/{endpoint}", label, key=key, body=body, content_type=content_type)
    result = read_json(response, label, key)
    images = result.get("data")
    if not isinstance(images, list) or not images or not isinstance(images[0], dict):
        raise ApiError(f"{label} returned no image data (HTTP {response.status}).")
    image = images[0]
    encoded = image.get("b64_json")
    if isinstance(encoded, str) and encoded:
        try:
            return decode_image(encoded)
        except ValueError:
            raise ApiError(f"{label} returned invalid base64 image data.") from None
    image_url = image.get("url")
    if isinstance(image_url, str) and image_url:
        http_url(image_url, "Image download URL")
        with open_response(image_url, "Image download") as download:
            return read_body(download, "Image download")
    raise ApiError(f"{label} returned no image data (HTTP {response.status}).")


def get_history(base_url, key, page, page_size):
    relay = urlsplit(normalize_relay_url(base_url)) if base_url else None
    if not relay or relay.scheme != "https" or relay.hostname not in KATUAI_HOSTS or relay.port not in (None, 443):
        raise ValueError("Katuai history requires relay.base_url to point to https://www.katuai.cn in EXTEND.md.")
    if not key:
        raise ValueError("IMAGE_RELAY_API_KEY is required for Katuai history.")
    query = urlencode({"page": page, "page_size": page_size})
    response = open_response(f"https://www.katuai.cn/v1/images/history?{query}", "Katuai history", key=key, history=True)
    result = read_json(response, "Katuai history", key)
    if not isinstance(result.get("data"), list):
        raise ApiError("Katuai history returned an invalid list.")

    history = {field: result[field] for field in ("page", "page_size", "total", "total_pages", "has_more", "range") if field in result}
    history["data"] = []
    for record in result["data"]:
        row = {
            field: record[field] for field in
            ("task_id", "request_id", "status", "status_label", "created_at", "execution_mode") if field in record
        }
        request = record.get("request") or {}
        row.update({field: request[field] for field in ("model", "size", "aspect_ratio") if field in request})
        error_class = (record.get("result") or {}).get("error_class")
        if error_class:
            row["error_class"] = error_class
        history["data"].append(row)
    return history
