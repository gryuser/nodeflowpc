from __future__ import annotations

import atexit
import collections
import datetime
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .paths import get_config_path, get_singbox_bin, get_xray_bin

IS_WINDOWS = sys.platform == "win32"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if IS_WINDOWS else 0
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def _subprocess_kwargs() -> dict[str, Any]:
    return {"creationflags": CREATE_NO_WINDOW} if IS_WINDOWS and CREATE_NO_WINDOW else {}


def _ensure_executable(bin_path: Path) -> None:
    if IS_WINDOWS or not bin_path.exists():
        return
    if not os.access(bin_path, os.X_OK):
        try:
            os.chmod(bin_path, bin_path.stat().st_mode | 0o755)
        except OSError:
            pass


class SingBoxManager:
    """
    Manages the local multi-port core process (supports both Xray-core v26.x and sing-box 1.12+).
    Validates config before restart, captures last 500 log lines with monotonic seq counter,
    hides console via CREATE_NO_WINDOW, and cleanly terminates child process on exit.
    """

    def __init__(self, on_status_change: Callable[[], None] | None = None) -> None:
        self._lock = threading.RLock()
        self._lifecycle_lock = threading.RLock()
        self._proc: subprocess.Popen[str] | None = None
        self._logs: collections.deque[dict[str, Any]] = collections.deque(maxlen=500)
        self._log_seq: int = 0
        self._started_at: str | None = None
        self._last_error: str | None = None
        self._active_ports: list[int] = []
        self._engine_kind: str = "xray"
        self._version_cache: dict[str, str] = {}
        self._on_status_change = on_status_change
        self._on_unexpected_exit: Callable[[str, int | None], None] | None = None
        self._singbox_bin = get_singbox_bin()
        self._xray_bin = get_xray_bin()
        self._config_path = get_config_path()
        atexit.register(self.stop)

    def set_on_unexpected_exit(self, cb: Callable[[str, int | None], None] | None) -> None:
        self._on_unexpected_exit = cb

    def _get_bin(self, engine_kind: str) -> Path:
        if engine_kind == "xray" and self._xray_bin.exists():
            return self._xray_bin
        return self._singbox_bin

    def get_engine_version(self, engine_kind: str | None = None) -> str:
        kind = engine_kind or self._engine_kind
        if kind in self._version_cache:
            return self._version_cache[kind]
        bin_path = self._get_bin(kind)
        if not bin_path.exists():
            return kind
        _ensure_executable(bin_path)
        try:
            res = subprocess.run(
                [str(bin_path), "version"],
                capture_output=True,
                text=True,
                timeout=3,
                **_subprocess_kwargs(),
            )
            first = ((res.stdout or "") + "\n" + (res.stderr or "")).strip().splitlines()
            if first:
                line = first[0].strip()
                m_x = re.search(r"Xray\s+([0-9]+\.[0-9]+\.[0-9]+)", line, re.IGNORECASE)
                if m_x:
                    ver = f"Xray {m_x.group(1)}"
                    self._version_cache[kind] = ver
                    return ver
                m_sb = re.search(r"sing-box\s+version\s+([0-9]+\.[0-9]+\.[0-9]+[^\s]*)", line, re.IGNORECASE)
                if m_sb:
                    ver = f"sing-box {m_sb.group(1)}"
                    self._version_cache[kind] = ver
                    return ver
        except Exception:
            pass
        return "Xray" if kind == "xray" else "sing-box"

    def _append_log(self, line: str) -> None:
        clean = ANSI_RE.sub("", line).rstrip("\r\n")
        if not clean:
            return
        with self._lock:
            self._log_seq += 1
            self._logs.append({"seq": self._log_seq, "text": clean})

    def get_logs(self) -> list[str]:
        with self._lock:
            return [entry["text"] for entry in self._logs]

    def get_logs_since(self, after_seq: int = 0) -> dict[str, Any]:
        with self._lock:
            if after_seq <= 0:
                items = list(self._logs)
            else:
                items = [entry for entry in self._logs if entry["seq"] > after_seq]
            return {
                "items": items,
                "seq": self._log_seq,
                "total": len(self._logs),
            }

    def clear_logs(self) -> int:
        with self._lock:
            self._logs.clear()
            return self._log_seq

    def is_running(self) -> bool:
        with self._lock:
            return self._proc is not None and self._proc.poll() is None

    def status(self) -> dict[str, Any]:
        with self._lock:
            running = self._proc is not None and self._proc.poll() is None
            active_bin = self._get_bin(self._engine_kind)
            kind = self._engine_kind
            pid = self._proc.pid if running and self._proc else None
            started = self._started_at if running else None
            ports = list(self._active_ports) if running else []
            last_err = self._last_error
            log_seq = self._log_seq
        return {
            "running": running,
            "engine_kind": kind,
            "engine_version": self._version_cache.get(kind) or ("Xray" if kind == "xray" else "sing-box"),
            "pid": pid,
            "started_at": started,
            "active_ports": ports,
            "last_error": last_err,
            "log_seq": log_seq,
            "bin_exists": active_bin.exists(),
            "bin_path": str(active_bin),
            "has_xray": self._xray_bin.exists(),
            "has_singbox": self._singbox_bin.exists(),
        }

    def check_config_file(self, path: Path, engine_kind: str = "sing-box") -> tuple[bool, str]:
        bin_path = self._get_bin(engine_kind)
        if not bin_path.exists():
            return False, f"Файл ядра не найден: {bin_path}"
        _ensure_executable(bin_path)
        cmd = (
            [str(bin_path), "run", "-test", "-c", str(path)]
            if engine_kind == "xray"
            else [str(bin_path), "check", "-c", str(path)]
        )
        try:
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=10,
                **_subprocess_kwargs(),
            )
            out = ((res.stdout or "") + "\n" + (res.stderr or "")).strip()
            out = ANSI_RE.sub("", out)
            return res.returncode == 0, out
        except Exception as exc:
            return False, str(exc)

    def _reader_loop(self, proc: subprocess.Popen[str], kind: str) -> None:
        assert proc.stdout is not None
        try:
            for line in proc.stdout:
                self._append_log(line)
        except Exception:
            pass
        finally:
            try:
                code = proc.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                code = proc.poll()
            unexpected = False
            with self._lock:
                if self._proc is proc:
                    unexpected = True
                    self._proc = None
                    self._active_ports = []
                    self._started_at = None
                    if code is not None and code != 0:
                        self._last_error = f"{kind} завершился с кодом {code}"
                    self._append_log(f"[NodeFlowPC] {kind} exited (code={code})")
            if self._on_status_change:
                try:
                    self._on_status_change()
                except Exception:
                    pass
            if unexpected and self._on_unexpected_exit:
                try:
                    self._on_unexpected_exit(kind, code)
                except Exception:
                    pass

    def _terminate_proc_unlocked(self, proc: subprocess.Popen[str] | None, kind: str) -> None:
        """Stop an already-detached subprocess without holding self._lock (never blocks UI status/log reads)."""
        if proc is None:
            return
        if proc.poll() is None:
            self._append_log(f"[NodeFlowPC] Остановка {kind} (PID {proc.pid})...")
            try:
                proc.terminate()
                proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                    proc.wait(timeout=2.0)
                except Exception:
                    pass
            except Exception:
                pass

    def start(self, config_dict: dict[str, Any], engine_kind: str = "sing-box") -> dict[str, Any]:
        with self._lifecycle_lock:
            bin_path = self._get_bin(engine_kind)
            if not bin_path.exists():
                with self._lock:
                    self._last_error = f"Бинарник ядра не найден: {bin_path}"
                raise RuntimeError(self._last_error)

            inbounds = config_dict.get("inbounds") or []
            if not inbounds:
                self.stop()
                with self._lock:
                    self._last_error = "Нет включённых профилей с назначенными портами"
                raise ValueError(self._last_error)

            # Warm version cache off the UI thread so status() never runs subprocess.run
            self.get_engine_version(engine_kind)

            tmp_path = self._config_path.with_name("config.tmp.json")
            tmp_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path.write_text(json.dumps(config_dict, indent=2, ensure_ascii=False), encoding="utf-8")

            # Run config validation WITHOUT holding self._lock
            ok, check_out = self.check_config_file(tmp_path, engine_kind=engine_kind)
            if not ok:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass
                err_msg = f"Ошибка валидации {engine_kind}: {check_out}"
                with self._lock:
                    self._last_error = err_msg
                self._append_log(f"[NodeFlowPC] CONFIG CHECK FAILED ({engine_kind}): {check_out}")
                raise ValueError(err_msg)

            # Detach old proc under self._lock, terminate it OUTSIDE self._lock
            with self._lock:
                old_proc = self._proc
                old_kind = self._engine_kind
                self._proc = None
                self._active_ports = []
                self._started_at = None
            self._terminate_proc_unlocked(old_proc, old_kind)

            os.replace(tmp_path, self._config_path)
            ports = [
                int(ib.get("listen_port") or ib.get("port"))
                for ib in inbounds
                if ib.get("listen_port") or ib.get("port")
            ]
            self._append_log(
                f"[NodeFlowPC] Запуск {engine_kind} на портах: {', '.join(str(p) for p in ports)}"
            )

            proc = subprocess.Popen(
                [str(bin_path), "run", "-c", str(self._config_path)],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                **_subprocess_kwargs(),
            )
            with self._lock:
                self._engine_kind = engine_kind
                self._proc = proc
                self._started_at = datetime.datetime.now().strftime("%H:%M:%S")
                self._active_ports = ports
                self._last_error = None

            t = threading.Thread(target=self._reader_loop, args=(proc, engine_kind), daemon=True)
            t.start()

            time.sleep(0.45)
            with self._lock:
                if self._proc is proc and proc.poll() is not None:
                    tail = " | ".join(e["text"] for e in list(self._logs)[-5:])
                    self._last_error = f"{engine_kind} упал при старте (код {proc.returncode}): {tail}"
                    self._proc = None
                    self._active_ports = []
                    raise RuntimeError(self._last_error)

        if self._on_status_change:
            try:
                self._on_status_change()
            except Exception:
                pass
        return self.status()

    def stop(self) -> dict[str, Any]:
        with self._lifecycle_lock:
            with self._lock:
                old_proc = self._proc
                old_kind = self._engine_kind
                self._proc = None
                self._active_ports = []
                self._started_at = None
                self._last_error = None
            self._terminate_proc_unlocked(old_proc, old_kind)
        if self._on_status_change:
            try:
                self._on_status_change()
            except Exception:
                pass
        return self.status()
