from __future__ import annotations

import base64
import hashlib
import json
import platform
import re
import sys
import urllib.parse
import urllib.request
from typing import Any

from .http_client import ProxyTarget, build_http_opener


SUPPORTED_SCHEMES = ("vless://", "vmess://", "trojan://", "ss://", "socks://", "socks5://", "http://")

REGION_RULES: list[tuple[str, list[str]]] = [
    ("usa", ["🇺🇸", "usa", "united states", "сша", "us-east", "us-west", "us-central", "america", "америк", "carolina", "oregon", "iowa", "virginia"]),
    ("sweden", ["🇸🇪", "sweden", "швеци", "stockholm", "стокгольм", "europe-north2", "swe"]),
    ("taiwan", ["🇹🇼", "taiwan", "тайван", "taipei", "asia-east1", "twn"]),
    ("finland", ["🇫🇮", "finland", "финлянди", "helsinki", "europe-north1"]),
    ("netherlands", ["🇳🇱", "netherlands", "нидерланд", "holland", "amsterdam", "europe-west4"]),
    ("germany", ["🇩🇪", "germany", "германи", "frankfurt", "berlin", "europe-west3"]),
    ("poland", ["🇵🇱", "poland", "польш", "warsaw", "europe-central2"]),
    ("uk", ["🇬🇧", "united kingdom", "britain", "london", "великобритани", "england"]),
    ("france", ["🇫🇷", "france", "франци", "paris"]),
    ("japan", ["🇯🇵", "japan", "япони", "tokyo", "osaka"]),
    ("singapore", ["🇸🇬", "singapore", "сингапур"]),
    ("hongkong", ["🇭🇰", "hong kong", "hongkong", "гонконг"]),
    ("canada", ["🇨🇦", "canada", "канад", "toronto", "montreal"]),
    ("switzerland", ["🇨🇭", "switzerland", "швейцари", "zurich"]),
    ("turkey", ["🇹🇷", "turkey", "турци", "istanbul"]),
    ("kazakhstan", ["🇰🇿", "kazakhstan", "казахстан"]),
]

SHORT_CODE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("usa", re.compile(r"(?:^|[\s\-_(\[\|])us(?:$|[\s\-_)\]\|])", re.IGNORECASE)),
    ("sweden", re.compile(r"(?:^|[\s\-_(\[\|])se(?:$|[\s\-_)\]\|])", re.IGNORECASE)),
    ("taiwan", re.compile(r"(?:^|[\s\-_(\[\|])tw(?:$|[\s\-_)\]\|])", re.IGNORECASE)),
    ("finland", re.compile(r"(?:^|[\s\-_(\[\|])fi(?:$|[\s\-_)\]\|])", re.IGNORECASE)),
    ("netherlands", re.compile(r"(?:^|[\s\-_(\[\|])nl(?:$|[\s\-_)\]\|])", re.IGNORECASE)),
    ("germany", re.compile(r"(?:^|[\s\-_(\[\|])de(?:$|[\s\-_)\]\|])", re.IGNORECASE)),
    ("poland", re.compile(r"(?:^|[\s\-_(\[\|])pl(?:$|[\s\-_)\]\|])", re.IGNORECASE)),
    ("uk", re.compile(r"(?:^|[\s\-_(\[\|])uk(?:$|[\s\-_)\]\|])", re.IGNORECASE)),
]


def _b64_decode(raw: str) -> bytes:
    cleaned = re.sub(r"\s+", "", raw.strip())
    pad = (-len(cleaned)) % 4
    cleaned += "=" * pad
    # Handle urlsafe alphabet transparently
    if "-" in cleaned or "_" in cleaned:
        return base64.urlsafe_b64decode(cleaned)
    return base64.b64decode(cleaned)


def clean_proxy_link(link: str) -> str:
    """Strip empty query parameters (e.g. headerType=&path=&host=) while preserving fragment."""
    s = link.strip()
    if not s.lower().startswith(("vless://", "trojan://")):
        return s
    hash_idx = s.find("#")
    base = s[:hash_idx] if hash_idx >= 0 else s
    remark = s[hash_idx:] if hash_idx >= 0 else ""
    q_idx = base.find("?")
    if q_idx < 0:
        return s
    prefix = base[:q_idx]
    query_str = base[q_idx + 1 :]
    kept = []
    for part in query_str.split("&"):
        if not part:
            continue
        if "=" in part:
            k, v = part.split("=", 1)
            if v.strip():
                kept.append(f"{k}={v}")
        elif part.strip():
            kept.append(part)
    return prefix + ("?" + "&".join(kept) if kept else "") + remark


def detect_region_key(name: str) -> str | None:
    text = (name or "").strip()
    if not text:
        return None
    low = text.lower()
    for canonical, tokens in REGION_RULES:
        for tok in tokens:
            if tok in low or tok in text:
                return canonical
    for canonical, pat in SHORT_CODE_PATTERNS:
        if pat.search(text):
            return canonical
    return None


