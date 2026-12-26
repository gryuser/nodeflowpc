from __future__ import annotations

import copy
import datetime
import json
import os
import plistlib
import re
import secrets
import socket
import sys
import threading
import urllib.parse
from pathlib import Path
from typing import Any

from .paths import get_executable_args, get_executable_command, get_state_path, is_frozen
from .version import APP_NAME, APP_PLATFORM, APP_SUBTITLE, APP_TITLE, APP_VERSION, DEFAULT_UPDATE_REPO

try:
    import winreg
except ImportError:  # pragma: no cover
    winreg = None  # type: ignore[assignment]

RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_REG_NAME = "NodeFlowPC"
LITE_RUN_REG_NAME = "NodeFlowPC Lite"
MACOS_LAUNCH_AGENT_LABEL = "com.nodeflowpc.app"
LITE_MACOS_LAUNCH_AGENT_LABEL = "com.nodeflowpc.lite"

DEFAULT_REGION_PORTS: dict[str, int] = {
    "usa": 10801,
    "sweden": 10802,
    "taiwan": 10803,
}

LEADING_FLAG_RE = re.compile(r"^(?:[\U0001F1E6-\U0001F1FF]{2}\s*)+")


def strip_flag_prefix(name: str) -> str:
    raw = (name or "").strip()
    cleaned = LEADING_FLAG_RE.sub("", raw).strip()
    return cleaned or raw


def default_settings() -> dict[str, Any]:
    return {
        "autostart": False,
        "theme": "neon",
        "language": "ru",
        "core_engine": "xray",
        "utls_fingerprint": "ios",
        "sync_enabled": True,
        "sync_interval_min": 5,
        "health_check_enabled": True,
        "health_check_interval_min": 5,
        "tg_bot_token": "",
        "tg_chat_id": "",
        "base_port": 10801,
        "allow_lan": False,
        "update_repo": DEFAULT_UPDATE_REPO,
        "auto_check_updates": True,
        "auto_check_updates_migrated": True,
        "ports_hint_dismissed": False,
        "device_hwid": "",
        "cloud_provider": "github",
        "cloud_github_token": "",
        "cloud_github_user": "",
        "cloud_github_gist_id": "",
        "cloud_last_sync": "",
        "cloud_last_revision": 0,
        "cloud_last_remote_updated_at": "",
        "cloud_use_encryption": False,
        "cloud_sync_ports": False,
    }


def get_local_lan_ip() -> str | None:
    """Detect primary LAN IPv4 address without sending network traffic."""
    sock: socket.socket | None = None
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        if ip and not ip.startswith("127.") and not ip.startswith("169.254."):
            return ip
    except OSError:
        pass
    finally:
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
    return None


def default_state() -> dict[str, Any]:
    return {
        "ports": [],
        "profiles": [],
        "subscriptions": [],
        "settings": default_settings(),
    }


def mask_token(token: str) -> str:
    s = (token or "").strip()
    if not s:
        return ""
    if len(s) <= 10:
        return "***"
    return f"{s[:4]}...{s[-4:]}"


def set_windows_autostart(
    enabled: bool,
    reg_name: str = RUN_REG_NAME,
    entry_script: str = "main.py",
) -> bool:
    if winreg is None:
        return False
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_SET_VALUE)
        try:
            if enabled:
                winreg.SetValueEx(
                    key,
                    reg_name,
                    0,
                    winreg.REG_SZ,
                    get_executable_command(entry_script),
                )
            else:
                try:
                    winreg.DeleteValue(key, reg_name)
                except FileNotFoundError:
                    pass
        finally:
            winreg.CloseKey(key)
        return True
    except OSError:
        return False


def get_windows_autostart(reg_name: str = RUN_REG_NAME) -> bool:
    if winreg is None:
        return False
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_READ)
        try:
            val, _ = winreg.QueryValueEx(key, reg_name)
            return bool(val)
        except FileNotFoundError:
            return False
        finally:
            winreg.CloseKey(key)
    except OSError:
        return False


def get_macos_launch_agent_path(label: str = MACOS_LAUNCH_AGENT_LABEL) -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"


def set_macos_autostart(
    enabled: bool,
    plist_path: Path | None = None,
    *,
    label: str = MACOS_LAUNCH_AGENT_LABEL,
    entry_script: str = "main.py",
) -> bool:
    target = plist_path or get_macos_launch_agent_path(label)
    try:
        if enabled:
            target.parent.mkdir(parents=True, exist_ok=True)
            payload: dict[str, Any] = {
                "Label": label,
                "ProgramArguments": get_executable_args(entry_script),
                "RunAtLoad": True,
                "ProcessType": "Interactive",
            }
            env_home = (
                os.environ.get("NODEFLOWPC_HOME")
                or os.environ.get("NODEFLOW_HOME")
                or os.environ.get("PORTROUTER_HOME")
            )
            if env_home:
                payload["EnvironmentVariables"] = {
                    "NODEFLOWPC_HOME": env_home,
                }
            with open(target, "wb") as f:
                plistlib.dump(payload, f)
        else:
            target.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def get_macos_autostart(
    plist_path: Path | None = None,
    *,
    label: str = MACOS_LAUNCH_AGENT_LABEL,
) -> bool:
    target = plist_path or get_macos_launch_agent_path(label)
    return target.is_file()


def set_autostart(enabled: bool, *, lite: bool = False) -> bool:
    entry = "lite_main.py" if lite else "main.py"
    if sys.platform == "win32":
        return set_windows_autostart(
            enabled,
            reg_name=LITE_RUN_REG_NAME if lite else RUN_REG_NAME,
            entry_script=entry,
        )
    if sys.platform == "darwin":
        return set_macos_autostart(
            enabled,
            label=LITE_MACOS_LAUNCH_AGENT_LABEL if lite else MACOS_LAUNCH_AGENT_LABEL,
            entry_script=entry,
        )
    return False


def get_autostart(*, lite: bool = False) -> bool | None:
    if sys.platform == "win32" and winreg is not None:
        return get_windows_autostart(LITE_RUN_REG_NAME if lite else RUN_REG_NAME)
    if sys.platform == "darwin":
        return get_macos_autostart(
            label=LITE_MACOS_LAUNCH_AGENT_LABEL if lite else MACOS_LAUNCH_AGENT_LABEL
        )
    return None


