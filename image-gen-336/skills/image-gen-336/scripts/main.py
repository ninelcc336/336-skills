import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import sys
from time import sleep
from urllib.parse import urlsplit
from uuid import uuid4

from config import OPTIONS, load_config, load_credentials, validate_choice
from image_api import (
    ApiError, KATUAI_HOSTS, OFFICIAL_BASE_URL, generate_image, get_history,
    normalize_relay_url, redact, reference_kind,
)
from image_size import resolve_size, validate_pixel_size, validate_resolution


def positive_int(value):
    if not re.fullmatch(r"[0-9]+", value) or not 0 < int(value) < 2**53:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return int(value)


def parse_args(argv):
    if argv and argv[0] == "--history":
        parser = argparse.ArgumentParser(prog="main.py --history", description="查询 Katuai 历史调用", allow_abbrev=False)
        parser.add_argument("--page", type=positive_int, default=1)
        parser.add_argument("--page-size", type=positive_int, default=10)
        args = parser.parse_args(argv[1:])
        if args.page_size > 50:
            parser.error("--page-size: Katuai allows at most 50 items per page.")
        return args, True

    parser = argparse.ArgumentParser(
        description="生成图片，或用 --history 查询 Katuai 历史调用。",
        epilog="使用 --history --help 查看历史查询选项。",
        allow_abbrev=False,
    )
    parser.add_argument("positional_prompt", nargs="*")
    parser.add_argument("-p", "--prompt")
    parser.add_argument("--promptfiles", nargs="+", action="extend", default=[])
    parser.add_argument("--image")
    parser.add_argument("--batchfile", "--batch")
    parser.add_argument("--jobs", type=positive_int)
    parser.add_argument("--provider", choices=OPTIONS["provider"])
    parser.add_argument("-m", "--model")
    parser.add_argument("--ar", "--aspect-ratio")
    parser.add_argument("--size")
    parser.add_argument("--resolution")
    parser.add_argument("--quality", choices=OPTIONS["quality"])
    parser.add_argument("--ref", "--reference", nargs="+", action="extend", default=[])
    parser.add_argument("--retry-once", action="store_const", const="once", dest="retry_policy")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_intermixed_args(argv)
    if args.positional_prompt:
        if args.prompt or args.promptfiles:
            parser.error("Positional prompt cannot be combined with --prompt or --promptfiles.")
        args.prompt = " ".join(args.positional_prompt)
    return args, False


def pick_provider(provider, credentials, base_url):
    if provider:
        return provider
    official_key = credentials.get("OPENAI_API_KEY")
    relay_key = credentials.get("IMAGE_RELAY_API_KEY")
    if relay_key and not base_url:
        raise ValueError("relay.base_url in EXTEND.md is required when IMAGE_RELAY_API_KEY is configured.")
    if official_key and relay_key:
        raise ValueError("Both official and relay credentials are configured. Please pass --provider official or --provider relay explicitly.")
    if official_key:
        return "official"
    if relay_key:
        return "relay"
    if base_url:
        raise ValueError("IMAGE_RELAY_API_KEY is required when relay.base_url is configured in EXTEND.md.")
    raise ValueError("No image provider credentials found. Set OPENAI_API_KEY, or set IMAGE_RELAY_API_KEY and relay.base_url in EXTEND.md.")


def read_task_options(task):
    values = {}
    for key in ("id", "prompt", "image", "provider", "model", "ar", "size", "quality", "resolution", "retryPolicy"):
        value = task.get(key)
        if value is not None and not isinstance(value, str):
            raise ValueError(f"Batch {key} must be a string.")
        values[key] = value
    for key, raw in (("promptfiles", task.get("promptFiles") if task.get("promptFiles") is not None else task.get("promptfiles")),
                     ("ref", task.get("ref"))):
        if raw is not None and (not isinstance(raw, list) or not all(isinstance(item, str) for item in raw)):
            raise ValueError(f"Batch {key} must be an array of strings.")
        values[key] = raw or []
    return values


