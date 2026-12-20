from __future__ import annotations

import datetime
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Callable

from .http_client import ProxyTarget, build_http_opener
from .paths import get_app_bundle_path, is_onefile_build
from .version import APP_NAME, APP_VERSION, LITE_BUILD_TAG, is_newer_lite_tag, is_newer_version

REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
ALLOWED_DOWNLOAD_PREFIXES = (
    "https://github.com/",
    "https://objects.githubusercontent.com/",
    "https://release-assets.githubusercontent.com/",
    "https://api.github.com/",
)

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


def _ps_quote(value: str) -> str:
    """Safely single-quote a string literal for PowerShell."""
    return "'" + str(value).replace("'", "''") + "'"


def _extract_mei_matchers(mei_dir: Path | str | None) -> tuple[str, str]:
    """Return normalized _MEIPASS full path and leaf dir name (if _MEI*) for scoped cleanup."""
    raw = str(mei_dir or "").strip()
    if not raw:
        return "", ""
    norm = raw.rstrip("\\/")
    leaf = norm.replace("\\", "/").rsplit("/", 1)[-1]
    mei_leaf = leaf.lower() if leaf.lower().startswith("_mei") else ""
    return norm, mei_leaf


def write_apply_update_script(
    ps1_path: Path,
    *,
    old_pid: int,
    src_dir: Path,
    app_dir: Path,
    zip_path: Path,
    stage_dir: Path,
    log_path: Path,
    wait_iterations: int = 10,
    launch_exe: bool = True,
    exe_name: str = "NodeFlowPC.exe",
    mei_dir: Path | str | None = None,
) -> Path:
    """
    Generate a 100% hidden UTF-8-with-BOM PowerShell self-updater script.
    UTF-8 BOM is mandatory so Windows PowerShell 5.1 handles Cyrillic paths cleanly.
    """
    launch_flag = "$true" if launch_exe else "$false"
    old_mei_dir, old_mei_leaf = _extract_mei_matchers(mei_dir)
    lines = [
        "$ErrorActionPreference = 'Continue'",
        f"$OldPid = {int(old_pid)}",
        f"$SrcDir = {_ps_quote(str(src_dir.resolve()))}",
        f"$AppDir = {_ps_quote(str(app_dir.resolve()))}",
        f"$OldMeiDir = {_ps_quote(old_mei_dir)}",
        f"$OldMeiLeaf = {_ps_quote(old_mei_leaf)}",
        f"$ZipPath = {_ps_quote(str(zip_path.resolve()))}",
        f"$StageDir = {_ps_quote(str(stage_dir.resolve()))}",
        f"$LogPath = {_ps_quote(str(log_path.resolve()))}",
        f"$SelfPath = {_ps_quote(str(ps1_path.resolve()))}",
        f"$WaitIters = {max(1, int(wait_iterations))}",
        f"$LaunchExe = {launch_flag}",
        "",
        "function Write-UpdateLog([string]$msg) {",
        "  try {",
        "    $ts = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'",
        "    $dir = Split-Path -Parent $LogPath",
        "    if ($dir -and -not (Test-Path $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }",
        "    Add-Content -Path $LogPath -Value \"[$ts] $msg\" -Encoding UTF8",
        "  } catch {}",
        "}",
        "",
        "Write-UpdateLog \"Starting update: OldPid=$OldPid Src=$SrcDir Dst=$AppDir\"",
        "",
        "# 1. Wait up to 5 seconds (10 x 500ms) for old process to exit cleanly",
        "for ($i = 1; $i -le $WaitIters; $i++) {",
        "  $p = Get-Process -Id $OldPid -ErrorAction SilentlyContinue",
        "  if (-not $p) {",
        "    Write-UpdateLog \"Old process $OldPid exited cleanly on check $i.\"",
        "    break",
        "  }",
        "  Start-Sleep -Milliseconds 500",
        "}",
        "",
        "# 2. Force-terminate old process & any bundled core binaries still locking $AppDir",
        "$stillAlive = Get-Process -Id $OldPid -ErrorAction SilentlyContinue",
        "if ($stillAlive) {",
        "  Write-UpdateLog \"Old process $OldPid still alive after timeout; force stopping.\"",
        "  Stop-Process -Id $OldPid -Force -ErrorAction SilentlyContinue",
        "  Start-Sleep -Milliseconds 400",
        "}",
        "try {",
        "  $normApp = $AppDir.TrimEnd('\\').ToLowerInvariant()",
        "  $normMei = if ($OldMeiDir) { $OldMeiDir.TrimEnd('\\').ToLowerInvariant() } else { '' }",
        "  $cores = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {",
        "    if (-not ($_.Name -match '^(xray|sing-box)\\.exe$')) { return $false }",
        "    if ($_.ParentProcessId -eq $OldPid) { return $true }",
        "    if (-not $_.ExecutablePath) { return $false }",
        "    $ep = $_.ExecutablePath.ToLowerInvariant()",
        "    if ($ep.StartsWith($normApp + '\\')) { return $true }",
        "    if ($normMei -and $ep.StartsWith($normMei + '\\')) { return $true }",
        "    if ($OldMeiLeaf -and ($ep -like ('*\\' + $OldMeiLeaf + '\\*'))) { return $true }",
        "    return $false",
        "  }",
        "  foreach ($c in $cores) {",
        "    Write-UpdateLog \"Stopping lingering core process $($c.Name) (PID $($c.ProcessId))\"",
        "    Stop-Process -Id $c.ProcessId -Force -ErrorAction SilentlyContinue",
        "  }",
        "} catch {",
        "  Write-UpdateLog \"Core cleanup warning: $_\"",
        "}",
        "Start-Sleep -Milliseconds 300",
        "",
        "# 3. Copy updated files via robocopy, strictly excluding user data/ and runtime/",
        "Write-UpdateLog 'Running robocopy /E /IS /IT /R:3 /W:1 /XD data runtime ...'",
        "$null = & robocopy $SrcDir $AppDir /E /IS /IT /R:3 /W:1 /XD data runtime /NFL /NDL /NJH /NJS /NP",
        "$rc = $LASTEXITCODE",
        "Write-UpdateLog \"robocopy exited with code $rc\"",
        "if ($rc -ge 8) {",
        "  Write-UpdateLog \"ERROR: robocopy failed with code $rc; aborting launch.\"",
        "  exit 1",
        "}",
        "",
        "# 4. Clean temporary update artifacts",
        "try { if (Test-Path $ZipPath) { Remove-Item -Path $ZipPath -Force -ErrorAction SilentlyContinue } } catch {}",
        "try { if (Test-Path $StageDir) { Remove-Item -Path $StageDir -Recurse -Force -ErrorAction SilentlyContinue } } catch {}",
        "",
        f"# 5. Launch updated {exe_name}",
        "if ($LaunchExe) {",
        f"  $exePath = Join-Path $AppDir {_ps_quote(exe_name)}",
        "  if (Test-Path $exePath) {",
        "    Write-UpdateLog \"Launching updated $exePath\"",
        "    Remove-Item Env:_MEIPASS2 -ErrorAction SilentlyContinue",
        "    Get-ChildItem Env: | Where-Object { $_.Name -like '_PYI_*' } | ForEach-Object { Remove-Item \"Env:$($_.Name)\" -ErrorAction SilentlyContinue }",
        "    $env:PYINSTALLER_RESET_ENVIRONMENT = '1'",
        "    Start-Process -FilePath $exePath -WorkingDirectory $AppDir",
        "  } else {",
        "    Write-UpdateLog \"WARNING: $exePath not found after robocopy.\"",
        "  }",
        "}",
        "Write-UpdateLog 'SUCCESS: Update applied cleanly.'",
        "try { if (Test-Path $SelfPath) { Remove-Item -Path $SelfPath -Force -ErrorAction SilentlyContinue } } catch {}",
    ]
    ps1_path.parent.mkdir(parents=True, exist_ok=True)
    # UTF-8 with BOM so Windows PowerShell 5.1 parses Cyrillic paths accurately
    ps1_path.write_bytes(("\r\n".join(lines) + "\r\n").encode("utf-8-sig"))
    return ps1_path


