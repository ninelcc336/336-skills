import math
import re


SIZE_MATRIX = {
    "1k": {
        "1:1": "1024x1024", "3:2": "1536x1024", "2:3": "1024x1536", "16:9": "1536x864",
        "9:16": "864x1536", "4:3": "1344x1008", "3:4": "1008x1344", "3:1": "2016x672",
        "1:3": "672x2016", "21:9": "1536x656", "9:21": "656x1536", "5:4": "1280x1024", "4:5": "1024x1280",
    },
    "2k": {
        "1:1": "2048x2048", "3:2": "2048x1360", "2:3": "1360x2048", "16:9": "2048x1152",
        "9:16": "1152x2048", "4:3": "2048x1536", "3:4": "1536x2048", "3:1": "3072x1024",
        "1:3": "1024x3072", "21:9": "2048x880", "9:21": "880x2048", "5:4": "2048x1648", "4:5": "1648x2048",
    },
    "4k": {
        "1:1": "2880x2880", "3:2": "3520x2352", "2:3": "2352x3520", "16:9": "3840x2160",
        "9:16": "2160x3840", "4:3": "3312x2480", "3:4": "2480x3312", "3:1": "3840x1280",
        "1:3": "1280x3840", "21:9": "3840x1648", "9:21": "1648x3840", "5:4": "3200x2560", "4:5": "2560x3200",
    },
}


def validate_pixel_size(value):
    match = re.fullmatch(r"([0-9]+)\s*[xX]\s*([0-9]+)", value.strip())
    if not match or not all(0 < int(part) < 2**53 for part in match.groups()):
        raise ValueError(f"Invalid --size: {value}. Expected a positive <width>x<height>.")
    return "x".join(str(int(part)) for part in match.groups())


def validate_resolution(value):
    resolution = value.strip().lower()
    if resolution not in SIZE_MATRIX:
        raise ValueError(f"Invalid resolution: {value}. Expected 1K, 2K, or 4K.")
    return resolution


def resolve_size(size, aspect_ratio, quality, resolution):
    if size:
        return size
    if not aspect_ratio:
        return SIZE_MATRIX.get(resolution or ("2k" if quality == "2k" else "1k"))["1:1"]

    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?):\s*([0-9]+(?:\.[0-9]+)?)", aspect_ratio.strip())
    if not match:
        raise ValueError(f"Invalid --ar: {aspect_ratio}. Expected a positive ratio such as 16:9.")
    width, height = (float(part) for part in match.groups())
    if not all(math.isfinite(part) and part > 0 for part in (width, height)):
        raise ValueError(f"Invalid --ar: {aspect_ratio}. Expected a positive ratio such as 16:9.")
    if max(width, height) > min(width, height) * 3:
        raise ValueError(f"Invalid --ar: {aspect_ratio}. The aspect ratio must not exceed 3:1.")
    if resolution:
        matrix_size = SIZE_MATRIX[resolution].get(f"{width:g}:{height:g}")
        if matrix_size:
            return matrix_size

    long_edge = {"1k": 1536, "2k": 2048, "4k": 3840}.get(resolution, 2048 if quality == "2k" else 1024)
    short_ratio = min(width, height) / max(width, height)
    short_edge = math.floor(long_edge * short_ratio / 16 + 0.5) * 16
    while not resolution and long_edge * short_edge < 655_360:
        long_edge += 16
        short_edge = math.floor(long_edge * short_ratio / 16 + 0.5) * 16
    return f"{long_edge}x{short_edge}" if width >= height else f"{short_edge}x{long_edge}"
