from __future__ import annotations

import base64
import datetime
import hashlib
import hmac
import json
import platform
import secrets
import socket
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from .http_client import ProxyTarget, build_http_opener
from .version import APP_NAME, APP_VERSION

DEFAULT_GITHUB_CLIENT_ID = "Ov23lioc4xIOcprjRCqV"
GITHUB_DEVICE_CODE_URL = "https://github.com/login/device/code"
GITHUB_ACCESS_TOKEN_URL = "https://github.com/login/oauth/access_token"
GITHUB_API_BASE = "https://api.github.com"
GITHUB_SYNC_SCOPE = "gist"

SYNC_SCHEMA_VERSION = "nodeflowpc-sync-v1"
SYNC_GIST_FILENAME = "nodeflowpc-sync.json"
SYNC_GIST_DESCRIPTION = "NodeFlowPC Cloud Sync (private)"

_PBKDF2_ITERATIONS = 200_000
_CIPHER_NAME = "hmac-sha256-ctr-etm-v1"
_USER_AGENT = f"{APP_NAME}/{APP_VERSION}"


class CloudSyncError(Exception):
    """Base error for cloud synchronization operations."""

    def __init__(self, message: str, *, code: str = "sync_error") -> None:
        super().__init__(message)
        self.code = code


class SyncAuthError(CloudSyncError):
    """Authentication or authorization error (expired/invalid token, missing scope)."""

    def __init__(self, message: str, *, code: str = "auth_error") -> None:
        super().__init__(message, code=code)


class SyncEncryptionError(CloudSyncError):
    """Encryption/decryption error (missing or wrong master passphrase)."""

    def __init__(self, message: str, *, code: str = "encryption_error") -> None:
        super().__init__(message, code=code)


class SyncConflictError(CloudSyncError):
    """Remote cloud state is newer than the last synced revision."""

    def __init__(
        self,
        message: str,
        *,
        remote_updated_at: str = "",
        remote_revision: int = 0,
        remote_device: str = "",
    ) -> None:
        super().__init__(message, code="conflict")
        self.remote_updated_at = remote_updated_at
        self.remote_revision = remote_revision
        self.remote_device = remote_device


@dataclass
class DeviceFlowStart:
    device_code: str
    user_code: str
    verification_uri: str
    expires_in: int
    interval: int


@dataclass
class CloudAccount:
    provider: str
    login: str
    name: str = ""
    avatar_url: str = ""


@dataclass
class RemoteSyncMeta:
    gist_id: str
    updated_at: str
    revision: int
    encrypted: bool
    device_name: str = ""


@dataclass
class SyncPushResult:
    gist_id: str
    updated_at: str
    revision: int
    encrypted: bool


@dataclass
class SyncPullResult:
    gist_id: str
    updated_at: str
    revision: int
    encrypted: bool
    device_name: str
    payload: dict[str, Any]


# ---------------------------------------------------------------------------
# Client-side authenticated encryption (pure stdlib, Encrypt-then-MAC)
# ---------------------------------------------------------------------------

def _derive_keys(passphrase: str, salt: bytes, iterations: int = _PBKDF2_ITERATIONS) -> tuple[bytes, bytes]:
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        passphrase.encode("utf-8"),
        salt,
        iterations,
        dklen=64,
    )
    return dk[:32], dk[32:]


def _keystream_xor(enc_key: bytes, nonce: bytes, data: bytes) -> bytes:
    if not data:
        return b""
    out = bytearray(len(data))
    counter = 1
    offset = 0
    total = len(data)
    while offset < total:
        block = hmac.new(enc_key, nonce + struct.pack(">I", counter), hashlib.sha256).digest()
        chunk_len = min(32, total - offset)
        for i in range(chunk_len):
            out[offset + i] = data[offset + i] ^ block[i]
        offset += chunk_len
        counter += 1
    return bytes(out)


