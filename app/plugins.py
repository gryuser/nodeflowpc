from __future__ import annotations

import base64
import datetime
import fnmatch
import hashlib
import hmac
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
import zlib
from pathlib import Path
from typing import Any, Callable

from .http_client import ProxyTarget, build_http_opener
from .paths import get_plugins_dir

KEY_PREFIX_PLAIN = "nfmod_"
KEY_PREFIX_ZLIB = "nfmodz_"

REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
MODULE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")
SHA256_RE = re.compile(r"\b([0-9a-fA-F]{64})\b")
VERSION_SEG_RE = re.compile(r"[-_.]v?\d+(?:\.\d+){1,4}(?:[-_.]?(?:alpha|beta|rc|ci)[A-Za-z0-9.-]*)?", re.IGNORECASE)
PLAT_SEG_RE = re.compile(r"[-_.](?:win64|win32|windows|x64|x86_64|amd64|arm64|macos|darwin|linux)(?=[-_.]|$)", re.IGNORECASE)

ALLOWED_DOWNLOAD_PREFIXES = (
    "https://github.com/",
    "https://objects.githubusercontent.com/",
    "https://release-assets.githubusercontent.com/",
    "https://api.github.com/",
)

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

DEFAULT_ASSET_PATTERNS: dict[str, list[str]] = {
    "win64": ["*win64*.exe", "*windows*.exe", "*win64*.zip"],
    "macos_arm64": ["*macos*arm64*.zip", "*darwin*arm64*.zip"],
    "macos_x64": ["*macos*x64*.zip", "*macos*amd64*.zip", "*darwin*amd64*.zip"],
    "linux_x64": ["*linux*x64*", "*linux*amd64*"],
}


_FALLBACK_PLUGIN_I18N: dict[str, dict[str, str]] = {
    "unlocker": {
        "ru": "Анлокер",
        "en": "Unlocker",
        "zh-CN": "解锁工具",
        "zh-TW": "解鎖工具",
        "fa": "آنلاکر",
    },
    "local patcher & proxy launcher": {
        "ru": "Локальный патч и запуск с прокси NodeFlowPC",
        "en": "Local patcher & proxy launcher",
        "zh-CN": "本地补丁与 NodeFlowPC 代理启动器",
        "zh-TW": "本地修補與 NodeFlowPC 代理啟動器",
        "fa": "پچ محلی و اجراکننده با پروکسی NodeFlowPC",
    },
    "targets & components": {
        "ru": "Цели и компоненты",
        "en": "Targets & components",
        "zh-CN": "目标与组件",
        "zh-TW": "目標與元件",
        "fa": "اهداف و اجزا",
    },
    "component": {
        "ru": "Компонент",
        "en": "Component",
        "zh-CN": "组件",
        "zh-TW": "元件",
        "fa": "جزء",
    },
    "auto-patch": {
        "ru": "Автопатч",
        "en": "Auto-patch",
        "zh-CN": "自动补丁",
        "zh-TW": "自動修補",
        "fa": "پچ خودکار",
    },
    "enable": {
        "ru": "Включить",
        "en": "Enable",
        "zh-CN": "启用",
        "zh-TW": "啟用",
        "fa": "فعال‌سازی",
    },
    "disable": {
        "ru": "Выключить",
        "en": "Disable",
        "zh-CN": "禁用",
        "zh-TW": "停用",
        "fa": "غیرفعال‌سازی",
    },
    "launch antigravity": {
        "ru": "Запустить Antigravity",
        "en": "Launch Antigravity",
        "zh-CN": "启动 Antigravity",
        "zh-TW": "啟動 Antigravity",
        "fa": "اجرای Antigravity",
    },
    "patch": {
        "ru": "Пропатчить",
        "en": "Patch",
        "zh-CN": "打补丁",
        "zh-TW": "套用修補",
        "fa": "اعمال پچ",
    },
    "unpatch": {
        "ru": "Откатить",
        "en": "Unpatch",
        "zh-CN": "还原",
        "zh-TW": "還原",
        "fa": "بازگردانی",
    },
    "ai studio pac domains": {
        "ru": "Домены AI Studio PAC",
        "en": "AI Studio PAC Domains",
        "zh-CN": "AI Studio PAC 域名",
        "zh-TW": "AI Studio PAC 網域",
        "fa": "دامنه‌های AI Studio PAC",
    },
    "other ai apis (openrouter, groq, ollama)": {
        "ru": "Другие AI API (openrouter, groq, ollama)",
        "en": "Other AI APIs (openrouter, groq, ollama)",
        "zh-CN": "其他 AI API (openrouter, groq, ollama)",
        "zh-TW": "其他 AI API (openrouter, groq, ollama)",
        "fa": "سایر AI APIها (openrouter, groq, ollama)",
    },
    "custom domains (one per line or comma-separated)": {
        "ru": "Свои домены (по одному на строку или через запятую)",
        "en": "Custom domains (one per line or comma-separated)",
        "zh-CN": "自定义域名（每行一个或用逗号分隔）",
        "zh-TW": "自訂網域（每行一個或以逗號分隔）",
        "fa": "دامنه‌های سفارشی (در هر خط یکی یا با ویرگول)",
    },
}


