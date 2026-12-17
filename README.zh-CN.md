<p align="center">
  <a href="README.md">English</a> · <a href="README.ru.md">Русский</a> · <strong>简体中文</strong> · <a href="README.zh-TW.md">繁體中文</a> · <a href="README.fa.md">فارسی</a>
</p>

<p align="center">
  <img src="ui/nodeflow.png" alt="NodeFlowPC 图标" height="160">
</p>

<h1 align="center">NodeFlowPC</h1>

<p align="center">
  <strong>NodeFlowPC：基于 Xray-core 与 sing-box 的代理/VPN 客户端——一切围绕本地端口展开，而不是地区节点列表。</strong>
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
  <img src="docs/banner.jpg" alt="NodeFlowPC 横幅" width="760">
</p>

---

> [!IMPORTANT]
> **NodeFlowPC 的核心不同之处：** 传统代理客户端（Throne、v2rayN、NekoBox）以**节点配置为中心**——每次要在不同的 Chrome 配置文件、Telegram 或指纹浏览器中切换出口地区，都得修改启动参数、快捷方式或手写路由 JSON。
> **NodeFlowPC 采用「端口优先（Port-First）」架构。** 只需为每个浏览器/软件配置一次固定的本地代理端口（插座 `127.0.0.1:PORT`），之后即可在面板中 **1 键切换** 任意端口对应的国家或置空，再也不用修改应用配置！

## ⚡ 端口优先架构（Port-First，而非节点优先）

- **一次配置，永久一键切区：** 将 Chrome 配置 A 指向 `127.0.0.1:20846`，配置 B 指向 `127.0.0.1:10801`，Telegram / WebView2 指向 `127.0.0.1:10803`，随时一键在瑞典、美国、台湾或 **`⭕ 空（未连接）`** 之间切换。
- **零端口与标签冲突：** 多个本地端口插座可以**同时指向同一个上游代理服务器**，也可以先保持未连接状态（`空`）按需随时接入。
- **订阅 IP 轮换无感更新：** 当 Gist 或订阅链接中的服务器 IP / 密钥更新时，所有已绑定端口的端口号、备注、自定义顺序和开关状态都会完整保留。

### 界面预览

<p align="center">
  <a href="docs/screenshot-ui-dark.png">
    <img src="docs/screenshot-ui-dark.png" alt="NodeFlowPC UI (Dark)" width="49%">
  </a>
  <a href="docs/screenshot-ui-light.png">
    <img src="docs/screenshot-ui-light.png" alt="NodeFlowPC UI (Light)" width="49%">
  </a>
</p>

---

