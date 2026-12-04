from __future__ import annotations

import ctypes
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

from app.paths import get_app_bundle_path, get_singbox_bin, get_xray_bin

_SW_HIDE = 0
_SEE_MASK_NOCLOSEPROCESS = 0x00000040
_WAIT_TIMEOUT = 0x00000102
_ERROR_CANCELLED = 1223
_CREATE_NO_WINDOW = 0x08000000


def _validate_port(port: Any) -> int:
    try:
        p = int(port)
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid port number") from exc
    if p < 1 or p > 65535:
        raise ValueError("Port must be between 1 and 65535")
    return p


def _build_windows_firewall_ps(port: int) -> str:
    return (
        "$ErrorActionPreference = 'Stop'; "
        f"$p = {int(port)}; "
        "foreach ($proto in 'TCP','UDP') { "
        "$name = \"NodeFlowPC LAN $p $proto\"; "
        "Remove-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue; "
        "New-NetFirewallRule -DisplayName $name -Direction Inbound -Protocol $proto "
        "-LocalPort $p -Action Allow -Profile Private | Out-Null "
        "}"
    )


def _is_windows_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _run_windows_elevated_ps(ps_cmd: str, *, timeout_ms: int = 30000) -> dict[str, Any]:
    """Execute a PowerShell command on Windows, requesting UAC elevation if needed."""
    args = [
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-WindowStyle",
        "Hidden",
        "-Command",
        ps_cmd,
    ]
    if _is_windows_admin():
        proc = subprocess.run(
            ["powershell.exe", *args],
            capture_output=True,
            text=True,
            timeout=max(5, timeout_ms // 1000),
            creationflags=_CREATE_NO_WINDOW,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()
            return {"ok": False, "error": err or f"PowerShell exited with code {proc.returncode}"}
        return {"ok": True}

    from ctypes import wintypes

    class SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("fMask", wintypes.ULONG),
            ("hwnd", wintypes.HWND),
            ("lpVerb", wintypes.LPCWSTR),
            ("lpFile", wintypes.LPCWSTR),
            ("lpParameters", wintypes.LPCWSTR),
            ("lpDirectory", wintypes.LPCWSTR),
            ("nShow", ctypes.c_int),
            ("hInstApp", wintypes.HINSTANCE),
            ("lpIDList", ctypes.c_void_p),
            ("lpClass", wintypes.LPCWSTR),
            ("hkeyClass", wintypes.HKEY),
            ("dwHotKey", wintypes.DWORD),
            ("hIconOrMonitor", wintypes.HANDLE),
            ("hProcess", wintypes.HANDLE),
        ]

    params = subprocess.list2cmdline(args)
    sei = SHELLEXECUTEINFOW()
    sei.cbSize = ctypes.sizeof(SHELLEXECUTEINFOW)
    sei.fMask = _SEE_MASK_NOCLOSEPROCESS
    sei.lpVerb = "runas"
    sei.lpFile = "powershell.exe"
    sei.lpParameters = params
    sei.nShow = _SW_HIDE

    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    ok = shell32.ShellExecuteExW(ctypes.byref(sei))
    if not ok:
        err_code = ctypes.get_last_error()
        if err_code == _ERROR_CANCELLED:
            return {"ok": False, "cancelled": True, "error": "UAC prompt was cancelled"}
        return {"ok": False, "error": f"ShellExecuteExW failed (error {err_code})"}

    h_proc = sei.hProcess
    if not h_proc:
        return {"ok": True}

    try:
        wait_res = kernel32.WaitForSingleObject(h_proc, timeout_ms)
        if wait_res == _WAIT_TIMEOUT:
            return {"ok": False, "error": "Firewall rule creation timed out"}
        exit_code = wintypes.DWORD(0)
        if not kernel32.GetExitCodeProcess(h_proc, ctypes.byref(exit_code)):
            return {"ok": False, "error": "Failed to read PowerShell exit code"}
        if exit_code.value != 0:
            return {"ok": False, "error": f"Firewall command exited with code {exit_code.value}"}
        return {"ok": True}
    finally:
        kernel32.CloseHandle(h_proc)


def _macos_firewall_targets() -> list[Path]:
    targets: list[Path] = []
    for p in (get_xray_bin(), get_singbox_bin()):
        if p.exists():
            targets.append(p)
    app_bundle = get_app_bundle_path()
    if app_bundle and app_bundle.exists():
        targets.append(app_bundle)
    return targets


def _escape_applescript_str(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def _open_macos_firewall() -> dict[str, Any]:
    fw_bin = "/usr/libexec/ApplicationFirewall/socketfilterfw"
    try:
        state_proc = subprocess.run(
            [fw_bin, "--getglobalstate"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        state_out = f"{state_proc.stdout}\n{state_proc.stderr}".lower()
        if state_proc.returncode == 0 and ("disabled" in state_out or "state = 0" in state_out):
            return {"ok": True, "already_open": True}
    except Exception:
        pass

    targets = _macos_firewall_targets()
    if not targets:
        return {"ok": False, "error": "Core binaries not found for macOS firewall"}

    cmds = []
    for target in targets:
        qt = shlex.quote(str(target))
        cmds.append(f"{shlex.quote(fw_bin)} --add {qt} && {shlex.quote(fw_bin)} --unblockapp {qt}")
    shell_script = " ; ".join(cmds)
    osa_expr = f'do shell script "{_escape_applescript_str(shell_script)}" with administrator privileges'

    proc = subprocess.run(
        ["osascript", "-e", osa_expr],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        low = err.lower()
        if "user canceled" in low or "-128" in low:
            return {"ok": False, "cancelled": True, "error": "Administrator prompt was cancelled"}
        return {"ok": False, "error": err or f"osascript exited with code {proc.returncode}"}
    return {"ok": True, "already_open": False}


def open_lan_port_in_firewall(port: Any) -> dict[str, Any]:
    """Open or allow a LAN proxy port in the OS firewall (Windows & macOS)."""
    p = _validate_port(port)

    if sys.platform == "win32":
        res = _run_windows_elevated_ps(_build_windows_firewall_ps(p))
        return {"platform": "windows", "port": p, **res}

    if sys.platform == "darwin":
        res = _open_macos_firewall()
        return {"platform": "macos", "port": p, **res}

    return {
        "ok": False,
        "platform": sys.platform,
        "port": p,
        "error": f"Automatic firewall setup is not supported on {sys.platform}",
    }
