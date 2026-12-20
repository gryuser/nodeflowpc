from __future__ import annotations

import concurrent.futures
import datetime
import json
import socket
import threading
import time
import urllib.request
from typing import Any, Callable

from .http_client import ProxyTarget, build_http_opener, format_local_proxy_url
from .parsers import (
    build_singbox_config,
    build_singbox_config_from_ports,
    build_xray_config,
    build_xray_config_from_ports,
    derive_ports_map_url,
    fetch_and_parse_subscription,
    fetch_url_text,
    is_placeholder_profiles,
    parse_subscription_content,
)
from .paths import get_app_home_dir, get_runtime_dir
from .singbox import SingBoxManager
from .state import StateStore
from .updater import apply_staged_update, check_github_release, install_update_from_zip, stage_update_from_zip
from .version import APP_NAME, APP_VERSION, DEFAULT_UPDATE_REPO


def measure_tcp_ping(
    host: str | None,
    port: int | None,
    attempts: int = 2,
    timeout: float = 3.0,
) -> int | None:
    """
    Measure pure TCP handshake RTT (in ms) to server host:port.
    Resolves DNS once before starting the timer and returns the best (minimum)
    sample across attempts to eliminate one-off jitter.
    """
    clean_host = (host or "").strip()
    if not clean_host or not port:
        return None
    try:
        target_port = int(port)
        infos = socket.getaddrinfo(clean_host, target_port, type=socket.SOCK_STREAM)
        if not infos:
            return None
        family, socktype, proto, _, sockaddr = infos[0]
    except Exception:
        return None

    samples: list[int] = []
    for _ in range(max(1, attempts)):
        sock: socket.socket | None = None
        try:
            sock = socket.socket(family, socktype, proto)
            sock.settimeout(timeout)
            t0 = time.perf_counter()
            sock.connect(sockaddr)
            rtt_ms = max(1, int(round((time.perf_counter() - t0) * 1000)))
            samples.append(rtt_ms)
        except Exception:
            continue
        finally:
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass

    return min(samples) if samples else None