* 基于 Python 3.12 与原生 **Qt 6（`PySide6-Essentials`）** 桌面界面构建，支持系统托盘后台常驻（无需 WebView / 浏览器内核）
* 双内核支持——**Xray-core**（默认，完整兼容 Reality / uTLS）与 **sing-box**——启动前自动校验配置
* **Windows 单文件 `.exe`（`--onefile`）**：放哪都能直接运行，不会在旁边生成多余文件夹（配置保存在 `%LOCALAPPDATA%\NodeFlowPC`；如需便携模式只需在同目录放置 `data/` 或 `portable.flag`）
* **内置 5 种界面语言**（`English`、`Русский`、`简体中文`、`繁體中文`、`فارسی`）与 **2 套简洁桌面主题**（`☀️ 浅色`、`🌑 深色`）
* 100% 本地运行，无广告、无遥测追踪、无需云账号；全部配置安全保存在 `state.json`
* 提供带 SHA-256 校验与 VirusTotal 链接的发布包：[GitHub Releases](https://github.com/gryuser/nodeflowpc/releases)

> [!NOTE]
> **Beta 版（Neon WebView）：** 原基于 `pywebview` + Vue 3 的赛博霓虹版（`main.py`，4 套主题）现作为 **Beta Pre-release**（`beta-*`）维护。

## 核心功能（Working Features）

### 端口插座与一键切换服务器

- 每个本地端口均为独立的 **mixed HTTP + SOCKS5** 代理插座，监听于 `127.0.0.1:<port>`（或 `0.0.0.0:<port>`，支持可选 LAN 鉴权与防 SSRF）。
- 直接在**「端口」表格行内下拉框**（或托盘菜单）中一键切换节点，也可设为 `— 空 —` 释放端口监听并保留插座记录。
- 支持使用 `Shift`、`Ctrl` / `Cmd`、`Ctrl+A` / `Cmd+A` 多选端口、服务器或订阅，并按 `Delete` / `Backspace` 或右键菜单批量删除。

### 简洁卡片界面、5 种语言与 2 套主题

- 主窗口聚焦 4 个标签页：**端口**、**服务器**、**订阅**、**设置**，底部附带可调高度的**内核日志**面板。
- 顶部栏提供 **`En / 中文 ▾`** 语言切换与单色太阳/月亮主题切换按钮（**浅色** / **深色**）。

### 节点目录与订阅同步

- 完整支持 `vless://`（Reality、TLS、XTLS Vision、TCP / WS / gRPC / xhttp）、`vmess://`、`trojan://`、`ss://`（SIP002 及旧版）以及 `socks5://` / `http://` 代理链接。
- 点击 **+ 添加订阅** 打开弹窗，可粘贴订阅 URL、GitHub Gist 及多行代理链接并支持自定义名称。
- 后台自动同步更新订阅时，自动保留每个端口插座的绑定关系、排序与启用状态。

### 实时内核日志与系统托盘

- 底部实时日志面板支持暂停、复制与清空（500 行环形缓冲区）。
- 最小化至系统托盘后台运行，带实时状态指示与端口切换子菜单；内置紧凑的 GitHub Releases 更新弹窗（含可折叠 **Credits**）。

## 安装与快速上手

### 预编译发布包（推荐）

**Windows 10/11 (x64):**
1. 前往 [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases) 下载单文件 **`NodeFlowPC-v1.0.0-win64.exe`**。
2. 放在桌面、下载目录或 U 盘即可直接双击运行，无需安装，也不会产生多余文件夹。

**macOS (Apple Silicon M1–M4 与 Intel):**
1. 前往 [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases) 下载 **`NodeFlowPC-v1.0.0-macos-arm64.dmg`**（Apple Silicon）或 **`NodeFlowPC-v1.0.0-macos-x64.dmg`**（Intel）。
2. 打开 `.dmg` 并将 **NodeFlowPC.app** 拖入 **Applications（应用程序）**。
3. 首次运行未签名开源版本时，请在 **系统设置 → 隐私与安全性 → 仍要打开** 中允许运行（或执行 `xattr -dr com.apple.quarantine /Applications/NodeFlowPC.app`）。配置保存在 `~/Library/Application Support/NodeFlowPC/`。

### 从源码运行与构建

需要 **Python 3.12**。代理内核二进制文件未包含在 Git 仓库中。

```powershell
git clone https://github.com/gryuser/nodeflowpc.git
cd nodeflowpc

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install certifi PySide6-Essentials pyinstaller
```

下载官方 Windows `amd64` 内核并放入 `bin\` 目录：
- `bin\xray.exe` — [XTLS/Xray-core Releases](https://github.com/XTLS/Xray-core/releases)
- `bin\sing-box.exe` — [SagerNet/sing-box Releases](https://github.com/SagerNet/sing-box/releases)（可选第二引擎）

运行单元测试与开发模式启动：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe lite_main.py
```

使用 PyInstaller 打包单文件 Windows `NodeFlowPC.exe`：

```powershell
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onefile --noconsole `
  --name NodeFlowPC --icon ui\nodeflow.ico `
  --add-data "ui\nodeflow.ico;ui" --add-data "ui\nodeflow.png;ui" --add-data "bin;bin" `
  --collect-data certifi lite_main.py
```

*（如需运行 Neon WebView Beta 版：安装 `requirements.txt` 并执行 `python main.py`。）*

## 后续规划（Upcoming Features）

- 支持导入 Clash / Mihomo YAML 订阅配置
- 每个端口的实时速率与会话流量统计
- 导出代理节点列表

## 致谢（Credits）

- [Xray-core](https://github.com/XTLS/Xray-core) — 高性能 VLESS / Reality / XTLS 代理内核
- [sing-box](https://github.com/SagerNet/sing-box) — 通用代理平台
- [Qt 6 / PySide6](https://doc.qt.io/qtforpython-6/) — 原生跨平台桌面界面
- [Vue 3](https://vuejs.org/) & [pywebview](https://pywebview.flowrl.com/) — Neon WebView Beta 版

## 开源协议

本项目基于 [MIT License](LICENSE) 开源。

**Copyright © 2026 gryuser.**