def write_onefile_apply_update_script(
    ps1_path: Path,
    *,
    old_pid: int,
    new_exe: Path,
    current_exe: Path,
    zip_path: Path,
    stage_dir: Path,
    log_path: Path,
    wait_iterations: int = 16,
    launch_exe: bool = True,
    mei_dir: Path | str | None = None,
) -> Path:
    """
    Generate a hidden UTF-8-with-BOM PowerShell self-updater for Windows --onefile binaries.
    Replaces `current_exe` strictly in-place (preserving exact filename & directory) via atomic rename.
    """
    launch_flag = "$true" if launch_exe else "$false"
    backup_exe = str(current_exe.resolve()) + ".old"
    old_mei_dir, old_mei_leaf = _extract_mei_matchers(mei_dir)
    lines = [
        "$ErrorActionPreference = 'Continue'",
        f"$OldPid = {int(old_pid)}",
        f"$NewExe = {_ps_quote(str(new_exe.resolve()))}",
        f"$CurrentExe = {_ps_quote(str(current_exe.resolve()))}",
        f"$BackupExe = {_ps_quote(backup_exe)}",
        f"$WorkDir = {_ps_quote(str(current_exe.resolve().parent))}",
        f"$OldMeiDir = {_ps_quote(old_mei_dir)}",
        f"$OldMeiLeaf = {_ps_quote(old_mei_leaf)}",
        f"$ZipPath = {_ps_quote(str(zip_path.resolve()))}",
        f"$StageDir = {_ps_quote(str(stage_dir.resolve()))}",
        f"$LogPath = {_ps_quote(str(log_path.resolve()))}",
        f"$SelfPath = {_ps_quote(str(ps1_path.resolve()))}",
        f"$WaitIters = {max(1, int(wait_iterations))}",
        f"$LaunchExe = {launch_flag}",
        "",
        "function Write-UpdateLog([string]$msg) {",
        "  try {",
        "    $ts = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'",
        "    $dir = Split-Path -Parent $LogPath",
        "    if ($dir -and -not (Test-Path $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }",
        "    Add-Content -Path $LogPath -Value \"[$ts] $msg\" -Encoding UTF8",
        "  } catch {}",
        "}",
        "",
        "Write-UpdateLog \"Starting onefile in-place update: OldPid=$OldPid Target=$CurrentExe\"",
        "",
        "# 1. Wait for old process to exit cleanly",
        "for ($i = 1; $i -le $WaitIters; $i++) {",
        "  $p = Get-Process -Id $OldPid -ErrorAction SilentlyContinue",
        "  if (-not $p) { break }",
        "  Start-Sleep -Milliseconds 350",
        "}",
        "if (Get-Process -Id $OldPid -ErrorAction SilentlyContinue) {",
        "  Stop-Process -Id $OldPid -Force -ErrorAction SilentlyContinue",
        "  Start-Sleep -Milliseconds 350",
        "}",
        "",
        "# 2. Stop only lingering core binaries spawned by THIS process or its own _MEI temp dir",
        "try {",
        "  $normMei = if ($OldMeiDir) { $OldMeiDir.TrimEnd('\\').ToLowerInvariant() } else { '' }",
        "  $cores = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {",
        "    if (-not ($_.Name -match '^(xray|sing-box)\\.exe$')) { return $false }",
        "    if ($_.ParentProcessId -eq $OldPid) { return $true }",
        "    if (-not $_.ExecutablePath) { return $false }",
        "    $ep = $_.ExecutablePath.ToLowerInvariant()",
        "    if ($normMei -and $ep.StartsWith($normMei + '\\')) { return $true }",
        "    if ($OldMeiLeaf -and ($ep -like ('*\\' + $OldMeiLeaf + '\\*'))) { return $true }",
        "    return $false",
        "  }",
        "  foreach ($c in $cores) {",
        "    Stop-Process -Id $c.ProcessId -Force -ErrorAction SilentlyContinue",
        "  }",
        "} catch {}",
        "Start-Sleep -Milliseconds 250",
        "",
        "# 3. Replace current_exe strictly in-place (rename old -> .old, move new -> current)",
        "if (Test-Path -LiteralPath $BackupExe) {",
        "  Remove-Item -LiteralPath $BackupExe -Force -ErrorAction SilentlyContinue",
        "}",
        "$swapped = $false",
        "for ($attempt = 1; $attempt -le 8; $attempt++) {",
        "  try {",
        "    if (Test-Path -LiteralPath $CurrentExe) {",
        "      Move-Item -LiteralPath $CurrentExe -Destination $BackupExe -Force -ErrorAction Stop",
        "    }",
        "    Move-Item -LiteralPath $NewExe -Destination $CurrentExe -Force -ErrorAction Stop",
        "    $swapped = $true",
        "    break",
        "  } catch {",
        "    Write-UpdateLog \"Swap attempt $attempt failed: $_\"",
        "    Start-Sleep -Milliseconds 400",
        "  }",
        "}",
        "if (-not $swapped) {",
        "  Write-UpdateLog 'ERROR: Could not replace executable; restoring backup if needed.'",
        "  if ((-not (Test-Path -LiteralPath $CurrentExe)) -and (Test-Path -LiteralPath $BackupExe)) {",
        "    Move-Item -LiteralPath $BackupExe -Destination $CurrentExe -Force -ErrorAction SilentlyContinue",
        "  }",
        "  exit 1",
        "}",
        "",
        "# 4. Clean staging files & old backup",
        "try { if (Test-Path -LiteralPath $BackupExe) { Remove-Item -LiteralPath $BackupExe -Force -ErrorAction SilentlyContinue } } catch {}",
        "try { if (Test-Path -LiteralPath $ZipPath) { Remove-Item -LiteralPath $ZipPath -Force -ErrorAction SilentlyContinue } } catch {}",
        "try { if (Test-Path -LiteralPath $StageDir) { Remove-Item -LiteralPath $StageDir -Recurse -Force -ErrorAction SilentlyContinue } } catch {}",
        "",
        "# 5. Launch updated executable at the exact same path",
        "if ($LaunchExe -and (Test-Path -LiteralPath $CurrentExe)) {",
        "  Write-UpdateLog \"Launching updated $CurrentExe\"",
        "  Remove-Item Env:_MEIPASS2 -ErrorAction SilentlyContinue",
        "  Get-ChildItem Env: | Where-Object { $_.Name -like '_PYI_*' } | ForEach-Object { Remove-Item \"Env:$($_.Name)\" -ErrorAction SilentlyContinue }",
        "  $env:PYINSTALLER_RESET_ENVIRONMENT = '1'",
        "  Start-Process -FilePath $CurrentExe -WorkingDirectory $WorkDir",
        "}",
        "Write-UpdateLog 'SUCCESS: Onefile update applied cleanly.'",
        "try { if (Test-Path -LiteralPath $SelfPath) { Remove-Item -LiteralPath $SelfPath -Force -ErrorAction SilentlyContinue } } catch {}",
    ]
    ps1_path.parent.mkdir(parents=True, exist_ok=True)
    ps1_path.write_bytes(("\r\n".join(lines) + "\r\n").encode("utf-8-sig"))
    return ps1_path


