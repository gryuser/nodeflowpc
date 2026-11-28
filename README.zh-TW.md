<p align="center">
  <a href="README.md">English</a> · <a href="README.ru.md">Русский</a> · <strong>繁體中文</strong>
</p>

<p align="center">
  <img src="ui/nodeflow.png" alt="NodeFlowPC 圖示" height="160">
</p>

<h1 align="center">NodeFlowPC</h1>

<p align="center">
  <strong>專為 Windows 設計的多連接埠代理用戶端</strong>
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
  <img src="docs/banner.jpg" alt="NodeFlowPC 橫幅" width="760">
</p>

---

* 以 Python 3.12、Vue 3 與原生 Windows WebView2（`pywebview`）打造，搭配系統匣背景常駐（`pystray`）
* **連接埠插座（Port Sockets）架構**：在瀏覽器或應用程式中設定一次固定本機連接埠（`127.0.0.1:PORT`），之後即可一鍵切換出口國家，無需反覆修改捷徑或設定檔
* 支援雙代理核心——**Xray-core**（預設，完整相容 Reality / uTLS）與 **sing-box**——並於套用前自動進行組態驗證
* 100% 本機運作、無廣告、無追蹤遙測、無需雲端帳號；所有設定與節點皆安全保存於本機 `data/state.json`
* 內建「賽博霓虹」預設主題與「沉穩深色」主題切換，並於 [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases) 提供免安裝可攜版

## 主要功能（Working Features）

### 連接埠插座與一鍵切換伺服器

- 每個本機連接埠皆作為獨立的 **mixed HTTP + SOCKS5** 代理插座運行於 `127.0.0.1:<port>`（支援 UDP 與 TLS / HTTP / QUIC 流量探測）。
- 透過附搜尋功能的霓虹浮動選單，一鍵為任意連接埠指定節點；多個本機連接埠可同時指向同一個上游伺服器，不會產生標籤或連接埠衝突。
- 支援個別連接埠開關、拖曳排序（Drag & Drop）、右鍵選單快速複製 `127.0.0.1:PORT` / `http://` / `socks5://` 位址，並內建 40 組離線內嵌 SVG 國旗圖示。

### 節點目錄與訂閱管理

- 完整支援 `vless://`（Reality、TLS、XTLS Vision、TCP / WS / gRPC / HTTPUpgrade）、`vmess://`、`trojan://` 與 `ss://`（SIP002 及舊版 Shadowsocks）。
- 可匯入單筆連結、多行清單、純文字網址或 Base64 訂閱來源（支援 GitHub Gist Raw 網址與選用的 `ports-map.json` 連接埠／排序對應表）。
- 背景自動同步更新訂閱時，即使伺服器 IP 或金鑰輪替，仍會自動保留既有連接埠綁定、自訂順序與啟用狀態。

### 即時 `LIVE LOGS` 監控主控台

- 仿 Throne 風格的可停靠、可調整高度底部即時日誌面板，直接顯示於連接埠、節點與訂閱分頁下方，另提供全畫面日誌分頁。
- 安全的純文字語法高亮（不使用 `v-html`），依不同連接埠路由（`[in-PORT -> out-PORT]`）、目標網域、連接埠與等級套用對應霓虹色彩，內建 500 行環形緩衝區。
- 支援依連接埠或網域／IP 關鍵字過濾、暫停／恢復捲動、自動捲動、一鍵清除與複製目前可見日誌。

### 系統匣操作與背景告警

- 可縮小至 Windows 系統匣常駐，圖示右下角附即時狀態燈號（綠燈＝正常、黃燈＝異常、灰燈＝已停止），並支援 Windows 開機自動啟動（`--minimized`）。
- 無需開啟主視窗，直接從系統匣子選單即可切換各連接埠使用的節點或啟閉連接埠。
- 提供真實的 TCP 握手延遲（`ping_ms`）量測，並透過代理驗證實際出口 IP 與國家；可選配背景健康檢查與 Telegram 斷線／恢復通知（連續失敗 2 次才觸發防洗版，且當直連 `api.telegram.org` 受阻時自動改走可用本機代理連接埠）。

### 內建 GitHub Releases 自動更新

- 點擊底部狀態列的 **`NodeFlowPC 1.0.0 · обновление`**（或至「設定」分頁）即可檢查最新版本，直連受限時會自動切換至使用中的本機代理連接埠。
- 以安全純文字呈現版本更新紀錄，一鍵下載並透過防 Zip Slip 驗證解壓縮與獨立 `robocopy` 更新程序覆蓋主程式（嚴格排除 `data/` 與 `runtime/`，確保 `data/state.json` 完整無損）。

## 安裝與快速上手

### 免安裝可攜版（建議）

1. 前往 [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases) 下載 **`NodeFlowPC-v1.0.0-win64.zip`**。
2. 將壓縮檔內的 `NodeFlowPC` 資料夾解壓縮至任意目錄（例如 `D:\Apps\NodeFlowPC`）。
3. 執行 **`NodeFlowPC.exe`** 即可使用，無需安裝程序或系統管理員權限。

### 從原始碼執行與建置

需於 Windows 10/11 x64 安裝 **Python 3.12**。為維持儲存庫精簡，代理核心執行檔並未納入 Git 版本控制。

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
.\.venv\Scripts\pyinstaller.exe --noconfirm --clean --onedir --noconsole `
  --name NodeFlowPC --icon ui\nodeflow.ico `
  --add-data "ui;ui" --add-data "bin;bin" `
  --hidden-import pystray._win32 --collect-all webview --collect-all clr_loader main.py
```

## 未來規劃（Upcoming Features）

- **macOS（MacBook）版本 — 即將推出**（原生支援 Apple Silicon M1–M4 與 Intel 的 `.dmg` 安裝檔與選單列控制）
- 支援匯入 Clash / Mihomo YAML 訂閱設定
- 顯示各連接埠即時流量速率與連線流量統計
- 透過 GitHub Actions 自動建置並發布可攜版 `.zip`
- 於應用程式設定內直接切換介面語言（English / Русский / 繁體中文）

## 致謝（Credits）

- [Xray-core](https://github.com/XTLS/Xray-core) — 高效能 VLESS / Reality / XTLS 代理核心
- [sing-box](https://github.com/SagerNet/sing-box) — 通用代理平台
- [Vue 3](https://vuejs.org/) — 離線封裝的響應式前端框架
- [pywebview](https://pywebview.flowrl.com/) — 輕量級原生 Windows WebView2 視窗容器
- [pystray](https://github.com/moses-palmer/pystray) 與 [Pillow](https://python-pillow.org/) — Windows 系統匣與圖示繪製

## 授權條款

本專案採用 [MIT License](LICENSE) 授權釋出。

**Copyright © 2026 gryuser.**
