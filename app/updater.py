from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Callable

from .version import APP_NAME, APP_VERSION, is_newer_version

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
) -> Path:
    """
    Generate a 100% hidden UTF-8-with-BOM PowerShell self-updater script.
    UTF-8 BOM is mandatory so Windows PowerShell 5.1 handles Cyrillic paths cleanly.
    """
    launch_flag = "$true" if launch_exe else "$false"
    lines = [
        "$ErrorActionPreference = 'Continue'",
        f"$OldPid = {int(old_pid)}",
        f"$SrcDir = {_ps_quote(str(src_dir.resolve()))}",
        f"$AppDir = {_ps_quote(str(app_dir.resolve()))}",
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
        "  $cores = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {",
        "    ($_.Name -match '^(xray|sing-box)\\.exe$') -and $_.ExecutablePath -and $_.ExecutablePath.ToLowerInvariant().StartsWith($normApp)",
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
        "Write-UpdateLog 'Running robocopy /E /R:3 /W:1 /XD data runtime ...'",
        "$null = & robocopy $SrcDir $AppDir /E /R:3 /W:1 /XD data runtime /NFL /NDL /NJH /NJS /NP",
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
        "# 5. Launch updated NodeFlowPC.exe",
        "if ($LaunchExe) {",
        "  $exePath = Join-Path $AppDir 'NodeFlowPC.exe'",
        "  if (Test-Path $exePath) {",
        "    Write-UpdateLog \"Launching updated $exePath\"",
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
        creationflags=CREATE_NO_WINDOW,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )


def validate_repo_slug(repo: str) -> str:
    clean = str(repo or "").strip().strip("/")
    if not REPO_RE.fullmatch(clean):
        raise ValueError("Репозиторий должен быть в формате owner/repo (например gryuser/nodeflowpc)")
    return clean


def select_release_asset(assets: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Pick the best Windows .zip asset from GitHub Release assets."""
    if not isinstance(assets, list):
        return None
    zips = [
        a
        for a in assets
        if isinstance(a, dict)
        and str(a.get("name") or "").lower().endswith(".zip")
        and str(a.get("browser_download_url") or "").startswith("https://")
    ]
    if not zips:
        return None

    def score(a: dict[str, Any]) -> int:
        name = str(a.get("name") or "").lower()
        s = 0
        if "win64" in name or "windows" in name or "win-x64" in name:
            s += 10
        if "nodeflowpc" in name:
            s += 6
        elif "nodeflow" in name:
            s += 4
        if "x64" in name or "amd64" in name:
            s += 3
        return s

    zips.sort(key=score, reverse=True)
    return zips[0]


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
    proxy_port: int | None = None,
) -> tuple[int, bytes]:
    """
    Perform HTTP GET directly, falling back to local mixed proxy port ONLY on network errors
    (HTTP status errors like 404 are returned cleanly without unnecessary proxy retry).
    """
    attempts: list[int | None] = [None]
    if proxy_port:
        attempts.append(int(proxy_port))

    last_err: Exception | None = None
    for p_port in attempts:
        try:
            req = urllib.request.Request(url, headers=headers)
            if p_port is None:
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            else:
                proxy_url = f"http://127.0.0.1:{p_port}"
                opener = urllib.request.build_opener(
                    urllib.request.ProxyHandler({"http": proxy_url, "https": proxy_url})
                )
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
    proxy_port: int | None = None,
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


def safe_extract_zip(zip_path: Path, dest_dir: Path) -> None:
    """Extract ZIP archive with strict Zip Slip path traversal protection."""
    dest_root = dest_dir.resolve()
    dest_root.mkdir(parents=True, exist_ok=True)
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

            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)


def install_update_from_zip(
    download_url: str,
    app_dir: Path,
    runtime_dir: Path,
    proxy_port: int | None = None,
    on_before_restart: Callable[[], None] | None = None,
) -> dict[str, Any]:
    if not getattr(sys, "frozen", False):
        return {
            "ok": False,
            "error": "Автообновление работает в собранном NodeFlowPC.exe. В dev-режиме обновитесь через git pull.",
        }

    clean_url = str(download_url or "").strip()
    if not clean_url.startswith(ALLOWED_DOWNLOAD_PREFIXES):
        return {
            "ok": False,
            "error": "Недопустимый URL загрузки обновления (разрешены только официальные URL GitHub Releases).",
        }

    runtime_dir.mkdir(parents=True, exist_ok=True)
    zip_path = runtime_dir / "update_pkg.zip"
    stage_dir = runtime_dir / "update_stage"
    ps1_path = runtime_dir / "apply_update.ps1"
    log_path = runtime_dir / "update.log"

    headers = {
        "User-Agent": f"{APP_NAME}/{APP_VERSION}",
        "Accept": "application/octet-stream",
    }
    code, payload = _open_url_with_fallback(clean_url, headers=headers, timeout=60.0, proxy_port=proxy_port)
    if code != 200 or not payload:
        return {"ok": False, "error": f"Не удалось скачать архив обновления (HTTP {code})"}

    zip_path.write_bytes(payload)
    if stage_dir.exists():
        shutil.rmtree(stage_dir, ignore_errors=True)
    safe_extract_zip(zip_path, stage_dir)

    # Locate folder containing NodeFlowPC.exe inside stage_dir
    exe_matches = list(stage_dir.rglob("NodeFlowPC.exe"))
    if not exe_matches:
        return {"ok": False, "error": "В архиве обновления не найден NodeFlowPC.exe"}
    src_dir = exe_matches[0].parent.resolve()
    target_dir = app_dir.resolve()
    pid = os.getpid()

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
    )
    launch_apply_update_script(ps1_path)

    if on_before_restart:
        threading.Timer(0.35, on_before_restart).start()

    return {
        "ok": True,
        "message": "Обновление скачано! NodeFlowPC перезапускается для установки...",
    }