def encrypt_sync_payload(payload: dict[str, Any], passphrase: str) -> dict[str, Any]:
    """Encrypt a sync payload dict with a user passphrase using PBKDF2 + HMAC-SHA256-CTR + EtM."""
    secret = (passphrase or "").strip()
    if not secret:
        raise SyncEncryptionError("Master passphrase is required for encryption", code="passphrase_required")
    plaintext = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(16)
    enc_key, mac_key = _derive_keys(secret, salt, _PBKDF2_ITERATIONS)
    ciphertext = _keystream_xor(enc_key, nonce, plaintext)
    mac = hmac.new(
        mac_key,
        SYNC_SCHEMA_VERSION.encode("ascii") + salt + nonce + ciphertext,
        hashlib.sha256,
    ).digest()
    return {
        "kdf": "pbkdf2-hmac-sha256",
        "iterations": _PBKDF2_ITERATIONS,
        "cipher": _CIPHER_NAME,
        "salt_b64": base64.b64encode(salt).decode("ascii"),
        "nonce_b64": base64.b64encode(nonce).decode("ascii"),
        "ciphertext_b64": base64.b64encode(ciphertext).decode("ascii"),
        "mac_b64": base64.b64encode(mac).decode("ascii"),
    }


def decrypt_sync_payload(envelope: dict[str, Any], passphrase: str) -> dict[str, Any]:
    """Decrypt an encrypted sync envelope using the user's master passphrase."""
    secret = (passphrase or "").strip()
    if not secret:
        raise SyncEncryptionError("Master passphrase is required to decrypt cloud data", code="passphrase_required")
    try:
        iterations = int(envelope.get("iterations") or _PBKDF2_ITERATIONS)
        if iterations < 10_000 or iterations > 5_000_000:
            raise ValueError("Invalid KDF iterations")
        salt = base64.b64decode(str(envelope["salt_b64"]), validate=True)
        nonce = base64.b64decode(str(envelope["nonce_b64"]), validate=True)
        ciphertext = base64.b64decode(str(envelope["ciphertext_b64"]), validate=True)
        expected_mac = base64.b64decode(str(envelope["mac_b64"]), validate=True)
    except Exception as exc:
        raise SyncEncryptionError(f"Corrupted encrypted cloud payload: {exc}", code="corrupted_payload") from exc

    enc_key, mac_key = _derive_keys(secret, salt, iterations)
    actual_mac = hmac.new(
        mac_key,
        SYNC_SCHEMA_VERSION.encode("ascii") + salt + nonce + ciphertext,
        hashlib.sha256,
    ).digest()
    if not hmac.compare_digest(actual_mac, expected_mac):
        raise SyncEncryptionError("Incorrect master passphrase", code="wrong_passphrase")

    plaintext = _keystream_xor(enc_key, nonce, ciphertext)
    try:
        parsed = json.loads(plaintext.decode("utf-8"))
    except Exception as exc:
        raise SyncEncryptionError(f"Decrypted payload is not valid JSON: {exc}", code="corrupted_payload") from exc
    if not isinstance(parsed, dict):
        raise SyncEncryptionError("Decrypted payload must be a JSON object", code="corrupted_payload")
    return parsed


def _utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _default_device_name() -> str:
    host = ""
    try:
        host = socket.gethostname().strip()
    except Exception:
        host = ""
    sys_name = platform.system() or "PC"
    return f"{host} ({sys_name})" if host else sys_name


def build_sync_envelope(
    payload: dict[str, Any],
    *,
    revision: int = 1,
    encryption_passphrase: str = "",
    device_name: str = "",
    updated_at: str = "",
) -> dict[str, Any]:
    ts = updated_at or _utc_now_iso()
    dev = (device_name or _default_device_name()).strip()[:80]
    rev = max(1, int(revision))
    base: dict[str, Any] = {
        "schema": SYNC_SCHEMA_VERSION,
        "encrypted": False,
        "revision": rev,
        "updated_at": ts,
        "device_name": dev,
    }
    if (encryption_passphrase or "").strip():
        base["encrypted"] = True
        base.update(encrypt_sync_payload(payload, encryption_passphrase))
    else:
        base["payload"] = payload
    return base