def run_task(args, task, task_id, directory, config, credentials):
    result = {
        "id": task_id, "provider": args.provider, "model": args.model, "outputPath": args.image or "",
        "success": False, "attempts": 0, "error": None,
    }
    try:
        output = args.image or (task.get("image") if isinstance(task.get("image"), str) else None)
        if output:
            path = Path(output)
            if args.batchfile and not path.is_absolute():
                path = Path(os.path.abspath(directory / path))
            result["outputPath"] = str(path if path.suffix else path.with_name(path.name + ".png"))
        else:
            raise ValueError("--image is required in single-image mode and for every batch task.")
        task = read_task_options(task)
        provider = args.provider or task["provider"] or config.get("default_provider")
        if task["provider"] is not None and args.provider is None:
            validate_choice(task["provider"], "provider")
        relay_url = (config.get("relay", {}).get("base_url") or "").strip()
        provider = pick_provider(provider, credentials, relay_url)
        result["provider"] = provider
        if provider == "relay":
            key = credentials.get("IMAGE_RELAY_API_KEY")
            if not key:
                raise ValueError("IMAGE_RELAY_API_KEY is required for the relay provider.")
            if not relay_url:
                raise ValueError("relay.base_url in EXTEND.md is required for the relay provider.")
            base_url = normalize_relay_url(relay_url)
            default_model = "gpt-image-2.6-sunburst" if urlsplit(base_url).hostname in KATUAI_HOSTS else "gpt-image-2"
        else:
            key = credentials.get("OPENAI_API_KEY")
            if not key:
                raise ValueError("OPENAI_API_KEY is required for the official provider. Codex/ChatGPT OAuth is not an API key.")
            base_url = OFFICIAL_BASE_URL
            default_model = "gpt-image-2"
        model = (args.model if args.model is not None else task["model"] or "").strip()
        model = model or (config.get("default_model", {}).get(provider) or "").strip() or default_model
        result["model"] = model

        size = args.size if args.size is not None else task["size"]
        resolution = args.resolution if args.resolution is not None else task["resolution"]
        if size is not None:
            size = validate_pixel_size(size)
        elif resolution is None and config.get("default_size"):
            width, height = map(int, config["default_size"].split("x"))
            if max(width, height) <= 3072 and width * height <= 2048**2:
                size = config["default_size"]
        if resolution is not None:
            resolution = validate_resolution(resolution)
        elif config.get("default_resolution") != "4k":
            resolution = config.get("default_resolution")
        quality = args.quality or task["quality"]
        if quality is not None:
            validate_choice(quality, "quality")
        quality = quality or config.get("default_quality") or "2k"
        ratio = args.ar if args.ar is not None else task["ar"]
        size = resolve_size(size, ratio if ratio is not None else config.get("default_aspect_ratio"), quality, resolution)
        retry_policy = args.retry_policy or task["retryPolicy"]
        if retry_policy is not None:
            validate_choice(retry_policy, "retry_policy")
        retry_policy = retry_policy or config.get("default_retry_policy") or "manual"

        references = []
        for source in args.ref or task["ref"]:
            source = source.strip()
            kind = reference_kind(source)
            if kind == "local":
                path = Path(source)
                if not args.ref:
                    path = directory / path
                if not path.is_file():
                    raise ValueError(f"Reference image not found or is not a file: {path}")
                source = str(path)
            references.append((source, kind))
        if references and "dall-e" in model.lower():
            raise ValueError("Reference images require a model that supports OpenAI Images edits.")

        direct_prompt = (args.prompt if args.prompt or args.promptfiles else task["prompt"]) or ""
        prompt_files = [Path(name) for name in args.promptfiles]
        if not args.prompt and not args.promptfiles:
            prompt_files = [directory / name for name in task["promptfiles"]]
        parts = [direct_prompt] if direct_prompt else []
        parts.extend(path.read_bytes().decode("utf-8") for path in prompt_files)
        prompt = "\n\n".join(parts).strip()
        if not prompt:
            raise ValueError("A prompt or at least one --promptfiles file is required.")

        result["attempts"] = 1
        try:
            image = generate_image(base_url, key, model, prompt, size, references)
        except ApiError as error:
            if retry_policy != "once" or not error.retryable:
                raise
            print(f"[{task_id}] 即将进行第 2 次请求。上一次失败请求可能已经产生费用。"
                  f"{redact(str(error), credentials.values())}", file=sys.stderr)
            sleep(0.25)
            result["attempts"] = 2
            image = generate_image(base_url, key, model, prompt, size, references)
        if not image:
            raise ValueError("Image provider returned an empty image.")
        output_path = Path(result["outputPath"])
        output_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = output_path.with_name(f".{output_path.name}.{uuid4().hex}.tmp")
        try:
            temporary.write_bytes(image)
            temporary.replace(output_path)
        finally:
            temporary.unlink(missing_ok=True)
        result["success"] = True
    except (ApiError, ValueError, OSError) as error:
        result["error"] = redact(str(error), credentials.values())
    return result