def _clean_updater_env() -> dict[str, str]:
    """Strip PyInstaller bootstrap vars so the restarted exe unpacks a fresh _MEI dir."""
    env = {
        k: v
        for k, v in os.environ.items()
        if k != "_MEIPASS2" and not k.startswith("_PYI_")
    }
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def launch_apply_update_script(ps1_path: Path) -> subprocess.Popen[bytes]:
    """Launch PowerShell updater completely hidden (CREATE_NO_WINDOW, NO DETACHED_PROCESS)."""
    return subprocess.Popen(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-WindowStyle",
            "Hidden",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ps1_path),
        ],
        env=_clean_updater_env(),
        creationflags=CREATE_NO_WINDOW,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )


def write_macos_apply_update_script(
    sh_path: Path,
    *,
    old_pid: int,
    src_app: Path,
    dst_app: Path,
    zip_path: Path,
    stage_dir: Path,
    log_path: Path,
    wait_iterations: int = 10,
    launch_app: bool = True,
) -> Path:
    """Generate a detached POSIX shell script to replace NodeFlowPC.app safely on macOS."""
    launch_val = "1" if launch_app else "0"
    lines = [
        "#!/bin/bash",
        "set -u",
        f"OLD_PID={int(old_pid)}",
        f"SRC_APP={shlex.quote(str(src_app.resolve()))}",
        f"DST_APP={shlex.quote(str(dst_app.resolve()))}",
        f"ZIP_PATH={shlex.quote(str(zip_path.resolve()))}",
        f"STAGE_DIR={shlex.quote(str(stage_dir.resolve()))}",
        f"LOG_PATH={shlex.quote(str(log_path.resolve()))}",
        f"SELF_PATH={shlex.quote(str(sh_path.resolve()))}",
        f"WAIT_ITERS={max(1, int(wait_iterations))}",
        f"LAUNCH_APP={launch_val}",
        "",
        "log() {",
        "  mkdir -p \"$(dirname \"$LOG_PATH\")\" 2>/dev/null || true",
        "  printf '[%s] %s\\n' \"$(date '+%Y-%m-%d %H:%M:%S')\" \"$1\" >> \"$LOG_PATH\" 2>/dev/null || true",
        "}",
        "",
        "log \"Starting macOS update: OldPid=$OLD_PID Src=$SRC_APP Dst=$DST_APP\"",
        "for ((i=1; i<=WAIT_ITERS; i++)); do",
        "  if ! kill -0 \"$OLD_PID\" 2>/dev/null; then",
        "    log \"Old process $OLD_PID exited cleanly on check $i.\"",
        "    break",
        "  fi",
        "  sleep 0.5",
        "done",
        "",
        "if kill -0 \"$OLD_PID\" 2>/dev/null; then",
        "  log \"Force stopping $OLD_PID...\"",
        "  kill -9 \"$OLD_PID\" 2>/dev/null || true",
        "  sleep 0.4",
        "fi",
        "",
        "pkill -f \"$DST_APP/Contents/.*(xray|sing-box)\" 2>/dev/null || true",
        "sleep 0.2",
        "",
        "rm -rf \"$DST_APP.new\" 2>/dev/null || true",
        "if command -v ditto >/dev/null 2>&1; then",
        "  ditto \"$SRC_APP\" \"$DST_APP.new\"",
        "else",
        "  cp -R \"$SRC_APP\" \"$DST_APP.new\"",
        "fi",
        "rc=$?",
        "if [ \"$rc\" -ne 0 ] || [ ! -d \"$DST_APP.new\" ]; then",
        "  log \"ERROR: failed to stage updated app bundle (code=$rc)\"",
        "  exit 1",
        "fi",
        "rm -rf \"$DST_APP\" && mv \"$DST_APP.new\" \"$DST_APP\"",
        "xattr -dr com.apple.quarantine \"$DST_APP\" 2>/dev/null || true",
        "",
        "rm -f \"$ZIP_PATH\" 2>/dev/null || true",
        "rm -rf \"$STAGE_DIR\" 2>/dev/null || true",
        "",
        "if [ \"$LAUNCH_APP\" = \"1\" ] && [ -d \"$DST_APP\" ]; then",
        "  log \"Launching updated $DST_APP\"",
        "  open -n \"$DST_APP\" >/dev/null 2>&1 || true",
        "fi",
        "log \"SUCCESS: Update applied cleanly.\"",
        "rm -f \"$SELF_PATH\" 2>/dev/null || true",
    ]
    sh_path.parent.mkdir(parents=True, exist_ok=True)
    sh_path.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    try:
        os.chmod(sh_path, 0o755)
    except OSError:
        pass
    return sh_path


