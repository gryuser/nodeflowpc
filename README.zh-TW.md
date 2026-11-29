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
  <img src="docs/screenshot-ui.png" alt="NodeFlowPC UI" width="880">
</p>

---

* 以 Python 3.12、Vue 3 與原生 Windows WebView2（`pywebview`）打造，搭配系統匣背景常駐（`pystray`）
* 支援雙代理核心——**Xray-core**（預設，完整相容 Reality / uTLS）與 **sing-box**——並於套用前自動驗證組態
* **內建 5 種介面語言**（`English`、`Русский`、`简体中文`、`繁體中文`、`فارسی` 支援 RTL）與 **4 套介面主題**（`⚡ 霓虹`、`☀️ 淺色`、`🌑 深色`、`🖥 系統`）
* 100% 本機運作、無廣告、無追蹤遙測、無需雲端帳號；所有設定安全保存於 `data/state.json`
* 於 [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases) 提供附 SHA-256 與 VirusTotal 驗證連結的免安裝可攜版

## 主要功能（Working Features）

### 連接埠插座與一鍵切換伺服器

- 每個本機連接埠皆作為獨立的 **mixed HTTP + SOCKS5** 代理插座運行於 `127.0.0.1:<port>`（支援 UDP 與 TLS / HTTP / QUIC 流量探測）。
- 新增連接埠預設為空插座，透過附搜尋功能的浮動選單即可一鍵指定任意國家，也能隨時切換回 `⭕ 空（未連線）` 釋放連接埠並保留插座列。
- 支援個別開關、拖曳排序（Drag & Drop）、右鍵選單快速複製 `127.0.0.1:PORT` / `http://` / `socks5://` 位址，內建 40 組離線內嵌 SVG 國旗圖示。

### 5 種介面語言（含 RTL）與 4 套主題

- 頂部列與設定頁皆可即時切換：**English**、**Русский**、**简体中文**、**繁體中文**、**فارسی（波斯語）**，切換波斯語時自動套用 `dir="rtl"` 鏡像版面，同時保持 IP、連接埠與日誌清晰易讀。
- 4 套精心設計的主題並支援一鍵循環切換：**⚡ 霓虹**（賽博霓虹）、**☀️ 淺色**（經典淺藍白高對比）、**🌑 深色**（經典沉穩深藍灰）、**🖥 系統**（自動跟隨 Windows 深淺色模式）。

### 節點目錄與訂閱管理

- 完整支援 `vless://`（Reality、TLS、XTLS Vision、TCP / WS / gRPC / HTTPUpgrade）、`vmess://`、`trojan://` 與 `ss://`（SIP002 及舊版 Shadowsocks）。
- 可匯入單筆連結、多行清單、純文字網址或 Base64 訂閱來源（支援 GitHub Gist Raw 網址與選用的 `ports-map.json` 連接埠／排序對應表）。
- 背景自動同步更新訂閱時，自動保留既有連接埠綁定、自訂順序與啟用狀態。

### 即時 `LIVE LOGS` 監控主控台

- 仿 Throne 風格的可停靠、可調整高度底部即時日誌面板，另提供全畫面日誌分頁。
- 安全的純文字語法高亮（不使用 `v-html`），依不同連接埠路由（`[in-PORT -> out-PORT]`）、目標網域、連接埠與等級套用色彩，內建 500 行環形緩衝區。
- 支援依連接埠或網域／IP 關鍵字過濾、暫停／恢復、自動捲動、一鍵清除與複製目前可見日誌。

### 系統匣操作與背景告警

- 可縮小至 Windows 系統匣常駐，圖示附即時狀態燈號（綠＝正常、黃＝異常、灰＝已停止），並支援 Windows 開機自動啟動（`--minimized`）。
- 無需開啟主視窗，直接從系統匣子選單即可切換各連接埠節點、設為空插座或啟閉連接埠。
- 提供真實的 TCP 握手延遲（`ping_ms`）量測與代理出口 IP／國家驗證；可選配背景健康檢查與 Telegram 斷線／恢復通知（連續失敗 2 次才觸發防洗版，直連受阻時自動改走可用本機代理連接埠）。

### 內建 GitHub Releases 自動更新

- 點擊底部狀態列的 **`NodeFlowPC · 更新`**（或至「設定」分頁）即可檢查最新版本，直連受限時會自動切換至使用中的本機代理連接埠。
- 以安全純文字呈現版本更新紀錄，一鍵下載並透過防 Zip Slip 驗證解壓縮與獨立 `robocopy` 更新程序覆蓋主程式（嚴格排除 `data/` 與 `runtime/`，確保 `data/state.json` 完整無損）。

## 安裝與快速上手

### 預編譯發佈版（建議）

**Windows 10/11 (x64):**
1. 前往 [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases) 下載 **`NodeFlowPC-win64.zip`**。
2. 將壓縮檔內的 `NodeFlowPC` 資料夾解壓縮至任意目錄（例如 `D:\Apps\NodeFlowPC`）。
3. 執行 **`NodeFlowPC.exe`** 即可使用，無需安裝程序或系統管理員權限。

**macOS (Apple Silicon M1–M4 與 Intel):**
1. 前往 [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases) 下載 **`NodeFlowPC-macos-arm64.dmg`**（Apple Silicon）或 **`NodeFlowPC-macos-x64.dmg`**（Intel）。
2. 開啟 `.dmg` 並將 **NodeFlowPC.app** 拖入 **Applications（應用程式）**。
3. 首次啟動未簽章的開源版本時，請至 **系統設定 → 隱私權與安全性 → 強制打開** 允許執行（或執行 `xattr -dr com.apple.quarantine /Applications/NodeFlowPC.app`）。設定儲存在 `~/Library/Application Support/NodeFlowPC/`。

### 從原始碼執行與建置

需於 Windows 10/11 x64 安裝 **Python 3.12**。代理核心執行檔並未納入 Git 版本控制。

```powershell
git clone https://github.com/gryuser/nodeflowpc.git
cd nodeflowpc

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

請從官方下載 Windows `amd64` 核心執行檔並放進 `bin\` 目錄：
- `bin\xray.exe` — [XTLS/Xray-core Releases](https://github.com/XTLS/Xray-core/releases)
- `bin\sing-box.exe` — [SagerNet/sing-box Releases](https://github.com/SagerNet/sing-box/releases)（選用次要核心）

執行單元測試與開發模式啟動：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe main.py
```

使用 PyInstaller 打包獨立 Windows 可攜版：

```powershell
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onedir --noconsole `
  --name NodeFlowPC --icon ui\nodeflow.ico `
  --add-data "ui;ui" --add-data "bin;bin" `
  --hidden-import pystray._win32 --collect-all webview --collect-all clr_loader main.py
```

## 未來規劃（Upcoming Features）

- 支援匯入 Clash / Mihomo YAML 訂閱設定
- 顯示各連接埠即時流量速率與連線流量統計
- 匯出代理節點清單

## 致謝（Credits）

- [Xray-core](https://github.com/XTLS/Xray-core) — 高效能 VLESS / Reality / XTLS 代理核心
- [sing-box](https://github.com/SagerNet/sing-box) — 通用代理平台
- [Vue 3](https://vuejs.org/) — 離線封裝的響應式前端框架
- [pywebview](https://pywebview.flowrl.com/) — 輕量級原生 Windows WebView2 視窗容器
- [pystray](https://github.com/moses-palmer/pystray) 與 [Pillow](https://python-pillow.org/) — Windows 系統匣與圖示繪製

## 授權條款

本專案採用 [MIT License](LICENSE) 授權釋出。

**Copyright © 2026 gryuser.**