def localize_text(val: Any, lang: str = "en") -> str:
    """Resolve a plain string or localized dict `{lang: text}` with sensible fallbacks."""
    if isinstance(val, str):
        fb = _FALLBACK_PLUGIN_I18N.get(val.strip().lower())
        if fb and lang in fb:
            return fb[lang]
        return val
    if not isinstance(val, dict):
        return ""
    lang_norm = (lang or "en").strip()
    if lang_norm in val and isinstance(val[lang_norm], str):
        return val[lang_norm]
    low = lang_norm.lower()
    for k, v in val.items():
        if isinstance(k, str) and k.lower() == low and isinstance(v, str):
            return v
    prefix = low.split("-", 1)[0].split("_", 1)[0]
    if prefix:
        for k, v in val.items():
            if isinstance(k, str) and isinstance(v, str):
                k_prefix = k.lower().split("-", 1)[0].split("_", 1)[0]
                if k_prefix == prefix:
                    return v
    # Check built-in fallback table using English (or any) key when manifest lacks this language
    for src_lang in ("en", "ru"):
        src_val = val.get(src_lang)
        if isinstance(src_val, str):
            fb = _FALLBACK_PLUGIN_I18N.get(src_val.strip().lower())
            if fb:
                if lang_norm in fb:
                    return fb[lang_norm]
                if prefix:
                    for fk, fv in fb.items():
                        if fk.lower().split("-", 1)[0] == prefix:
                            return fv
    for fb in ("en", "ru"):
        if fb in val and isinstance(val[fb], str):
            return val[fb]
    for v in val.values():
        if isinstance(v, str):
            return v
    return ""


def format_module_log(text: str, log_i18n: Any, lang: str = "en") -> str:
    """Translate raw module stdout/stderr using a declarative `log_i18n` mapping."""
    clean = (text or "").rstrip("\r\n")
    if not clean or not isinstance(log_i18n, dict) or not log_i18n:
        return clean

    items = sorted(
        ((str(k), v) for k, v in log_i18n.items() if str(k)),
        key=lambda kv: len(kv[0]),
        reverse=True,
    )
    out_lines: list[str] = []
    for line in clean.splitlines():
        cur = line
        for key, val in items:
            localized = localize_text(val, lang)
            if not localized:
                continue
            if key.startswith("re:"):
                pattern = key[3:]
                try:
                    cur = re.sub(pattern, localized, cur)
                except re.error:
                    continue
            elif key in cur:
                cur = cur.replace(key, localized)
        out_lines.append(cur)
    return "\n".join(out_lines)


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    pad = "=" * ((4 - len(text) % 4) % 4)
    return base64.urlsafe_b64decode((text + pad).encode("ascii"))


def _slugify_module_id(raw: str) -> str:
    slug = re.sub(r"[^a-z0-9_-]+", "-", (raw or "").strip().lower()).strip("-_")
    if not slug:
        return ""
    if not slug[0].isalnum():
        slug = "m-" + slug
    return slug[:48].rstrip("-_")


def encode_module_key(payload: dict[str, Any], *, compress: bool = True) -> str:
    """Encode a module descriptor dict into an `nfmod_` or `nfmodz_` key string."""
    if not isinstance(payload, dict):
        raise ValueError("Payload must be a JSON object")
    repo = str(payload.get("repo") or "").strip()
    if not REPO_RE.match(repo):
        raise ValueError(f"Invalid repository format: {repo!r}")
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if compress:
        return KEY_PREFIX_ZLIB + _b64url_encode(zlib.compress(raw, 9))
    return KEY_PREFIX_PLAIN + _b64url_encode(raw)


