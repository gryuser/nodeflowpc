from __future__ import annotations

import base64
import hashlib
import json
import re
import urllib.parse
import urllib.request
from typing import Any


SUPPORTED_SCHEMES = ("vless://", "vmess://", "trojan://", "ss://")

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
    raise ValueError("Неподдерживаемый протокол (поддерживаются vless://, vmess://, trojan://, ss://)")


def parse_subscription_content(content: str) -> tuple[list[dict[str, Any]], list[str]]:
    """
    Parse either plain-text proxy links or Base64-encoded subscription content.
    Returns (parsed_profiles, errors).
    """
    text = (content or "").strip()
    if not text:
        return [], ["Пустое содержимое подписки"]

    # Check if already contains raw proxy links
    if not any(scheme in text.lower() for scheme in SUPPORTED_SCHEMES):
        try:
            decoded = _b64_decode(text).decode("utf-8", errors="replace")
            if any(scheme in decoded.lower() for scheme in SUPPORTED_SCHEMES):
                text = decoded
        except Exception:
            pass

    lines = [ln.strip() for ln in re.split(r"[\r\n]+", text) if ln.strip()]
    profiles: list[dict[str, Any]] = []
    errors: list[str] = []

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


def fetch_url_text(url: str, timeout: int = 12, proxy_ports: list[int] | None = None) -> str:
    """Fetch URL directly, falling back to active local mixed proxy ports if direct access fails."""
    headers = {
        "User-Agent": "v2rayN/6.60 (NodeFlowPC)",
        "Accept": "*/*",
        "Cache-Control": "no-cache",
    }

    last_err: Exception | None = None
    attempts: list[int | None] = [None]
    if proxy_ports:
        attempts.extend(proxy_ports)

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
                return resp.read().decode("utf-8", errors="replace")
        except Exception as exc:
            last_err = exc
            continue

    raise RuntimeError(f"Не удалось загрузить URL: {last_err}")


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


def build_singbox_config(profiles: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Build a valid sing-box 1.12+ multi-port config for all enabled profiles.
    Raises ValueError on duplicate or invalid ports among enabled profiles.
    """
    inbounds: list[dict[str, Any]] = []
    outbounds: list[dict[str, Any]] = []
    rules: list[dict[str, Any]] = [{"action": "sniff"}]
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

        inbounds.append(
            {
                "type": "mixed",
                "tag": in_tag,
                "listen": "127.0.0.1",
                "listen_port": port,
            }
        )

        # Ensure outbound is fresh from raw_link if available, else stored outbound
        if prof.get("raw_link"):
            parsed_out = parse_proxy_link(prof["raw_link"])["outbound"]
        elif isinstance(prof.get("outbound"), dict):
            parsed_out = dict(prof["outbound"])
        else:
            raise ValueError(f"У профиля «{prof.get('name', '?')}» нет валидного outbound")

        parsed_out["tag"] = out_tag
        outbounds.append(parsed_out)
        rules.append({"inbound": [in_tag], "outbound": out_tag})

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

    if otype != "shadowsocks":
        x_ob["streamSettings"] = stream
    return x_ob


def build_xray_config(profiles: list[dict[str, Any]], fp_override: str | None = "ios") -> dict[str, Any]:
    """
    Build a valid Xray-core v26.x multi-port config (mixed HTTP+SOCKS5 per port).
    Default fp_override='ios' guarantees universal Reality compatibility across both
    Xray 24.x and Xray 26.x servers simultaneously.
    """
    # Reuse strict port & duplicate validation from build_singbox_config
    sb_cfg = build_singbox_config(profiles)
    inbounds: list[dict[str, Any]] = []
    outbounds: list[dict[str, Any]] = []
    rules: list[dict[str, Any]] = []

    for ib in sb_cfg["inbounds"]:
        port = int(ib["listen_port"])
        in_tag = f"in-{port}"
        out_tag = f"out-{port}"
        inbounds.append(
            {
                "tag": in_tag,
                "listen": "127.0.0.1",
                "port": port,
                "protocol": "mixed",
                "settings": {"udp": True},
                "sniffing": {"enabled": True, "destOverride": ["http", "tls", "quic"]},
            }
        )
        rules.append({"type": "field", "inboundTag": [in_tag], "outboundTag": out_tag})

    for ob in sb_cfg["outbounds"]:
        if ob.get("type") == "direct":
            continue
        outbounds.append(_singbox_outbound_to_xray(ob, tag=ob["tag"], fp_override=fp_override))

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
        entries.append(entry)

    return entries


def build_singbox_config_from_ports(
    ports: list[dict[str, Any]],
    profiles: list[dict[str, Any]],
) -> dict[str, Any]:
    entries = _expand_ports_to_active_entries(ports, profiles)
    return build_singbox_config(entries)


def build_xray_config_from_ports(
    ports: list[dict[str, Any]],
    profiles: list[dict[str, Any]],
    fp_override: str | None = "ios",
) -> dict[str, Any]:
    entries = _expand_ports_to_active_entries(ports, profiles)
    return build_xray_config(entries, fp_override=fp_override)
