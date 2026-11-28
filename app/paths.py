from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def get_bundle_dir() -> Path:
    """Directory containing bundled read-only assets (ui/, bin/sing-box.exe)."""
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_app_home_dir() -> Path:
    """Writable directory for data/ and runtime/."""
    env_home = os.environ.get("NODEFLOWPC_HOME") or os.environ.get("NODEFLOW_HOME") or os.environ.get("PORTROUTER_HOME")
    if env_home:
        return Path(env_home).resolve()
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_ui_dir() -> Path:
    bundle_ui = get_bundle_dir() / "ui"
    if bundle_ui.exists():
        return bundle_ui
    return get_app_home_dir() / "ui"


def get_singbox_bin() -> Path:
    candidates = [
        get_bundle_dir() / "bin" / "sing-box.exe",
        get_app_home_dir() / "bin" / "sing-box.exe",
        Path(sys.executable).resolve().parent / "bin" / "sing-box.exe",
    ]
    for p in candidates:
        if p.exists():
            return p
    return candidates[0]


def get_xray_bin() -> Path:
    candidates = [
        get_bundle_dir() / "bin" / "xray.exe",
        get_app_home_dir() / "bin" / "xray.exe",
        Path(sys.executable).resolve().parent / "bin" / "xray.exe",
    ]
    for p in candidates:
        if p.exists():
            return p
    return candidates[0]


def get_data_dir() -> Path:
    d = get_app_home_dir() / "data"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_runtime_dir() -> Path:
    d = get_app_home_dir() / "runtime"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_state_path() -> Path:
    state_file = get_data_dir() / "state.json"
    # If running from dist\PortRouter\ and no local state exists yet, seed from project data/state.json if present
    if is_frozen() and not state_file.exists():
        dev_state = get_app_home_dir().parent.parent / "data" / "state.json"
        if dev_state.exists():
            try:
                shutil.copy2(dev_state, state_file)
            except OSError:
                pass
    return state_file


def get_config_path() -> Path:
    return get_runtime_dir() / "config.json"


def get_executable_command() -> str:
    """Command string used for Windows autostart registry entry."""
    if is_frozen():
        return f'"{Path(sys.executable).resolve()}" --minimized'
    pythonw = Path(sys.executable).resolve().parent / "pythonw.exe"
    exe = pythonw if pythonw.exists() else Path(sys.executable).resolve()
    main_py = get_app_home_dir() / "main.py"
    return f'"{exe}" "{main_py}" --minimized'
