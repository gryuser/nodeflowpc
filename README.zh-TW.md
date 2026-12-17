<p align="center">
  <a href="README.md">English</a> · <a href="README.ru.md">Русский</a> · <a href="README.zh-CN.md">简体中文</a> · <strong>繁體中文</strong> · <a href="README.fa.md">فارسی</a>
</p>

<p align="center">
  <img src="ui/nodeflow.png" alt="NodeFlowPC 圖示" height="160">
</p>

<h1 align="center">NodeFlowPC</h1>

<p align="center">
  <strong>NodeFlowPC：基於 Xray-core 與 sing-box 的代理/VPN 客戶端——一切圍繞本地埠口展開，而非地區節點列表。</strong>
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
  <img src="docs/banner.jpg" alt="NodeFlowPC 橫幅" width="760">
</p>

---

> [!IMPORTANT]
> **NodeFlowPC 的核心差異：** 大多數代理用戶端（Throne、v2rayN、NekoBox）以**節點設定檔為中心**——每當要在不同 Chrome 設定檔、Telegram 或指紋瀏覽器中切換出口國家時，都得修改啟動參數、捷徑或手動編輯路由 JSON。
> **NodeFlowPC 採用「連接埠優先（Port-First）」架構。** 只需在各個瀏覽器與應用程式中設定一次固定本機連接埠（插座 `127.0.0.1:PORT`），之後即可在介面中 **一鍵切換** 任何插座的出口國家或清空，無需再更動任何程式捷徑！

## ⚡ 連接埠優先架構（Port-First，而非節點優先）

- **設定一次，永久一鍵換國：** 將 Chrome 設定檔 A 指向 `127.0.0.1:20846`、設定檔 B 指向 `127.0.0.1:10801`、Telegram / WebView2 指向 `127.0.0.1:10803`，隨時一鍵在瑞典、美國、台灣或 **`⭕ 空（未連線）`** 之間切換。
- **零連接埠與標籤衝突：** 多個本機連接埠插座可**同時指向同一個上游 VPN 伺服器**，也可保持空插座（`空`）待需要時再接入。
- **自動承接訂閱 IP 輪替：** 當 Gist 或訂閱來源的伺服器 IP／金鑰輪替時，所有連接埠插座的埠號、名稱、排序與啟用狀態皆會完整保留。

### 介面預覽

<p align="center">
  <a href="docs/screenshot-ui-dark.png">
    <img src="docs/screenshot-ui-dark.png" alt="NodeFlowPC UI (Dark)" width="49%">
  </a>
  <a href="docs/screenshot-ui-light.png">
    <img src="docs/screenshot-ui-light.png" alt="NodeFlowPC UI (Light)" width="49%">
  </a>
</p>

---

* 以 Python 3.12 與原生 **Qt 6（`PySide6-Essentials`）** 桌面介面打造，支援系統匣背景常駐（無需 WebView / 瀏覽器引擎）
* 支援雙代理核心——**Xray-core**（預設，完整相容 Reality / uTLS）與 **sing-box**——並於套用前自動驗證組態
* **Windows 單一檔案 `.exe`（`--onefile`）**：放哪都能直接執行，不會在旁產生多餘資料夾（設定儲存在 `%LOCALAPPDATA%\NodeFlowPC`；如需可攜模式只需在同目錄放置 `data/` 或 `portable.flag`）
* **內建 5 種介面語言**（`English`、`Русский`、`简体中文`、`繁體中文`、`فارسی`）與 **2 套簡潔桌面主題**（`☀️ 淺色`、`🌑 深色`）
* 100% 本機運作、無廣告、無追蹤遙測、無需雲端帳號；所有設定安全保存於 `state.json`
* 於 [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases) 提供附 SHA-256 與 VirusTotal 驗證連結的發佈檔

> [!NOTE]
> **Beta 版（Neon WebView）：** 原先基於 `pywebview` + Vue 3 的霓虹介面版（`main.py`，4 套主題）現改為 **Beta Pre-release**（`beta-*`）維護。

## 主要功能（Working Features）

### 連接埠插座與一鍵切換伺服器

- 每個本機連接埠皆作為獨立的 **mixed HTTP + SOCKS5** 代理插座運行於 `127.0.0.1:<port>`（或 `0.0.0.0:<port>`，支援選用 LAN 驗證與防 SSRF）。
- 直接在**「連接埠」表格列內下拉選單**（或系統匣選單）一鍵切換節點，也可設為 `— 空 —` 釋放連接埠並保留插座紀錄。
- 支援使用 `Shift`、`Ctrl` / `Cmd`、`Ctrl+A` / `Cmd+A` 多選連接埠、伺服器或訂閱，並按 `Delete` / `Backspace` 或右鍵選單批次刪除。