def launch_macos_apply_update_script(sh_path: Path) -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        ["/bin/bash", str(sh_path)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        close_fds=True,
    )


def validate_repo_slug(repo: str) -> str:
    clean = str(repo or "").strip().strip("/")
    if not REPO_RE.fullmatch(clean):
        raise ValueError("Репозиторий должен быть в формате owner/repo (например gryuser/nodeflowpc)")
    return clean


def select_release_asset(
    assets: list[dict[str, Any]],
    platform_name: str | None = None,
    arch: str | None = None,
) -> dict[str, Any] | None:
    """Pick the best platform-specific asset from GitHub Release assets."""
    if not isinstance(assets, list):
        return None
    plat = (platform_name or sys.platform).lower()
    mach = (arch or platform.machine()).lower()
    is_mac = plat == "darwin"
    is_arm64 = mach in ("arm64", "aarch64")

    allowed_exts = (".zip", ".dmg") if is_mac else (".zip",)
    candidates = [
        a
        for a in assets
        if isinstance(a, dict)
        and str(a.get("name") or "").lower().endswith(allowed_exts)
        and str(a.get("browser_download_url") or "").startswith("https://")
    ]
    if not candidates:
        return None

    def score(a: dict[str, Any]) -> int:
        name = str(a.get("name") or "").lower()
        s = 0
        if "source" in name:
            s -= 50
        if is_mac:
            if "macos" in name or "darwin" in name:
                s += 20
            elif not name.endswith(".dmg"):
                s -= 100
            if "win64" in name or "windows" in name or "win-x64" in name:
                s -= 100
            if is_arm64:
                if "arm64" in name or "apple-silicon" in name or "aarch64" in name:
                    s += 15
                elif "x64" in name or "amd64" in name or "x86_64" in name or "intel" in name:
                    s -= 30
            else:
                if "x64" in name or "amd64" in name or "x86_64" in name or "intel" in name:
                    s += 15
                elif "arm64" in name or "apple-silicon" in name or "aarch64" in name:
                    s -= 30
            # Prefer .zip for in-app 1-click update, .dmg as fallback
            if name.endswith(".zip"):
                s += 5
            elif name.endswith(".dmg"):
                s += 2
        else:
            if "win64" in name or "windows" in name or "win-x64" in name:
                s += 20
            if "macos" in name or "darwin" in name or name.endswith(".dmg"):
                s -= 100
            if "x64" in name or "amd64" in name:
                s += 3

        if "nodeflowpc" in name:
            s += 6
        elif "nodeflow" in name:
            s += 4
        return s

    candidates.sort(key=score, reverse=True)
    best = candidates[0]
    if score(best) < 0:
        return None
    return best


