from __future__ import annotations

import json
import mimetypes
import secrets
import threading
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .firewall import open_lan_port_in_firewall
from .monitor import PortRouterController
from .parsers import parse_subscription_content
from .paths import get_ui_dir


class LocalAPIServer:
    def __init__(
        self,
        controller: PortRouterController,
        on_shutdown: Any = None,
    ) -> None:
        self.controller = controller
        self.on_shutdown = on_shutdown
        self.api_token = secrets.token_urlsafe(24)
        self.ui_dir: Path = get_ui_dir()
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.port: int = 0

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> int:
        server_ref = self

        class RequestHandler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _send_bytes(self, status: int, content_type: str, body: bytes) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _send_json(self, status: int, obj: Any) -> None:
                data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self._send_bytes(status, "application/json; charset=utf-8", data)

            def _check_auth(self) -> bool:
                token = self.headers.get("X-Api-Token", "")
                if secrets.compare_digest(token, server_ref.api_token):
                    return True
                self._send_json(HTTPStatus.UNAUTHORIZED, {"ok": False, "error": "Unauthorized"})
                return False

            def _read_json(self) -> dict[str, Any]:
                length = int(self.headers.get("Content-Length") or 0)
                if length <= 0:
                    return {}
                raw = self.rfile.read(min(length, 2 * 1024 * 1024))
                if not raw:
                    return {}
                return json.loads(raw.decode("utf-8"))

            def _serve_static(self, rel_path: str) -> None:
                clean = rel_path.lstrip("/") or "index.html"
                target = (server_ref.ui_dir / clean).resolve()
                ui_root = server_ref.ui_dir.resolve()
                if not target.is_relative_to(ui_root) or not target.is_file():
                    self._send_bytes(HTTPStatus.NOT_FOUND, "text/plain; charset=utf-8", b"Not Found")
                    return

                if target.name == "index.html":
                    html = target.read_text(encoding="utf-8")
                    meta = f'<meta name="pr-token" content="{server_ref.api_token}">'
                    html = html.replace("<!--PR_TOKEN_META-->", meta)
                    self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", html.encode("utf-8"))
                    return

                ctype, _ = mimetypes.guess_type(str(target))
                if target.suffix == ".js":
                    ctype = "application/javascript; charset=utf-8"
                elif target.suffix == ".css":
                    ctype = "text/css; charset=utf-8"
                elif not ctype:
                    ctype = "application/octet-stream"
                self._send_bytes(HTTPStatus.OK, ctype, target.read_bytes())

            def do_GET(self) -> None:  # noqa: N802
                parsed = urllib.parse.urlsplit(self.path)
                path = parsed.path

                if path == "/api/state":
                    if not self._check_auth():
                        return
                    snap = server_ref.controller.store.get_public_snapshot(
                        server_ref.controller.engine.status(),
                        server_ref.controller.engine.get_logs(),
                        update_info=server_ref.controller.get_update_info(),
                    )
                    self._send_json(HTTPStatus.OK, {"ok": True, "data": snap})
                    return

                if path == "/api/logs":
                    if not self._check_auth():
                        return
                    qs = urllib.parse.parse_qs(parsed.query)
                    try:
                        after_seq = int((qs.get("after") or ["0"])[0])
                    except ValueError:
                        after_seq = 0
                    payload = server_ref.controller.engine.get_logs_since(after_seq=after_seq)
                    st = server_ref.controller.engine.status()
                    payload["running"] = st["running"]
                    payload["engine_kind"] = st["engine_kind"]
                    payload["engine_version"] = st["engine_version"]
                    self._send_json(HTTPStatus.OK, {"ok": True, **payload})
                    return

                if path == "/health":
                    self._send_json(HTTPStatus.OK, {"ok": True})
                    return

                self._serve_static(path)

            def do_POST(self) -> None:  # noqa: N802
                parsed = urllib.parse.urlsplit(self.path)
                path = parsed.path

                if not path.startswith("/api/"):
                    self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Not Found"})
                    return

                if not self._check_auth():
                    return

                try:
                    body = self._read_json()
                except Exception as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": f"Некорректный JSON: {exc}"})
                    return

                ctrl = server_ref.controller
                try:
                    if path == "/api/port/add":
                        slot = ctrl.store.add_port(
                            body.get("port"),
                            label=str(body.get("label") or ""),
                            profile_id=body.get("profile_id"),
                            enabled=bool(body.get("enabled", True)),
                            allow_lan=bool(body.get("allow_lan", False)),
                            lan_auth_enabled=bool(body.get("lan_auth_enabled", False)),
                            lan_user=str(body.get("lan_user") or ""),
                            lan_pass=str(body.get("lan_pass") or ""),
                        )
                        if ctrl.engine.is_running() and slot.get("enabled"):
                            ctrl.restart_engine_if_running()
                        snap = ctrl.store.get_public_snapshot(
                            ctrl.engine.status(),
                            ctrl.engine.get_logs(),
                            update_info=ctrl.get_update_info(),
                        )
                        self._send_json(HTTPStatus.OK, {"ok": True, "slot": slot, "data": snap})
                        return

                    if path == "/api/port/update":
                        sid = str(body.get("id") or "")
                        kwargs: dict[str, Any] = {}
                        if "port" in body:
                            kwargs["port"] = body["port"]
                        if "label" in body:
                            kwargs["label"] = body["label"]
                        if "profile_id" in body:
                            kwargs["profile_id"] = body["profile_id"]
                        if "enabled" in body:
                            kwargs["enabled"] = bool(body["enabled"])
                        if "allow_lan" in body:
                            kwargs["allow_lan"] = bool(body["allow_lan"])
                        if "lan_auth_enabled" in body:
                            kwargs["lan_auth_enabled"] = bool(body["lan_auth_enabled"])
                        if "lan_user" in body:
                            kwargs["lan_user"] = str(body["lan_user"] or "")
                        if "lan_pass" in body:
                            kwargs["lan_pass"] = str(body["lan_pass"] or "")
                        updated = ctrl.store.update_port(sid, **kwargs)
                        if ctrl.engine.is_running():
                            ctrl.restart_engine_if_running()
                        snap = ctrl.store.get_public_snapshot(
                            ctrl.engine.status(),
                            ctrl.engine.get_logs(),
                            update_info=ctrl.get_update_info(),
                        )
                        self._send_json(HTTPStatus.OK, {"ok": True, "slot": updated, "data": snap})
                        return

                    if path == "/api/port/delete":
                        sid = str(body.get("id") or "")
                        removed = ctrl.store.delete_port(sid)
                        if removed and ctrl.engine.is_running():
                            ctrl.restart_engine_if_running()
                        snap = ctrl.store.get_public_snapshot(
                            ctrl.engine.status(),
                            ctrl.engine.get_logs(),
                            update_info=ctrl.get_update_info(),
                        )
                        self._send_json(HTTPStatus.OK, {"ok": True, "removed": removed, "data": snap})
                        return

                    if path == "/api/port/reorder":
                        raw_ids = body.get("ids")
                        if not isinstance(raw_ids, list):
                            raise ValueError("Ожидался массив ids")
                        ctrl.store.reorder_ports([str(i) for i in raw_ids])
                        snap = ctrl.store.get_public_snapshot(
                            ctrl.engine.status(),
                            ctrl.engine.get_logs(),
                            update_info=ctrl.get_update_info(),
                        )
                        self._send_json(HTTPStatus.OK, {"ok": True, "data": snap})
                        return

                    if path == "/api/port/check":
                        sid = body.get("id")
                        res = ctrl.check_ports(slot_id=str(sid) if sid else None, trigger_alerts=False)
                        self._send_json(HTTPStatus.OK, {"ok": True, **res})
                        return

                    if path == "/api/port/firewall":
                        res = open_lan_port_in_firewall(body.get("port"))
                        if not res.get("ok"):
                            self._send_json(HTTPStatus.BAD_REQUEST, res)
                            return
                        self._send_json(HTTPStatus.OK, res)
                        return

                    if path == "/api/profile/ping":
                        pid = body.get("id") or body.get("profile_id")
                        res = ctrl.ping_profiles(profile_id=str(pid) if pid else None)
                        self._send_json(HTTPStatus.OK, {"ok": True, **res})
                        return

                    if path == "/api/profile/add":
                        raw_text = str(body.get("links") or body.get("text") or "").strip()
                        parsed_list, errs = parse_subscription_content(raw_text)
                        if not parsed_list:
                            raise ValueError(
                                errs[0]
                                if errs
                                else "Не найдено валидных ссылок vless/vmess/trojan/ss/socks/socks5/http"
                            )
                        added = ctrl.store.add_manual_profiles(parsed_list, auto_assign=False, create_slots=False)
                        self._send_json(
                            HTTPStatus.OK,
                            {
                                "ok": True,
                                "added": len(added),
                                "errors": errs,
                            },
                        )
                        return

                    if path == "/api/profile/update":
                        action = str(body.get("action") or "update")
                        pid = str(body.get("id") or "")
                        if action == "delete":
                            removed = ctrl.store.delete_profile(pid)
                            if removed and ctrl.engine.is_running():
                                ctrl.restart_engine_if_running()
                            self._send_json(HTTPStatus.OK, {"ok": True, "removed": removed})
                            return

                        kwargs: dict[str, Any] = {}
                        if "name" in body:
                            kwargs["name"] = body["name"]
                        if "port" in body:
                            kwargs["port"] = body["port"]
                        if "enabled" in body:
                            kwargs["enabled"] = bool(body["enabled"])
                        updated = ctrl.store.update_profile(pid, **kwargs)
                        if ctrl.engine.is_running():
                            ctrl.restart_engine_if_running()
                        self._send_json(HTTPStatus.OK, {"ok": True, "profile_id": updated["id"], "port": updated["port"], "enabled": updated["enabled"]})
                        return

                    if path == "/api/profile/reorder":
                        raw_ids = body.get("ids")
                        if not isinstance(raw_ids, list):
                            raise ValueError("Ожидался массив ids")
                        ctrl.store.reorder_profiles([str(i) for i in raw_ids])
                        snap = ctrl.store.get_public_snapshot(
                            ctrl.engine.status(),
                            ctrl.engine.get_logs(),
                            update_info=ctrl.get_update_info(),
                        )
                        self._send_json(HTTPStatus.OK, {"ok": True, "data": snap})
                        return

                    if path == "/api/subscription/add":
                        sub = ctrl.store.add_subscription(
                            str(body.get("name") or ""),
                            str(body.get("url") or ""),
                        )
                        sync_res = ctrl.sync_subscriptions(sub_id=sub["id"])
                        self._send_json(HTTPStatus.OK, {"ok": True, "subscription": sub, "sync": sync_res})
                        return

                    if path == "/api/subscription/rename":
                        sub_id = str(body.get("id") or "")
                        new_name = str(body.get("name") or "")
                        sub = ctrl.store.rename_subscription(sub_id, new_name)
                        self._send_json(HTTPStatus.OK, {"ok": True, "subscription": sub})
                        return

                    if path == "/api/subscription/delete":
                        sub_id = str(body.get("id") or "")
                        remove_profiles = bool(body.get("remove_profiles", True))
                        removed = ctrl.store.delete_subscription(sub_id, remove_profiles=remove_profiles)
                        if removed and ctrl.engine.is_running():
                            ctrl.restart_engine_if_running()
                        self._send_json(HTTPStatus.OK, {"ok": True, "removed": removed})
                        return

                    if path == "/api/subscription/sync":
                        sub_id = body.get("id")
                        sync_res = ctrl.sync_subscriptions(sub_id=str(sub_id) if sub_id else None)
                        self._send_json(HTTPStatus.OK, {"ok": True, "sync": sync_res})
                        return

                    if path == "/api/engine/start":
                        st = ctrl.start_engine()
                        self._send_json(HTTPStatus.OK, {"ok": True, "engine": st})
                        return

                    if path == "/api/engine/stop":
                        st = ctrl.stop_engine()
                        self._send_json(HTTPStatus.OK, {"ok": True, "engine": st})
                        return

                    if path == "/api/engine/restart":
                        st = ctrl.start_engine()
                        self._send_json(HTTPStatus.OK, {"ok": True, "engine": st})
                        return

                    if path == "/api/check":
                        sid = body.get("slot_id")
                        pid = body.get("profile_id")
                        if sid:
                            res = ctrl.check_ports(slot_id=str(sid), trigger_alerts=False)
                        elif pid:
                            res = ctrl.ping_profiles(profile_id=str(pid))
                        else:
                            res = ctrl.check_ports(slot_id=None, trigger_alerts=False)
                        self._send_json(HTTPStatus.OK, {"ok": True, **res})
                        return

                    if path == "/api/logs/clear":
                        seq = ctrl.engine.clear_logs()
                        self._send_json(HTTPStatus.OK, {"ok": True, "seq": seq})
                        return

                    if path == "/api/update/check":
                        info = ctrl.check_updates()
                        self._send_json(HTTPStatus.OK, {"ok": True, "update_info": info})
                        return

                    if path == "/api/update/download":
                        dl_url = body.get("download_url")
                        res = ctrl.download_update(download_url=str(dl_url) if dl_url else None)
                        status_code = HTTPStatus.OK if res.get("ok") else HTTPStatus.BAD_REQUEST
                        self._send_json(status_code, res)
                        return

                    if path == "/api/update/apply":
                        res = ctrl.apply_update(on_before_restart=server_ref.on_shutdown)
                        status_code = HTTPStatus.OK if res.get("ok") else HTTPStatus.BAD_REQUEST
                        self._send_json(status_code, res)
                        return

                    if path == "/api/update/install":
                        dl_url = body.get("download_url")
                        res = ctrl.install_update(
                            download_url=str(dl_url) if dl_url else None,
                            on_before_restart=server_ref.on_shutdown,
                        )
                        status_code = HTTPStatus.OK if res.get("ok") else HTTPStatus.BAD_REQUEST
                        self._send_json(status_code, res)
                        return

                    if path == "/api/settings":
                        if body.get("action") == "test_telegram":
                            # Save pending tg fields first if sent along
                            if "tg_bot_token" in body or "tg_chat_id" in body:
                                ctrl.store.update_settings(body)
                            ok, msg = ctrl.send_test_telegram()
                            self._send_json(HTTPStatus.OK if ok else HTTPStatus.BAD_REQUEST, {"ok": ok, "message": msg})
                            return
                        old_s = ctrl.store.get_settings()
                        pub = ctrl.store.update_settings(body)
                        if ctrl.engine.is_running() and (
                            old_s.get("core_engine") != pub.get("core_engine")
                            or old_s.get("utls_fingerprint") != pub.get("utls_fingerprint")
                            or bool(old_s.get("allow_lan", False)) != bool(pub.get("allow_lan", False))
                        ):
                            try:
                                ctrl.restart_engine_if_running()
                            except Exception:
                                pass
                        self._send_json(HTTPStatus.OK, {"ok": True, "settings": pub})
                        return

                    self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Unknown API endpoint"})
                except (ValueError, KeyError) as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
                except Exception as exc:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(exc)})

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), RequestHandler)
        self._httpd.daemon_threads = True
        self.port = int(self._httpd.server_address[1])
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return self.port

    def stop(self) -> None:
        if self._httpd:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except Exception:
                pass
            self._httpd = None