### 簡潔卡片介面、5 種語言與 2 套主題

- 主視窗聚焦 4 個分頁：**連接埠**、**伺服器**、**訂閱**、**設定**，底部附帶可調整高度的**核心日誌**面板。
- 頂部列提供 **`En / 中文 ▾`** 語言切換與單色太陽/月亮主題切換按鈕（**淺色** / **深色**）。

### 節點目錄與訂閱管理

- 完整支援 `vless://`（Reality、TLS、XTLS Vision、TCP / WS / gRPC / xhttp）、`vmess://`、`trojan://`、`ss://`（SIP002 及舊版）以及 `socks5://` / `http://` 代理連結。
- 點擊 **+ 新增訂閱** 開啟匯入視窗，支援貼上訂閱網址、GitHub Gist 與多行代理連結並可自訂名稱。
- 背景自動同步更新訂閱時，自動保留既有連接埠綁定、自訂順序與啟用狀態。

### 即時核心日誌與系統匣

- 底部即時日誌面板支援暫停、複製與清除（500 行環形緩衝區）。
- 可縮小至系統匣常駐並即時切換各連接埠節點；內建精簡的 GitHub Releases 更新視窗（含可折疊 **Credits**）。

## 安裝與快速上手

### 預編譯發佈版（建議）

**Windows 10/11 (x64):**
1. 前往 [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases) 下載單一檔案 **`NodeFlowPC-v1.0.0-win64.exe`**。
2. 放在桌面、下載資料夾或隨身碟即可直接執行，無需安裝，也不會建立多餘資料夾。

**macOS (Apple Silicon M1–M4 與 Intel):**
1. 前往 [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases) 下載 **`NodeFlowPC-v1.0.0-macos-arm64.dmg`**（Apple Silicon）或 **`NodeFlowPC-v1.0.0-macos-x64.dmg`**（Intel）。
2. 開啟 `.dmg` 並將 **NodeFlowPC.app** 拖入 **Applications（應用程式）**。
3. 首次啟動未簽章的開源版本時，請至 **系統設定 → 隱私權與安全性 → 強制打開** 允許執行（或執行 `xattr -dr com.apple.quarantine /Applications/NodeFlowPC.app`）。設定儲存在 `~/Library/Application Support/NodeFlowPC/`。

### 從原始碼執行與建置

需安裝 **Python 3.12**。代理核心執行檔並未納入 Git 版本控制。

```powershell
git clone https://github.com/gryuser/nodeflowpc.git
cd nodeflowpc

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install certifi PySide6-Essentials pyinstaller
```

請從官方下載 Windows `amd64` 核心執行檔並放進 `bin\` 目錄：
- `bin\xray.exe` — [XTLS/Xray-core Releases](https://github.com/XTLS/Xray-core/releases)
- `bin\sing-box.exe` — [SagerNet/sing-box Releases](https://github.com/SagerNet/sing-box/releases)（選用次要核心）

執行單元測試與開發模式啟動：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe lite_main.py
```

使用 PyInstaller 打包單一檔案 `NodeFlowPC.exe`：

```powershell
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onefile --noconsole `
  --name NodeFlowPC --icon ui\nodeflow.ico `
  --add-data "ui\nodeflow.ico;ui" --add-data "ui\nodeflow.png;ui" --add-data "bin;bin" `
  --collect-data certifi lite_main.py
```

*（如需執行 Neon WebView Beta 版：安裝 `requirements.txt` 並執行 `python main.py`。）*

## 未來規劃（Upcoming Features）

- 支援匯入 Clash / Mihomo YAML 訂閱設定
- 顯示各連接埠即時流量速率與連線流量統計
- 匯出代理節點清單

## 致謝（Credits）

- [Xray-core](https://github.com/XTLS/Xray-core) — 高效能 VLESS / Reality / XTLS 代理核心
- [sing-box](https://github.com/SagerNet/sing-box) — 通用代理平台
- [Qt 6 / PySide6](https://doc.qt.io/qtforpython-6/) — 原生跨平台桌面介面
- [Vue 3](https://vuejs.org/) & [pywebview](https://pywebview.flowrl.com/) — Neon WebView Beta 版

## 授權條款

本專案採用 [MIT License](LICENSE) 授權釋出。

**Copyright © 2026 gryuser.**