def decode_module_key(raw_key: str) -> dict[str, Any]:
    """Decode and validate an `nfmod_` or `nfmodz_` module key."""
    text = (raw_key or "").strip()
    if not text:
        raise ValueError("Module key is empty")

    if text.startswith(KEY_PREFIX_ZLIB):
        body = text[len(KEY_PREFIX_ZLIB):].strip()
        try:
            raw_bytes = zlib.decompress(_b64url_decode(body))
        except Exception as exc:
            raise ValueError("Invalid compressed module key payload") from exc
    elif text.startswith(KEY_PREFIX_PLAIN):
        body = text[len(KEY_PREFIX_PLAIN):].strip()
        try:
            raw_bytes = _b64url_decode(body)
        except Exception as exc:
            raise ValueError("Invalid base64 module key payload") from exc
    else:
        raise ValueError(f"Module key must start with {KEY_PREFIX_PLAIN!r} or {KEY_PREFIX_ZLIB!r}")

    try:
        payload = json.loads(raw_bytes.decode("utf-8"))
    except Exception as exc:
        raise ValueError("Module key does not contain valid JSON") from exc

    if not isinstance(payload, dict):
        raise ValueError("Module key payload must be a JSON object")

    ver = payload.get("v", 1)
    if ver != 1:
        raise ValueError(f"Unsupported module key schema version: {ver!r}")

    repo = str(payload.get("repo") or "").strip()
    if not REPO_RE.match(repo):
        raise ValueError(f"Invalid repository in module key: {repo!r}")

    mod_id = str(payload.get("id") or "").strip().lower()
    if not mod_id:
        mod_id = _slugify_module_id(repo.split("/", 1)[1])
    if not MODULE_ID_RE.match(mod_id):
        raise ValueError(f"Invalid module id: {mod_id!r}")

    asset_cfg = payload.get("asset")
    if asset_cfg is not None and not isinstance(asset_cfg, dict):
        raise ValueError("Module 'asset' field must be an object")

    ui_cfg = payload.get("ui")
    if ui_cfg is not None and not isinstance(ui_cfg, dict):
        raise ValueError("Module 'ui' field must be an object")

    token = payload.get("token")
    if token is not None:
        token = str(token).strip() or None

    manifest_file = payload.get("manifest_file")
    if manifest_file is not None:
        manifest_file = str(manifest_file).strip() or None

    return {
        "v": 1,
        "id": mod_id,
        "repo": repo,
        "name": payload.get("name") or repo.split("/", 1)[1],
        "subtitle": payload.get("subtitle") or "",
        "token": token,
        "asset": dict(asset_cfg) if isinstance(asset_cfg, dict) else {},
        "manifest_file": manifest_file,
        "require_sha256": bool(payload.get("require_sha256", True)),
        "ui": dict(ui_cfg) if isinstance(ui_cfg, dict) else {},
    }


def current_platform_key() -> str:
    """Return canonical platform key for asset selection."""
    if sys.platform == "win32":
        return "win64"
    if sys.platform == "darwin":
        mach = (platform.machine() or "").lower()
        if "arm" in mach or "aarch64" in mach:
            return "macos_arm64"
        return "macos_x64"
    return "linux_x64"


def select_release_asset(
    assets: list[dict[str, Any]],
    asset_patterns: dict[str, Any] | None = None,
    *,
    plat: str | None = None,
) -> dict[str, Any] | None:
    """Select the best matching release asset for the current or specified platform."""
    target_plat = plat or current_platform_key()
    patterns: list[str] = []
    if isinstance(asset_patterns, dict):
        custom = asset_patterns.get(target_plat)
        if isinstance(custom, str) and custom.strip():
            patterns.append(custom.strip())
        elif isinstance(custom, list):
            patterns.extend(str(p).strip() for p in custom if str(p).strip())
    if not patterns:
        patterns = list(DEFAULT_ASSET_PATTERNS.get(target_plat, []))

    valid_assets = [a for a in assets if isinstance(a, dict) and str(a.get("name") or "").strip()]
    for pat in patterns:
        pat_low = pat.lower()
        for asset in valid_assets:
            name_low = str(asset["name"]).lower()
            if name_low.endswith(".sha256") or name_low.endswith(".sig"):
                continue
            if fnmatch.fnmatch(name_low, pat_low):
                return asset
    return None