def compute_match_key(name: str, protocol: str, credential: str = "", server: str = "") -> str:
    """
    Generate a stable match_key so that when a server IP rotates in a Gist subscription,
    the updated link preserves its previously assigned local port and enabled state.
    """
    region = detect_region_key(name)
    if region:
        return region

    # Normalize human-readable remark (strip IPs and noisy punctuation)
    cleaned = re.sub(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", "", name or "")
    cleaned = re.sub(r"[^a-zA-Zа-яА-ЯёЁ0-9]+", " ", cleaned).strip().lower()
    if cleaned:
        return f"name:{cleaned[:48]}"

    seed = f"{protocol}:{credential or server}"
    return "hash:" + hashlib.sha1(seed.encode("utf-8")).hexdigest()[:12]


def _parse_query(query: str) -> dict[str, str]:
    pairs = urllib.parse.parse_qsl(query, keep_blank_values=False)
    return {k: v.strip() for k, v in pairs if v.strip()}


def _build_transport(net: str, params: dict[str, str]) -> dict[str, Any] | None:
    net = (net or "tcp").lower()
    if net == "ws":
        raw_path = params.get("path", "/") or "/"
        max_early_data = 0
        # Handle ?ed=2048 embedded in WS path
        if "?ed=" in raw_path:
            p_part, ed_part = raw_path.split("?ed=", 1)
            raw_path = p_part or "/"
            try:
                max_early_data = int(re.match(r"\d+", ed_part).group(0))  # type: ignore[union-attr]
            except Exception:
                max_early_data = 0
        tr: dict[str, Any] = {"type": "ws", "path": raw_path}
        host_hdr = params.get("host", "")
        if host_hdr:
            tr["headers"] = {"Host": host_hdr}
        if max_early_data > 0:
            tr["max_early_data"] = max_early_data
            tr["early_data_header_name"] = "Sec-WebSocket-Protocol"
        return tr
    if net == "grpc":
        svc = params.get("serviceName") or params.get("path") or ""
        tr = {"type": "grpc"}
        if svc:
            tr["service_name"] = svc
        return tr
    if net == "httpupgrade":
        tr = {"type": "httpupgrade", "path": params.get("path", "/") or "/"}
        if params.get("host"):
            tr["host"] = params["host"]
        return tr
    if net in ("h2", "http"):
        tr = {"type": "http", "path": params.get("path", "/") or "/"}
        if params.get("host"):
            tr["host"] = [h.strip() for h in params["host"].split(",") if h.strip()]
        return tr
    if net in ("xhttp", "splithttp"):
        tr = {"type": "xhttp", "path": params.get("path", "/") or "/"}
        if params.get("host"):
            tr["host"] = params["host"]
        if params.get("mode"):
            tr["mode"] = params["mode"]
        if params.get("extra"):
            try:
                extra_obj = json.loads(params["extra"])
                if isinstance(extra_obj, dict) and extra_obj:
                    tr["extra"] = extra_obj
            except Exception:
                pass
        return tr
    return None


def parse_vless(link: str) -> dict[str, Any]:
    cleaned = clean_proxy_link(link)
    parsed = urllib.parse.urlsplit(cleaned)
    if parsed.scheme.lower() != "vless":
        raise ValueError("Ожидалась ссылка vless://")

    uuid = urllib.parse.unquote(parsed.username or "").strip()
    server = (parsed.hostname or "").strip()
    port = parsed.port
    if not uuid or not server or not port:
        raise ValueError("Некорректная VLESS ссылка (отсутствует UUID, хост или порт)")

    params = _parse_query(parsed.query)
    remark = urllib.parse.unquote(parsed.fragment or "").strip() or f"VLESS {server}"
    net = params.get("type", "tcp").lower()
    security = params.get("security", "none").lower()
    flow = params.get("flow", "").strip()
    sni = params.get("sni") or params.get("host") or server
    fp = params.get("fp", "").strip()
    pbk = params.get("pbk", "").strip()
    sid = params.get("sid", "").strip()
    alpn_raw = params.get("alpn", "").strip()
    insecure = params.get("allowInsecure", "").lower() in ("1", "true", "yes")
    packet_encoding = params.get("packetEncoding", "xudp").strip() or "xudp"

    outbound: dict[str, Any] = {
        "type": "vless",
        "server": server,
        "server_port": int(port),
        "uuid": uuid,
        "packet_encoding": packet_encoding,
    }

    if flow and net in ("tcp", "raw"):
        outbound["flow"] = flow

    if security == "reality":
        if not pbk:
            raise ValueError("В VLESS Reality ссылке отсутствует параметр pbk (public_key)")
        tls_cfg: dict[str, Any] = {
            "enabled": True,
            "server_name": sni,
            "utls": {
                "enabled": True,
                "fingerprint": fp or "chrome",
            },
            "reality": {
                "enabled": True,
                "public_key": pbk,
            },
        }
        if sid:
            tls_cfg["reality"]["short_id"] = sid
        outbound["tls"] = tls_cfg
    elif security == "tls":
        tls_cfg = {
            "enabled": True,
            "server_name": sni,
        }
        if insecure:
            tls_cfg["insecure"] = True
        if fp:
            tls_cfg["utls"] = {"enabled": True, "fingerprint": fp}
        if alpn_raw:
            tls_cfg["alpn"] = [a.strip() for a in alpn_raw.split(",") if a.strip()]
        outbound["tls"] = tls_cfg

    transport = _build_transport(net, params)
    if transport:
        outbound["transport"] = transport

    return {
        "name": remark,
        "protocol": "vless",
        "server": server,
        "server_port": int(port),
        "raw_link": cleaned,
        "credential_hash": hashlib.sha1(uuid.encode("utf-8")).hexdigest()[:12],
        "match_key": compute_match_key(remark, "vless", credential=uuid, server=server),
        "outbound": outbound,
    }


def parse_vmess(link: str) -> dict[str, Any]:
    body = link.strip()[len("vmess://") :]
    if "#" in body:
        body = body.split("#", 1)[0]
    try:
        data = json.loads(_b64_decode(body).decode("utf-8"))
    except Exception as exc:
        raise ValueError(f"Не удалось декодировать VMess JSON: {exc}") from exc

    server = str(data.get("add") or "").strip()
    port = int(data.get("port") or 0)
    uuid = str(data.get("id") or "").strip()
    if not server or not port or not uuid:
        raise ValueError("Некорректная VMess ссылка (отсутствует add, port или id)")

    remark = str(data.get("ps") or "").strip() or f"VMess {server}"
    security = str(data.get("scy") or data.get("security") or "auto").strip() or "auto"
    alter_id = int(data.get("aid") or 0)
    net = str(data.get("net") or "tcp").strip().lower()
    tls_flag = str(data.get("tls") or "").strip().lower()
    sni = str(data.get("sni") or data.get("host") or server).strip()
    fp = str(data.get("fp") or "").strip()
    alpn_raw = str(data.get("alpn") or "").strip()

    outbound: dict[str, Any] = {
        "type": "vmess",
        "server": server,
        "server_port": port,
        "uuid": uuid,
        "security": security,
        "alter_id": alter_id,
    }

    if tls_flag == "tls":
        tls_cfg: dict[str, Any] = {"enabled": True, "server_name": sni}
        if fp:
            tls_cfg["utls"] = {"enabled": True, "fingerprint": fp}
        if alpn_raw:
            tls_cfg["alpn"] = [a.strip() for a in alpn_raw.split(",") if a.strip()]
        outbound["tls"] = tls_cfg

    transport = _build_transport(
        net,
        {
            "path": str(data.get("path") or ""),
            "host": str(data.get("host") or ""),
            "serviceName": str(data.get("path") or ""),
        },
    )
    if transport:
        outbound["transport"] = transport

    return {
        "name": remark,
        "protocol": "vmess",
        "server": server,
        "server_port": port,
        "raw_link": link.strip(),
        "credential_hash": hashlib.sha1(uuid.encode("utf-8")).hexdigest()[:12],
        "match_key": compute_match_key(remark, "vmess", credential=uuid, server=server),
        "outbound": outbound,
    }


def parse_trojan(link: str) -> dict[str, Any]:
    cleaned = clean_proxy_link(link)
    parsed = urllib.parse.urlsplit(cleaned)
    if parsed.scheme.lower() != "trojan":
        raise ValueError("Ожидалась ссылка trojan://")

    password = urllib.parse.unquote(parsed.username or "").strip()
    server = (parsed.hostname or "").strip()
    port = parsed.port
    if not password or not server or not port:
        raise ValueError("Некорректная Trojan ссылка (отсутствует пароль, хост или порт)")

    params = _parse_query(parsed.query)
    remark = urllib.parse.unquote(parsed.fragment or "").strip() or f"Trojan {server}"
    net = params.get("type", "tcp").lower()
    security = params.get("security", "tls").lower()
    sni = params.get("sni") or params.get("peer") or params.get("host") or server
    fp = params.get("fp", "").strip()
    alpn_raw = params.get("alpn", "").strip()
    insecure = params.get("allowInsecure", "").lower() in ("1", "true", "yes")

    outbound: dict[str, Any] = {
        "type": "trojan",
        "server": server,
        "server_port": int(port),
        "password": password,
    }

    if security != "none":
        tls_cfg: dict[str, Any] = {"enabled": True, "server_name": sni}
        if insecure:
            tls_cfg["insecure"] = True
        if fp:
            tls_cfg["utls"] = {"enabled": True, "fingerprint": fp}
        if alpn_raw:
            tls_cfg["alpn"] = [a.strip() for a in alpn_raw.split(",") if a.strip()]
        outbound["tls"] = tls_cfg

    transport = _build_transport(net, params)
    if transport:
        outbound["transport"] = transport

    return {
        "name": remark,
        "protocol": "trojan",
        "server": server,
        "server_port": int(port),
        "raw_link": cleaned,
        "credential_hash": hashlib.sha1(password.encode("utf-8")).hexdigest()[:12],
        "match_key": compute_match_key(remark, "trojan", credential=password, server=server),
        "outbound": outbound,
    }


def parse_ss(link: str) -> dict[str, Any]:
    raw = link.strip()
    if not raw.lower().startswith("ss://"):
        raise ValueError("Ожидалась ссылка ss://")

    body = raw[5:]
    remark = ""
    if "#" in body:
        body, frag = body.split("#", 1)
        remark = urllib.parse.unquote(frag).strip()

    query_params: dict[str, str] = {}
    if "?" in body:
        body, q = body.split("?", 1)
        query_params = _parse_query(q)

    body = body.rstrip("/")
    method = ""
    password = ""
    server = ""
    port = 0

    if "@" in body:
        # SIP002: userinfo@host:port
        userinfo, hostport = body.rsplit("@", 1)
        userinfo_dec = urllib.parse.unquote(userinfo)
        if ":" in userinfo_dec and not re.fullmatch(r"[A-Za-z0-9+/=_-]+", userinfo_dec):
            method, password = userinfo_dec.split(":", 1)
        else:
            if ":" in userinfo_dec:
                # Could be plain method:password (e.g. aes-256-gcm:pass)
                maybe_m, maybe_p = userinfo_dec.split(":", 1)
                if maybe_m.lower().startswith(("aes-", "chacha20", "2022-", "rc4", "xchacha20", "none")):
                    method, password = maybe_m, maybe_p
            if not method:
                decoded = _b64_decode(userinfo_dec).decode("utf-8")
                if ":" not in decoded:
                    raise ValueError("Некорректный userinfo в ss://")
                method, password = decoded.split(":", 1)

        parsed_hp = urllib.parse.urlsplit(f"ss://{hostport}")
        server = (parsed_hp.hostname or "").strip()
        port = int(parsed_hp.port or 0)
    else:
        # Legacy base64: base64(method:password@host:port)
        decoded = _b64_decode(body).decode("utf-8")
        if "@" not in decoded:
            raise ValueError("Некорректная legacy ss:// ссылка")
        cred, hostport = decoded.rsplit("@", 1)
        if ":" not in cred:
            raise ValueError("Некорректный формат method:password в ss://")
        method, password = cred.split(":", 1)
        parsed_hp = urllib.parse.urlsplit(f"ss://{hostport}")
        server = (parsed_hp.hostname or "").strip()
        port = int(parsed_hp.port or 0)

    if not method or not server or not port:
        raise ValueError("Некорректная Shadowsocks ссылка (method/server/port)")

    if not remark:
        remark = f"SS {server}"

    outbound: dict[str, Any] = {
        "type": "shadowsocks",
        "server": server,
        "server_port": port,
        "method": method,
        "password": password,
    }
    if query_params.get("plugin"):
        plugin_raw = urllib.parse.unquote(query_params["plugin"])
        if ";" in plugin_raw:
            p_name, p_opts = plugin_raw.split(";", 1)
            outbound["plugin"] = p_name
            outbound["plugin_opts"] = p_opts
        else:
            outbound["plugin"] = plugin_raw

    return {
        "name": remark,
        "protocol": "shadowsocks",
        "server": server,
        "server_port": port,
        "raw_link": raw,
        "credential_hash": hashlib.sha1(f"{method}:{password}".encode("utf-8")).hexdigest()[:12],
        "match_key": compute_match_key(remark, "shadowsocks", credential=password, server=server),
        "outbound": outbound,
    }


def _decode_proxy_userinfo(raw_userinfo: str, *, allow_b64: bool = False) -> tuple[str, str]:
    """Decode user:pass from URI userinfo (supports URL-encoding and optional Base64 user:pass)."""
    raw = (raw_userinfo or "").strip()
    if not raw:
        return "", ""
    if ":" in raw:
        u_raw, p_raw = raw.split(":", 1)
        return urllib.parse.unquote(u_raw), urllib.parse.unquote(p_raw)
    unquoted = urllib.parse.unquote(raw)
    if ":" in unquoted:
        u_dec, p_dec = unquoted.split(":", 1)
        return u_dec, p_dec
    if allow_b64:
        try:
            b64_text = _b64_decode(raw).decode("utf-8")
            if ":" in b64_text:
                u_b64, p_b64 = b64_text.split(":", 1)
                return u_b64, p_b64
        except Exception:
            pass
    return unquoted, ""


def _parse_host_port(hostport: str, scheme_label: str) -> tuple[str, int]:
    """Parse IPv4, IPv6 ([::1]:port), or domain:port safely."""
    clean_hp = (hostport or "").strip().rstrip("/")
    if not clean_hp:
        raise ValueError(f"Некорректная {scheme_label} ссылка (отсутствует хост или порт)")
    parsed = urllib.parse.urlsplit(f"socks5://{clean_hp}")
    server = (parsed.hostname or "").strip()
    try:
        port = int(parsed.port or 0)
    except ValueError as exc:
        raise ValueError(f"Некорректный порт в {scheme_label} ссылке") from exc
    if not server or port < 1 or port > 65535:
        raise ValueError(f"Некорректная {scheme_label} ссылка (отсутствует хост или валидный порт)")
    return server, port


def parse_socks(link: str) -> dict[str, Any]:
    raw = (link or "").strip()
    low = raw.lower()
    if low.startswith("socks5://"):
        body = raw[len("socks5://") :]
    elif low.startswith("socks://"):
        body = raw[len("socks://") :]
    else:
        raise ValueError("Ожидалась ссылка socks:// или socks5://")

    remark = ""
    if "#" in body:
        body, frag = body.split("#", 1)
        remark = urllib.parse.unquote(frag).strip()

    if "?" in body:
        body = body.split("?", 1)[0]
    body = body.strip().rstrip("/")

    username = ""
    password = ""
    if "@" in body:
        raw_userinfo, hostport = body.rsplit("@", 1)
        username, password = _decode_proxy_userinfo(raw_userinfo, allow_b64=True)
    else:
        # Support full-base64 Shadowrocket/v2rayN format: socks://base64(user:pass@host:port)
        hostport = body
        if ":" not in body and "[" not in body:
            try:
                decoded = _b64_decode(body).decode("utf-8").strip()
                if "@" in decoded:
                    u_part, hostport = decoded.rsplit("@", 1)
                    username, password = _decode_proxy_userinfo(u_part, allow_b64=False)
                elif ":" in decoded:
                    hostport = decoded
            except Exception:
                pass

    server, port = _parse_host_port(hostport, "SOCKS5")
    if not remark:
        remark = f"SOCKS5 {server}:{port}"

    outbound: dict[str, Any] = {
        "type": "socks",
        "server": server,
        "server_port": port,
        "version": "5",
    }
    if username or password:
        outbound["username"] = username
        outbound["password"] = password

    cred_seed = f"{username}:{password}" if (username or password) else f"{server}:{port}"
    return {
        "name": remark,
        "protocol": "socks",
        "server": server,
        "server_port": port,
        "raw_link": raw,
        "credential_hash": hashlib.sha1(cred_seed.encode("utf-8")).hexdigest()[:12],
        "match_key": compute_match_key(remark, "socks", credential=cred_seed, server=server),
        "outbound": outbound,
    }


def parse_http_proxy(link: str) -> dict[str, Any]:
    raw = (link or "").strip()
    if not raw.lower().startswith("http://"):
        raise ValueError("Ожидалась ссылка http://")

    body = raw[len("http://") :]
    remark = ""
    if "#" in body:
        body, frag = body.split("#", 1)
        remark = urllib.parse.unquote(frag).strip()

    if "?" in body:
        body = body.split("?", 1)[0]

    # Split authority from optional trailing path; HTTP proxy links must not have non-root paths
    authority = body
    if "/" in body:
        authority, path_tail = body.split("/", 1)
        if path_tail.strip():
            raise ValueError("Некорректная HTTP-прокси ссылка (укажите формат http://[user:pass@]host:port)")

    username = ""
    password = ""
    if "@" in authority:
        raw_userinfo, hostport = authority.rsplit("@", 1)
        username, password = _decode_proxy_userinfo(raw_userinfo, allow_b64=False)
    else:
        hostport = authority

    server, port = _parse_host_port(hostport, "HTTP")
    if not remark:
        remark = f"HTTP {server}:{port}"

    outbound: dict[str, Any] = {
        "type": "http",
        "server": server,
        "server_port": port,
    }
    if username or password:
        outbound["username"] = username
        outbound["password"] = password

    cred_seed = f"{username}:{password}" if (username or password) else f"{server}:{port}"
    return {
        "name": remark,
        "protocol": "http",
        "server": server,
        "server_port": port,
        "raw_link": raw,
        "credential_hash": hashlib.sha1(cred_seed.encode("utf-8")).hexdigest()[:12],
        "match_key": compute_match_key(remark, "http", credential=cred_seed, server=server),
        "outbound": outbound,
    }


def parse_proxy_link(link: str) -> dict[str, Any]:
    s = (link or "").strip()
    low = s.lower()
    if low.startswith("vless://"):
        return parse_vless(s)
    if low.startswith("vmess://"):
        return parse_vmess(s)
    if low.startswith("trojan://"):
        return parse_trojan(s)
    if low.startswith("ss://"):
        return parse_ss(s)
    if low.startswith(("socks://", "socks5://")):
        return parse_socks(s)
    if low.startswith("http://"):
        return parse_http_proxy(s)
    raise ValueError(
        "Неподдерживаемый протокол (поддерживаются vless://, vmess://, trojan://, ss://, socks://, socks5://, http://)"
    )


def _parse_xray_outbound(ob: dict[str, Any], remark: str) -> dict[str, Any] | None:
    """Convert a single Xray-core JSON outbound (e.g. from Happ/v2RayTun JSON subscriptions) to profile dict."""
    proto = str(ob.get("protocol") or "").strip().lower()
    settings = ob.get("settings") if isinstance(ob.get("settings"), dict) else {}
    stream = ob.get("streamSettings") if isinstance(ob.get("streamSettings"), dict) else {}

    server = ""
    port = 0
    cred = ""
    outbound: dict[str, Any] = {}

    if proto == "vless":
        vnext = settings.get("vnext")
        if not isinstance(vnext, list) or not vnext or not isinstance(vnext[0], dict):
            return None
        node = vnext[0]
        users = node.get("users")
        if not isinstance(users, list) or not users or not isinstance(users[0], dict):
            return None
        user = users[0]
        server = str(node.get("address") or "").strip()
        port = int(node.get("port") or 0)
        cred = str(user.get("id") or "").strip()
        if not server or not port or not cred:
            return None
        outbound = {
            "type": "vless",
            "server": server,
            "server_port": port,
            "uuid": cred,
            "packet_encoding": "xudp",
        }
        flow = str(user.get("flow") or "").strip()
        if flow:
            outbound["flow"] = flow
    elif proto == "vmess":
        vnext = settings.get("vnext")
        if not isinstance(vnext, list) or not vnext or not isinstance(vnext[0], dict):
            return None
        node = vnext[0]
        users = node.get("users")
        if not isinstance(users, list) or not users or not isinstance(users[0], dict):
            return None
        user = users[0]
        server = str(node.get("address") or "").strip()
        port = int(node.get("port") or 0)
        cred = str(user.get("id") or "").strip()
        if not server or not port or not cred:
            return None
        outbound = {
            "type": "vmess",
            "server": server,
            "server_port": port,
            "uuid": cred,
            "security": str(user.get("security") or "auto"),
            "alter_id": int(user.get("alterId") or 0),
        }
    elif proto == "trojan":
        servers = settings.get("servers")
        if not isinstance(servers, list) or not servers or not isinstance(servers[0], dict):
            return None
        node = servers[0]
        server = str(node.get("address") or "").strip()
        port = int(node.get("port") or 0)
        cred = str(node.get("password") or "").strip()
        if not server or not port or not cred:
            return None
        outbound = {
            "type": "trojan",
            "server": server,
            "server_port": port,
            "password": cred,
        }
    elif proto == "shadowsocks":
        servers = settings.get("servers")
        if not isinstance(servers, list) or not servers or not isinstance(servers[0], dict):
            return None
        node = servers[0]
        server = str(node.get("address") or "").strip()
        port = int(node.get("port") or 0)
        method = str(node.get("method") or "").strip()
        password = str(node.get("password") or "").strip()
        if not server or not port or not method or not password:
            return None
        cred = f"{method}:{password}"
        outbound = {
            "type": "shadowsocks",
            "server": server,
            "server_port": port,
            "method": method,
            "password": password,
        }
    else:
        return None

    # Stream transport
    net = str(stream.get("network") or "tcp").strip().lower()
    if net == "ws":
        ws_s = stream.get("wsSettings") if isinstance(stream.get("wsSettings"), dict) else {}
        tr: dict[str, Any] = {"type": "ws", "path": str(ws_s.get("path") or "/")}
        ws_hdrs = ws_s.get("headers") if isinstance(ws_s.get("headers"), dict) else {}
        ws_host = ws_s.get("host") or ws_hdrs.get("Host") or ws_hdrs.get("host")
        if ws_host:
            tr["headers"] = {"Host": str(ws_host)}
        outbound["transport"] = tr
    elif net == "grpc":
        g_s = stream.get("grpcSettings") if isinstance(stream.get("grpcSettings"), dict) else {}
        tr = {"type": "grpc"}
        if g_s.get("serviceName"):
            tr["service_name"] = str(g_s["serviceName"])
        outbound["transport"] = tr
    elif net == "httpupgrade":
        hu_s = stream.get("httpupgradeSettings") if isinstance(stream.get("httpupgradeSettings"), dict) else {}
        tr = {"type": "httpupgrade", "path": str(hu_s.get("path") or "/")}
        if hu_s.get("host"):
            tr["host"] = str(hu_s["host"])
        outbound["transport"] = tr
    elif net in ("xhttp", "splithttp"):
        xh_s = (
            stream.get("xhttpSettings")
            if isinstance(stream.get("xhttpSettings"), dict)
            else stream.get("splithttpSettings")
            if isinstance(stream.get("splithttpSettings"), dict)
            else {}
        )
        tr = {"type": "xhttp", "path": str(xh_s.get("path") or "/")}
        if xh_s.get("host"):
            tr["host"] = str(xh_s["host"])
        if xh_s.get("mode"):
            tr["mode"] = str(xh_s["mode"])
        if isinstance(xh_s.get("extra"), dict) and xh_s["extra"]:
            tr["extra"] = xh_s["extra"]
        outbound["transport"] = tr

    # Drop flow if transport is not tcp/raw
    if outbound.get("flow") and net not in ("tcp", "raw"):
        outbound.pop("flow", None)

    # TLS / Reality
    sec = str(stream.get("security") or "none").strip().lower()
    if sec == "reality":
        r_s = stream.get("realitySettings") if isinstance(stream.get("realitySettings"), dict) else {}
        pbk = str(r_s.get("publicKey") or r_s.get("password") or "").strip()
        if not pbk:
            return None
        tls_cfg: dict[str, Any] = {
            "enabled": True,
            "server_name": str(r_s.get("serverName") or server),
            "utls": {
                "enabled": True,
                "fingerprint": str(r_s.get("fingerprint") or "chrome"),
            },
            "reality": {
                "enabled": True,
                "public_key": pbk,
            },
        }
        sid = str(r_s.get("shortId") or "").strip()
        if sid:
            tls_cfg["reality"]["short_id"] = sid
        outbound["tls"] = tls_cfg
    elif sec == "tls":
        t_s = stream.get("tlsSettings") if isinstance(stream.get("tlsSettings"), dict) else {}
        tls_cfg = {
            "enabled": True,
            "server_name": str(t_s.get("serverName") or server),
        }
        if t_s.get("allowInsecure"):
            tls_cfg["insecure"] = True
        fp = str(t_s.get("fingerprint") or "").strip()
        if fp:
            tls_cfg["utls"] = {"enabled": True, "fingerprint": fp}
        alpn = t_s.get("alpn")
        if isinstance(alpn, list) and alpn:
            tls_cfg["alpn"] = [str(a).strip() for a in alpn if str(a).strip()]
        outbound["tls"] = tls_cfg

    clean_name = (remark or "").strip() or f"{proto.upper()} {server}"
    return {
        "name": clean_name,
        "protocol": proto,
        "server": server,
        "server_port": port,
        "raw_link": "",
        "credential_hash": hashlib.sha1(cred.encode("utf-8")).hexdigest()[:12],
        "match_key": compute_match_key(clean_name, proto, credential=cred, server=server),
        "outbound": outbound,
    }


def _parse_xray_json_subscription(text: str) -> tuple[list[dict[str, Any]], list[str]] | None:
    """Parse Happ / v2RayTun Xray JSON array (or single Xray config object) subscriptions."""
    stripped = text.strip()
    if not stripped or stripped[0] not in ("[", "{"):
        return None
    try:
        data = json.loads(stripped)
    except Exception:
        return None

    items: list[dict[str, Any]]
    if isinstance(data, dict) and isinstance(data.get("outbounds"), list):
        items = [data]
    elif isinstance(data, list):
        items = [x for x in data if isinstance(x, dict) and isinstance(x.get("outbounds"), list)]
        if not items:
            return None
    else:
        return None

    profiles: list[dict[str, Any]] = []
    errors: list[str] = []
    for item in items:
        remarks = str(item.get("remarks") or item.get("name") or "").strip()
        proxy_outs = [
            o
            for o in (item.get("outbounds") or [])
            if isinstance(o, dict)
            and str(o.get("protocol") or "").strip().lower() in ("vless", "vmess", "trojan", "shadowsocks")
        ]
        if not proxy_outs:
            continue
        # For single-entry configs (or primary node in grouped country configs), take primary outbound
        try:
            prof = _parse_xray_outbound(proxy_outs[0], remarks)
            if prof:
                profiles.append(prof)
        except Exception as exc:
            errors.append(f"{remarks or 'xray-json'}: {exc}")

    return profiles, errors


def parse_subscription_content(content: str) -> tuple[list[dict[str, Any]], list[str]]:
    """
    Parse plain-text proxy links, Base64-encoded subscription content,
    or Happ/Xray JSON array subscription payloads.
    Returns (parsed_profiles, errors).
    """
    text = (content or "").strip()
    if not text:
        return [], ["Пустое содержимое подписки"]

    profiles: list[dict[str, Any]] = []
    errors: list[str] = []

    xray_json_res = _parse_xray_json_subscription(text)
    if xray_json_res is not None:
        profiles, errors = xray_json_res
    else:
        # Check if already contains raw proxy links (line-start match avoids false positives in Base64)
        raw_lines = [ln.strip() for ln in re.split(r"[\r\n]+", text) if ln.strip()]
        has_raw_links = any(ln.lower().startswith(SUPPORTED_SCHEMES) for ln in raw_lines)
        if not has_raw_links:
            try:
                decoded = _b64_decode(text).decode("utf-8", errors="replace")
                dec_lines = [ln.strip() for ln in re.split(r"[\r\n]+", decoded) if ln.strip()]
                if any(ln.lower().startswith(SUPPORTED_SCHEMES) for ln in dec_lines):
                    text = decoded
                else:
                    dec_json = _parse_xray_json_subscription(decoded)
                    if dec_json is not None:
                        profiles, errors = dec_json
                        text = ""
            except Exception:
                pass

        if text:
            lines = [ln.strip() for ln in re.split(r"[\r\n]+", text) if ln.strip()]
            for line in lines:
                if not line.lower().startswith(SUPPORTED_SCHEMES):
                    continue
                try:
                    profiles.append(parse_proxy_link(line))
                except Exception as exc:
                    errors.append(f"{line[:32]}...: {exc}")

    # Disambiguate duplicate match_keys inside a single subscription batch
    seen_counts: dict[str, int] = {}
    for prof in profiles:
        base_key = prof["match_key"]
        cnt = seen_counts.get(base_key, 0) + 1
        seen_counts[base_key] = cnt
        if cnt > 1:
            prof["match_key"] = f"{base_key}_{cnt}"

    return profiles, errors


PLACEHOLDER_HOSTS = {"0.0.0.0", "127.0.0.1", "localhost", "::", "::1"}


def is_placeholder_profiles(profiles: list[dict[str, Any]]) -> bool:
    """
    Detect panel warning stubs (e.g. Remnawave/Marzban returning 0.0.0.0:1 dummy VLESS links
    such as 'Приложение не поддерживается' when User-Agent or HWID headers are rejected).
    """
    if not profiles:
        return False
    for p in profiles:
        host = str(p.get("server") or "").strip().lower()
        port = int(p.get("server_port") or 0)
        if host not in PLACEHOLDER_HOSTS and port > 1:
            return False
    return True


def _get_device_os_meta() -> tuple[str, str, str, str]:
    """Return (os_tag, x_device_os, x_ver_os, x_device_model) for subscription HWID headers."""
    if sys.platform == "win32":
        ver = (platform.release() or "11").strip()
        return "windows", "Windows", ver, "PC"
    if sys.platform == "darwin":
        ver = (platform.mac_ver()[0] or "14.0").strip()
        return "macos", "macOS", ver, "Mac"
    ver = (platform.release() or "6.0").strip()
    return "linux", "Linux", ver, "PC"


def get_subscription_user_agents() -> list[str]:
    """
    Ordered list of compatible subscription User-Agents:
    1. HiddifyNext — universally returns clean URI links (vless/vmess/trojan/ss) on Remnawave, Marzban, 3x-ui, Gist.
    2. Happ — fallback for Telegram bots strictly whitelisting Happ (returns Xray JSON or URI links).
    3. v2rayN — legacy panel fallback.
    """
    os_tag, _, _, _ = _get_device_os_meta()
    return [
        f"HiddifyNext/2.5.7 ({os_tag})",
        f"Happ/3.3.0/{os_tag}",
        "v2rayN/6.60",
    ]


def build_subscription_headers(
    hwid: str | None = None,
    user_agent: str | None = None,
) -> dict[str, str]:
    """Build HTTP headers for fetching VPN subscriptions with optional persistent HWID metadata."""
    _, dev_os, ver_os, dev_model = _get_device_os_meta()
    ua = (user_agent or "").strip() or get_subscription_user_agents()[0]
    headers: dict[str, str] = {
        "User-Agent": ua,
        "Accept": "*/*",
        "Cache-Control": "no-cache",
    }
    clean_hwid = (hwid or "").strip()
    if clean_hwid:
        headers["x-hwid"] = clean_hwid
        headers["x-device-os"] = dev_os
        headers["x-ver-os"] = ver_os
        headers["x-device-model"] = dev_model
    return headers


def _decode_profile_title_value(raw: str) -> str:
    val = (raw or "").strip().strip('"').strip("'")
    if not val:
        return ""
    if val.lower().startswith("base64:"):
        b64_part = val[7:].strip()
        try:
            pad = "=" * (-len(b64_part) % 4)
            decoded = base64.b64decode(b64_part + pad).decode("utf-8", errors="replace").strip()
            if decoded:
                val = decoded
        except Exception:
            pass
    elif "%" in val:
        try:
            val = urllib.parse.unquote(val).strip()
        except Exception:
            pass
    val = re.sub(r"[\r\n\t]+", " ", val)
    val = re.sub(r"\s{2,}", " ", val).strip()
    return val[:80]


def extract_subscription_title(
    url: str,
    headers: dict[str, str] | None = None,
    raw_text: str = "",
) -> str | None:
    """
    Extract human-readable subscription title just like Happ / Hiddify / Marzban:
    1. HTTP header `profile-title` (plain, URL-encoded, or `base64:...`)
    2. Comment header `#profile-title: ...` in the first lines of body
    3. HTTP header `content-disposition` (`filename*=UTF-8''...` / `filename="..."`)
    4. URL `#fragment`
    """
    hdrs = {str(k).lower(): str(v) for k, v in (headers or {}).items()}

    if hdrs.get("profile-title"):
        title = _decode_profile_title_value(hdrs["profile-title"])
        if title:
            return title

    for line in (raw_text or "").splitlines()[:15]:
        m = re.match(r"^\s*#\s*profile-title\s*:\s*(.+)$", line, re.IGNORECASE)
        if m:
            title = _decode_profile_title_value(m.group(1))
            if title:
                return title

    cd = hdrs.get("content-disposition", "")
    if cd:
        m_utf8 = re.search(r"filename\*\s*=\s*UTF-8''([^;\r\n]+)", cd, re.IGNORECASE)
        m_plain = re.search(r'filename\s*=\s*"?([^";\r\n]+)"?', cd, re.IGNORECASE)
        fname = m_utf8.group(1) if m_utf8 else (m_plain.group(1) if m_plain else "")
        if fname:
            fname = _decode_profile_title_value(fname)
            fname = re.sub(r"\.(txt|yaml|yml|json|conf)$", "", fname, flags=re.IGNORECASE).strip()
            if fname and fname.lower() not in ("subscription", "sub", "config"):
                return fname

    try:
        frag = urllib.parse.unquote((urllib.parse.urlparse(url).fragment or "")).strip()
        if frag:
            title = _decode_profile_title_value(frag)
            if title:
                return title
    except Exception:
        pass

    return None


def fetch_url_with_headers(
    url: str,
    timeout: int = 12,
    proxy_ports: list[ProxyTarget] | None = None,
    *,
    hwid: str | None = None,
    user_agent: str | None = None,
) -> tuple[str, dict[str, str]]:
    """Fetch URL directly, falling back to active local mixed proxy ports if direct access fails."""
    headers = build_subscription_headers(hwid=hwid, user_agent=user_agent)

    last_err: Exception | None = None
    attempts: list[ProxyTarget | None] = [None]
    if proxy_ports:
        attempts.extend(proxy_ports)

    for p_port in attempts:
        try:
            req = urllib.request.Request(url, headers=headers)
            opener = build_http_opener(p_port)
            with opener.open(req, timeout=timeout) as resp:
                resp_headers = {str(k).lower(): str(v) for k, v in resp.headers.items()} if getattr(resp, "headers", None) else {}
                text = resp.read().decode("utf-8", errors="replace")
                return text, resp_headers
        except Exception as exc:
            last_err = exc
            continue

    raise RuntimeError(f"Не удалось загрузить URL: {last_err}")


def fetch_url_text(
    url: str,
    timeout: int = 12,
    proxy_ports: list[ProxyTarget] | None = None,
    *,
    hwid: str | None = None,
    user_agent: str | None = None,
    headers_out: dict[str, str] | None = None,
) -> str:
    """Fetch URL directly, falling back to active local mixed proxy ports if direct access fails."""
    text, resp_headers = fetch_url_with_headers(
        url,
        timeout=timeout,
        proxy_ports=proxy_ports,
        hwid=hwid,
        user_agent=user_agent,
    )
    if headers_out is not None:
        headers_out.update(resp_headers)
    return text


def fetch_and_parse_subscription(
    url: str,
    timeout: int = 12,
    proxy_ports: list[ProxyTarget] | None = None,
    *,
    hwid: str | None = None,
    user_agents: list[str] | None = None,
    meta_out: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """
    Fetch and parse a subscription URL with automatic User-Agent fallback (HiddifyNext -> Happ -> v2rayN)
    while reusing the same persistent HWID so only one device slot is consumed.
    Stops on the first response containing real (non-placeholder) profiles.
    """
    candidates = list(user_agents) if user_agents else get_subscription_user_agents()
    fallback_profiles: list[dict[str, Any]] = []
    fallback_errors: list[str] = []
    last_fetch_exc: Exception | None = None
    any_fetched = False

    for ua in candidates:
        resp_headers: dict[str, str] = {}
        try:
            try:
                raw_text = fetch_url_text(
                    url,
                    timeout=timeout,
                    proxy_ports=proxy_ports,
                    hwid=hwid,
                    user_agent=ua,
                    headers_out=resp_headers if meta_out is not None else None,
                )
            except TypeError:
                raw_text = fetch_url_text(
                    url,
                    timeout=timeout,
                    proxy_ports=proxy_ports,
                    hwid=hwid,
                    user_agent=ua,
                )
            any_fetched = True
        except Exception as exc:
            last_fetch_exc = exc
            continue

        if meta_out is not None and not meta_out.get("title"):
            detected_title = extract_subscription_title(url, resp_headers, raw_text)
            if detected_title:
                meta_out["title"] = detected_title

        parsed, parse_errs = parse_subscription_content(raw_text)
        if parsed and not is_placeholder_profiles(parsed):
            return parsed, parse_errs

        # Keep first placeholder/parse result as fallback diagnostic while trying next UA
        if parsed and not fallback_profiles:
            fallback_profiles = parsed
        if parse_errs and not fallback_errors:
            fallback_errors = parse_errs

    if not any_fetched and last_fetch_exc is not None:
        raise last_fetch_exc

    return fallback_profiles, fallback_errors


def derive_ports_map_url(sub_url: str) -> str | None:
    """For GitHub Gist raw URLs, derive sibling raw/ports-map.json URL."""
    m = re.match(
        r"^(https://gist\.githubusercontent\.com/[^/]+/[^/]+)/raw(?:/[^/?#]+)?/[^?#]+",
        (sub_url or "").strip(),
    )
    if not m:
        return None
    return f"{m.group(1)}/raw/ports-map.json"


def parse_singbox_outbound_as_profile(
    outbound: dict[str, Any],
    name: str,
    port: int | None = None,
    enabled: bool = True,
) -> dict[str, Any]:
    """Import an existing sing-box outbound block (e.g. from throne_3ports.json)."""
    proto = str(outbound.get("type") or "").lower()
    server = str(outbound.get("server") or "")
    server_port = int(outbound.get("server_port") or 0)
    cred = str(outbound.get("uuid") or outbound.get("password") or "")
    clean_out = {k: v for k, v in outbound.items() if k != "tag"}
    return {
        "name": name,
        "protocol": proto,
        "server": server,
        "server_port": server_port,
        "raw_link": "",
        "credential_hash": hashlib.sha1(cred.encode("utf-8")).hexdigest()[:12] if cred else "",
        "match_key": compute_match_key(name, proto, credential=cred, server=server),
        "outbound": clean_out,
        "port": port,
        "enabled": enabled,
    }


def build_singbox_config(profiles: list[dict[str, Any]], *, allow_lan: bool = False) -> dict[str, Any]:
    """
    Build a valid sing-box 1.12+ multi-port config for all enabled profiles.
    Raises ValueError on duplicate or invalid ports among enabled profiles.
    """
    inbounds: list[dict[str, Any]] = []
    outbounds: list[dict[str, Any]] = []
    lan_inbound_tags: list[str] = []
    port_rules: list[dict[str, Any]] = []
    used_ports: dict[int, str] = {}

    for prof in profiles:
        if not prof.get("enabled"):
            continue
        raw_port = prof.get("port")
        if raw_port is None or raw_port == "":
            raise ValueError(f"У включённого профиля «{prof.get('name', '?')}» не назначен локальный порт")
        try:
            port = int(raw_port)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Некорректный порт у профиля «{prof.get('name', '?')}»: {raw_port}") from exc

        if port < 1024 or port > 65535:
            raise ValueError(f"Порт {port} у «{prof.get('name', '?')}» вне диапазона 1024..65535")

        if port in used_ports:
            raise ValueError(
                f"Конфликт портов: порт {port} назначен одновременно профилям "
                f"«{used_ports[port]}» и «{prof.get('name', '?')}»"
            )
        used_ports[port] = str(prof.get("name") or prof.get("id") or port)

        in_tag = f"in-{port}"
        out_tag = f"out-{port}"
        is_lan = bool(allow_lan or prof.get("allow_lan"))
        listen_addr = "0.0.0.0" if is_lan else "127.0.0.1"

        ib_obj: dict[str, Any] = {
            "type": "mixed",
            "tag": in_tag,
            "listen": listen_addr,
            "listen_port": port,
        }
        # Only attach proxy auth to LAN inbounds (0.0.0.0); never require auth on 127.0.0.1
        if is_lan:
            lan_inbound_tags.append(in_tag)
            if prof.get("lan_auth_enabled"):
                lan_u = str(prof.get("lan_user") or "").strip()
                lan_p = str(prof.get("lan_pass") or "").strip()
                if lan_u and lan_p:
                    ib_obj["users"] = [{"username": lan_u, "password": lan_p}]

        inbounds.append(ib_obj)

        # Ensure outbound is fresh from raw_link if available, else stored outbound
        if prof.get("raw_link"):
            parsed_out = parse_proxy_link(prof["raw_link"])["outbound"]
        elif isinstance(prof.get("outbound"), dict):
            parsed_out = dict(prof["outbound"])
        else:
            raise ValueError(f"У профиля «{prof.get('name', '?')}» нет валидного outbound")

        parsed_out["tag"] = out_tag
        outbounds.append(parsed_out)
        port_rules.append({"inbound": [in_tag], "outbound": out_tag})

    rules: list[dict[str, Any]] = [{"action": "sniff"}]
    if lan_inbound_tags:
        # Anti-SSRF: block LAN clients from reaching host loopback services
        rules.append(
            {
                "inbound": list(lan_inbound_tags),
                "ip_cidr": ["127.0.0.0/8", "::1/128"],
                "action": "reject",
            }
        )
        rules.append(
            {
                "inbound": list(lan_inbound_tags),
                "domain": ["localhost"],
                "action": "reject",
            }
        )
    rules.extend(port_rules)

    outbounds.append({"type": "direct", "tag": "direct"})

    return {
        "log": {
            "level": "info",
            "timestamp": True,
        },
        "inbounds": inbounds,
        "outbounds": outbounds,
        "route": {
            "rules": rules,
            "final": "direct",
            "auto_detect_interface": True,
        },
    }


def _singbox_outbound_to_xray(ob: dict[str, Any], tag: str, fp_override: str | None = None) -> dict[str, Any]:
    """Convert normalized sing-box outbound dict to Xray-core v26.x outbound dict."""
    otype = str(ob.get("type") or "").lower()
    server = ob.get("server", "")
    port = int(ob.get("server_port") or 0)

    if otype == "vless":
        user: dict[str, Any] = {
            "id": ob["uuid"],
            "encryption": "none",
        }
        if ob.get("flow"):
            user["flow"] = ob["flow"]
        x_ob: dict[str, Any] = {
            "tag": tag,
            "protocol": "vless",
            "settings": {"vnext": [{"address": server, "port": port, "users": [user]}]},
        }
    elif otype == "vmess":
        x_ob = {
            "tag": tag,
            "protocol": "vmess",
            "settings": {
                "vnext": [
                    {
                        "address": server,
                        "port": port,
                        "users": [
                            {
                                "id": ob["uuid"],
                                "alterId": int(ob.get("alter_id") or 0),
                                "security": ob.get("security") or "auto",
                            }
                        ],
                    }
                ]
            },
        }
    elif otype == "trojan":
        x_ob = {
            "tag": tag,
            "protocol": "trojan",
            "settings": {
                "servers": [{"address": server, "port": port, "password": ob["password"]}]
            },
        }
    elif otype == "shadowsocks":
        x_ob = {
            "tag": tag,
            "protocol": "shadowsocks",
            "settings": {
                "servers": [
                    {
                        "address": server,
                        "port": port,
                        "method": ob["method"],
                        "password": ob["password"],
                    }
                ]
            },
        }
    elif otype == "socks":
        srv: dict[str, Any] = {"address": server, "port": port}
        u = str(ob.get("username") or "").strip()
        pw = str(ob.get("password") or "").strip()
        if u or pw:
            srv["users"] = [{"user": u, "pass": pw}]
        x_ob = {
            "tag": tag,
            "protocol": "socks",
            "settings": {"servers": [srv]},
        }
    elif otype == "http":
        srv = {"address": server, "port": port}
        u = str(ob.get("username") or "").strip()
        pw = str(ob.get("password") or "").strip()
        if u or pw:
            srv["users"] = [{"user": u, "pass": pw}]
        x_ob = {
            "tag": tag,
            "protocol": "http",
            "settings": {"servers": [srv]},
        }
    else:
        raise ValueError(f"Неподдерживаемый тип outbound для Xray: {otype}")

    # Stream settings (transport + TLS/Reality)
    tr = ob.get("transport") or {}
    net_type = str(tr.get("type") or "tcp").lower()
    stream: dict[str, Any] = {"network": "tcp" if net_type == "raw" else net_type}

    if net_type == "ws":
        ws_cfg: dict[str, Any] = {"path": tr.get("path") or "/"}
        if isinstance(tr.get("headers"), dict) and tr["headers"].get("Host"):
            ws_cfg["headers"] = {"Host": tr["headers"]["Host"]}
        stream["wsSettings"] = ws_cfg
    elif net_type == "grpc":
        stream["grpcSettings"] = {"serviceName": tr.get("service_name") or ""}
    elif net_type == "httpupgrade":
        hu_cfg: dict[str, Any] = {"path": tr.get("path") or "/"}
        if tr.get("host"):
            hu_cfg["host"] = tr["host"]
        stream["httpupgradeSettings"] = hu_cfg
    elif net_type in ("xhttp", "splithttp"):
        stream["network"] = "xhttp"
        xh_cfg: dict[str, Any] = {"path": tr.get("path") or "/"}
        if tr.get("host"):
            xh_cfg["host"] = tr["host"]
        if tr.get("mode"):
            xh_cfg["mode"] = tr["mode"]
        if isinstance(tr.get("extra"), dict) and tr["extra"]:
            xh_cfg["extra"] = tr["extra"]
        stream["xhttpSettings"] = xh_cfg

    tls = ob.get("tls") or {}
    if tls.get("enabled"):
        reality = tls.get("reality") or {}
        if reality.get("enabled"):
            fp = fp_override or (tls.get("utls") or {}).get("fingerprint") or "ios"
            stream["security"] = "reality"
            stream["realitySettings"] = {
                "serverName": tls.get("server_name") or server,
                "fingerprint": fp,
                "publicKey": reality.get("public_key", ""),
                "shortId": reality.get("short_id", ""),
            }
        else:
            stream["security"] = "tls"
            tls_s: dict[str, Any] = {
                "serverName": tls.get("server_name") or server,
                "allowInsecure": bool(tls.get("insecure", False)),
            }
            fp_tls = (tls.get("utls") or {}).get("fingerprint")
            if fp_tls:
                tls_s["fingerprint"] = fp_tls
            if tls.get("alpn"):
                tls_s["alpn"] = tls["alpn"]
            stream["tlsSettings"] = tls_s

    if otype not in ("shadowsocks", "socks", "http"):
        x_ob["streamSettings"] = stream
    return x_ob


def build_xray_config(
    profiles: list[dict[str, Any]],
    fp_override: str | None = "ios",
    *,
    allow_lan: bool = False,
) -> dict[str, Any]:
    """
    Build a valid Xray-core v26.x multi-port config (mixed HTTP+SOCKS5 per port).
    Default fp_override='ios' guarantees universal Reality compatibility across both
    Xray 24.x and Xray 26.x servers simultaneously.
    """
    # Reuse strict port & duplicate validation from build_singbox_config
    sb_cfg = build_singbox_config(profiles, allow_lan=allow_lan)
    inbounds: list[dict[str, Any]] = []
    outbounds: list[dict[str, Any]] = []
    lan_inbound_tags: list[str] = []
    port_rules: list[dict[str, Any]] = []

    for ib in sb_cfg["inbounds"]:
        port = int(ib["listen_port"])
        in_tag = f"in-{port}"
        out_tag = f"out-{port}"
        listen_addr = str(ib.get("listen") or "127.0.0.1")
        is_lan = listen_addr == "0.0.0.0"

        ib_settings: dict[str, Any] = {"udp": True}
        if is_lan:
            lan_inbound_tags.append(in_tag)
            sb_users = ib.get("users")
            if isinstance(sb_users, list) and sb_users:
                accounts = [
                    {"user": str(u.get("username") or ""), "pass": str(u.get("password") or "")}
                    for u in sb_users
                    if isinstance(u, dict) and u.get("username") and u.get("password")
                ]
                if accounts:
                    ib_settings["auth"] = "password"
                    ib_settings["accounts"] = accounts

        inbounds.append(
            {
                "tag": in_tag,
                "listen": listen_addr,
                "port": port,
                "protocol": "mixed",
                "settings": ib_settings,
                "sniffing": {"enabled": True, "destOverride": ["http", "tls", "quic"]},
            }
        )
        port_rules.append({"type": "field", "inboundTag": [in_tag], "outboundTag": out_tag})

    for ob in sb_cfg["outbounds"]:
        if ob.get("type") == "direct":
            continue
        outbounds.append(_singbox_outbound_to_xray(ob, tag=ob["tag"], fp_override=fp_override))

    rules: list[dict[str, Any]] = []
    if lan_inbound_tags:
        outbounds.append({"tag": "block", "protocol": "blackhole"})
        rules.append(
            {
                "type": "field",
                "inboundTag": list(lan_inbound_tags),
                "ip": ["127.0.0.0/8", "::1/128"],
                "outboundTag": "block",
            }
        )
        rules.append(
            {
                "type": "field",
                "inboundTag": list(lan_inbound_tags),
                "domain": ["full:localhost"],
                "outboundTag": "block",
            }
        )
    rules.extend(port_rules)

    outbounds.append({"tag": "direct", "protocol": "freedom"})

    return {
        "log": {"loglevel": "info"},
        "inbounds": inbounds,
        "outbounds": outbounds,
        "routing": {
            "domainStrategy": "AsIs",
            "rules": rules,
        },
    }


def _expand_ports_to_active_entries(
    ports: list[dict[str, Any]],
    profiles: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    Resolve enabled port sockets against profile catalog.
    Allows multiple sockets to reference the same profile_id while forbidding
    duplicate listening port numbers among enabled sockets.
    """
    profs_by_id = {p["id"]: p for p in profiles}
    entries: list[dict[str, Any]] = []
    seen_ports: dict[int, str] = {}

    for slot in ports:
        if not slot.get("enabled"):
            continue
        raw_port = slot.get("port")
        try:
            port = int(raw_port)  # type: ignore[arg-type]
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Некорректный порт розетки «{slot.get('label', '?')}»: {raw_port}") from exc
        if port < 1024 or port > 65535:
            raise ValueError(f"Порт {port} вне диапазона 1024..65535")
        if port in seen_ports:
            raise ValueError(
                f"Конфликт портов: {port} используется одновременно розетками "
                f"«{seen_ports[port]}» и «{slot.get('label', port)}»"
            )
        pid = slot.get("profile_id")
        prof = profs_by_id.get(pid) if pid else None
        if not prof:
            raise ValueError(f"Для включённой розетки {port} («{slot.get('label', '')}») не выбран сервер")
        seen_ports[port] = str(slot.get("label") or port)
        entry = dict(prof)
        entry["port"] = port
        entry["enabled"] = True
        entry["allow_lan"] = bool(slot.get("allow_lan", False))
        entry["lan_auth_enabled"] = bool(slot.get("lan_auth_enabled", False))
        entry["lan_user"] = str(slot.get("lan_user") or "")
        entry["lan_pass"] = str(slot.get("lan_pass") or "")
        entries.append(entry)

    return entries


def build_singbox_config_from_ports(
    ports: list[dict[str, Any]],
    profiles: list[dict[str, Any]],
    *,
    allow_lan: bool = False,
) -> dict[str, Any]:
    entries = _expand_ports_to_active_entries(ports, profiles)
    return build_singbox_config(entries, allow_lan=allow_lan)


def build_xray_config_from_ports(
    ports: list[dict[str, Any]],
    profiles: list[dict[str, Any]],
    fp_override: str | None = "ios",
    *,
    allow_lan: bool = False,
) -> dict[str, Any]:
    entries = _expand_ports_to_active_entries(ports, profiles)
    return build_xray_config(entries, fp_override=fp_override, allow_lan=allow_lan)