def parse_github_release_payload(
    data: dict[str, Any],
    repo: str,
    current_version: str,
    checked_at: str | None = None,
) -> dict[str, Any]:
    tag = str(data.get("tag_name") or "").strip()
    latest_ver = tag.lstrip("vV") if tag else ""
    asset = select_release_asset(data.get("assets") or [])
    newer = bool(latest_ver and is_newer_version(latest_ver, current_version))
    return {
        "ok": True,
        "status": "update_available" if newer else "up_to_date",
        "message": (
            f"Доступна новая версия v{latest_ver}!"
            if newer
            else f"Установлена актуальная версия v{current_version}"
        ),
        "current_version": current_version,
        "latest_version": latest_ver or current_version,
        "tag_name": tag,
        "release_name": str(data.get("name") or tag or ""),
        "changelog": str(data.get("body") or "").strip(),
        "html_url": str(data.get("html_url") or f"https://github.com/{repo}/releases"),
        "download_url": str(asset.get("browser_download_url")) if asset else None,
        "asset_name": str(asset.get("name")) if asset else None,
        "asset_size": int(asset.get("size") or 0) if asset else 0,
        "repo": repo,
        "checked_at": checked_at or datetime.datetime.now().strftime("%H:%M:%S"),
    }


def _open_url_with_fallback(
    url: str,
    headers: dict[str, str],
    timeout: float,
    proxy_port: ProxyTarget | None = None,
) -> tuple[int, bytes]:
    """
    Perform HTTP GET directly, falling back to local mixed proxy port ONLY on network errors
    (HTTP status errors like 404 are returned cleanly without unnecessary proxy retry).
    """
    attempts: list[ProxyTarget | None] = [None]
    if proxy_port is not None:
        attempts.append(proxy_port)

    last_err: Exception | None = None
    for p_port in attempts:
        try:
            req = urllib.request.Request(url, headers=headers)
            opener = build_http_opener(p_port)
            with opener.open(req, timeout=timeout) as resp:
                return int(resp.getcode() or 200), resp.read()
        except urllib.error.HTTPError as http_err:
            # Real HTTP response from GitHub (404, 403, etc.) — no need to retry via proxy
            body = b""
            try:
                body = http_err.read()
            except Exception:
                pass
            return int(http_err.code), body
        except Exception as exc:
            last_err = exc
            continue

    raise RuntimeError(f"Сетевая ошибка при подключении к GitHub: {last_err}")