class StateStore:
    def __init__(self, state_path: Path | None = None, *, autostart_lite: bool = False) -> None:
        self._lock = threading.RLock()
        self._autostart_lite = bool(autostart_lite)
        self._path = state_path or get_state_path()
        self._state: dict[str, Any] = default_state()
        self.load()

    @property
    def path(self) -> Path:
        return self._path

    def load(self) -> None:
        migrated = False
        with self._lock:
            if self._path.exists():
                try:
                    raw = json.loads(self._path.read_text(encoding="utf-8"))
                    merged = default_state()
                    if isinstance(raw.get("profiles"), list):
                        merged["profiles"] = raw["profiles"]
                    if isinstance(raw.get("subscriptions"), list):
                        merged["subscriptions"] = raw["subscriptions"]
                    if isinstance(raw.get("settings"), dict):
                        merged["settings"].update(raw["settings"])
                        if merged["settings"].get("update_repo") in ("gryuser/port-router", "gryuser/nodeflow"):
                            merged["settings"]["update_repo"] = DEFAULT_UPDATE_REPO
                            migrated = True
                        if not raw["settings"].get("auto_check_updates_migrated"):
                            merged["settings"]["auto_check_updates"] = True
                            merged["settings"]["auto_check_updates_migrated"] = True
                            migrated = True
                        if not str(merged["settings"].get("device_hwid") or "").strip():
                            merged["settings"]["device_hwid"] = secrets.token_hex(16)
                            migrated = True

                    if isinstance(raw.get("ports"), list):
                        merged["ports"] = raw["ports"]
                    else:
                        # One-time zero-loss auto-migration from legacy profile-bound ports -> ports sockets
                        migrated_ports: list[dict[str, Any]] = []
                        seen_enabled_ports: set[int] = set()
                        for p in merged["profiles"]:
                            raw_port = p.get("port")
                            if isinstance(raw_port, int) and 1024 <= raw_port <= 65535:
                                is_enabled = bool(p.get("enabled", True))
                                if is_enabled and raw_port in seen_enabled_ports:
                                    is_enabled = False
                                if is_enabled:
                                    seen_enabled_ports.add(raw_port)
                                migrated_ports.append(
                                    {
                                        "id": "slot_" + secrets.token_hex(5),
                                        "port": raw_port,
                                        "label": strip_flag_prefix(str(p.get("name") or f"Порт {raw_port}")),
                                        "enabled": is_enabled,
                                        "profile_id": p["id"],
                                        "last_check": copy.deepcopy(p.get("last_check")),
                                    }
                                )
                        merged["ports"] = migrated_ports
                        migrated = True

                    self._state = merged
                except Exception:
                    self._state = default_state()
            else:
                self._state = default_state()

            if not str(self._state["settings"].get("device_hwid") or "").strip():
                self._state["settings"]["device_hwid"] = secrets.token_hex(16)

            detected_autostart = get_autostart(lite=self._autostart_lite)
            if detected_autostart is not None:
                self._state["settings"]["autostart"] = detected_autostart
            if migrated:
                self.save()

    def save(self) -> None:
        with self._lock:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(self._state, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self._path)

    def get_ports(self) -> list[dict[str, Any]]:
        with self._lock:
            return copy.deepcopy(self._state["ports"])

    def get_profiles(self) -> list[dict[str, Any]]:
        with self._lock:
            return copy.deepcopy(self._state["profiles"])

    def get_subscriptions(self) -> list[dict[str, Any]]:
        with self._lock:
            return copy.deepcopy(self._state["subscriptions"])

    def get_settings(self) -> dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._state["settings"])

    def _used_ports_locked(self, exclude_slot_id: str | None = None) -> set[int]:
        ports: set[int] = set()
        for slot in self._state["ports"]:
            if exclude_slot_id and slot.get("id") == exclude_slot_id:
                continue
            val = slot.get("port")
            if isinstance(val, int) and 1024 <= val <= 65535:
                ports.add(val)
        return ports

    def get_next_free_port(self, preferred: int | None = None) -> int:
        with self._lock:
            used = self._used_ports_locked()
            if preferred and 1024 <= preferred <= 65535 and preferred not in used:
                return preferred
            base = int(self._state["settings"].get("base_port") or 10801)
            port = max(1024, base)
            while port in used and port < 65535:
                port += 1
            return port

    # ------------------------------------------------------------------
    # PORTS (SOCKETS) CRUD & REORDER
    # ------------------------------------------------------------------

    def add_port(
        self,
        port: int | str | None,
        label: str = "",
        profile_id: str | None = None,
        enabled: bool = True,
        allow_lan: bool = False,
        lan_auth_enabled: bool = False,
        lan_user: str = "",
        lan_pass: str = "",
    ) -> dict[str, Any]:
        with self._lock:
            if port is None or str(port).strip() == "":
                p_num = self.get_next_free_port()
            else:
                try:
                    p_num = int(port)
                except (TypeError, ValueError) as exc:
                    raise ValueError("Порт должен быть целым числом (1024..65535)") from exc
                if p_num < 1024 or p_num > 65535:
                    raise ValueError("Порт должен быть в диапазоне 1024..65535")

            pid = (profile_id or "").strip() or None
            prof = None
            if pid:
                prof = next((p for p in self._state["profiles"] if p["id"] == pid), None)
                if not prof:
                    raise KeyError("Выбранный профиль не найден")

            final_enabled = bool(enabled) and bool(pid)
            if final_enabled:
                conflict = next(
                    (s for s in self._state["ports"] if s.get("enabled") and s.get("port") == p_num),
                    None,
                )
                if conflict:
                    raise ValueError(
                        f"Порт {p_num} уже занят включённой розеткой «{conflict.get('label') or conflict['port']}»"
                    )

            clean_label = (label or "").strip()
            if not clean_label:
                clean_label = strip_flag_prefix(prof["name"]) if prof else f"Порт {p_num}"

            clean_user = str(lan_user or "").strip()
            clean_pass = str(lan_pass or "").strip()
            auth_on = bool(lan_auth_enabled)
            global_lan = bool(self._state["settings"].get("allow_lan", False))
            if (bool(allow_lan) or global_lan) and auth_on and (not clean_user or not clean_pass):
                raise ValueError("Укажите логин и пароль для защиты LAN-порта")

            slot = {
                "id": "slot_" + secrets.token_hex(5),
                "port": p_num,
                "label": clean_label,
                "enabled": final_enabled,
                "allow_lan": bool(allow_lan),
                "lan_auth_enabled": auth_on,
                "lan_user": clean_user,
                "lan_pass": clean_pass,
                "profile_id": pid,
                "last_check": None,
            }
            self._state["ports"].append(slot)
            self.save()
            return copy.deepcopy(slot)

    def update_port(
        self,
        slot_id: str,
        *,
        port: int | str | object = ...,
        label: str | None = None,
        profile_id: str | None | object = ...,
        enabled: bool | None = None,
        allow_lan: bool | None = None,
        lan_auth_enabled: bool | None = None,
        lan_user: str | None = None,
        lan_pass: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            slot = next((s for s in self._state["ports"] if s["id"] == slot_id), None)
            if not slot:
                raise KeyError("Розетка порта не найдена")

            next_port = slot["port"]
            if port is not ...:
                try:
                    p_num = int(port)  # type: ignore[arg-type]
                except (TypeError, ValueError) as exc:
                    raise ValueError("Порт должен быть целым числом (1024..65535)") from exc
                if p_num < 1024 or p_num > 65535:
                    raise ValueError("Порт должен быть в диапазоне 1024..65535")
                next_port = p_num

            next_pid = slot.get("profile_id")
            profile_changed = False
            if profile_id is not ...:
                if profile_id is None or str(profile_id).strip() == "":
                    next_pid = None
                else:
                    pid_str = str(profile_id).strip()
                    prof = next((p for p in self._state["profiles"] if p["id"] == pid_str), None)
                    if not prof:
                        raise KeyError("Выбранный сервер не найден")
                    next_pid = pid_str
                if next_pid != slot.get("profile_id"):
                    profile_changed = True

            next_enabled = slot["enabled"] if enabled is None else bool(enabled)
            if not next_pid:
                if enabled is True:
                    raise ValueError("Сначала выберите сервер для этого порта")
                next_enabled = False

            if next_enabled:
                conflict = next(
                    (
                        s
                        for s in self._state["ports"]
                        if s["id"] != slot_id and s.get("enabled") and s.get("port") == next_port
                    ),
                    None,
                )
                if conflict:
                    raise ValueError(
                        f"Конфликт портов: порт {next_port} уже занят включённой розеткой «{conflict.get('label') or conflict['port']}»"
                    )

            next_allow_lan = bool(slot.get("allow_lan", False)) if allow_lan is None else bool(allow_lan)
            next_auth = bool(slot.get("lan_auth_enabled", False)) if lan_auth_enabled is None else bool(lan_auth_enabled)
            next_user = str(slot.get("lan_user") or "").strip() if lan_user is None else str(lan_user or "").strip()
            next_pass = str(slot.get("lan_pass") or "").strip() if lan_pass is None else str(lan_pass or "").strip()
            global_lan = bool(self._state["settings"].get("allow_lan", False))
            if (next_allow_lan or global_lan) and next_auth and (not next_user or not next_pass):
                raise ValueError("Укажите логин и пароль для защиты LAN-порта")

            slot["port"] = next_port
            slot["profile_id"] = next_pid
            slot["enabled"] = next_enabled
            slot["allow_lan"] = next_allow_lan
            slot["lan_auth_enabled"] = next_auth
            slot["lan_user"] = next_user
            slot["lan_pass"] = next_pass
            if label is not None:
                clean_lbl = label.strip()
                if clean_lbl:
                    slot["label"] = clean_lbl
            if profile_changed:
                slot["last_check"] = None

            self.save()
            return copy.deepcopy(slot)

    def delete_port(self, slot_id: str) -> bool:
        with self._lock:
            before = len(self._state["ports"])
            self._state["ports"] = [s for s in self._state["ports"] if s["id"] != slot_id]
            removed = len(self._state["ports"]) < before
            if removed:
                self.save()
            return removed

    def reorder_ports(self, ordered_ids: list[str]) -> list[dict[str, Any]]:
        with self._lock:
            by_id = {s["id"]: s for s in self._state["ports"]}
            reordered: list[dict[str, Any]] = []
            seen: set[str] = set()
            for sid in ordered_ids:
                if sid in by_id and sid not in seen:
                    reordered.append(by_id[sid])
                    seen.add(sid)
            for s in self._state["ports"]:
                if s["id"] not in seen:
                    reordered.append(s)
                    seen.add(s["id"])
            self._state["ports"] = reordered
            self.save()
            return copy.deepcopy(self._state["ports"])

    def set_port_check(self, slot_id: str, result: dict[str, Any]) -> None:
        with self._lock:
            slot = next((s for s in self._state["ports"] if s["id"] == slot_id), None)
            if not slot:
                return
            slot["last_check"] = result
            pid = slot.get("profile_id")
            if pid:
                prof = next((p for p in self._state["profiles"] if p["id"] == pid), None)
                if prof:
                    prof["last_check"] = copy.deepcopy(result)
            self.save()

    # ------------------------------------------------------------------
    # PROFILES (SERVER CATALOG) CRUD & REORDER
    # ------------------------------------------------------------------

    def add_manual_profiles(
        self,
        parsed_list: list[dict[str, Any]],
        auto_assign: bool = False,
        create_slots: bool = False,
    ) -> list[dict[str, Any]]:
        added: list[dict[str, Any]] = []
        with self._lock:
            for item in parsed_list:
                port = item.get("port")
                if port is None and auto_assign:
                    pref = DEFAULT_REGION_PORTS.get(item.get("match_key", ""))
                    port = self.get_next_free_port(preferred=pref)
                prof = {
                    "id": "p_" + secrets.token_hex(6),
                    "name": item["name"],
                    "custom_name": False,
                    "protocol": item["protocol"],
                    "server": item["server"],
                    "server_port": item["server_port"],
                    "raw_link": item.get("raw_link", ""),
                    "outbound": item.get("outbound", {}),
                    "match_key": item["match_key"],
                    "credential_hash": item.get("credential_hash", ""),
                    "source_type": "manual",
                    "source_id": None,
                    "port": int(port) if port else None,
                    "enabled": bool(item.get("enabled", bool(port))),
                    "last_check": None,
                }
                self._state["profiles"].append(prof)
                if create_slots and prof["port"]:
                    self._state["ports"].append(
                        {
                            "id": "slot_" + secrets.token_hex(5),
                            "port": prof["port"],
                            "label": strip_flag_prefix(prof["name"]),
                            "enabled": prof["enabled"],
                            "profile_id": prof["id"],
                            "last_check": None,
                        }
                    )
                added.append(copy.deepcopy(prof))
            self.save()
        return added

    def update_profile(
        self,
        profile_id: str,
        *,
        name: str | None = None,
        port: int | None | object = ...,
        enabled: bool | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            target = next((p for p in self._state["profiles"] if p["id"] == profile_id), None)
            if not target:
                raise KeyError("Профиль не найден")

            if name is not None:
                clean_name = name.strip()
                if clean_name:
                    target["name"] = clean_name
                    target["custom_name"] = True

            if port is not ...:
                if port is None or port == "":
                    target["port"] = None
                    target["enabled"] = False
                else:
                    try:
                        p_num = int(port)  # type: ignore[arg-type]
                    except (TypeError, ValueError) as exc:
                        raise ValueError("Порт должен быть целым числом (1024..65535)") from exc
                    if p_num < 1024 or p_num > 65535:
                        raise ValueError("Порт должен быть в диапазоне 1024..65535")
                    target["port"] = p_num

            if enabled is not None:
                target["enabled"] = bool(enabled)

            self.save()
            return copy.deepcopy(target)

    def delete_profile(self, profile_id: str) -> bool:
        with self._lock:
            before = len(self._state["profiles"])
            self._state["profiles"] = [p for p in self._state["profiles"] if p["id"] != profile_id]
            removed = len(self._state["profiles"]) < before
            if removed:
                # Safely unbind & disable any sockets pointing to the deleted profile
                for slot in self._state["ports"]:
                    if slot.get("profile_id") == profile_id:
                        slot["profile_id"] = None
                        slot["enabled"] = False
                        slot["last_check"] = None
                self.save()
            return removed

    def reorder_profiles(self, ordered_ids: list[str]) -> list[dict[str, Any]]:
        """Persist custom profile ordering while keeping any unknown/new profiles at the end."""
        with self._lock:
            by_id = {p["id"]: p for p in self._state["profiles"]}
            reordered: list[dict[str, Any]] = []
            seen: set[str] = set()
            for pid in ordered_ids:
                if pid in by_id and pid not in seen:
                    reordered.append(by_id[pid])
                    seen.add(pid)
            for p in self._state["profiles"]:
                if p["id"] not in seen:
                    reordered.append(p)
                    seen.add(p["id"])
            self._state["profiles"] = reordered
            self.save()
            return copy.deepcopy(self._state["profiles"])

    def set_profile_check(self, profile_id: str, result: dict[str, Any]) -> None:
        with self._lock:
            target = next((p for p in self._state["profiles"] if p["id"] == profile_id), None)
            if target:
                target["last_check"] = result
                self.save()

    # ------------------------------------------------------------------
    # SUBSCRIPTIONS & MERGE
    # ------------------------------------------------------------------

    @staticmethod
    def _default_sub_name_from_url(url: str) -> str:
        try:
            host = (urllib.parse.urlparse(url).hostname or "").strip().lower()
            if host.startswith("www."):
                host = host[4:]
            return host
        except Exception:
            return ""

    def add_subscription(self, name: str, url: str) -> dict[str, Any]:
        clean_url = url.strip()
        if not clean_url.startswith(("http://", "https://")):
            raise ValueError("URL подписки должен начинаться с http:// или https://")
        has_custom = bool(name.strip())
        clean_name = name.strip() or self._default_sub_name_from_url(clean_url) or "Подписка"
        with self._lock:
            existing = next((s for s in self._state["subscriptions"] if s["url"] == clean_url), None)
            if existing:
                return copy.deepcopy(existing)
            sub = {
                "id": "sub_" + secrets.token_hex(5),
                "name": clean_name,
                "custom_name": has_custom,
                "url": clean_url,
                "last_sync": None,
                "last_count": 0,
                "last_error": None,
                "ports_map_applied": False,
            }
            self._state["subscriptions"].append(sub)
            self.save()
            return copy.deepcopy(sub)

    def rename_subscription(self, sub_id: str, name: str) -> dict[str, Any]:
        clean_name = (name or "").strip()
        if not clean_name:
            raise ValueError("Название подписки не может быть пустым")
        with self._lock:
            sub = next((s for s in self._state["subscriptions"] if s["id"] == sub_id), None)
            if not sub:
                raise KeyError("Подписка не найдена")
            sub["name"] = clean_name
            sub["custom_name"] = True
            self.save()
            return copy.deepcopy(sub)

    def update_subscription(
        self,
        sub_id: str,
        *,
        name: str | None = None,
        url: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            sub = next((s for s in self._state["subscriptions"] if s["id"] == sub_id), None)
            if not sub:
                raise KeyError("Подписка не найдена")
            if url is not None:
                clean_url = url.strip()
                if not clean_url.startswith(("http://", "https://")):
                    raise ValueError("URL подписки должен начинаться с http:// или https://")
                dup = next(
                    (s for s in self._state["subscriptions"] if s["id"] != sub_id and s["url"] == clean_url),
                    None,
                )
                if dup:
                    raise ValueError("Подписка с таким URL уже существует")
                if clean_url != sub["url"]:
                    sub["url"] = clean_url
                    sub["last_error"] = None
            if name is not None:
                clean_name = name.strip()
                if clean_name:
                    if clean_name != sub.get("name"):
                        sub["name"] = clean_name
                        sub["custom_name"] = True
                elif url is not None:
                    sub["name"] = self._default_sub_name_from_url(sub["url"]) or sub["name"]
                    sub["custom_name"] = False
            self.save()
            return copy.deepcopy(sub)

    def delete_subscription(self, sub_id: str, remove_profiles: bool = True) -> bool:
        with self._lock:
            before = len(self._state["subscriptions"])
            self._state["subscriptions"] = [s for s in self._state["subscriptions"] if s["id"] != sub_id]
            removed = len(self._state["subscriptions"]) < before
            if removed and remove_profiles:
                removed_pids = {
                    p["id"] for p in self._state["profiles"] if p.get("source_id") == sub_id
                }
                self._state["profiles"] = [
                    p for p in self._state["profiles"] if p.get("source_id") != sub_id
                ]
                for slot in self._state["ports"]:
                    if slot.get("profile_id") in removed_pids:
                        slot["profile_id"] = None
                        slot["enabled"] = False
                        slot["last_check"] = None
            if removed:
                self.save()
            return removed

    def update_subscription_meta(
        self,
        sub_id: str,
        *,
        last_count: int | None = None,
        last_error: str | None = None,
        ports_map_applied: bool | None = None,
        auto_name: str | None = None,
    ) -> None:
        with self._lock:
            sub = next((s for s in self._state["subscriptions"] if s["id"] == sub_id), None)
            if not sub:
                return
            sub["last_sync"] = datetime.datetime.now().strftime("%d.%m %H:%M:%S")
            if last_count is not None:
                sub["last_count"] = last_count
            sub["last_error"] = last_error
            if ports_map_applied is not None:
                sub["ports_map_applied"] = ports_map_applied
            clean_auto = (auto_name or "").strip()
            if clean_auto:
                cur = str(sub.get("name") or "").strip().lower()
                host_default = self._default_sub_name_from_url(str(sub.get("url") or "")).lower()
                if not sub.get("custom_name") or cur in ("", "subscription", "подписка", host_default):
                    sub["name"] = clean_auto
            self.save()

    def merge_subscription_profiles(
        self,
        sub_id: str,
        parsed_profiles: list[dict[str, Any]],
        ports_map: dict[str, Any] | None = None,
        ports_order: list[str] | None = None,
    ) -> tuple[bool, int]:
        """
        Merge fresh subscription links into state while preserving profile IDs (so all bound sockets
        automatically receive rotated IPs/keys!), assigned ports, enabled states, and custom order.
        """
        active_changed = False
        now_matched_ids: set[str] = set()

        port_lookup: dict[str, int] = {}
        order_keys: list[str] = []
        if isinstance(ports_map, dict):
            raw_ports = ports_map.get("ports") if isinstance(ports_map.get("ports"), dict) else ports_map
            for k, v in raw_ports.items():
                if k == "order":
                    continue
                if isinstance(v, int) and 1024 <= v <= 65535:
                    port_lookup[str(k).strip().lower()] = v
            if isinstance(ports_map.get("order"), list):
                order_keys = [str(x).strip().lower() for x in ports_map["order"] if str(x).strip()]
        if isinstance(ports_order, list) and ports_order:
            order_keys = [str(x).strip().lower() for x in ports_order if str(x).strip()]

        with self._lock:
            existing_sub_profiles = [
                p for p in self._state["profiles"] if p.get("source_id") == sub_id
            ]
            by_match_key = {p["match_key"]: p for p in existing_sub_profiles if p.get("match_key")}
            by_cred_hash = {
                (p.get("protocol"), p.get("credential_hash")): p
                for p in existing_sub_profiles
                if p.get("credential_hash")
            }

            # Track which profile IDs are bound to active sockets
            active_bound_pids = {
                s.get("profile_id")
                for s in self._state["ports"]
                if s.get("enabled") and s.get("profile_id")
            }

            new_sub_profiles: list[dict[str, Any]] = []
            for item in parsed_profiles:
                mk = item["match_key"]
                ch_key = (item["protocol"], item.get("credential_hash", ""))
                existing = by_match_key.get(mk)
                if existing is None or existing["id"] in now_matched_ids:
                    cand = by_cred_hash.get(ch_key)
                    if cand is not None and cand["id"] not in now_matched_ids:
                        existing = cand
                    else:
                        existing = None

                mapped_port = None
                if port_lookup:
                    raw_mp = port_lookup.get(mk.lower()) or port_lookup.get(item["name"].lower())
                    if isinstance(raw_mp, int) and 1024 <= raw_mp <= 65535:
                        mapped_port = raw_mp

                if existing is not None:
                    now_matched_ids.add(existing["id"])
                    old_sig = (
                        existing.get("raw_link"),
                        existing.get("server"),
                        existing.get("server_port"),
                        existing.get("port"),
                        existing.get("enabled"),
                    )
                    if not existing.get("custom_name"):
                        existing["name"] = item["name"]
                    existing["protocol"] = item["protocol"]
                    existing["server"] = item["server"]
                    existing["server_port"] = item["server_port"]
                    existing["raw_link"] = item.get("raw_link", "")
                    existing["outbound"] = item.get("outbound", {})
                    existing["match_key"] = mk
                    existing["credential_hash"] = item.get("credential_hash", "")
                    if mapped_port:
                        existing["port"] = mapped_port
                    new_sig = (
                        existing.get("raw_link"),
                        existing.get("server"),
                        existing.get("server_port"),
                        existing.get("port"),
                        existing.get("enabled"),
                    )
                    if old_sig != new_sig and (existing["id"] in active_bound_pids or existing.get("enabled")):
                        active_changed = True
                    new_sub_profiles.append(existing)
                else:
                    pref_port = mapped_port or DEFAULT_REGION_PORTS.get(mk)
                    assigned_port = self.get_next_free_port(preferred=pref_port)
                    prof = {
                        "id": "p_" + secrets.token_hex(6),
                        "name": item["name"],
                        "custom_name": False,
                        "protocol": item["protocol"],
                        "server": item["server"],
                        "server_port": item["server_port"],
                        "raw_link": item.get("raw_link", ""),
                        "outbound": item.get("outbound", {}),
                        "match_key": mk,
                        "credential_hash": item.get("credential_hash", ""),
                        "source_type": "subscription",
                        "source_id": sub_id,
                        "port": assigned_port,
                        "enabled": True,
                        "last_check": None,
                    }
                    self._state["profiles"].append(prof)
                    new_sub_profiles.append(prof)

            # Remove obsolete profiles from this subscription & safely unbind sockets
            kept_ids = {p["id"] for p in new_sub_profiles}
            removed_ids: set[str] = set()
            for old_p in existing_sub_profiles:
                if old_p["id"] not in kept_ids:
                    removed_ids.add(old_p["id"])
                    if old_p["id"] in active_bound_pids or old_p.get("enabled"):
                        active_changed = True
            self._state["profiles"] = [
                p
                for p in self._state["profiles"]
                if p.get("source_id") != sub_id or p["id"] in kept_ids
            ]
            if removed_ids:
                for slot in self._state["ports"]:
                    if slot.get("profile_id") in removed_ids:
                        slot["profile_id"] = None
                        slot["enabled"] = False
                        slot["last_check"] = None

            if order_keys:
                ordered: list[dict[str, Any]] = []
                used_ids: set[str] = set()
                for key_wanted in order_keys:
                    for p in self._state["profiles"]:
                        if p["id"] in used_ids:
                            continue
                        if str(p.get("match_key") or "").strip().lower() == key_wanted:
                            ordered.append(p)
                            used_ids.add(p["id"])
                for p in self._state["profiles"]:
                    if p["id"] not in used_ids:
                        ordered.append(p)
                self._state["profiles"] = ordered

            self.save()

        return active_changed, len(new_sub_profiles)

    # ------------------------------------------------------------------
    # SETTINGS & PUBLIC SNAPSHOT
    # ------------------------------------------------------------------

    def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            s = self._state["settings"]
            if "autostart" in patch:
                want = bool(patch["autostart"])
                set_autostart(want, lite=self._autostart_lite)
                detected = get_autostart(lite=self._autostart_lite)
                s["autostart"] = detected if detected is not None else want
            if "theme" in patch and patch["theme"] in ("neon", "light", "dark", "classic", "system"):
                s["theme"] = patch["theme"]
            if "language" in patch and patch["language"] in ("en", "ru", "zh-CN", "zh-TW", "fa"):
                s["language"] = patch["language"]
            if "core_engine" in patch and patch["core_engine"] in ("xray", "sing-box"):
                s["core_engine"] = patch["core_engine"]
            if "utls_fingerprint" in patch and patch["utls_fingerprint"] in ("ios", "link", "chrome", "firefox"):
                s["utls_fingerprint"] = patch["utls_fingerprint"]
            if "sync_enabled" in patch:
                s["sync_enabled"] = bool(patch["sync_enabled"])
            if "sync_interval_min" in patch:
                try:
                    sync_int = int(patch["sync_interval_min"])
                except (TypeError, ValueError) as exc:
                    raise ValueError("Интервал синхронизации должен быть целым числом (1..1440)") from exc
                s["sync_interval_min"] = max(1, min(1440, sync_int))
            if "health_check_enabled" in patch:
                s["health_check_enabled"] = bool(patch["health_check_enabled"])
            if "health_check_interval_min" in patch:
                try:
                    hc_int = int(patch["health_check_interval_min"])
                except (TypeError, ValueError) as exc:
                    raise ValueError("Интервал Health-Check должен быть целым числом (1..1440)") from exc
                s["health_check_interval_min"] = max(1, min(1440, hc_int))
            if "tg_chat_id" in patch:
                s["tg_chat_id"] = str(patch["tg_chat_id"] or "").strip()
            if "tg_bot_token" in patch:
                tok = str(patch["tg_bot_token"] or "").strip()
                if tok:
                    s["tg_bot_token"] = tok
            if patch.get("clear_tg_token"):
                s["tg_bot_token"] = ""
            if "base_port" in patch:
                try:
                    bp = int(patch["base_port"])
                except (TypeError, ValueError) as exc:
                    raise ValueError("Стартовый порт должен быть целым числом (1024..65000)") from exc
                if 1024 <= bp <= 65000:
                    s["base_port"] = bp
                else:
                    raise ValueError("Стартовый порт должен быть в диапазоне 1024..65000")
            if "allow_lan" in patch:
                s["allow_lan"] = bool(patch["allow_lan"])
            s["update_repo"] = DEFAULT_UPDATE_REPO
            if "auto_check_updates" in patch:
                s["auto_check_updates"] = bool(patch["auto_check_updates"])
                s["auto_check_updates_migrated"] = True
            if "ports_hint_dismissed" in patch:
                s["ports_hint_dismissed"] = bool(patch["ports_hint_dismissed"])
            if "device_hwid" in patch:
                hwid_val = str(patch["device_hwid"] or "").strip()[:128]
                if hwid_val:
                    s["device_hwid"] = hwid_val
            if patch.get("regenerate_hwid"):
                s["device_hwid"] = secrets.token_hex(16)
            if "cloud_provider" in patch and patch["cloud_provider"] in ("github",):
                s["cloud_provider"] = str(patch["cloud_provider"])
            if "cloud_github_token" in patch:
                tok = str(patch["cloud_github_token"] or "").strip()
                if tok:
                    s["cloud_github_token"] = tok
            if patch.get("clear_cloud_auth"):
                s["cloud_github_token"] = ""
                s["cloud_github_user"] = ""
                s["cloud_github_gist_id"] = ""
                s["cloud_last_sync"] = ""
                s["cloud_last_revision"] = 0
                s["cloud_last_remote_updated_at"] = ""
            if "cloud_github_user" in patch:
                s["cloud_github_user"] = str(patch["cloud_github_user"] or "").strip()[:128]
            if "cloud_github_gist_id" in patch:
                s["cloud_github_gist_id"] = str(patch["cloud_github_gist_id"] or "").strip()[:128]
            if "cloud_last_sync" in patch:
                s["cloud_last_sync"] = str(patch["cloud_last_sync"] or "").strip()[:64]
            if "cloud_last_revision" in patch:
                try:
                    s["cloud_last_revision"] = max(0, int(patch["cloud_last_revision"]))
                except (TypeError, ValueError):
                    pass
            if "cloud_last_remote_updated_at" in patch:
                s["cloud_last_remote_updated_at"] = str(patch["cloud_last_remote_updated_at"] or "").strip()[:64]
            if "cloud_use_encryption" in patch:
                s["cloud_use_encryption"] = bool(patch["cloud_use_encryption"])
            if "cloud_sync_ports" in patch:
                s["cloud_sync_ports"] = bool(patch["cloud_sync_ports"])
            self.save()
            return self.get_public_settings()

    def get_public_settings(self) -> dict[str, Any]:
        with self._lock:
            s = copy.deepcopy(self._state["settings"])
            s.pop("auto_check_updates_migrated", None)
            raw_tok = s.pop("tg_bot_token", "")
            s["has_bot_token"] = bool(raw_tok)
            s["tg_bot_token_masked"] = mask_token(raw_tok)
            raw_cloud_tok = s.pop("cloud_github_token", "")
            s["has_cloud_token"] = bool(raw_cloud_tok)
            s["cloud_token_masked"] = mask_token(raw_cloud_tok)
            return s

    # ------------------------------------------------------------------
    # CLOUD SYNC PAYLOAD EXPORT / IMPORT
    # ------------------------------------------------------------------

    _SYNCABLE_SETTING_KEYS = (
        "core_engine",
        "utls_fingerprint",
        "sync_enabled",
        "sync_interval_min",
        "health_check_enabled",
        "health_check_interval_min",
        "base_port",
        "allow_lan",
    )

    def export_sync_payload(self) -> dict[str, Any]:
        """Export portable subscriptions, profiles, ports layout, and core settings (no secrets/HWID/tokens)."""
        with self._lock:
            subs = []
            for sub in self._state["subscriptions"]:
                subs.append(
                    {
                        "id": str(sub.get("id") or ""),
                        "name": str(sub.get("name") or ""),
                        "url": str(sub.get("url") or ""),
                        "ports_map_applied": bool(sub.get("ports_map_applied", False)),
                    }
                )

            profiles = []
            for p in self._state["profiles"]:
                profiles.append(
                    {
                        "id": str(p.get("id") or ""),
                        "name": str(p.get("name") or ""),
                        "custom_name": bool(p.get("custom_name", False)),
                        "protocol": str(p.get("protocol") or ""),
                        "server": str(p.get("server") or ""),
                        "server_port": int(p.get("server_port") or 0),
                        "raw_link": str(p.get("raw_link") or ""),
                        "outbound": copy.deepcopy(p.get("outbound") or {}),
                        "match_key": str(p.get("match_key") or ""),
                        "credential_hash": str(p.get("credential_hash") or ""),
                        "source_type": str(p.get("source_type") or "manual"),
                        "source_id": p.get("source_id"),
                        "port": p.get("port"),
                        "enabled": bool(p.get("enabled", True)),
                    }
                )

            ports = []
            for slot in self._state["ports"]:
                ports.append(
                    {
                        "id": str(slot.get("id") or ""),
                        "port": int(slot.get("port") or 0),
                        "label": str(slot.get("label") or ""),
                        "enabled": bool(slot.get("enabled", False)),
                        "allow_lan": bool(slot.get("allow_lan", False)),
                        "lan_auth_enabled": bool(slot.get("lan_auth_enabled", False)),
                        "lan_user": str(slot.get("lan_user") or ""),
                        "lan_pass": str(slot.get("lan_pass") or ""),
                        "profile_id": slot.get("profile_id"),
                    }
                )

            cur_s = self._state["settings"]
            portable_settings = {
                k: copy.deepcopy(cur_s[k])
                for k in self._SYNCABLE_SETTING_KEYS
                if k in cur_s
            }

            return {
                "subscriptions": subs,
                "profiles": profiles,
                "ports": ports,
                "settings": portable_settings,
            }

    def import_sync_payload(self, payload: dict[str, Any], *, include_ports: bool = True) -> dict[str, int]:
        """Apply cloud sync payload atomically while preserving device-local auth, theme, language, and HWID.

        When include_ports is False, local port sockets (numbers, labels, count, LAN flags) are preserved
        and their profile bindings are matched against the newly imported profiles by id, match_key, or server.
        """
        if not isinstance(payload, dict):
            raise ValueError("Sync payload must be a JSON object")

        raw_subs = payload.get("subscriptions")
        raw_profs = payload.get("profiles")
        raw_ports = payload.get("ports")
        if not isinstance(raw_subs, list) or not isinstance(raw_profs, list) or not isinstance(raw_ports, list):
            raise ValueError("Sync payload is missing subscriptions, profiles, or ports lists")

        clean_subs: list[dict[str, Any]] = []
        sub_ids: set[str] = set()
        for item in raw_subs:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip()
            if not url:
                continue
            sid = str(item.get("id") or "").strip() or ("sub_" + secrets.token_hex(5))
            if sid in sub_ids:
                continue
            sub_ids.add(sid)
            clean_subs.append(
                {
                    "id": sid,
                    "name": str(item.get("name") or "Subscription").strip() or "Subscription",
                    "url": url,
                    "last_sync": None,
                    "last_count": 0,
                    "last_error": None,
                    "ports_map_applied": bool(item.get("ports_map_applied", False)),
                }
            )

        clean_profs: list[dict[str, Any]] = []
        prof_ids: set[str] = set()
        for item in raw_profs:
            if not isinstance(item, dict):
                continue
            pid = str(item.get("id") or "").strip() or ("p_" + secrets.token_hex(6))
            if pid in prof_ids:
                continue
            server = str(item.get("server") or "").strip()
            if not server:
                continue
            try:
                srv_port = int(item.get("server_port") or 0)
            except (TypeError, ValueError):
                continue
            prof_ids.add(pid)
            src_type = str(item.get("source_type") or "manual")
            src_id = item.get("source_id") if src_type == "subscription" and item.get("source_id") in sub_ids else None
            if src_type == "subscription" and src_id is None:
                src_type = "manual"
            clean_profs.append(
                {
                    "id": pid,
                    "name": str(item.get("name") or server).strip() or server,
                    "custom_name": bool(item.get("custom_name", False)),
                    "protocol": str(item.get("protocol") or "vless"),
                    "server": server,
                    "server_port": srv_port,
                    "raw_link": str(item.get("raw_link") or ""),
                    "outbound": copy.deepcopy(item.get("outbound") or {}),
                    "match_key": str(item.get("match_key") or ""),
                    "credential_hash": str(item.get("credential_hash") or ""),
                    "source_type": src_type,
                    "source_id": src_id,
                    "port": item.get("port"),
                    "enabled": bool(item.get("enabled", True)),
                    "last_check": None,
                }
            )

        clean_ports: list[dict[str, Any]] = []
        seen_enabled_ports: set[int] = set()
        for item in raw_ports:
            if not isinstance(item, dict):
                continue
            try:
                p_num = int(item.get("port") or 0)
            except (TypeError, ValueError):
                continue
            if p_num < 1024 or p_num > 65535:
                continue
            pid = str(item.get("profile_id") or "").strip() or None
            if pid and pid not in prof_ids:
                pid = None
            enabled = bool(item.get("enabled", False)) and bool(pid)
            if enabled:
                if p_num in seen_enabled_ports:
                    enabled = False
                else:
                    seen_enabled_ports.add(p_num)
            clean_ports.append(
                {
                    "id": str(item.get("id") or "").strip() or ("slot_" + secrets.token_hex(5)),
                    "port": p_num,
                    "label": str(item.get("label") or f"Порт {p_num}").strip() or f"Порт {p_num}",
                    "enabled": enabled,
                    "allow_lan": bool(item.get("allow_lan", False)),
                    "lan_auth_enabled": bool(item.get("lan_auth_enabled", False)),
                    "lan_user": str(item.get("lan_user") or "").strip(),
                    "lan_pass": str(item.get("lan_pass") or "").strip(),
                    "profile_id": pid,
                    "last_check": None,
                }
            )

        with self._lock:
            old_profs_by_id = {str(p.get("id") or ""): p for p in self._state["profiles"]}
            self._state["subscriptions"] = clean_subs
            self._state["profiles"] = clean_profs

            if include_ports:
                self._state["ports"] = clean_ports
                ports_count = len(clean_ports)
            else:
                # Preserve local port sockets & rebind them to matching imported profiles
                new_by_id = {p["id"]: p for p in clean_profs}
                new_by_mk: dict[str, str] = {}
                new_by_srv: dict[tuple[str, int], str] = {}
                for p in clean_profs:
                    mk = str(p.get("match_key") or "").strip().lower()
                    if mk and mk not in new_by_mk:
                        new_by_mk[mk] = p["id"]
                    srv_key = (str(p.get("server") or "").lower(), int(p.get("server_port") or 0))
                    if srv_key[0] and srv_key not in new_by_srv:
                        new_by_srv[srv_key] = p["id"]

                for slot in self._state["ports"]:
                    old_pid = str(slot.get("profile_id") or "").strip()
                    if not old_pid:
                        continue
                    if old_pid in new_by_id:
                        continue
                    old_p = old_profs_by_id.get(old_pid)
                    matched_pid: str | None = None
                    if old_p:
                        old_mk = str(old_p.get("match_key") or "").strip().lower()
                        if old_mk and old_mk in new_by_mk:
                            matched_pid = new_by_mk[old_mk]
                        else:
                            old_srv = (str(old_p.get("server") or "").lower(), int(old_p.get("server_port") or 0))
                            if old_srv in new_by_srv:
                                matched_pid = new_by_srv[old_srv]
                    slot["profile_id"] = matched_pid
                    if not matched_pid:
                        slot["enabled"] = False
                    slot["last_check"] = None
                ports_count = len(self._state["ports"])

            raw_settings = payload.get("settings")
            if isinstance(raw_settings, dict):
                s = self._state["settings"]
                if raw_settings.get("core_engine") in ("xray", "sing-box"):
                    s["core_engine"] = raw_settings["core_engine"]
                if raw_settings.get("utls_fingerprint") in ("ios", "link", "chrome", "firefox"):
                    s["utls_fingerprint"] = raw_settings["utls_fingerprint"]
                if "sync_enabled" in raw_settings:
                    s["sync_enabled"] = bool(raw_settings["sync_enabled"])
                if "sync_interval_min" in raw_settings:
                    try:
                        s["sync_interval_min"] = max(1, min(1440, int(raw_settings["sync_interval_min"])))
                    except (TypeError, ValueError):
                        pass
                if "health_check_enabled" in raw_settings:
                    s["health_check_enabled"] = bool(raw_settings["health_check_enabled"])
                if "health_check_interval_min" in raw_settings:
                    try:
                        s["health_check_interval_min"] = max(1, min(1440, int(raw_settings["health_check_interval_min"])))
                    except (TypeError, ValueError):
                        pass
                if include_ports:
                    if "base_port" in raw_settings:
                        try:
                            bp = int(raw_settings["base_port"])
                            if 1024 <= bp <= 65000:
                                s["base_port"] = bp
                        except (TypeError, ValueError):
                            pass
                    if "allow_lan" in raw_settings:
                        s["allow_lan"] = bool(raw_settings["allow_lan"])

            self.save()

        return {
            "subscriptions": len(clean_subs),
            "profiles": len(clean_profs),
            "ports": ports_count,
        }

    def get_public_snapshot(
        self,
        engine_status: dict[str, Any],
        logs: list[str],
        update_info: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            subs_map = {s["id"]: s["name"] for s in self._state["subscriptions"]}
            profs_by_id = {p["id"]: p for p in self._state["profiles"]}

            # Map profile_id -> list of bound socket port numbers
            bound_by_pid: dict[str, list[dict[str, Any]]] = {}
            for slot in self._state["ports"]:
                pid = slot.get("profile_id")
                if pid:
                    bound_by_pid.setdefault(pid, []).append(
                        {"id": slot["id"], "port": slot["port"], "enabled": bool(slot.get("enabled"))}
                    )

            safe_ports = []
            for slot in self._state["ports"]:
                pid = slot.get("profile_id")
                prof = profs_by_id.get(pid) if pid else None
                prof_chk = (prof.get("last_check") or {}) if prof else {}
                safe_ports.append(
                    {
                        "id": slot["id"],
                        "port": slot["port"],
                        "label": slot.get("label") or f"Порт {slot['port']}",
                        "enabled": bool(slot.get("enabled")),
                        "allow_lan": bool(slot.get("allow_lan", False)),
                        "lan_auth_enabled": bool(slot.get("lan_auth_enabled", False)),
                        "lan_user": str(slot.get("lan_user") or ""),
                        "lan_pass": str(slot.get("lan_pass") or ""),
                        "profile_id": pid if prof else None,
                        "profile_name": prof["name"] if prof else None,
                        "profile_protocol": prof["protocol"] if prof else None,
                        "profile_server": prof["server"] if prof else None,
                        "profile_server_port": prof["server_port"] if prof else None,
                        "profile_match_key": prof.get("match_key", "") if prof else "",
                        "profile_source_type": prof.get("source_type", "manual") if prof else None,
                        "profile_source_id": prof.get("source_id") if prof else None,
                        "profile_source_name": subs_map.get(prof.get("source_id"), "Вручную") if prof else None,
                        "profile_ping_ms": prof_chk.get("ping_ms") if isinstance(prof_chk, dict) else None,
                        "last_check": slot.get("last_check"),
                    }
                )

            safe_profiles = []
            for p in self._state["profiles"]:
                safe_profiles.append(
                    {
                        "id": p["id"],
                        "name": p["name"],
                        "protocol": p["protocol"],
                        "server": p["server"],
                        "server_port": p["server_port"],
                        "match_key": p.get("match_key", ""),
                        "source_type": p.get("source_type", "manual"),
                        "source_id": p.get("source_id"),
                        "source_name": subs_map.get(p.get("source_id"), "Вручную"),
                        "raw_link": p.get("raw_link", "") if p.get("source_type", "manual") == "manual" else "",
                        "port": p.get("port"),
                        "enabled": bool(p.get("enabled")),
                        "bound_ports": bound_by_pid.get(p["id"], []),
                        "last_check": p.get("last_check"),
                    }
                )

            safe_subs = []
            for s in self._state["subscriptions"]:
                safe_subs.append(
                    {
                        "id": s["id"],
                        "name": s["name"],
                        "url": s["url"],
                        "last_sync": s.get("last_sync"),
                        "last_count": s.get("last_count", 0),
                        "last_error": s.get("last_error"),
                        "ports_map_applied": bool(s.get("ports_map_applied")),
                    }
                )

            pub_settings = self.get_public_settings()
            return {
                "ports": safe_ports,
                "profiles": safe_profiles,
                "subscriptions": safe_subs,
                "settings": pub_settings,
                "engine": engine_status,
                "logs": logs,
                "next_free_port": self.get_next_free_port(),
                "app_info": {
                    "name": APP_NAME,
                    "subtitle": APP_SUBTITLE,
                    "title": APP_TITLE,
                    "version": APP_VERSION,
                    "platform": APP_PLATFORM,
                    "frozen": is_frozen(),
                    "repo": DEFAULT_UPDATE_REPO,
                    "lan_ip": get_local_lan_ip(),
                },
                "update_info": update_info,
            }
