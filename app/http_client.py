from __future__ import annotations

import http.cookiejar
import ssl
import urllib.parse
import urllib.request
from functools import lru_cache
from typing import Union

ProxyTarget = Union[int, str, tuple[int, str | None, str | None]]


def format_local_proxy_url(
    port: int,
    username: str | None = None,
    password: str | None = None,
) -> str:
    """Format local HTTP proxy URL, embedding URL-encoded credentials when LAN auth is enabled."""
    u = (username or "").strip()
    p = (password or "").strip()
    if u and p:
        eu = urllib.parse.quote(u, safe="")
        ep = urllib.parse.quote(p, safe="")
        return f"http://{eu}:{ep}@127.0.0.1:{int(port)}"
    return f"http://127.0.0.1:{int(port)}"


@lru_cache(maxsize=1)
def get_ssl_context() -> ssl.SSLContext:
    """
    Build a verified TLS SSLContext backed by Mozilla CA bundle (certifi).
    Crucial on macOS frozen PyInstaller bundles where system OpenSSL CA paths are absent.
    """
    try:
        import certifi

        ca_path = certifi.where()
        if ca_path:
            return ssl.create_default_context(cafile=ca_path)
    except Exception:
        pass
    return ssl.create_default_context()


def build_http_opener(
    proxy_port: ProxyTarget | None = None,
    *,
    proxy_auth: tuple[str, str] | None = None,
    with_cookies: bool = True,
) -> urllib.request.OpenerDirector:
    """
    Build urllib opener with verified certifi SSL context, optional in-memory cookie jar
    (needed for 307/302 Set-Cookie anti-bot redirects), and optional local proxy (with optional auth).
    """
    if proxy_port is None:
        proxy_handler = urllib.request.ProxyHandler({})
    else:
        if isinstance(proxy_port, str):
            proxy_url = proxy_port
        elif isinstance(proxy_port, tuple):
            p_num, u, p = proxy_port
            proxy_url = format_local_proxy_url(int(p_num), u, p)
        else:
            u, p = proxy_auth if proxy_auth else (None, None)
            proxy_url = format_local_proxy_url(int(proxy_port), u, p)
        proxy_handler = urllib.request.ProxyHandler({"http": proxy_url, "https": proxy_url})
    https_handler = urllib.request.HTTPSHandler(context=get_ssl_context())
    handlers: list[urllib.request.BaseHandler] = [proxy_handler, https_handler]
    if with_cookies:
        handlers.append(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    return urllib.request.build_opener(*handlers)