def check_github_release(
    repo: str,
    current_version: str = APP_VERSION,
    proxy_port: ProxyTarget | None = None,
) -> dict[str, Any]:
    clean_repo = validate_repo_slug(repo)
    checked_at = datetime.datetime.now().strftime("%H:%M:%S")
    url = f"https://api.github.com/repos/{clean_repo}/releases/latest"
    headers = {
        "User-Agent": f"{APP_NAME}/{current_version}",
        "Accept": "application/vnd.github+json",
    }

    try:
        code, raw = _open_url_with_fallback(url, headers=headers, timeout=8.0, proxy_port=proxy_port)
    except Exception as exc:
        return {
            "ok": False,
            "status": "error",
            "message": str(exc),
            "current_version": current_version,
            "latest_version": None,
            "repo": clean_repo,
            "checked_at": checked_at,
        }

    if code == 404:
        return {
            "ok": True,
            "status": "not_published",
            "message": "Репозиторий обновлений ещё не опубликован на GitHub",
            "current_version": current_version,
            "latest_version": None,
            "html_url": f"https://github.com/{clean_repo}/releases",
            "repo": clean_repo,
            "checked_at": checked_at,
        }

    if code != 200:
        detail = raw.decode("utf-8", errors="replace")[:160]
        return {
            "ok": False,
            "status": "error",
            "message": f"GitHub API вернул HTTP {code}: {detail}",
            "current_version": current_version,
            "latest_version": None,
            "repo": clean_repo,
            "checked_at": checked_at,
        }

    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        return {
            "ok": False,
            "status": "error",
            "message": f"Некорректный JSON от GitHub API: {exc}",
            "current_version": current_version,
            "latest_version": None,
            "repo": clean_repo,
            "checked_at": checked_at,
        }

    return parse_github_release_payload(data, repo=clean_repo, current_version=current_version, checked_at=checked_at)


def check_github_lite_release(
    repo: str,
    current_tag: str = LITE_BUILD_TAG,
    proxy_port: ProxyTarget | None = None,
) -> dict[str, Any]:
    """Check latest GitHub release/pre-release with tag starting with 'lite-'."""
    clean_repo = validate_repo_slug(repo)
    checked_at = datetime.datetime.now().strftime("%H:%M:%S")
    url = f"https://api.github.com/repos/{clean_repo}/releases?per_page=20"
    headers = {
        "User-Agent": f"{APP_NAME}-Lite/{current_tag}",
        "Accept": "application/vnd.github+json",
    }

    try:
        code, raw = _open_url_with_fallback(url, headers=headers, timeout=8.0, proxy_port=proxy_port)
    except Exception as exc:
        return {
            "ok": False,
            "status": "error",
            "message": str(exc),
            "current_version": current_tag,
            "latest_version": None,
            "repo": clean_repo,
            "checked_at": checked_at,
        }

    if code != 200:
        detail = raw.decode("utf-8", errors="replace")[:160]
        return {
            "ok": False,
            "status": "error",
            "message": f"GitHub API HTTP {code}: {detail}",
            "current_version": current_tag,
            "latest_version": None,
            "repo": clean_repo,
            "checked_at": checked_at,
        }

    try:
        releases = json.loads(raw.decode("utf-8", errors="replace"))
    except Exception as exc:
        return {
            "ok": False,
            "status": "error",
            "message": f"Invalid JSON from GitHub API: {exc}",
            "current_version": current_tag,
            "latest_version": None,
            "repo": clean_repo,
            "checked_at": checked_at,
        }

    lite_releases = [
        r
        for r in (releases if isinstance(releases, list) else [])
        if isinstance(r, dict)
        and not r.get("draft")
        and str(r.get("tag_name") or "").strip().lower().startswith("lite-")
    ]
    if not lite_releases:
        return {
            "ok": True,
            "status": "not_published",
            "message": "Lite releases not published yet",
            "current_version": current_tag,
            "latest_version": current_tag,
            "html_url": f"https://github.com/{clean_repo}/releases",
            "repo": clean_repo,
            "checked_at": checked_at,
        }

    # Pick highest Lite tag by numeric comparison
    best = max(lite_releases, key=lambda r: parse_lite_tag_safe(str(r.get("tag_name") or "")))
    tag = str(best.get("tag_name") or "").strip()
    asset = select_release_asset(best.get("assets") or [])
    newer = bool(tag and is_newer_lite_tag(tag, current_tag))
    return {
        "ok": True,
        "status": "update_available" if newer else "up_to_date",
        "message": (
            f"Доступно обновление {tag}!"
            if newer
            else f"Установлена актуальная версия {current_tag}"
        ),
        "current_version": current_tag,
        "latest_version": tag or current_tag,
        "tag_name": tag,
        "release_name": str(best.get("name") or tag or ""),
        "changelog": str(best.get("body") or "").strip(),
        "html_url": str(best.get("html_url") or f"https://github.com/{clean_repo}/releases"),
        "download_url": str(asset.get("browser_download_url")) if asset else None,
        "asset_name": str(asset.get("name")) if asset else None,
        "asset_size": int(asset.get("size") or 0) if asset else 0,
        "repo": clean_repo,
        "checked_at": checked_at,
    }