def parse_sync_envelope(raw_text: str, *, encryption_passphrase: str = "") -> tuple[dict[str, Any], dict[str, Any]]:
    """Parse raw JSON envelope and return (meta_dict, decrypted_payload_dict)."""
    try:
        env = json.loads(raw_text)
    except Exception as exc:
        raise CloudSyncError(f"Invalid cloud sync JSON: {exc}", code="invalid_json") from exc
    if not isinstance(env, dict):
        raise CloudSyncError("Cloud sync file must be a JSON object", code="invalid_json")

    schema = str(env.get("schema") or "")
    if schema != SYNC_SCHEMA_VERSION:
        raise CloudSyncError(f"Unsupported sync schema: {schema or 'unknown'}", code="unsupported_schema")

    encrypted = bool(env.get("encrypted", False))
    meta = {
        "revision": int(env.get("revision") or 1),
        "updated_at": str(env.get("updated_at") or ""),
        "device_name": str(env.get("device_name") or ""),
        "encrypted": encrypted,
    }
    if encrypted:
        payload = decrypt_sync_payload(env, encryption_passphrase)
    else:
        payload = env.get("payload")
        if not isinstance(payload, dict):
            raise CloudSyncError("Cloud sync payload is missing or invalid", code="invalid_payload")
    return meta, payload


# ---------------------------------------------------------------------------
# Unified SyncProvider Interface
# ---------------------------------------------------------------------------

class SyncProvider(ABC):
    """Abstract cloud sync backend (GitHub Secret Gist now, Google Drive appDataFolder later)."""

    provider_id: str = "base"

    @abstractmethod
    def verify_auth(self) -> CloudAccount:
        raise NotImplementedError

    @abstractmethod
    def get_remote_meta(self) -> RemoteSyncMeta | None:
        raise NotImplementedError

    @abstractmethod
    def push(
        self,
        payload: dict[str, Any],
        *,
        encryption_passphrase: str = "",
        last_known_remote_updated_at: str = "",
        last_known_revision: int = 0,
        force: bool = False,
    ) -> SyncPushResult:
        raise NotImplementedError

    @abstractmethod
    def pull(self, *, encryption_passphrase: str = "") -> SyncPullResult:
        raise NotImplementedError


# ---------------------------------------------------------------------------
# GitHub OAuth Device Flow + Secret Gist Provider (Zero-Backend)
# ---------------------------------------------------------------------------

def _http_json_request(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body_bytes: bytes | None = None,
    timeout: float = 15.0,
    proxy_port: ProxyTarget | None = None,
) -> tuple[int, dict[str, str], dict[str, Any] | list[Any]]:
    req_headers = {"User-Agent": _USER_AGENT}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=body_bytes, headers=req_headers, method=method)
    opener = build_http_opener(proxy_port=proxy_port, with_cookies=False)
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            data = json.loads(raw) if raw.strip() else {}
            return int(resp.status), resp_headers, data
    except urllib.error.HTTPError as exc:
        raw_err = ""
        try:
            raw_err = exc.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        err_headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
        try:
            err_data = json.loads(raw_err) if raw_err.strip() else {}
        except Exception:
            err_data = {"message": raw_err.strip() or str(exc)}
        return int(exc.code), err_headers, err_data
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise CloudSyncError(f"Network error contacting GitHub: {exc}", code="network_error") from exc


