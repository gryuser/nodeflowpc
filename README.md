<p align="center">
  <strong>English</strong> · <a href="README.ru.md">Русский</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.zh-TW.md">繁體中文</a> · <a href="README.fa.md">فارسی</a>
</p>

<p align="center">
  <img src="ui/nodeflow.png" alt="NodeFlowPC Logo" height="160">
</p>

<h1 align="center">NodeFlowPC</h1>

<p align="center">
  <strong>NodeFlowPC: a proxy &amp; VPN client powered by Xray-core &amp; sing-box built around local ports, not a list of regions.</strong>
</p>

<p align="center">
  <a href="https://github.com/gryuser/nodeflowpc/releases">
    <img src="https://img.shields.io/github/v/release/gryuser/nodeflowpc?label=Release&color=00f5ff&style=flat-square" alt="GitHub Release">
  </a>
  <img src="https://img.shields.io/badge/Platform-Windows%2010%2F11%20x64-39ff14?style=flat-square" alt="Windows 10/11 x64">
  <img src="https://img.shields.io/badge/macOS-Apple%20Silicon%20%26%20Intel-39ff14?style=flat-square&logo=apple&logoColor=white" alt="macOS Apple Silicon & Intel">
  <img src="https://img.shields.io/badge/Cores-Xray--core%20%7C%20sing--box-b026ff?style=flat-square" alt="Xray-core | sing-box">
  <a href="LICENSE">
    <img src="https://img.shields.io/badge/License-MIT-38bdf8?style=flat-square" alt="MIT License">
  </a>
</p>

<p align="center">
  <img src="docs/banner.jpg" alt="NodeFlowPC Banner" width="760">
</p>

---

> [!IMPORTANT]
> **Why NodeFlowPC is different:** Most proxy clients (Throne, v2rayN, NekoBox) are **profile-first** — every time you switch servers or need separate countries in different Chrome profiles, Telegram, or antidetect browsers, you have to touch proxy flags, shortcuts, or routing JSON.
> **NodeFlowPC is Port-First.** You define permanent local proxy ports (**Sockets**) once, point each browser/app to its own `127.0.0.1:PORT`, and swap the exit country on any socket in **1 click** — without ever editing shortcuts or configs again.

## ⚡ Port-First Architecture (Not Profile-First)

- **Configure each app once, never touch flags again:** Bind Chrome Profile A to `127.0.0.1:20846`, Chrome Profile B to `127.0.0.1:10801`, Telegram / WebView2 to `127.0.0.1:10803`, and switch any of them between Sweden, USA, Taiwan, or **Empty (unplugged)** in 1 click.
- **Zero port or tag conflicts:** Multiple local port sockets can route through the **exact same upstream VPN server simultaneously**, or remain cleanly unplugged (`⭕ None / Empty`) until you need them.
- **Survives IP & key rotation automatically:** When your subscription/Gist rotates server IPs, every port socket keeps its exact port number, label, order, and active state automatically.

### Interface Preview

<p align="center">
  <img src="docs/screenshot-ui.png" alt="NodeFlowPC UI" width="880">
</p>

---

* Python 3.12, Vue 3, and native Windows WebView2 (`pywebview`) with a system tray daemon (`pystray`)
* Dual proxy core support — **Xray-core** (default, full Reality / uTLS compatibility) and **sing-box** — with pre-start config validation
* **5 built-in UI languages** (`English`, `Русский`, `简体中文`, `繁體中文`, `فارسی` with native RTL) & **4 UI themes** (`⚡ Neon`, `☀️ Light`, `🌑 Dark`, `🖥 System`)
* 100% local execution with zero telemetry, zero ads, and zero cloud accounts; your configuration stays in `data/state.json`
* Portable builds with SHA-256 checksums on [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases)

## Working Features

### Port Sockets & 1-Click Server Switching

- Each local port runs as an independent **mixed HTTP + SOCKS5** socket on `127.0.0.1:<port>` (UDP enabled, TLS/HTTP/QUIC sniffing enabled).
- Create empty port sockets by default and plug in any country in 1 click via the searchable floating dropdown — or switch back to `⭕ None / Empty (disconnected)` anytime to free the port while keeping its slot.
- Toggle individual ports on/off, reorder rows via Drag & Drop, copy `127.0.0.1:PORT`, `http://`, or `socks5://` endpoints from the right-click menu, and identify countries at a glance with 40 offline inline SVG flags.

### 5 Languages (with RTL) & 4 Themes

