from __future__ import annotations

import http.cookiejar
import ssl
import urllib.request
from functools import lru_cache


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
    proxy_port: int | None = None,
    *,
    with_cookies: bool = True,
) -> urllib.request.OpenerDirector:
    """
    Build urllib opener with verified certifi SSL context, optional in-memory cookie jar
    (needed for 307/302 Set-Cookie anti-bot redirects), and optional local proxy.
    """
    if proxy_port is None:
        proxy_handler = urllib.request.ProxyHandler({})
    else:
        proxy_url = f"http://127.0.0.1:{int(proxy_port)}"
        proxy_handler = urllib.request.ProxyHandler({"http": proxy_url, "https": proxy_url})
    https_handler = urllib.request.HTTPSHandler(context=get_ssl_context())
    handlers: list[urllib.request.BaseHandler] = [proxy_handler, https_handler]
    if with_cookies:
        handlers.append(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    return urllib.request.build_opener(*handlers)