def run_batch(args, cwd, config, credentials):
    if args.image is not None:
        raise ValueError("--image cannot be used with --batchfile; set a distinct image path on every batch task.")
    path = cwd / args.batchfile
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError:
        raise ValueError(f"Invalid batch JSON: {path}") from None
    tasks = payload.get("tasks") if isinstance(payload, dict) else payload
    if not isinstance(tasks, list) or not tasks:
        raise ValueError("Batch file must contain a non-empty tasks array.")
    if not all(isinstance(task, dict) for task in tasks):
        raise ValueError("Each batch task must be a JSON object.")
    file_jobs = payload.get("jobs") if isinstance(payload, dict) else None
    if file_jobs is not None and (type(file_jobs) is not int or not 0 < file_jobs < 2**53):
        raise ValueError(f"Invalid batch jobs value: {file_jobs}")
    workers = min(len(tasks), args.jobs or file_jobs or 4)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = []
        for index, task in enumerate(tasks, 1):
            task_id = task.get("id")
            task_id = (task_id.strip() if isinstance(task_id, str) else "") or f"task-{index}"
            futures.append(pool.submit(run_task, args, task, task_id, path.absolute().parent, config, credentials))
        results = [future.result() for future in futures]
    succeeded = sum(item["success"] for item in results)
    return {"mode": "batch", "total": len(results), "succeeded": succeeded, "failed": len(results) - succeeded, "results": results}


def main(argv=None, *, cwd=None, home=None):
    args, history = parse_args(sys.argv[1:] if argv is None else argv)
    cwd = Path.cwd() if cwd is None else cwd
    home = Path.home() if home is None else home
    credentials = {}
    try:
        credentials = load_credentials(cwd, home)
        config = load_config(cwd, home)
        if history:
            result = get_history(config.get("relay", {}).get("base_url"), credentials.get("IMAGE_RELAY_API_KEY"), args.page, args.page_size)
        elif args.batchfile:
            result = run_batch(args, cwd, config, credentials)
            print(f"Batch complete: {result['total']} total, {result['succeeded']} succeeded, {result['failed']} failed.", file=sys.stderr)
            for item in result["results"]:
                if item["error"]:
                    print(f"- {item['id']}: {item['error']}", file=sys.stderr)
        else:
            result = run_task(args, {}, "image", cwd, config, credentials)
            if not result["success"]:
                print(result["error"], file=sys.stderr)
                return 1
            result["savedImage"] = result["outputPath"]
        if history or args.json:
            print(json.dumps(result, indent=2, ensure_ascii=False))
        elif not args.batchfile:
            print(result["outputPath"])
        return int(bool(result.get("failed")))
    except (ApiError, ValueError, OSError) as error:
        print(redact(str(error), credentials.values()), file=sys.stderr)
        return 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