- Instant language switcher right in the header and Settings: **English**, **Русский**, **简体中文**, **繁體中文**, and **فارسی (Persian)** with automatic `dir="rtl"` layout mirroring while keeping IPs, ports, and logs cleanly left-to-right.
- 4 crafted themes with 1-click header cycling: **⚡ Neon** (Acid-Neon Cyberpunk), **☀️ Light** (Clean Classic Blue-White), **🌑 Dark** (Refined Navy-Slate), and **🖥 System** (follows Windows dark/light mode automatically).

### Profiles & Subscriptions

- Supports `vless://` (Reality, TLS, XTLS Vision, TCP/WS/gRPC/HTTPUpgrade), `vmess://`, `trojan://`, and `ss://` (SIP002 & legacy Shadowsocks).
- Imports single links, multi-line lists, plain-text URLs, and Base64 subscription feeds (including GitHub Gist raw URLs and optional companion `ports-map.json` port/order manifests).
- Background auto-sync preserves every port socket's binding, custom order, and enabled state automatically across upstream IP rotations.

### Real-Time `LIVE LOGS` Console

- Dockable, resizable bottom log stream (Throne-style) visible right under the Ports, Profiles, and Subscriptions tabs, plus a dedicated full-height Logs tab.
- XSS-safe syntax highlighting with distinct colors per port route (`[in-PORT -> out-PORT]`), target domains, ports, and log levels, backed by a 500-line ring buffer.
- Filter live traffic by port or domain/IP substring, pause/resume streaming, toggle auto-scroll, clear, or copy visible lines in one click.

### System Tray & Background Alerts

- Runs unobtrusively in the Windows system tray with a live status indicator dot (green = healthy, amber = degraded, gray = stopped) and optional Windows autostart (`--minimized`).
- Switch servers for any configured port, unplug a port (`Empty`), or toggle ports directly from nested system tray submenus without opening the main window.
- Honest TCP handshake RTT ping (`ping_ms`) alongside full proxied external IP + country verification; optional background health-checks send Telegram down/recovery alerts (anti-spam: triggers after 2 consecutive failures, automatically falling back through a live local proxy port if `api.telegram.org` is unreachable directly).

### Built-in GitHub Releases Updater

- Click **`NodeFlowPC · updates`** in the status bar (or check in **Settings**) to query GitHub Releases directly or via an active local proxy port.
- Displays release notes safely as plain text and downloads/installs new portable builds via a verified Zip-Slip-safe extractor and detached `robocopy` swap that strictly excludes `data/` and `runtime/`, keeping `data/state.json` intact.

## Installation & Quick Start

### Prebuilt Releases (Recommended)

**Windows 10/11 (x64):**
1. Download **`NodeFlowPC-win64.zip`** from [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases).
2. Extract the `NodeFlowPC` folder anywhere on your PC (e.g. `D:\Apps\NodeFlowPC`).
3. Run **`NodeFlowPC.exe`** — no installation or administrator privileges required.

**macOS (Apple Silicon M1–M4 & Intel):**
1. Download **`NodeFlowPC-macos-arm64.dmg`** (Apple Silicon) or **`NodeFlowPC-macos-x64.dmg`** (Intel) from [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases).
2. Open the `.dmg` and drag **NodeFlowPC.app** to **Applications**.
3. On first launch (unsigned open-source build), allow it in **System Settings → Privacy & Security → Open Anyway** (or run `xattr -dr com.apple.quarantine /Applications/NodeFlowPC.app`). User config is safely stored in `~/Library/Application Support/NodeFlowPC/`.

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
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onedir --noconsole `
  --name NodeFlowPC --icon ui\nodeflow.ico `
  --add-data "ui;ui" --add-data "bin;bin" `
  --hidden-import pystray._win32 --collect-all webview --collect-all clr_loader main.py
```

## Upcoming Features

- Clash / Mihomo YAML subscription import
- Per-port live traffic speed & session byte counters
- Export proxy endpoints list

## Credits

- [Xray-core](https://github.com/XTLS/Xray-core) — high-performance VLESS / Reality / XTLS proxy core
- [sing-box](https://github.com/SagerNet/sing-box) — universal proxy platform
- [Vue 3](https://vuejs.org/) — reactive frontend framework (bundled offline)
- [pywebview](https://pywebview.flowrl.com/) — lightweight native Windows WebView2 container
- [pystray](https://github.com/moses-palmer/pystray) & [Pillow](https://python-pillow.org/) — Windows system tray & icon rendering

## License

Released under the [MIT License](LICENSE).

**Copyright © 2026 gryuser.**
