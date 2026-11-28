<p align="center">
  <strong>English</strong> · <a href="README.ru.md">Русский</a> · <a href="README.zh-TW.md">繁體中文</a>
</p>

<p align="center">
  <img src="ui/nodeflow.png" alt="NodeFlowPC Logo" height="160">
</p>

<h1 align="center">NodeFlowPC</h1>

<p align="center">
  <strong>Multi-Port Proxy Client for Windows</strong>
</p>

<p align="center">
  <a href="https://github.com/gryuser/nodeflowpc/releases">
    <img src="https://img.shields.io/github/v/release/gryuser/nodeflowpc?label=Release&color=00f5ff&style=flat-square" alt="GitHub Release">
  </a>
  <img src="https://img.shields.io/badge/Platform-Windows%2010%2F11%20x64-39ff14?style=flat-square" alt="Windows 10/11 x64">
  <img src="https://img.shields.io/badge/macOS-Coming%20Soon-7c3aed?style=flat-square&logo=apple&logoColor=white" alt="macOS Coming Soon">
  <img src="https://img.shields.io/badge/Cores-Xray--core%20%7C%20sing--box-b026ff?style=flat-square" alt="Xray-core | sing-box">
  <a href="LICENSE">
    <img src="https://img.shields.io/badge/License-MIT-38bdf8?style=flat-square" alt="MIT License">
  </a>
</p>

<p align="center">
  <img src="docs/banner.jpg" alt="NodeFlowPC Banner" width="760">
</p>

---

* Python 3.12, Vue 3, and native Windows WebView2 (`pywebview`) with a system tray daemon (`pystray`)
* **Port Socket architecture**: bind fixed local ports (`127.0.0.1:PORT`) to your browsers or apps once and switch exit countries in 1 click without editing shortcuts
* Dual proxy core support — **Xray-core** (default, full Reality / uTLS compatibility) and **sing-box** — with pre-start config validation
* 100% local execution with zero telemetry, zero ads, and zero cloud accounts; your configuration stays in `data/state.json`
* Acid-Neon Cyberpunk default theme + Calm Dark theme switcher, with portable builds on [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases)

## Working Features

### Port Sockets & 1-Click Server Switching

- Each local port acts as an independent **mixed HTTP + SOCKS5** socket on `127.0.0.1:<port>` (UDP enabled, TLS/HTTP/QUIC sniffing enabled).
- Assign any server from your catalog to any port in 1 click using a searchable floating neon selector. Multiple local ports can route through the same upstream server simultaneously without tag or port conflicts.
- Toggle individual ports on/off, reorder rows via Drag & Drop, copy `127.0.0.1:PORT`, `http://`, or `socks5://` endpoints from the right-click context menu, and identify regions at a glance with 40 offline inline SVG country flags.

### Profiles & Subscriptions

- Supports `vless://` (Reality, TLS, XTLS Vision, TCP/WS/gRPC/HTTPUpgrade), `vmess://`, `trojan://`, and `ss://` (SIP002 & legacy Shadowsocks).
- Imports single links, multi-line lists, plain-text URLs, and Base64 subscription feeds (including GitHub Gist raw URLs and optional companion `ports-map.json` port/order manifests).
- Background auto-sync preserves every port socket's binding, custom order, and enabled state automatically when server IPs or keys rotate upstream.

### Real-Time `LIVE LOGS` Console

- Dockable, resizable bottom log stream (Throne-style) visible right under the Ports, Profiles, and Subscriptions tabs, plus a dedicated full-height Logs tab.
- XSS-safe syntax highlighting with distinct neon colors per port route (`[in-PORT -> out-PORT]`), target domains, ports, and log levels, backed by a 500-line ring buffer.
- Filter live traffic by port or domain/IP substring, pause/resume streaming, toggle auto-scroll, clear, or copy visible lines in one click.

### System Tray & Background Alerts

- Runs unobtrusively in the Windows system tray with a live status indicator dot (green = healthy, amber = degraded, gray = stopped) and optional Windows autostart (`--minimized`).
- Switch servers for any configured port or toggle ports directly from nested system tray submenus without opening the main window.
- Honest TCP handshake RTT ping (`ping_ms`) alongside full proxied external IP + country verification; optional background health-checks send Telegram down/recovery alerts (anti-spam: triggers after 2 consecutive failures, automatically falling back through a live local proxy port if `api.telegram.org` is unreachable directly).

### Built-in GitHub Releases Updater

- Click **`NodeFlowPC 1.0.0 · обновление`** in the status bar (or check in **Settings**) to query GitHub Releases directly or via an active local proxy port.
- Displays release notes safely as plain text and downloads/installs new portable builds via a verified Zip-Slip-safe extractor and detached `robocopy` swap that strictly excludes `data/` and `runtime/`, keeping `data/state.json` intact.

## Installation & Quick Start

### Portable Release (Recommended)

1. Download **`NodeFlowPC-v1.0.0-win64.zip`** from [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases).
2. Extract the `NodeFlowPC` folder anywhere on your PC (e.g. `D:\Apps\NodeFlowPC`).
3. Run **`NodeFlowPC.exe`** — no installation or administrator privileges required.

### Run or Build from Source

Requires **Python 3.12** on Windows 10/11 x64. Core binaries are excluded from the Git repository to keep it lightweight.

```powershell
git clone https://github.com/gryuser/nodeflowpc.git
cd nodeflowpc

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Download the official Windows `amd64` binaries and place them inside `bin\`:
- `bin\xray.exe` — from [XTLS/Xray-core Releases](https://github.com/XTLS/Xray-core/releases)
- `bin\sing-box.exe` — from [SagerNet/sing-box Releases](https://github.com/SagerNet/sing-box/releases) (optional secondary engine)

Launch in dev mode or run the test suite:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe main.py
```

Build a standalone portable Windows package with PyInstaller:

```powershell
.\.venv\Scripts\pyinstaller.exe --noconfirm --clean --onedir --noconsole `
  --name NodeFlowPC --icon ui\nodeflow.ico `
  --add-data "ui;ui" --add-data "bin;bin" `
  --hidden-import pystray._win32 --collect-all webview --collect-all clr_loader main.py
```

## Upcoming Features

- **macOS (MacBook) build — coming soon** (native Apple Silicon M1–M4 & Intel `.dmg` via GitHub Actions with Menu Bar control)
- Clash / Mihomo YAML subscription import
- Per-port live traffic speed & session byte counters
- Automated GitHub Actions release pipeline for signed portable `.zip` builds
- In-app UI language switcher (English / Русский / 繁體中文)

## Credits

- [Xray-core](https://github.com/XTLS/Xray-core) — high-performance VLESS / Reality / XTLS proxy core
- [sing-box](https://github.com/SagerNet/sing-box) — universal proxy platform
- [Vue 3](https://vuejs.org/) — reactive frontend framework (bundled offline)
- [pywebview](https://pywebview.flowrl.com/) — lightweight native Windows WebView2 container
- [pystray](https://github.com/moses-palmer/pystray) & [Pillow](https://python-pillow.org/) — Windows system tray & icon rendering

## License

Released under the [MIT License](LICENSE).

**Copyright © 2026 gryuser.**
