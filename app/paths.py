from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"
IS_MACOS = sys.platform == "darwin"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def is_onefile_build() -> bool:
    """True when running from a PyInstaller --onefile binary (extracted to temp _MEIPASS)."""
    if not is_frozen():
        return False
    meipass = getattr(sys, "_MEIPASS", None)
    if not meipass:
        return False
    try:
        exe_dir = Path(sys.executable).resolve().parent
        mei_dir = Path(meipass).resolve()
        return mei_dir != exe_dir and mei_dir.parent != exe_dir
    except Exception:
        return False


def get_app_install_dir() -> Path:
    """Directory where the application executable resides."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_app_bundle_path() -> Path | None:
    """Return path to `NodeFlowPC.app` when running as a frozen macOS app bundle."""
    if not (IS_MACOS and is_frozen()):
        return None
    exe = Path(sys.executable).resolve()
    for parent in exe.parents:
        if parent.suffix.lower() == ".app":
            return parent
    return None


def get_bundle_dir() -> Path:
    """Directory containing bundled read-only assets (ui/, bin/)."""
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
        if IS_MACOS:
            # macOS .app bundles in /Applications must not be written to; store user state in Application Support
            return Path.home() / "Library" / "Application Support" / "NodeFlowPC"
        exe_dir = Path(sys.executable).resolve().parent
        if is_onefile_build():
            # Portable override: if user explicitly placed data/ or portable.flag next to the .exe, use exe_dir
            if (exe_dir / "data").is_dir() or (exe_dir / "portable.flag").exists():
                return exe_dir
            base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
            if base:
                return Path(base) / "NodeFlowPC"
            return Path.home() / ".nodeflowpc"
        return exe_dir
    return Path(__file__).resolve().parent.parent


def get_ui_dir() -> Path:
    exe_dir = Path(sys.executable).resolve().parent
    candidates = [
        get_bundle_dir() / "ui",
        exe_dir.parent / "Resources" / "ui",
        get_app_home_dir() / "ui",
    ]
    for p in candidates:
        if p.exists():
            return p
    return candidates[0]


def _get_core_bin(base_name: str) -> Path:
    exe_name = f"{base_name}.exe" if IS_WINDOWS else base_name
    exe_dir = Path(sys.executable).resolve().parent
    candidates = [
        get_bundle_dir() / "bin" / exe_name,
        exe_dir.parent / "Resources" / "bin" / exe_name,
        get_app_home_dir() / "bin" / exe_name,
        exe_dir / "bin" / exe_name,
    ]
    for p in candidates:
        if p.exists():
            return p
    return candidates[0]


def get_singbox_bin() -> Path:
    return _get_core_bin("sing-box")


def get_xray_bin() -> Path:
    return _get_core_bin("xray")


def get_data_dir() -> Path:
    d = get_app_home_dir() / "data"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_runtime_dir() -> Path:
    d = get_app_home_dir() / "runtime"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_plugins_dir() -> Path:
    d = get_data_dir() / "plugins"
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


def get_executable_args(entry_script: str = "main.py") -> list[str]:
    """Argument list for OS autostart (Windows registry & macOS LaunchAgent)."""
    if is_frozen():
        return [str(Path(sys.executable).resolve()), "--minimized"]
    if IS_WINDOWS:
        pythonw = Path(sys.executable).absolute().parent / "pythonw.exe"
        exe = pythonw if pythonw.exists() else Path(sys.executable).absolute()
    else:
        exe = Path(sys.executable).absolute()
    main_py = Path(__file__).resolve().parent.parent / entry_script
    return [str(exe), str(main_py), "--minimized"]


def get_executable_command(entry_script: str = "main.py") -> str:
    """Command string used for Windows autostart registry entry."""
    args = get_executable_args(entry_script)
    if len(args) == 2:
        return f'"{args[0]}" {args[1]}'
    return f'"{args[0]}" "{args[1]}" {args[2]}'
