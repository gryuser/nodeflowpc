from __future__ import annotations

import platform
import re
import sys

APP_NAME = "NodeFlowPC"
APP_SUBTITLE = "Proxy Client"
APP_TITLE = "NodeFlowPC — Proxy Client"
APP_VERSION = "1.1.10"
LITE_BUILD_TAG = "lite-v1.1.10-10"
DEFAULT_UPDATE_REPO = "gryuser/nodeflowpc"


def get_app_platform() -> str:
    """Return human-readable platform label for UI & API metadata."""
    if sys.platform == "win32":
        return "Python + Vue 3 · Windows 10/11 x64"
    if sys.platform == "darwin":
        arch = platform.machine().lower()
        if arch in ("arm64", "aarch64"):
            return "Python + Vue 3 · macOS (Apple Silicon)"
        return "Python + Vue 3 · macOS (Intel x64)"
    return f"Python + Vue 3 · {sys.platform}"


APP_PLATFORM = get_app_platform()


def parse_semver(version: str) -> tuple[int, ...]:
    """Parse version string like 'v1.2.3' or '1.10.0-beta' into integer tuple."""
    raw = str(version or "").strip()
    if raw.lower().startswith("v"):
        raw = raw[1:]
    # Drop prerelease/build metadata suffix for core numeric comparison
    core = re.split(r"[-+]", raw, maxsplit=1)[0].strip()
    if not core:
        return (0, 0, 0)
    nums: list[int] = []
    for part in core.split("."):
        m = re.match(r"(\d+)", part.strip())
        nums.append(int(m.group(1)) if m else 0)
    return tuple(nums) if nums else (0, 0, 0)


def is_newer_version(latest: str, current: str) -> bool:
    """Return True strictly when `latest` > `current` by SemVer numeric comparison."""
    a = parse_semver(latest)
    b = parse_semver(current)
    max_len = max(len(a), len(b))
    a_pad = a + (0,) * (max_len - len(a))
    b_pad = b + (0,) * (max_len - len(b))
    return a_pad > b_pad


def parse_lite_tag(tag: str) -> tuple[int, int, int, int]:
    """Parse Lite release tag like 'lite-v1.1.10-6' into (major, minor, patch, build)."""
    raw = str(tag or "").strip()
    if raw.lower().startswith("lite-"):
        raw = raw[5:]
    if raw.lower().startswith("v"):
        raw = raw[1:]
    parts = raw.split("-", 1)
    sem = parse_semver(parts[0])
    sem3 = (sem + (0, 0, 0))[:3]
    build_num = 0
    if len(parts) > 1:
        m = re.search(r"(\d+)", parts[1])
        if m:
            build_num = int(m.group(1))
    return (sem3[0], sem3[1], sem3[2], build_num)


def is_newer_lite_tag(latest_tag: str, current_tag: str) -> bool:
    """Return True strictly when `latest_tag` > `current_tag` for Lite releases."""
    return parse_lite_tag(latest_tag) > parse_lite_tag(current_tag)
