from __future__ import annotations

import re

APP_NAME = "NodeFlowPC"
APP_SUBTITLE = "Proxy Client"
APP_TITLE = "NodeFlowPC — Proxy Client"
APP_VERSION = "1.0.0"
APP_PLATFORM = "Python + Vue 3 · Windows 10/11 x64"
DEFAULT_UPDATE_REPO = "gryuser/nodeflowpc"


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