def parse_lite_tag_safe(tag: str) -> tuple[int, int, int, int]:
    from .version import parse_lite_tag
    return parse_lite_tag(tag)


def _verify_zip_paths_safe(zip_path: Path, dest_dir: Path) -> None:
    dest_root = dest_dir.resolve()
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            member_path = Path(info.filename)
            if member_path.is_absolute() or ".." in member_path.parts:
                raise ValueError(f"Обнаружен небезопасный путь в архиве (Zip Slip): {info.filename}")
            target = (dest_root / member_path).resolve()
            try:
                target.relative_to(dest_root)
            except ValueError as exc:
                raise ValueError(f"Выход пути за пределы папки распаковки (Zip Slip): {info.filename}") from exc


def safe_extract_zip(zip_path: Path, dest_dir: Path) -> None:
    """Extract ZIP archive with strict Zip Slip path traversal protection."""
    dest_root = dest_dir.resolve()
    dest_root.mkdir(parents=True, exist_ok=True)
    _verify_zip_paths_safe(zip_path, dest_root)

    if sys.platform == "darwin" and shutil.which("ditto"):
        res = subprocess.run(["ditto", "-x", "-k", str(zip_path), str(dest_root)], capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"Ошибка распаковки ditto: {res.stderr.strip()}")
        return

    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            target = (dest_root / Path(info.filename)).resolve()
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)


def stage_update_from_zip(
    download_url: str,
    app_dir: Path,
    runtime_dir: Path,
    proxy_port: ProxyTarget | None = None,
    version: str | None = None,
    exe_name: str = "NodeFlowPC.exe",
    app_bundle_name: str = "NodeFlowPC.app",
) -> dict[str, Any]:
    """Download and extract update archive into runtime/update_stage without stopping VPN or closing the app."""
    if not getattr(sys, "frozen", False):
        return {
            "ok": False,
            "error": "Автообновление работает в собранном приложении. В dev-режиме обновитесь через git pull.",
        }

    clean_url = str(download_url or "").strip()
    if not clean_url.startswith(ALLOWED_DOWNLOAD_PREFIXES):
        return {
            "ok": False,
            "error": "Недопустимый URL загрузки обновления (разрешены только официальные URL GitHub Releases).",
        }

    if sys.platform == "darwin" and clean_url.lower().split("?")[0].endswith(".dmg"):
        return {
            "ok": False,
            "error": "Найден .dmg установщик без .zip-архива автообновления. Скачайте .dmg со страницы релиза.",
        }

    runtime_dir.mkdir(parents=True, exist_ok=True)
    zip_path = runtime_dir / "update_pkg.zip"
    stage_dir = runtime_dir / "update_stage"

    headers = {
        "User-Agent": f"{APP_NAME}/{APP_VERSION}",
        "Accept": "application/octet-stream",
    }
    code, payload = _open_url_with_fallback(clean_url, headers=headers, timeout=60.0, proxy_port=proxy_port)
    if code != 200 or not payload:
        return {"ok": False, "error": f"Не удалось скачать архив обновления (HTTP {code})"}

    if stage_dir.exists():
        shutil.rmtree(stage_dir, ignore_errors=True)
    if clean_url.lower().split("?")[0].endswith(".exe"):
        stage_dir.mkdir(parents=True, exist_ok=True)
        (stage_dir / exe_name).write_bytes(payload)
    else:
        zip_path.write_bytes(payload)
        safe_extract_zip(zip_path, stage_dir)

    if sys.platform == "darwin":
        dst_bundle = app_dir.resolve() if app_dir.suffix.lower() == ".app" else get_app_bundle_path()
        if not dst_bundle or not dst_bundle.exists():
            return {"ok": False, "error": f"Не найден пакет {app_bundle_name} для автообновления."}
        app_matches = list(stage_dir.rglob(app_bundle_name))
        if not app_matches:
            return {"ok": False, "error": f"В архиве обновления не найден {app_bundle_name}"}
    else:
        exe_matches = list(stage_dir.rglob(exe_name))
        if not exe_matches:
            return {"ok": False, "error": f"В архиве обновления не найден {exe_name}"}

    return {
        "ok": True,
        "staged": True,
        "version": str(version or ""),
        "message": "Обновление скачано и готово к установке. Перезапустите NodeFlowPC, когда будете готовы.",
    }


