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
  <a href="docs/screenshot-ui-dark.png">
    <img src="docs/screenshot-ui-dark.png" alt="NodeFlowPC UI (Dark)" width="49%">
  </a>
  <a href="docs/screenshot-ui-light.png">
    <img src="docs/screenshot-ui-light.png" alt="NodeFlowPC UI (Light)" width="49%">
  </a>
</p>

---

* Python 3.12 and native **Qt 6 (`PySide6-Essentials`)** desktop UI with a system tray daemon (no WebView / browser engine overhead)
* Dual proxy core support — **Xray-core** (default, full Reality / uTLS compatibility) and **sing-box** — with pre-start config validation
* **Single-file Windows `.exe` (`--onefile`)**: drop it anywhere — zero folders created beside it (settings stored in `%LOCALAPPDATA%\NodeFlowPC`; optional portable mode if `data/` or `portable.flag` is placed next to the `.exe`)
* **5 built-in UI languages** (`English`, `Русский`, `简体中文`, `繁體中文`, `فارسی`) & **2 clean desktop themes** (`☀️ Light`, `🌑 Dark`)
* 100% local execution with zero telemetry, zero ads, and zero cloud accounts; your configuration stays in `state.json`
* Portable builds with SHA-256 checksums on [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases)

> [!NOTE]
> **Beta Edition (Neon WebView):** The classic cyberpunk Neon UI built with `pywebview` + Vue 3 (`main.py`, 4 themes) is now maintained as a **Beta Pre-release** (`beta-*`).

## Working Features

### Port Sockets & 1-Click Server Switching

- Each local port runs as an independent **mixed HTTP + SOCKS5** socket on `127.0.0.1:<port>` (or `0.0.0.0:<port>` with optional LAN auth and anti-SSRF protection).
- Switch the exit server directly from the **inline dropdown in the Ports table** (or from the system tray), or unplug a port (`— Empty —`) while keeping its port number and label.
- Multi-select ports, servers, or subscriptions with `Shift`, `Ctrl` / `Cmd`, or `Ctrl+A` / `Cmd+A` and delete with `Delete` / `Backspace` or via the right-click context menu.

### Clean Card UI, 5 Languages & 2 Themes

- Four focused tabs inside a single clean window: **Ports**, **Servers**, **Subscriptions**, and **Settings** — plus a resizable **Core Logs** console docked at the bottom.
- Instant `En / 中文 ▾` language switcher (**English**, **Русский**, **简体中文**, **繁體中文**, **فارسی**) and monochrome sun/moon theme toggle (**Light** & **Dark**).

### Profiles & Subscriptions

- Supports `vless://` (Reality, TLS, XTLS Vision, TCP/WS/gRPC/xhttp), `vmess://`, `trojan://`, `ss://` (SIP002 & legacy), and `socks5://` / `http://` proxy links.
- Click **+ Add Subscription** to open the import modal accepting subscription URLs, GitHub Gist raw URLs, and multi-line proxy links with optional custom naming.
- Background auto-sync preserves every port socket's binding, custom order, and enabled state automatically across upstream IP rotations.

### Real-Time Core Logs Console

- Resizable bottom log console with Pause, Copy, and Clear controls, backed by a 500-line ring buffer.

### System Tray & Built-in GitHub Releases Updater

- Runs unobtrusively in the system tray with a live status indicator dot and port switching submenus.
- Compact **Updates** dialog with **Check Again**, **Download & Update**, **GitHub**, and collapsible **Credits** (release notes).

## Installation & Quick Start

### Prebuilt Releases (Recommended)

**Windows 10/11 (x64):**
1. Download **`NodeFlowPC-v1.0.0-win64.exe`** (single standalone file) from [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases).
2. Put it anywhere (Desktop, Downloads, USB drive) and run it — no installation or extra folders required.

**macOS (Apple Silicon M1–M4 & Intel):**
1. Download **`NodeFlowPC-v1.0.0-macos-arm64.dmg`** (Apple Silicon) or **`NodeFlowPC-v1.0.0-macos-x64.dmg`** (Intel) from [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases).
2. Open the `.dmg` and drag **NodeFlowPC.app** to **Applications**.
3. On first launch (unsigned open-source build), allow it in **System Settings → Privacy & Security → Open Anyway** (or run `xattr -dr com.apple.quarantine /Applications/NodeFlowPC.app`). User config is safely stored in `~/Library/Application Support/NodeFlowPC/`.

### Run or Build from Source

Requires **Python 3.12**. Core binaries are excluded from the Git repository to keep it lightweight.

```powershell
git clone https://github.com/gryuser/nodeflowpc.git
cd nodeflowpc

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install certifi PySide6-Essentials pyinstaller
```

Download the official Windows `amd64` binaries and place them inside `bin\`:
- `bin\xray.exe` — from [XTLS/Xray-core Releases](https://github.com/XTLS/Xray-core/releases)
- `bin\sing-box.exe` — from [SagerNet/sing-box Releases](https://github.com/SagerNet/sing-box/releases) (optional secondary engine)

Launch in dev mode or run the test suite:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe lite_main.py
```

Build a single-file Windows `NodeFlowPC.exe` with PyInstaller:

```powershell
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onefile --noconsole `
  --name NodeFlowPC --icon ui\nodeflow.ico `
  --add-data "ui\nodeflow.ico;ui" --add-data "ui\nodeflow.png;ui" --add-data "bin;bin" `
  --collect-data certifi lite_main.py
```

*(To run the Neon WebView Beta edition from source: install `requirements.txt` and run `python main.py`.)*

## Upcoming Features

- Clash / Mihomo YAML subscription import
- Per-port live traffic speed & session byte counters
- Export proxy endpoints list

## Credits

- [Xray-core](https://github.com/XTLS/Xray-core) — high-performance VLESS / Reality / XTLS proxy core
- [sing-box](https://github.com/SagerNet/sing-box) — universal proxy platform
- [Qt 6 / PySide6](https://doc.qt.io/qtforpython-6/) — native cross-platform desktop UI
- [Vue 3](https://vuejs.org/) & [pywebview](https://pywebview.flowrl.com/) — Neon WebView Beta edition

## License

Released under the [MIT License](LICENSE).

**Copyright © 2026 gryuser.**