def compute_file_sha256(path: Path) -> str:
    """Compute lowercase streaming SHA-256 hex digest for a file."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def _parse_sha256_for_asset_name(text: str, asset_name: str) -> str | None:
    if not text or not asset_name:
        return None
    name_low = asset_name.lower()
    for line in text.splitlines():
        if name_low in line.lower():
            m = SHA256_RE.search(line)
            if m:
                return m.group(1).lower()
    return None


def extract_sha256_from_release(
    release: dict[str, Any],
    asset: dict[str, Any],
    *,
    opener: urllib.request.OpenerDirector | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 15.0,
) -> str | None:
    """Extract expected SHA-256 hex digest from asset digest, release body, or checksum assets."""
    asset_name = str(asset.get("name") or "").strip()
    if not asset_name:
        return None

    digest_field = asset.get("digest")
    if isinstance(digest_field, str):
        d = digest_field.strip()
        if d.lower().startswith("sha256:"):
            d = d.split(":", 1)[1].strip()
        if re.fullmatch(r"[0-9a-fA-F]{64}", d):
            return d.lower()

    body = str(release.get("body") or "")
    from_body = _parse_sha256_for_asset_name(body, asset_name)
    if from_body:
        return from_body

    if opener is not None:
        assets = release.get("assets") or []
        req_headers = dict(headers or {})
        candidates: list[dict[str, Any]] = []
        exact_name = f"{asset_name}.sha256".lower()
        for item in assets:
            if not isinstance(item, dict):
                continue
            cname = str(item.get("name") or "").lower()
            if cname == exact_name or (
                cname.startswith("checksums") and cname.endswith(".txt")
            ) or cname.startswith("sha256sums"):
                candidates.append(item)
        for cand in candidates:
            dl_url = str(cand.get("browser_download_url") or "").strip()
            if not dl_url or not _is_allowed_download_url(dl_url):
                continue
            try:
                req = urllib.request.Request(dl_url, headers=req_headers)
                with opener.open(req, timeout=timeout) as resp:
                    raw = resp.read().decode("utf-8", errors="replace")
                if str(cand.get("name") or "").lower() == exact_name:
                    m = SHA256_RE.search(raw)
                    if m:
                        return m.group(1).lower()
                found = _parse_sha256_for_asset_name(raw, asset_name)
                if found:
                    return found
            except Exception:
                continue
    return None


def _is_allowed_download_url(url: str) -> bool:
    u = (url or "").strip()
    return any(u.startswith(prefix) for prefix in ALLOWED_DOWNLOAD_PREFIXES)


def resolve_config_path(path_spec: str | dict[str, Any] | None, plugin_dir: Path) -> Path | None:
    """Resolve a declarative config path spec (string or per-OS dict) into a concrete Path."""
    if not path_spec:
        return None
    template = ""
    if isinstance(path_spec, dict):
        os_key = "windows" if sys.platform == "win32" else ("darwin" if sys.platform == "darwin" else "linux")
        raw_val = path_spec.get(os_key) or path_spec.get("default")
        if raw_val:
            template = str(raw_val).strip()
    elif isinstance(path_spec, str):
        template = path_spec.strip()
    if not template:
        return None

    home = Path.home()
    localappdata = Path(os.environ.get("LOCALAPPDATA") or (home / "AppData" / "Local"))
    appdata = Path(os.environ.get("APPDATA") or (home / "AppData" / "Roaming"))
    xdg_config = Path(os.environ.get("XDG_CONFIG_HOME") or (home / ".config"))
    app_support = home / "Library" / "Application Support"

    mapping = {
        "localappdata": str(localappdata),
        "appdata": str(appdata),
        "home": str(home),
        "app_support": str(app_support),
        "xdg_config": str(xdg_config),
        "plugin_dir": str(plugin_dir),
    }
    try:
        rendered = template.format(**mapping)
    except KeyError:
        rendered = template
        for k, v in mapping.items():
            rendered = rendered.replace("{" + k + "}", v)
    return Path(rendered).expanduser()


def read_json_file(path: Path | None) -> dict[str, Any]:
    """Read a JSON object from disk, returning `{}` if missing or invalid."""
    if path is None or not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def update_json_file(path: Path, patch: dict[str, Any]) -> Path:
    """Atomically merge `patch` into a JSON file on disk."""
    current = read_json_file(path)
    current.update(patch)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    text = json.dumps(current, ensure_ascii=False, indent=2) + "\n"
    tmp_path.write_text(text, encoding="utf-8")
    os.replace(tmp_path, path)
    return path


def _stable_binary_name(asset_name: str, explicit_name: str | None = None) -> str:
    if explicit_name and explicit_name.strip():
        return Path(explicit_name.strip()).name
    p = Path(asset_name)
    known_exts = {".exe", ".bat", ".cmd", ".bin", ".appimage", ".sh"}
    if p.suffix.lower() in known_exts:
        stem, suffix = p.stem, p.suffix
    else:
        stem, suffix = p.name, ""
    cleaned = VERSION_SEG_RE.sub("", stem)
    cleaned = PLAT_SEG_RE.sub("", cleaned)
    cleaned = re.sub(r"[-_.]{2,}", "-", cleaned).strip("-_.")
    if not cleaned:
        cleaned = stem
    return cleaned + suffix


def _safe_extract_zip(zip_path: Path, dest_dir: Path) -> None:
    """Extract a ZIP archive safely (preventing Zip-Slip) and preserving POSIX mode bits."""
    dest_resolved = dest_dir.resolve()
    dest_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            member_path = info.filename
            if member_path.startswith("/") or member_path.startswith("\\"):
                raise ValueError(f"Unsafe absolute path in archive: {member_path!r}")
            target = (dest_resolved / member_path).resolve()
            try:
                target.relative_to(dest_resolved)
            except ValueError as exc:
                raise ValueError(f"Unsafe path traversal in archive: {member_path!r}") from exc

        for info in zf.infolist():
            target = (dest_resolved / info.filename).resolve()
            mode = (info.external_attr >> 16) & 0o7777
            is_symlink = stat.S_ISLNK(info.external_attr >> 16)

            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue

            target.parent.mkdir(parents=True, exist_ok=True)
            if is_symlink and sys.platform != "win32":
                link_target = zf.read(info).decode("utf-8", errors="replace")
                link_resolved = (target.parent / link_target).resolve()
                try:
                    link_resolved.relative_to(dest_resolved)
                except ValueError as exc:
                    raise ValueError(f"Unsafe symlink in archive: {info.filename!r} -> {link_target!r}") from exc
                if target.exists() or target.is_symlink():
                    target.unlink()
                os.symlink(link_target, target)
                continue

            with zf.open(info, "r") as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            if mode and sys.platform != "win32":
                try:
                    os.chmod(target, mode)
                except OSError:
                    pass


def _find_extracted_executable(bin_dir: Path, asset_cfg: dict[str, Any]) -> Path:
    if sys.platform == "darwin":
        mac_glob = str(asset_cfg.get("macos_bin") or "").strip()
        if mac_glob:
            matches = sorted(p for p in bin_dir.glob(mac_glob) if p.is_file())
            if matches:
                return matches[0]
        app_bins = sorted(p for p in bin_dir.glob("*.app/Contents/MacOS/*") if p.is_file())
        if app_bins:
            return app_bins[0]

    explicit = str(asset_cfg.get("bin_name") or "").strip()
    if explicit:
        for p in bin_dir.rglob(Path(explicit).name):
            if p.is_file():
                return p

    if sys.platform == "win32":
        exes = [p for p in bin_dir.rglob("*.exe") if p.is_file()]
        if exes:
            return max(exes, key=lambda p: p.stat().st_size)

    candidates = [p for p in bin_dir.rglob("*") if p.is_file() and not p.name.endswith(".old")]
    if not candidates:
        raise RuntimeError(f"No executable found after extracting archive into {bin_dir}")
    exec_candidates = [p for p in candidates if os.access(p, os.X_OK)]
    pool = exec_candidates if exec_candidates else candidates
    return max(pool, key=lambda p: p.stat().st_size)


def _strip_macos_quarantine(path: Path) -> None:
    if sys.platform != "darwin":
        return
    try:
        subprocess.run(
            ["xattr", "-dr", "com.apple.quarantine", str(path)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=False,
        )
    except Exception:
        pass


def _cleanup_old_artifacts(root: Path) -> None:
    if not root.exists():
        return
    for item in list(root.iterdir()):
        if item.name.endswith(".old"):
            try:
                if item.is_dir():
                    shutil.rmtree(item, ignore_errors=True)
                else:
                    item.unlink(missing_ok=True)
            except OSError:
                pass


def _utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


class PluginManager:
    """Serverless GitHub-Releases-backed extension manager."""

    def __init__(self, plugins_dir: Path | None = None) -> None:
        self.plugins_dir = Path(plugins_dir) if plugins_dir is not None else get_plugins_dir()
        self.plugins_dir.mkdir(parents=True, exist_ok=True)
        self.registry_path = self.plugins_dir / "registry.json"

    def _load_registry(self) -> dict[str, Any]:
        if not self.registry_path.exists():
            return {"version": 1, "modules": []}
        try:
            data = json.loads(self.registry_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("modules"), list):
                return data
        except Exception:
            pass
        return {"version": 1, "modules": []}

    def _save_registry(self, data: dict[str, Any]) -> None:
        self.plugins_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.registry_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, self.registry_path)

    def list_modules(self) -> list[dict[str, Any]]:
        reg = self._load_registry()
        return [dict(m) for m in reg.get("modules", []) if isinstance(m, dict) and m.get("id")]

    def get_module(self, mod_id: str) -> dict[str, Any] | None:
        target = (mod_id or "").strip().lower()
        for m in self.list_modules():
            if str(m.get("id") or "").lower() == target:
                return m
        return None

    def get_module_dir(self, mod_id: str) -> Path:
        return self.plugins_dir / mod_id

    def get_module_executable(self, mod_id: str) -> Path:
        mod = self.get_module(mod_id)
        if not mod:
            raise FileNotFoundError(f"Module {mod_id!r} is not installed")
        rel = str(mod.get("bin_path") or "").strip()
        if not rel:
            raise FileNotFoundError(f"Module {mod_id!r} has no registered executable")
        exe_path = (self.get_module_dir(mod_id) / rel).resolve()
        if not exe_path.exists():
            raise FileNotFoundError(f"Module executable not found: {exe_path}")
        return exe_path

    def _build_api_headers(self, token: str | None = None, *, accept: str = "application/vnd.github+json") -> dict[str, str]:
        headers = {
            "Accept": accept,
            "User-Agent": "NodeFlowPC-Extensions/1.0",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def _http_get_bytes(
        self,
        url: str,
        *,
        headers: dict[str, str],
        proxy_port: ProxyTarget | None = None,
        timeout: float = 30.0,
    ) -> bytes:
        if not _is_allowed_download_url(url):
            raise ValueError(f"Disallowed download URL: {url}")

        attempts: list[ProxyTarget | None] = [None]
        if proxy_port is not None:
            attempts.append(proxy_port)

        last_exc: Exception | None = None
        for target in attempts:
            opener = build_http_opener(target, with_cookies=True)
            req = urllib.request.Request(url, headers=headers)
            try:
                with opener.open(req, timeout=timeout) as resp:
                    return resp.read()
            except Exception as exc:
                last_exc = exc
        raise RuntimeError(str(last_exc or f"Failed to fetch {url}"))

    def _http_download_to_file(
        self,
        url: str,
        dest: Path,
        *,
        headers: dict[str, str],
        proxy_port: ProxyTarget | None = None,
        timeout: float = 120.0,
    ) -> str:
        if not _is_allowed_download_url(url):
            raise ValueError(f"Disallowed download URL: {url}")

        dest.parent.mkdir(parents=True, exist_ok=True)
        attempts: list[ProxyTarget | None] = [None]
        if proxy_port is not None:
            attempts.append(proxy_port)

        last_exc: Exception | None = None
        for target in attempts:
            opener = build_http_opener(target, with_cookies=True)
            req = urllib.request.Request(url, headers=headers)
            h = hashlib.sha256()
            try:
                with opener.open(req, timeout=timeout) as resp, dest.open("wb") as out:
                    while True:
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        out.write(chunk)
                        h.update(chunk)
                return h.hexdigest().lower()
            except Exception as exc:
                last_exc = exc
                dest.unlink(missing_ok=True)
        raise RuntimeError(str(last_exc or f"Failed to download {url}"))

    def _fetch_latest_release(
        self,
        repo: str,
        *,
        token: str | None = None,
        proxy_port: ProxyTarget | None = None,
    ) -> dict[str, Any]:
        api_url = f"https://api.github.com/repos/{repo}/releases/latest"
        headers = self._build_api_headers(token)
        raw = self._http_get_bytes(api_url, headers=headers, proxy_port=proxy_port, timeout=20.0)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise RuntimeError("Invalid release metadata from GitHub API")
        return data

    def check_module_update(
        self,
        mod_id_or_spec: str | dict[str, Any],
        *,
        proxy_port: ProxyTarget | None = None,
    ) -> dict[str, Any]:
        installed: dict[str, Any] | None = None
        if isinstance(mod_id_or_spec, dict):
            spec = mod_id_or_spec
            installed = self.get_module(str(spec.get("id") or ""))
        else:
            raw = str(mod_id_or_spec or "").strip()
            if raw.startswith(KEY_PREFIX_PLAIN) or raw.startswith(KEY_PREFIX_ZLIB):
                spec = decode_module_key(raw)
                installed = self.get_module(spec["id"])
            else:
                installed = self.get_module(raw)
                if not installed:
                    raise FileNotFoundError(f"Module {raw!r} is not installed")
                spec = decode_module_key(str(installed.get("raw_key") or ""))

        release = self._fetch_latest_release(spec["repo"], token=spec.get("token"), proxy_port=proxy_port)
        tag = str(release.get("tag_name") or "").strip()
        assets = release.get("assets") or []
        asset = select_release_asset(assets, spec.get("asset"))
        opener = build_http_opener(proxy_port, with_cookies=True)
        expected_sha = (
            extract_sha256_from_release(
                release,
                asset,
                opener=opener,
                headers=self._build_api_headers(spec.get("token"), accept="application/octet-stream"),
            )
            if asset
            else None
        )
        cur_ver = str((installed or {}).get("version") or "").strip()
        has_update = bool(tag and tag != cur_ver)
        return {
            "id": spec["id"],
            "repo": spec["repo"],
            "current_version": cur_ver,
            "latest_version": tag,
            "has_update": has_update,
            "asset_name": str(asset.get("name") or "") if asset else "",
            "expected_sha256": expected_sha,
        }

    def install_or_update_module(
        self,
        raw_key_or_mod_id: str,
        *,
        proxy_port: ProxyTarget | None = None,
        on_progress: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        token_input = (raw_key_or_mod_id or "").strip()
        existing: dict[str, Any] | None = None
        if token_input.startswith(KEY_PREFIX_PLAIN) or token_input.startswith(KEY_PREFIX_ZLIB):
            raw_key = token_input
            spec = decode_module_key(raw_key)
            existing = self.get_module(spec["id"])
        else:
            existing = self.get_module(token_input)
            if not existing:
                raise ValueError("Invalid module key or unknown module id")
            raw_key = str(existing.get("raw_key") or "").strip()
            spec = decode_module_key(raw_key)

        mod_id = spec["id"]
        repo = spec["repo"]
        gh_token = spec.get("token")
        asset_cfg = spec.get("asset") or {}

        if on_progress:
            on_progress(f"Checking latest release for {mod_id}...")
        release = self._fetch_latest_release(repo, token=gh_token, proxy_port=proxy_port)
        tag = str(release.get("tag_name") or "").strip() or "latest"
        assets = release.get("assets") or []

        asset = select_release_asset(assets, asset_cfg)
        if not asset:
            raise RuntimeError(f"No matching release asset for platform {current_platform_key()!r}")

        asset_name = str(asset.get("name") or "").strip()
        dl_url = str(asset.get("browser_download_url") or "").strip()
        if not dl_url or not _is_allowed_download_url(dl_url):
            raise RuntimeError(f"Invalid asset download URL for {asset_name!r}")

        opener = build_http_opener(None, with_cookies=True)
        expected_sha = extract_sha256_from_release(
            release,
            asset,
            opener=opener,
            headers=self._build_api_headers(gh_token, accept="application/octet-stream"),
        )
        if not expected_sha and proxy_port is not None:
            opener_proxy = build_http_opener(proxy_port, with_cookies=True)
            expected_sha = extract_sha256_from_release(
                release,
                asset,
                opener=opener_proxy,
                headers=self._build_api_headers(gh_token, accept="application/octet-stream"),
            )

        if spec.get("require_sha256", True) and not expected_sha:
            raise RuntimeError(f"Missing expected SHA-256 digest for {asset_name!r}")

        mod_dir = self.get_module_dir(mod_id)
        tmp_dir = mod_dir / "_tmp"
        bin_dir = mod_dir / "bin"
        if tmp_dir.exists():
            shutil.rmtree(tmp_dir, ignore_errors=True)
        tmp_dir.mkdir(parents=True, exist_ok=True)
        tmp_file = tmp_dir / asset_name

        try:
            if on_progress:
                on_progress(f"Downloading {asset_name}...")
            dl_headers = self._build_api_headers(gh_token, accept="application/octet-stream")
            actual_sha = self._http_download_to_file(
                dl_url,
                tmp_file,
                headers=dl_headers,
                proxy_port=proxy_port,
            )

            if expected_sha and not hmac.compare_digest(actual_sha.lower(), expected_sha.lower()):
                raise RuntimeError(
                    f"SHA-256 mismatch for {asset_name}: expected {expected_sha}, got {actual_sha}"
                )

            # Optional release manifest override for UI schema
            ui_cfg = dict(spec.get("ui") or {})
            manifest_file = spec.get("manifest_file")
            if manifest_file:
                for item in assets:
                    if isinstance(item, dict) and str(item.get("name") or "") == manifest_file:
                        m_url = str(item.get("browser_download_url") or "").strip()
                        if m_url and _is_allowed_download_url(m_url):
                            try:
                                m_bytes = self._http_get_bytes(m_url, headers=dl_headers, proxy_port=proxy_port, timeout=20.0)
                                parsed = json.loads(m_bytes.decode("utf-8"))
                                if isinstance(parsed, dict):
                                    ui_cfg = parsed
                            except Exception:
                                pass
                        break

            if on_progress:
                on_progress(f"Installing {mod_id} {tag}...")

            _cleanup_old_artifacts(mod_dir)
            _cleanup_old_artifacts(bin_dir)

            if asset_name.lower().endswith(".zip"):
                stage_dir = tmp_dir / "stage"
                stage_dir.mkdir(parents=True, exist_ok=True)
                extracted = False
                if sys.platform == "darwin" and shutil.which("ditto"):
                    proc = subprocess.run(
                        ["ditto", "-x", "-k", str(tmp_file), str(stage_dir)],
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=60,
                        check=False,
                    )
                    extracted = proc.returncode == 0
                if not extracted:
                    _safe_extract_zip(tmp_file, stage_dir)

                if bin_dir.exists():
                    old_dir = mod_dir / f"bin.{os.getpid()}.old"
                    try:
                        os.replace(bin_dir, old_dir)
                    except OSError:
                        shutil.rmtree(bin_dir, ignore_errors=True)
                os.replace(stage_dir, bin_dir)
                _strip_macos_quarantine(bin_dir)
                exe_path = _find_extracted_executable(bin_dir, asset_cfg)
                if sys.platform != "win32":
                    try:
                        os.chmod(exe_path, os.stat(exe_path).st_mode | 0o111)
                    except OSError:
                        pass
            else:
                bin_dir.mkdir(parents=True, exist_ok=True)
                stable_name = _stable_binary_name(asset_name, asset_cfg.get("bin_name"))
                dest_exe = bin_dir / stable_name
                if sys.platform != "win32":
                    try:
                        os.chmod(tmp_file, 0o755)
                    except OSError:
                        pass
                try:
                    os.replace(tmp_file, dest_exe)
                except OSError:
                    if dest_exe.exists():
                        old_exe = bin_dir / f"{stable_name}.{os.getpid()}.old"
                        os.replace(dest_exe, old_exe)
                    os.replace(tmp_file, dest_exe)
                _strip_macos_quarantine(dest_exe)
                exe_path = dest_exe

            _cleanup_old_artifacts(mod_dir)
            _cleanup_old_artifacts(bin_dir)
        finally:
            if tmp_dir.exists():
                shutil.rmtree(tmp_dir, ignore_errors=True)

        now = _utc_now_iso()
        rel_bin = exe_path.relative_to(mod_dir).as_posix()
        record: dict[str, Any] = {
            "id": mod_id,
            "repo": repo,
            "raw_key": raw_key,
            "name": spec.get("name") or mod_id,
            "subtitle": spec.get("subtitle") or "",
            "version": tag,
            "sha256": actual_sha,
            "asset_name": asset_name,
            "bin_path": rel_bin,
            "ui": ui_cfg,
            "installed_at": str((existing or {}).get("installed_at") or now),
            "updated_at": now,
        }

        reg = self._load_registry()
        modules = [m for m in reg.get("modules", []) if str(m.get("id") or "").lower() != mod_id]
        modules.append(record)
        reg["modules"] = modules
        self._save_registry(reg)
        return record

    def uninstall_module(self, mod_id: str) -> bool:
        target = (mod_id or "").strip().lower()
        if not target:
            return False
        reg = self._load_registry()
        before = len(reg.get("modules", []))
        reg["modules"] = [m for m in reg.get("modules", []) if str(m.get("id") or "").lower() != target]
        removed = len(reg["modules"]) < before
        if removed:
            self._save_registry(reg)
        mod_dir = self.get_module_dir(target)
        if mod_dir.exists():
            shutil.rmtree(mod_dir, ignore_errors=True)
            removed = True
        return removed

    def run_module_command(
        self,
        mod_id: str,
        args: list[str],
        *,
        vars_map: dict[str, Any] | None = None,
        timeout: float = 45.0,
    ) -> dict[str, Any]:
        exe_path = self.get_module_executable(mod_id)
        subst = {str(k): str(v) for k, v in (vars_map or {}).items()}
        rendered_args: list[str] = []
        for raw_arg in args:
            s = str(raw_arg)
            if subst:
                for k, v in subst.items():
                    s = s.replace("{" + k + "}", v)
            rendered_args.append(s)

        cmd = [str(exe_path), *rendered_args]
        kwargs: dict[str, Any] = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "timeout": timeout,
            "shell": False,
        }
        if sys.platform == "win32":
            kwargs["creationflags"] = CREATE_NO_WINDOW

        proc = subprocess.run(cmd, **kwargs)
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": proc.stdout or "",
            "stderr": proc.stderr or "",
            "cmd": rendered_args,
        }