def apply_staged_update(
    app_dir: Path,
    runtime_dir: Path,
    on_before_restart: Callable[[], None] | None = None,
    exe_name: str = "NodeFlowPC.exe",
    app_bundle_name: str = "NodeFlowPC.app",
) -> dict[str, Any]:
    """Launch apply_update script for an already staged update and restart the application."""
    if not getattr(sys, "frozen", False):
        return {
            "ok": False,
            "error": "Автообновление работает в собранном приложении. В dev-режиме обновитесь через git pull.",
        }

    zip_path = runtime_dir / "update_pkg.zip"
    stage_dir = runtime_dir / "update_stage"
    log_path = runtime_dir / "update.log"
    if not stage_dir.exists():
        return {"ok": False, "error": "Обновление ещё не скачано. Сначала скачайте архив."}

    pid = os.getpid()

    if sys.platform == "darwin":
        dst_bundle = app_dir.resolve() if app_dir.suffix.lower() == ".app" else get_app_bundle_path()
        if not dst_bundle or not dst_bundle.exists():
            return {"ok": False, "error": f"Не найден пакет {app_bundle_name} для автообновления."}
        app_matches = list(stage_dir.rglob(app_bundle_name))
        if not app_matches:
            return {"ok": False, "error": f"В папке обновления не найден {app_bundle_name}"}
        sh_path = runtime_dir / "apply_update.sh"
        write_macos_apply_update_script(
            sh_path,
            old_pid=pid,
            src_app=app_matches[0].resolve(),
            dst_app=dst_bundle,
            zip_path=zip_path,
            stage_dir=stage_dir,
            log_path=log_path,
            wait_iterations=10,
            launch_app=True,
        )
        launch_macos_apply_update_script(sh_path)
    else:
        ps1_path = runtime_dir / "apply_update.ps1"
        exe_matches = list(stage_dir.rglob(exe_name))
        if not exe_matches:
            exe_matches = list(stage_dir.rglob("*.exe"))
        if not exe_matches:
            return {"ok": False, "error": f"В папке обновления не найден {exe_name}"}

        new_exe = exe_matches[0].resolve()
        current_mei = getattr(sys, "_MEIPASS", None)
        if is_onefile_build():
            write_onefile_apply_update_script(
                ps1_path,
                old_pid=pid,
                new_exe=new_exe,
                current_exe=Path(sys.executable).resolve(),
                zip_path=zip_path,
                stage_dir=stage_dir,
                log_path=log_path,
                wait_iterations=16,
                launch_exe=True,
                mei_dir=current_mei,
            )
        else:
            src_dir = new_exe.parent
            target_dir = app_dir.resolve()
            write_apply_update_script(
                ps1_path,
                old_pid=pid,
                src_dir=src_dir,
                app_dir=target_dir,
                zip_path=zip_path,
                stage_dir=stage_dir,
                log_path=log_path,
                wait_iterations=10,
                launch_exe=True,
                exe_name=exe_name,
                mei_dir=current_mei,
            )
        launch_apply_update_script(ps1_path)

    if on_before_restart:
        threading.Timer(0.35, on_before_restart).start()

    return {
        "ok": True,
        "restarting": True,
        "message": "NodeFlowPC перезапускается для установки обновления...",
    }


def install_update_from_zip(
    download_url: str,
    app_dir: Path,
    runtime_dir: Path,
    proxy_port: ProxyTarget | None = None,
    on_before_restart: Callable[[], None] | None = None,
) -> dict[str, Any]:
    staged = stage_update_from_zip(
        download_url=download_url,
        app_dir=app_dir,
        runtime_dir=runtime_dir,
        proxy_port=proxy_port,
    )
    if not staged.get("ok"):
        return staged
    return apply_staged_update(
        app_dir=app_dir,
        runtime_dir=runtime_dir,
        on_before_restart=on_before_restart,
    )