def check_port_connectivity(
    port: int,
    timeout: float = 10.0,
    server_host: str | None = None,
    server_port: int | None = None,
    proxy_auth: tuple[str, str] | None = None,
) -> dict[str, Any]:
    """
    Verify outbound connectivity through local mixed proxy 127.0.0.1:<port>
    and measure honest TCP RTT (ping_ms) directly to server_host:server_port.
    """
    opener = build_http_opener(port, proxy_auth=proxy_auth)
    checked_at = datetime.datetime.now().strftime("%H:%M:%S")
    headers = {"User-Agent": f"{APP_NAME}/{APP_VERSION}"}

    tcp_ping_ms = measure_tcp_ping(server_host, server_port, attempts=2, timeout=3.0)

    # Primary: ip-api.com (returns IP + country + code in a single HTTP request)
    t0 = time.perf_counter()
    try:
        req = urllib.request.Request(
            "http://ip-api.com/json/?fields=status,country,countryCode,query",
            headers=headers,
        )
        with opener.open(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        http_ms = int(round((time.perf_counter() - t0) * 1000))
        if data.get("status") == "success" and data.get("query"):
            shown_ping = tcp_ping_ms if tcp_ping_ms is not None else http_ms
            return {
                "ok": True,
                "ip": str(data["query"]),
                "country": str(data.get("country") or ""),
                "country_code": str(data.get("countryCode") or ""),
                "ping_ms": tcp_ping_ms,
                "http_ms": http_ms,
                "latency_ms": shown_ping,
                "error": None,
                "checked_at": checked_at,
            }
    except Exception as err_primary:
        primary_msg = str(err_primary)
    else:
        primary_msg = "ip-api returned non-success"

    # Fallback: HTTPS api.ipify.org
    t1 = time.perf_counter()
    try:
        req = urllib.request.Request("https://api.ipify.org?format=json", headers=headers)
        with opener.open(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        http_ms = int(round((time.perf_counter() - t1) * 1000))
        if data.get("ip"):
            shown_ping = tcp_ping_ms if tcp_ping_ms is not None else http_ms
            return {
                "ok": True,
                "ip": str(data["ip"]),
                "country": "",
                "country_code": "",
                "ping_ms": tcp_ping_ms,
                "http_ms": http_ms,
                "latency_ms": shown_ping,
                "error": None,
                "checked_at": checked_at,
            }
    except Exception as err_fallback:
        return {
            "ok": False,
            "ip": None,
            "country": None,
            "country_code": None,
            "ping_ms": tcp_ping_ms,
            "http_ms": None,
            "latency_ms": None,
            "error": str(err_fallback) or primary_msg,
            "checked_at": checked_at,
        }

    return {
        "ok": False,
        "ip": None,
        "country": None,
        "country_code": None,
        "ping_ms": tcp_ping_ms,
        "http_ms": None,
        "latency_ms": None,
        "error": primary_msg,
        "checked_at": checked_at,
    }


def send_telegram_notification(
    bot_token: str,
    chat_id: str,
    text: str,
    proxy_ports: list[ProxyTarget] | None = None,
) -> tuple[bool, str]:
    """
    Send HTML Telegram message. Tries direct connection first; if blocked (e.g. RF),
    automatically falls back to any live local proxy port.
    """
    token = (bot_token or "").strip()
    cid = (chat_id or "").strip()
    if not token or not cid:
        return False, "Не указаны Telegram Bot Token или Chat ID"

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = json.dumps(
        {
            "chat_id": cid,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
    ).encode("utf-8")

    attempts: list[ProxyTarget | None] = [None]
    if proxy_ports:
        attempts.extend(proxy_ports)

    last_err = "Неизвестная ошибка"
    for p_port in attempts:
        try:
            req = urllib.request.Request(
                url,
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            opener = build_http_opener(p_port)
            timeout = 5.0 if p_port is None else 8.0
            with opener.open(req, timeout=timeout) as resp:
                body = json.loads(resp.read().decode("utf-8", errors="replace"))
            if body.get("ok"):
                if p_port is None:
                    via = "напрямую"
                elif isinstance(p_port, tuple):
                    via = f"через порт {p_port[0]}"
                else:
                    via = f"через порт {p_port}"
                return True, f"Отправлено ({via})"
            last_err = str(body.get("description") or "Telegram API error")
        except Exception as exc:
            last_err = str(exc)
            continue

    return False, f"Ошибка отправки в Telegram: {last_err}"


AUTO_UPDATE_CHECK_INTERVAL_SEC = 1800  # 30 minutes online polling
AUTO_UPDATE_RETRY_ON_ERROR_SEC = 180   # 3 minutes retry if network/proxy was not ready
AUTO_UPDATE_STARTUP_DELAY_SEC = 3      # short delay after startup so proxy can come up


class PortRouterController:
    """Orchestrates StateStore, SingBoxManager, subscription sync, health-checks, and alerts."""

    def __init__(
        self,
        store: StateStore,
        engine: SingBoxManager,
        on_change: Callable[[], None] | None = None,
    ) -> None:
        self.store = store
        self.engine = engine
        self._on_change = on_change
        self._stop_event = threading.Event()
        self._bg_thread: threading.Thread | None = None
        self._sync_lock = threading.Lock()
        self._check_lock = threading.Lock()
        self._update_check_lock = threading.Lock()
        self._fail_counts: dict[str, int] = {}
        self._alerted_down: dict[str, bool] = {}
        self._user_stopped = False
        self._watchdog_lock = threading.Lock()
        self._watchdog_attempts = 0
        self._watchdog_max_attempts = 6
        self._watchdog_delay_sec = 1.5
        self._watchdog_max_delay_sec = 30.0
        self._watchdog_last_start_ts = 0.0
        self._watchdog_timer: threading.Timer | None = None
        if hasattr(self.engine, "set_on_unexpected_exit"):
            self.engine.set_on_unexpected_exit(self._on_engine_unexpected_exit)
        self._update_info: dict[str, Any] | None = None
        self._staged_update_version: str | None = None
        self._last_sync_ts: float = time.monotonic()
        self._last_health_ts: float = time.monotonic()
        self._last_update_check_ts: float = time.monotonic() - (
            AUTO_UPDATE_CHECK_INTERVAL_SEC - AUTO_UPDATE_STARTUP_DELAY_SEC
        )

    def get_update_info(self) -> dict[str, Any] | None:
        return dict(self._update_info) if isinstance(self._update_info, dict) else None

    def check_updates(self, *, silent: bool = False) -> dict[str, Any]:
        with self._update_check_lock:
            repo = DEFAULT_UPDATE_REPO
            active_targets = self.get_active_proxy_targets()
            proxy_target = active_targets[0] if active_targets else None
            info = check_github_release(repo=repo, current_version=APP_VERSION, proxy_port=proxy_target)
            now = time.monotonic()
            if info.get("status") == "error" and silent:
                self._last_update_check_ts = now - (
                    AUTO_UPDATE_CHECK_INTERVAL_SEC - AUTO_UPDATE_RETRY_ON_ERROR_SEC
                )
                if isinstance(self._update_info, dict) and self._update_info.get("status") == "update_available":
                    return dict(self._update_info)
            else:
                self._last_update_check_ts = now
            if (
                self._staged_update_version
                and info.get("status") == "update_available"
                and str(info.get("latest_version") or "") == self._staged_update_version
            ):
                info["staged"] = True
            self._update_info = info
            return info

    def download_update(self, download_url: str | None = None) -> dict[str, Any]:
        url = (download_url or "").strip()
        ver = ""
        if isinstance(self._update_info, dict):
            if not url:
                url = str(self._update_info.get("download_url") or "").strip()
            ver = str(self._update_info.get("latest_version") or "")
        if not url:
            return {"ok": False, "error": "Сначала проверьте обновления, чтобы получить ссылку на архив релиза"}
        active_targets = self.get_active_proxy_targets()
        proxy_target = active_targets[0] if active_targets else None
        res = stage_update_from_zip(
            download_url=url,
            app_dir=get_app_home_dir(),
            runtime_dir=get_runtime_dir(),
            proxy_port=proxy_target,
            version=ver,
        )
        if res.get("ok"):
            self._staged_update_version = ver or "staged"
            if isinstance(self._update_info, dict):
                self._update_info["staged"] = True
            res["update_info"] = self.get_update_info()
        return res

    def apply_update(self, on_before_restart: Callable[[], None] | None = None) -> dict[str, Any]:
        return apply_staged_update(
            app_dir=get_app_home_dir(),
            runtime_dir=get_runtime_dir(),
            on_before_restart=on_before_restart,
        )

    def install_update(
        self,
        download_url: str | None = None,
        on_before_restart: Callable[[], None] | None = None,
    ) -> dict[str, Any]:
        url = (download_url or "").strip()
        if not url and isinstance(self._update_info, dict):
            url = str(self._update_info.get("download_url") or "").strip()
        if not url:
            return {"ok": False, "error": "Сначала проверьте обновления, чтобы получить ссылку на архив релиза"}
        active_targets = self.get_active_proxy_targets()
        proxy_target = active_targets[0] if active_targets else None
        return install_update_from_zip(
            download_url=url,
            app_dir=get_app_home_dir(),
            runtime_dir=get_runtime_dir(),
            proxy_port=proxy_target,
            on_before_restart=on_before_restart,
        )

    def _notify_change(self) -> None:
        if self._on_change:
            try:
                self._on_change()
            except Exception:
                pass

    def get_active_proxy_ports(self) -> list[int]:
        st = self.engine.status()
        if not st["running"]:
            return []
        return list(st.get("active_ports") or [])

    def get_slot_proxy_auth(self, slot: dict[str, Any], *, global_allow_lan: bool | None = None) -> tuple[str, str] | None:
        """Return (user, pass) for internal proxy requests if LAN auth is active on this slot."""
        g_lan = bool(self.store.get_settings().get("allow_lan", False)) if global_allow_lan is None else global_allow_lan
        is_lan = g_lan or bool(slot.get("allow_lan", False))
        if not is_lan or not slot.get("lan_auth_enabled"):
            return None
        u = str(slot.get("lan_user") or "").strip()
        p = str(slot.get("lan_pass") or "").strip()
        return (u, p) if (u and p) else None

    def get_proxy_url_for_port(self, port: int) -> str:
        """Return authenticated or plain local proxy URL for a configured port."""
        global_lan = bool(self.store.get_settings().get("allow_lan", False))
        for slot in self.store.get_ports():
            if slot.get("enabled") and int(slot.get("port") or 0) == int(port):
                auth = self.get_slot_proxy_auth(slot, global_allow_lan=global_lan)
                if auth:
                    return format_local_proxy_url(int(port), auth[0], auth[1])
                break
        return format_local_proxy_url(int(port))

    def get_active_proxy_targets(self) -> list[ProxyTarget]:
        """Return active local proxy targets (with LAN credentials where enabled)."""
        ports = self.get_active_proxy_ports()
        if not ports:
            return []
        global_lan = bool(self.store.get_settings().get("allow_lan", False))
        slots_by_port = {
            int(s["port"]): s for s in self.store.get_ports() if s.get("enabled") and s.get("port")
        }
        targets: list[ProxyTarget] = []
        for pt in ports:
            slot = slots_by_port.get(int(pt))
            auth = self.get_slot_proxy_auth(slot, global_allow_lan=global_lan) if slot else None
            targets.append((int(pt), auth[0], auth[1]) if auth else int(pt))
        return targets

    def get_tray_health_state(self) -> str:
        """Return 'stopped' | 'ok' | 'degraded' for dynamic tray icon."""
        st = self.engine.status()
        if not st["running"]:
            return "stopped"
        if st.get("last_error"):
            return "degraded"
        for slot in self.store.get_ports():
            if slot.get("enabled") and slot.get("profile_id"):
                chk = slot.get("last_check")
                if isinstance(chk, dict) and chk.get("ok") is False:
                    return "degraded"
        return "ok"

    def _cancel_watchdog(self) -> None:
        with self._watchdog_lock:
            t = self._watchdog_timer
            self._watchdog_timer = None
        if t is not None:
            t.cancel()

    def _on_engine_unexpected_exit(self, kind: str, code: int | None) -> None:
        with self._watchdog_lock:
            if self._user_stopped or self._stop_event.is_set():
                return
            now = time.monotonic()
            uptime_sec = (now - self._watchdog_last_start_ts) if self._watchdog_last_start_ts else 0.0
            if self._watchdog_last_start_ts and uptime_sec > 30.0:
                self._watchdog_attempts = 0
            if self._watchdog_attempts >= self._watchdog_max_attempts:
                self.engine._append_log(
                    f"[NodeFlowPC] Watchdog: достигнут лимит автоперезапусков ({self._watchdog_max_attempts}), ядро остановлено."
                )
                return
            self._watchdog_attempts += 1
            attempt = self._watchdog_attempts
            delay = min(
                self._watchdog_delay_sec * (2 ** (attempt - 1)),
                self._watchdog_max_delay_sec,
            )
            if self._watchdog_timer is not None:
                self._watchdog_timer.cancel()

            def _do_restart() -> None:
                with self._watchdog_lock:
                    self._watchdog_timer = None
                    if self._user_stopped or self._stop_event.is_set():
                        return
                if self.engine.is_running():
                    return
                try:
                    self.start_engine()
                except Exception as exc:
                    self.engine._append_log(f"[NodeFlowPC] Watchdog: ошибка автоперезапуска: {exc}")

            uptime_note = f", uptime={uptime_sec:.1f}с" if self._watchdog_last_start_ts else ""
            self.engine._append_log(
                f"[NodeFlowPC] Watchdog: неожиданный выход {kind} (code={code}{uptime_note}), автоперезапуск через {delay:.1f}с ({attempt}/{self._watchdog_max_attempts})..."
            )
            timer = threading.Timer(delay, _do_restart)
            timer.daemon = True
            self._watchdog_timer = timer
            timer.start()

    def start_engine(self) -> dict[str, Any]:
        with self._watchdog_lock:
            self._user_stopped = False
        self._cancel_watchdog()
        ports = self.store.get_ports()
        profiles = self.store.get_profiles()
        settings = self.store.get_settings()
        engine_kind = settings.get("core_engine") or "xray"
        global_allow_lan = bool(settings.get("allow_lan", False))
        if engine_kind == "xray" and not self.engine._xray_bin.exists():
            engine_kind = "sing-box"
        if engine_kind == "xray":
            fp_pref = settings.get("utls_fingerprint", "ios")
            fp_override = None if fp_pref == "link" else fp_pref
            cfg = build_xray_config_from_ports(
                ports, profiles, fp_override=fp_override, allow_lan=global_allow_lan
            )
        else:
            cfg = build_singbox_config_from_ports(ports, profiles, allow_lan=global_allow_lan)
        res = self.engine.start(cfg, engine_kind=engine_kind)
        with self._watchdog_lock:
            self._watchdog_last_start_ts = time.monotonic()
        self._notify_change()
        return res

    def stop_engine(self) -> dict[str, Any]:
        with self._watchdog_lock:
            self._user_stopped = True
            self._watchdog_attempts = 0
        self._cancel_watchdog()
        res = self.engine.stop()
        self._notify_change()
        return res

    def restart_engine_if_running(self) -> dict[str, Any]:
        if not self.engine.is_running():
            return self.engine.status()
        return self.start_engine()

    def auto_start_if_enabled(self) -> None:
        enabled_slots = [
            s for s in self.store.get_ports() if s.get("enabled") and s.get("port") and s.get("profile_id")
        ]
        if enabled_slots:
            try:
                self.start_engine()
            except Exception:
                pass

    def _fetch_ports_map(self, sub_url: str, proxy_ports: list[ProxyTarget]) -> dict[str, Any] | None:
        map_url = derive_ports_map_url(sub_url)
        if not map_url:
            return None
        try:
            raw = fetch_url_text(map_url, timeout=6, proxy_ports=proxy_ports)
            data = json.loads(raw)
            if isinstance(data, dict):
                source = data.get("ports") if isinstance(data.get("ports"), dict) else data
                ports_out: dict[str, int] = {}
                for k, v in source.items():
                    if k == "order":
                        continue
                    try:
                        p = int(v)
                        if 1024 <= p <= 65535:
                            ports_out[str(k).strip().lower()] = p
                    except (TypeError, ValueError):
                        continue
                order_out: list[str] = []
                if isinstance(data.get("order"), list):
                    order_out = [str(x).strip().lower() for x in data["order"] if str(x).strip()]
                if ports_out or order_out:
                    return {"ports": ports_out, "order": order_out}
        except Exception:
            return None
        return None

    def sync_subscriptions(self, sub_id: str | None = None) -> dict[str, Any]:
        with self._sync_lock:
            subs = self.store.get_subscriptions()
            if sub_id:
                subs = [s for s in subs if s["id"] == sub_id]
            proxy_ports = self.get_active_proxy_targets()
            device_hwid = str(self.store.get_settings().get("device_hwid") or "").strip() or None

            any_active_changed = False
            results = []
            for sub in subs:
                try:
                    sub_meta: dict[str, Any] = {}
                    parsed, parse_errs = fetch_and_parse_subscription(
                        sub["url"],
                        timeout=12,
                        proxy_ports=proxy_ports,
                        hwid=device_hwid,
                        meta_out=sub_meta,
                    )
                    if not parsed:
                        err_msg = parse_errs[0] if parse_errs else "В подписке не найдено поддерживаемых ссылок"
                        self.store.update_subscription_meta(sub["id"], last_error=err_msg)
                        results.append({"id": sub["id"], "name": sub["name"], "ok": False, "error": err_msg})
                        continue
                    if is_placeholder_profiles(parsed):
                        stub_names = " · ".join(
                            str(p.get("name") or "").strip() for p in parsed[:3] if str(p.get("name") or "").strip()
                        )
                        err_msg = (
                            f"Подписка вернула заглушку вместо серверов: {stub_names}"
                            if stub_names
                            else "Подписка вернула только заглушки (0.0.0.0:1)"
                        )
                        self.store.update_subscription_meta(sub["id"], last_error=err_msg)
                        results.append({"id": sub["id"], "name": sub["name"], "ok": False, "error": err_msg})
                        continue

                    ports_map = self._fetch_ports_map(sub["url"], proxy_ports)
                    changed, count = self.store.merge_subscription_profiles(
                        sub["id"], parsed, ports_map=ports_map
                    )
                    if changed:
                        any_active_changed = True
                    self.store.update_subscription_meta(
                        sub["id"],
                        last_count=count,
                        last_error=None,
                        ports_map_applied=bool(ports_map),
                        auto_name=sub_meta.get("title"),
                    )
                    results.append(
                        {
                            "id": sub["id"],
                            "name": sub["name"],
                            "ok": True,
                            "count": count,
                            "changed": changed,
                            "ports_map_applied": bool(ports_map),
                        }
                    )
                except Exception as exc:
                    self.store.update_subscription_meta(sub["id"], last_error=str(exc))
                    results.append({"id": sub["id"], "name": sub["name"], "ok": False, "error": str(exc)})

            restarted = False
            restart_error = None
            if any_active_changed and self.engine.is_running():
                try:
                    self.restart_engine_if_running()
                    restarted = True
                except Exception as exc:
                    restart_error = str(exc)

            self._last_sync_ts = time.monotonic()
            self._notify_change()
            return {
                "results": results,
                "restarted": restarted,
                "restart_error": restart_error,
            }

    def check_ports(self, slot_id: str | None = None, trigger_alerts: bool = False) -> dict[str, Any]:
        """Check one or all enabled port sockets (TCP RTT to bound server + external IP via local proxy)."""
        with self._check_lock:
            if not self.engine.is_running():
                raise RuntimeError("Сначала запустите ядро, чтобы проверить локальные порты")

            ports = self.store.get_ports()
            profs_by_id = {p["id"]: p for p in self.store.get_profiles()}

            if slot_id:
                targets = [s for s in ports if s["id"] == slot_id]
                if not targets:
                    raise KeyError("Розетка порта не найдена")
                if not targets[0].get("enabled") or not targets[0].get("profile_id"):
                    raise ValueError("Порт выключен или не выбран сервер")
            else:
                targets = [s for s in ports if s.get("enabled") and s.get("port") and s.get("profile_id")]

            if not targets:
                return {"checked": []}

            results: list[dict[str, Any]] = []
            global_lan = bool(self.store.get_settings().get("allow_lan", False))
            max_workers = min(8, len(targets))
            with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
                future_map = {}
                for slot in targets:
                    prof = profs_by_id.get(slot.get("profile_id"))
                    if not prof:
                        continue
                    slot_auth = self.get_slot_proxy_auth(slot, global_allow_lan=global_lan)
                    fut = pool.submit(
                        check_port_connectivity,
                        int(slot["port"]),
                        10.0,
                        prof.get("server"),
                        prof.get("server_port"),
                        slot_auth,
                    )
                    future_map[fut] = (slot, prof)

                for fut in concurrent.futures.as_completed(future_map):
                    slot, prof = future_map[fut]
                    res = fut.result()
                    self.store.set_port_check(slot["id"], res)
                    results.append(
                        {
                            "slot_id": slot["id"],
                            "profile_id": prof["id"],
                            "port": slot["port"],
                            "label": slot.get("label") or str(slot["port"]),
                            "name": prof["name"],
                            **res,
                        }
                    )

            if trigger_alerts:
                self._process_alerts(results)

            self._last_health_ts = time.monotonic()
            self._notify_change()
            return {"checked": results}

    def ping_profiles(self, profile_id: str | None = None) -> dict[str, Any]:
        """Measure pure TCP ping for one or all profiles in the catalog."""
        profiles = self.store.get_profiles()
        targets = [p for p in profiles if p["id"] == profile_id] if profile_id else profiles
        if profile_id and not targets:
            raise KeyError("Профиль не найден")
        if not targets:
            return {"checked": []}

        checked_at = datetime.datetime.now().strftime("%H:%M:%S")
        results: list[dict[str, Any]] = []
        max_workers = min(8, len(targets))
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
            fut_map = {
                pool.submit(measure_tcp_ping, p.get("server"), p.get("server_port"), 2, 3.0): p
                for p in targets
            }
            for fut in concurrent.futures.as_completed(fut_map):
                prof = fut_map[fut]
                ping_ms = fut.result()
                prev = prof.get("last_check") if isinstance(prof.get("last_check"), dict) else {}
                updated = {
                    "ok": ping_ms is not None,
                    "ip": prev.get("ip") or prof.get("server"),
                    "country": prev.get("country") or "",
                    "country_code": prev.get("country_code") or "",
                    "ping_ms": ping_ms,
                    "http_ms": prev.get("http_ms"),
                    "latency_ms": ping_ms,
                    "error": None if ping_ms is not None else "TCP таймаут",
                    "checked_at": checked_at,
                }
                self.store.set_profile_check(prof["id"], updated)
                results.append({"profile_id": prof["id"], "name": prof["name"], **updated})
        self._notify_change()
        return {"checked": results}

    def check_profiles(self, profile_id: str | None = None, trigger_alerts: bool = False) -> dict[str, Any]:
        """Backwards-compatible entry point: checks sockets when profile_id is None, or pings a profile."""
        if profile_id:
            return self.ping_profiles(profile_id=profile_id)
        return self.check_ports(slot_id=None, trigger_alerts=trigger_alerts)

    def _process_alerts(self, check_results: list[dict[str, Any]]) -> None:
        settings = self.store.get_settings()
        token = settings.get("tg_bot_token", "")
        chat_id = settings.get("tg_chat_id", "")
        if not token or not chat_id:
            return

        healthy_port_nums = [int(r["port"]) for r in check_results if r.get("ok") and r.get("port")]
        all_targets = self.get_active_proxy_targets()
        target_by_port = {
            (t[0] if isinstance(t, tuple) else int(t)): t
            for t in all_targets
            if isinstance(t, (int, tuple))
        }
        fallback_ports: list[ProxyTarget] = [
            target_by_port.get(p, p) for p in healthy_port_nums
        ] + [
            t for pt, t in target_by_port.items() if pt not in healthy_port_nums
        ]

        for r in check_results:
            key_id = r.get("slot_id") or r.get("profile_id")
            port = r["port"]
            label = r.get("label") or str(port)
            name = r["name"]
            if r.get("ok"):
                self._fail_counts[key_id] = 0
                if self._alerted_down.get(key_id):
                    self._alerted_down[key_id] = False
                    country = f" ({r['country_code']})" if r.get("country_code") else ""
                    ping_val = r.get("ping_ms") if r.get("ping_ms") is not None else r.get("latency_ms")
                    msg = (
                        f"🟢 <b>NodeFlowPC: порт {port} ({label}) → {name} восстановлен</b>\n"
                        f"• Локальный порт: <code>127.0.0.1:{port}</code>\n"
                        f"• Внешний IP: <code>{r.get('ip') or '?'}</code>{country} (пинг {ping_val} мс)"
                    )
                    send_telegram_notification(token, chat_id, msg, proxy_ports=fallback_ports)
            else:
                fails = self._fail_counts.get(key_id, 0) + 1
                self._fail_counts[key_id] = fails
                if fails >= 2 and not self._alerted_down.get(key_id):
                    self._alerted_down[key_id] = True
                    err_txt = str(r.get("error") or "таймаут")[:140]
                    msg = (
                        f"🔴 <b>NodeFlowPC: порт {port} ({label}) → {name} недоступен (2 провала подряд)</b>\n"
                        f"• Локальный порт: <code>127.0.0.1:{port}</code>\n"
                        f"• Ошибка: <code>{err_txt}</code>"
                    )
                    send_telegram_notification(token, chat_id, msg, proxy_ports=fallback_ports)

    def send_test_telegram(self) -> tuple[bool, str]:
        settings = self.store.get_settings()
        token = settings.get("tg_bot_token", "")
        chat_id = settings.get("tg_chat_id", "")
        ports = self.get_active_proxy_ports()
        targets = self.get_active_proxy_targets()
        msg = (
            "✅ <b>NodeFlowPC: тестовое уведомление</b>\n"
            f"Активных портов: <b>{len(ports)}</b> "
            f"({', '.join(str(p) for p in ports) if ports else 'нет'})"
        )
        return send_telegram_notification(token, chat_id, msg, proxy_ports=targets)

    def start_background_tasks(self) -> None:
        if self._bg_thread and self._bg_thread.is_alive():
            return
        self._stop_event.clear()
        self._bg_thread = threading.Thread(target=self._scheduler_loop, daemon=True)
        self._bg_thread.start()

    def _safe_background_update_check(self) -> None:
        try:
            self.check_updates(silent=True)
        except Exception:
            pass

    def stop_background_tasks(self) -> None:
        self._stop_event.set()
        with self._watchdog_lock:
            self._user_stopped = True
        self._cancel_watchdog()

    def _scheduler_loop(self) -> None:
        while not self._stop_event.wait(2.0):
            try:
                settings = self.store.get_settings()
                now = time.monotonic()

                if settings.get("sync_enabled") and self.store.get_subscriptions():
                    sync_sec = max(60, int(settings.get("sync_interval_min") or 5) * 60)
                    if now - self._last_sync_ts >= sync_sec:
                        self._last_sync_ts = now
                        try:
                            self.sync_subscriptions()
                        except Exception:
                            pass

                if settings.get("health_check_enabled") and self.engine.is_running():
                    hc_sec = max(60, int(settings.get("health_check_interval_min") or 5) * 60)
                    if now - self._last_health_ts >= hc_sec:
                        self._last_health_ts = now
                        try:
                            self.check_profiles(trigger_alerts=True)
                        except Exception:
                            pass

                if settings.get("auto_check_updates"):
                    if now - self._last_update_check_ts >= AUTO_UPDATE_CHECK_INTERVAL_SEC:
                        self._last_update_check_ts = now
                        threading.Thread(target=self._safe_background_update_check, daemon=True).start()
            except Exception:
                pass