def start_github_device_flow(
    client_id: str = DEFAULT_GITHUB_CLIENT_ID,
    *,
    scope: str = GITHUB_SYNC_SCOPE,
    proxy_port: ProxyTarget | None = None,
    timeout: float = 15.0,
) -> DeviceFlowStart:
    """Start GitHub OAuth Device Flow (RFC 8628) — no client_secret required."""
    cid = (client_id or "").strip()
    if not cid:
        raise SyncAuthError("GitHub OAuth Client ID is empty", code="missing_client_id")
    body = urllib.parse.urlencode({"client_id": cid, "scope": scope}).encode("utf-8")
    status, _hdrs, data = _http_json_request(
        GITHUB_DEVICE_CODE_URL,
        method="POST",
        headers={
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        body_bytes=body,
        timeout=timeout,
        proxy_port=proxy_port,
    )
    if not isinstance(data, dict):
        raise SyncAuthError("Unexpected response from GitHub Device Flow", code="device_flow_error")
    if status >= 400 or data.get("error"):
        err_code = str(data.get("error") or f"http_{status}")
        err_desc = str(data.get("error_description") or data.get("message") or err_code)
        raise SyncAuthError(f"GitHub Device Flow error: {err_desc}", code=err_code)

    device_code = str(data.get("device_code") or "").strip()
    user_code = str(data.get("user_code") or "").strip()
    verification_uri = str(data.get("verification_uri") or "https://github.com/login/device").strip()
    if not device_code or not user_code:
        raise SyncAuthError("GitHub did not return device_code / user_code", code="device_flow_error")

    return DeviceFlowStart(
        device_code=device_code,
        user_code=user_code,
        verification_uri=verification_uri,
        expires_in=max(60, int(data.get("expires_in") or 900)),
        interval=max(5, int(data.get("interval") or 5)),
    )


def poll_github_device_flow(
    device_code: str,
    *,
    client_id: str = DEFAULT_GITHUB_CLIENT_ID,
    interval: int = 5,
    expires_in: int = 900,
    stop_event: threading.Event | None = None,
    proxy_port: ProxyTarget | None = None,
    sleep_fn: Any = time.sleep,
) -> str:
    """Poll GitHub OAuth access_token endpoint until authorized, cancelled, or expired."""
    cid = (client_id or "").strip()
    if not cid or not (device_code or "").strip():
        raise SyncAuthError("Invalid Device Flow parameters", code="device_flow_error")

    poll_interval = max(5, int(interval))
    deadline = time.monotonic() + max(30, int(expires_in))
    body = urllib.parse.urlencode(
        {
            "client_id": cid,
            "device_code": device_code.strip(),
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
        }
    ).encode("utf-8")

    while time.monotonic() < deadline:
        if stop_event is not None and stop_event.is_set():
            raise SyncAuthError("GitHub sign-in cancelled", code="cancelled")

        # Interruptible wait before each poll
        waited = 0.0
        while waited < poll_interval:
            if stop_event is not None and stop_event.is_set():
                raise SyncAuthError("GitHub sign-in cancelled", code="cancelled")
            step = min(0.25, poll_interval - waited)
            sleep_fn(step)
            waited += step

        if stop_event is not None and stop_event.is_set():
            raise SyncAuthError("GitHub sign-in cancelled", code="cancelled")

        status, _hdrs, data = _http_json_request(
            GITHUB_ACCESS_TOKEN_URL,
            method="POST",
            headers={
                "Accept": "application/json",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            body_bytes=body,
            timeout=15.0,
            proxy_port=proxy_port,
        )
        if not isinstance(data, dict):
            continue

        token = str(data.get("access_token") or "").strip()
        if token:
            return token

        err = str(data.get("error") or "").strip()
        if err == "authorization_pending":
            continue
        if err == "slow_down":
            new_int = int(data.get("interval") or (poll_interval + 5))
            poll_interval = max(poll_interval + 5, new_int)
            continue
        if err == "expired_token":
            raise SyncAuthError("Device code expired. Please try signing in again.", code="expired_token")
        if err == "access_denied":
            raise SyncAuthError("GitHub sign-in was denied by user.", code="access_denied")
        if err:
            desc = str(data.get("error_description") or err)
            raise SyncAuthError(f"GitHub OAuth error: {desc}", code=err)
        if status >= 400:
            raise SyncAuthError(f"GitHub OAuth HTTP {status}", code=f"http_{status}")

    raise SyncAuthError("Device code expired. Please try signing in again.", code="expired_token")


class GitHubGistProvider(SyncProvider):
    """Stores NodeFlowPC sync state in a private (Secret) GitHub Gist (`nodeflowpc-sync.json`)."""

    provider_id = "github"

    def __init__(
        self,
        token: str,
        *,
        gist_id: str = "",
        proxy_port: ProxyTarget | None = None,
        timeout: float = 20.0,
    ) -> None:
        self._token = (token or "").strip()
        self._gist_id = (gist_id or "").strip()
        self._proxy_port = proxy_port
        self._timeout = timeout

    @property
    def gist_id(self) -> str:
        return self._gist_id

    def _api_headers(self) -> dict[str, str]:
        if not self._token:
            raise SyncAuthError("Not signed in to GitHub", code="not_authenticated")
        return {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def _api_call(
        self,
        path: str,
        *,
        method: str = "GET",
        json_body: dict[str, Any] | None = None,
    ) -> tuple[int, dict[str, str], dict[str, Any] | list[Any]]:
        url = path if path.startswith("https://") else f"{GITHUB_API_BASE}{path}"
        headers = self._api_headers()
        body_bytes: bytes | None = None
        if json_body is not None:
            headers["Content-Type"] = "application/json; charset=utf-8"
            body_bytes = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
        status, resp_headers, data = _http_json_request(
            url,
            method=method,
            headers=headers,
            body_bytes=body_bytes,
            timeout=self._timeout,
            proxy_port=self._proxy_port,
        )
        if status == 401:
            raise SyncAuthError("GitHub token is invalid or expired. Please sign in again.", code="unauthorized")
        if status == 403:
            msg = data.get("message", "") if isinstance(data, dict) else ""
            raise SyncAuthError(f"GitHub access forbidden: {msg or 'check token permissions (gist)'}", code="forbidden")
        return status, resp_headers, data

    def verify_auth(self) -> CloudAccount:
        status, headers, data = self._api_call("/user")
        if status >= 400 or not isinstance(data, dict) or not data.get("login"):
            msg = data.get("message", f"HTTP {status}") if isinstance(data, dict) else f"HTTP {status}"
            raise SyncAuthError(f"Failed to verify GitHub account: {msg}", code="auth_failed")

        # Classic OAuth tokens & classic PATs expose X-OAuth-Scopes; verify 'gist' scope when present
        scopes_raw = headers.get("x-oauth-scopes", "").strip()
        if scopes_raw:
            scopes = {s.strip().lower() for s in scopes_raw.split(",") if s.strip()}
            if "gist" not in scopes:
                raise SyncAuthError(
                    "GitHub token does not have the required 'gist' scope.",
                    code="missing_gist_scope",
                )

        return CloudAccount(
            provider=self.provider_id,
            login=str(data.get("login") or ""),
            name=str(data.get("name") or ""),
            avatar_url=str(data.get("avatar_url") or ""),
        )

    def _fetch_gist_by_id(self, gid: str) -> dict[str, Any] | None:
        if not gid:
            return None
        status, _hdrs, data = self._api_call(f"/gists/{urllib.parse.quote(gid, safe='')}")
        if status == 404:
            return None
        if status >= 400 or not isinstance(data, dict):
            msg = data.get("message", f"HTTP {status}") if isinstance(data, dict) else f"HTTP {status}"
            raise CloudSyncError(f"Failed to fetch Gist: {msg}", code="gist_fetch_failed")
        return data

    def _find_sync_gist(self) -> dict[str, Any] | None:
        if self._gist_id:
            found = self._fetch_gist_by_id(self._gist_id)
            if found is not None:
                files = found.get("files") or {}
                if SYNC_GIST_FILENAME in files:
                    return found

        status, _hdrs, data = self._api_call("/gists?per_page=100")
        if status >= 400 or not isinstance(data, list):
            msg = data.get("message", f"HTTP {status}") if isinstance(data, dict) else f"HTTP {status}"
            raise CloudSyncError(f"Failed to list GitHub Gists: {msg}", code="gist_list_failed")

        for item in data:
            if not isinstance(item, dict):
                continue
            files = item.get("files") or {}
            if SYNC_GIST_FILENAME in files and not bool(item.get("public", False)):
                gid = str(item.get("id") or "").strip()
                if gid:
                    self._gist_id = gid
                    full = self._fetch_gist_by_id(gid)
                    return full or item
        return None

    def _read_gist_file_content(self, gist: dict[str, Any]) -> str:
        files = gist.get("files") or {}
        finfo = files.get(SYNC_GIST_FILENAME)
        if not isinstance(finfo, dict):
            raise CloudSyncError(f"Sync file {SYNC_GIST_FILENAME} not found in Gist", code="sync_file_missing")
        content = finfo.get("content")
        truncated = bool(finfo.get("truncated", False))
        if isinstance(content, str) and not truncated:
            return content
        raw_url = str(finfo.get("raw_url") or "").strip()
        if not raw_url:
            if isinstance(content, str):
                return content
            raise CloudSyncError("Gist file content is empty", code="sync_file_empty")
        opener = build_http_opener(proxy_port=self._proxy_port, with_cookies=False)
        req = urllib.request.Request(raw_url, headers={"User-Agent": _USER_AGENT})
        try:
            with opener.open(req, timeout=self._timeout) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except Exception as exc:
            raise CloudSyncError(f"Failed to download Gist raw content: {exc}", code="gist_raw_failed") from exc

    def _extract_remote_meta_from_gist(self, gist: dict[str, Any]) -> RemoteSyncMeta:
        gid = str(gist.get("id") or self._gist_id or "")
        gist_updated = str(gist.get("updated_at") or "")
        try:
            raw = self._read_gist_file_content(gist)
            env = json.loads(raw)
            if isinstance(env, dict) and env.get("schema") == SYNC_SCHEMA_VERSION:
                return RemoteSyncMeta(
                    gist_id=gid,
                    updated_at=str(env.get("updated_at") or gist_updated),
                    revision=int(env.get("revision") or 1),
                    encrypted=bool(env.get("encrypted", False)),
                    device_name=str(env.get("device_name") or ""),
                )
        except Exception:
            pass
        return RemoteSyncMeta(
            gist_id=gid,
            updated_at=gist_updated,
            revision=1,
            encrypted=False,
            device_name="",
        )

    def get_remote_meta(self) -> RemoteSyncMeta | None:
        gist = self._find_sync_gist()
        if gist is None:
            return None
        return self._extract_remote_meta_from_gist(gist)

    def push(
        self,
        payload: dict[str, Any],
        *,
        encryption_passphrase: str = "",
        last_known_remote_updated_at: str = "",
        last_known_revision: int = 0,
        force: bool = False,
    ) -> SyncPushResult:
        existing = self._find_sync_gist()
        next_revision = max(1, int(last_known_revision) + 1)

        if existing is not None:
            remote_meta = self._extract_remote_meta_from_gist(existing)
            if not force:
                conflict = False
                if last_known_remote_updated_at and remote_meta.updated_at:
                    if remote_meta.updated_at > last_known_remote_updated_at:
                        conflict = True
                elif not last_known_remote_updated_at and last_known_revision == 0 and remote_meta.revision >= 1:
                    # First push from a fresh device while cloud already has a backup
                    conflict = True
                if last_known_revision > 0 and remote_meta.revision > last_known_revision:
                    conflict = True
                if conflict:
                    raise SyncConflictError(
                        "Cloud backup is newer than this device's last sync.",
                        remote_updated_at=remote_meta.updated_at,
                        remote_revision=remote_meta.revision,
                        remote_device=remote_meta.device_name,
                    )
            next_revision = max(next_revision, remote_meta.revision + 1)

        envelope = build_sync_envelope(
            payload,
            revision=next_revision,
            encryption_passphrase=encryption_passphrase,
        )
        content_str = json.dumps(envelope, ensure_ascii=False, indent=2)
        body = {
            "description": SYNC_GIST_DESCRIPTION,
            "files": {
                SYNC_GIST_FILENAME: {
                    "content": content_str,
                }
            },
        }

        if existing is not None:
            gid = str(existing.get("id") or self._gist_id)
            status, _hdrs, data = self._api_call(
                f"/gists/{urllib.parse.quote(gid, safe='')}",
                method="PATCH",
                json_body=body,
            )
        else:
            body["public"] = False
            status, _hdrs, data = self._api_call("/gists", method="POST", json_body=body)

        if status >= 400 or not isinstance(data, dict) or not data.get("id"):
            msg = data.get("message", f"HTTP {status}") if isinstance(data, dict) else f"HTTP {status}"
            raise CloudSyncError(f"Failed to save cloud backup: {msg}", code="gist_save_failed")

        self._gist_id = str(data["id"])
        return SyncPushResult(
            gist_id=self._gist_id,
            updated_at=str(envelope["updated_at"]),
            revision=int(envelope["revision"]),
            encrypted=bool(envelope["encrypted"]),
        )

    def pull(self, *, encryption_passphrase: str = "") -> SyncPullResult:
        existing = self._find_sync_gist()
        if existing is None:
            raise CloudSyncError("No cloud backup found in your GitHub Gists.", code="not_found")
        gid = str(existing.get("id") or self._gist_id)
        self._gist_id = gid
        raw = self._read_gist_file_content(existing)
        meta, payload = parse_sync_envelope(raw, encryption_passphrase=encryption_passphrase)
        return SyncPullResult(
            gist_id=gid,
            updated_at=str(meta.get("updated_at") or existing.get("updated_at") or ""),
            revision=int(meta.get("revision") or 1),
            encrypted=bool(meta.get("encrypted", False)),
            device_name=str(meta.get("device_name") or ""),
            payload=payload,
        )
