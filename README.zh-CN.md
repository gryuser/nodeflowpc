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
  <img src="docs/screenshot-ui.png" alt="NodeFlowPC UI" width="880">
</p>

---

* 基于 Python 3.12、Vue 3 与原生 Windows WebView2（`pywebview`）构建，配合系统托盘常驻（`pystray`）
* 双内核支持——**Xray-core**（默认，完整兼容 Reality / uTLS）与 **sing-box**——启动前自动校验配置
* **内置 5 种界面语言**（`English`、`Русский`、`简体中文`、`繁體中文`、`فارسی` 支持 RTL）与 **4 套界面主题**（`⚡ 霓虹`、`☀️ 浅色`、`🌑 深色`、`🖥 跟随系统`）
* 100% 本地运行，无广告、无遥测追踪、无需云账号；全部配置安全保存在 `data/state.json`
* 提供带 SHA-256 校验与 VirusTotal 链接的绿色便携版：[GitHub Releases](https://github.com/gryuser/nodeflowpc/releases)

## 核心功能（Working Features）

### 端口插座与一键切换服务器

- 每个本地端口均为独立的 **mixed HTTP + SOCKS5** 代理插座，监听于 `127.0.0.1:<port>`（支持 UDP 及 TLS / HTTP / QUIC 流量嗅探）。
- 新建端口默认为空插座，可通过带搜索功能的悬浮下拉菜单一键绑定任意国家节点，也可随时切换回 `⭕ 空（未连接）` 释放端口监听并保留插座记录。
- 支持独立开关、拖拽排序（Drag & Drop）、右键菜单快捷复制 `127.0.0.1:PORT` / `http://` / `socks5://`，内置 40 组离线内嵌 SVG 国旗图标。

### 5 种界面语言（含 RTL）与 4 套主题

- 顶部栏与设置页均可一键切换：**English**、**Русский**、**简体中文**、**繁體中文**、**فارسی（波斯语）**，切换波斯语时自动启用 `dir="rtl"` 镜像排版，同时保持 IP、端口和日志清晰可读。
- 4 套精心调校的主题：**⚡ 霓虹**（赛博朋克霓虹）、**☀️ 浅色**（经典浅蓝白高对比）、**🌑 深色**（经典深邃蓝灰）、**🖥 跟随系统**（自动响应 Windows 深浅色切换）。

### 节点目录与订阅同步

- 完整支持 `vless://`（Reality、TLS、XTLS Vision、TCP / WS / gRPC / HTTPUpgrade）、`vmess://`、`trojan://` 与 `ss://`（SIP002 及旧版 Shadowsocks）。
- 支持导入单条链接、批量列表、纯文本链接及 Base64 订阅（包括 GitHub Gist Raw 链接与可选 `ports-map.json` 端口/排序映射表）。
- 后台自动同步更新订阅时，自动保留每个端口插座的绑定关系、排序与启用状态。

### 实时 `LIVE LOGS` 日志控制台

- 仿 Throne 风格的可停靠、可拖拽调节高度的底部实时日志面板，同时提供独立的全屏「内核日志」标签页。
- 安全的纯文本语法高亮（无 `v-html`），按端口路由（`[in-PORT -> out-PORT]`）、目标域名、端口和日志级别区分着色，内置 500 行环形缓冲区。
- 支持按端口与域名/IP 关键字过滤、暂停/继续、自动滚动、清空与一键复制可见日志。

### 系统托盘与后台告警

- 最小化至 Windows 系统托盘后台运行，托盘图标自带实时状态指示点（绿＝正常、黄＝异常、灰＝已停止），支持开机自启（`--minimized`）。
- 无需打开主窗口，直接在托盘嵌套子菜单中即可切换各端口节点、置空或启停单个端口。
- 真实 TCP 握手延迟（`ping_ms`）测量 + 经本地代理验证出口 IP 与国家；可选配后台健康检查与 Telegram 离线/恢复告警（连续失败 2 次触发防刷屏，直连受限时自动走可用本地代理端口发送）。

### 内置 GitHub Releases 自动更新

- 点击底部状态栏 **`NodeFlowPC · 更新`**（或在「设置」页）即可检查最新 Release，支持直连与本地代理回退。
- 安全纯文本展示更新日志，一键下载并通过防 Zip Slip 校验解压与独立 `robocopy` 替换程序文件，严格排除 `data/` 和 `runtime/`，完整保留您的 `data/state.json`。

## 安装与快速上手

### 预编译发布包（推荐）

**Windows 10/11 (x64):**
1. 前往 [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases) 下载 **`NodeFlowPC-win64.zip`**。
2. 将压缩包中的 `NodeFlowPC` 文件夹解压到任意目录（例如 `D:\Apps\NodeFlowPC`）。
3. 双击运行 **`NodeFlowPC.exe`**，无需安装与管理员权限。

**macOS (Apple Silicon M1–M4 与 Intel):**
1. 前往 [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases) 下载 **`NodeFlowPC-macos-arm64.dmg`**（Apple Silicon）或 **`NodeFlowPC-macos-x64.dmg`**（Intel）。
2. 打开 `.dmg` 并将 **NodeFlowPC.app** 拖入 **Applications（应用程序）**。
3. 首次运行未签名开源版本时，请在 **系统设置 → 隐私与安全性 → 仍要打开** 中允许运行（或执行 `xattr -dr com.apple.quarantine /Applications/NodeFlowPC.app`）。配置保存在 `~/Library/Application Support/NodeFlowPC/`。

### 从源码运行与构建

需要 Windows 10/11 x64 环境下的 **Python 3.12**。代理内核二进制文件未包含在 Git 仓库中。

```powershell
git clone https://github.com/gryuser/nodeflowpc.git
cd nodeflowpc

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

下载官方 Windows `amd64` 内核并放入 `bin\` 目录：
- `bin\xray.exe` — [XTLS/Xray-core Releases](https://github.com/XTLS/Xray-core/releases)
- `bin\sing-box.exe` — [SagerNet/sing-box Releases](https://github.com/SagerNet/sing-box/releases)（可选第二引擎）

运行单元测试与开发模式启动：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe main.py
```

使用 PyInstaller 打包独立便携版：

```powershell
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onedir --noconsole `
  --name NodeFlowPC --icon ui\nodeflow.ico `
  --add-data "ui;ui" --add-data "bin;bin" `
  --hidden-import pystray._win32 --collect-all webview --collect-all clr_loader main.py
```

## 后续规划（Upcoming Features）

- 支持导入 Clash / Mihomo YAML 订阅配置
- 每个端口的实时速率与会话流量统计
- 导出代理节点列表

## 致谢（Credits）

- [Xray-core](https://github.com/XTLS/Xray-core) — 高性能 VLESS / Reality / XTLS 代理内核
- [sing-box](https://github.com/SagerNet/sing-box) — 通用代理平台
- [Vue 3](https://vuejs.org/) — 离线打包的响应式前端框架
- [pywebview](https://pywebview.flowrl.com/) — 轻量级原生 Windows WebView2 容器
- [pystray](https://github.com/moses-palmer/pystray) & [Pillow](https://python-pillow.org/) — Windows 系统托盘与图标渲染

## 开源协议

本项目基于 [MIT License](LICENSE) 开源。

**Copyright © 2026 gryuser.**
