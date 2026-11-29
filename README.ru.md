<p align="center">
  <a href="README.md">English</a> · <strong>Русский</strong> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.zh-TW.md">繁體中文</a> · <a href="README.fa.md">فارسی</a>
</p>

<p align="center">
  <img src="ui/nodeflow.png" alt="Логотип NodeFlowPC" height="160">
</p>

<h1 align="center">NodeFlowPC</h1>

<p align="center">
  <strong>NodeFlowPC: прокси-клиент на Xray-core и sing-box, где всё крутится вокруг портов, а не вокруг списка регионов.</strong>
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
  <img src="docs/banner.jpg" alt="Баннер NodeFlowPC" width="760">
</p>

---

> [!IMPORTANT]
> **Главное отличие NodeFlowPC:** Обычные клиенты (Throne, v2rayN, NekoBox) строятся вокруг **профилей** — каждый раз, когда нужно поменять страну в конкретном профиле Chrome, Telegram или антидетекте, приходится менять ярлыки, флаги запуска или вручную править JSON-роутинг.
> **NodeFlowPC построен по принципу Port-First (во главе стоят порты-розетки).** Вы один раз прописываете постоянный локальный порт (`127.0.0.1:PORT`) в программе — и навсегда переключаете страну на этом порту за **1 клик**, больше никогда не трогая настройки браузеров!

## ⚡ Архитектура Port-First (Порты-розетки, а не профили)

- **Настроил один раз — меняй страну за 1 клик:** Закрепите Профиль Chrome №1 за `127.0.0.1:20846`, Профиль №2 за `127.0.0.1:10801`, Telegram / WebView2 за `127.0.0.1:10803` и переключайте на любом из них Швецию, США, Тайвань или **`⭕ Пусто`** в один клик.
- **Ноль конфликтов портов и тегов:** Несколько локальных розеток могут одновременно смотреть на **один и тот же VPN-сервер**, либо оставаться пустыми (`⭕ Пусто (не подключено)`) без прослушивания порта до момента, пока они не понадобятся.
- **Устойчивость к смене IP в подписке:** При ротации IP или ключей серверов в Gist все ваши розетки автоматически получают свежий IP, сохраняя свои номера портов, подписи, порядок и статусы.

### Интерфейс программы

<p align="center">
  <img src="docs/screenshot-ui.png" alt="NodeFlowPC UI" width="880">
</p>

---

* Python 3.12, Vue 3 и нативное окно Windows WebView2 (`pywebview`) с фоновой работой в системном трее (`pystray`)
* Двойное ядро — **Xray-core** (по умолчанию, полная совместимость с Reality / uTLS) и **sing-box** — с обязательной валидацией конфига перед перезапуском
* **5 языков интерфейса** (`English`, `Русский`, `简体中文`, `繁體中文`, `فارسی` с поддержкой RTL) и **4 темы оформления** (`⚡ Неон`, `☀️ Светлая`, `🌑 Тёмная`, `🖥 Системная`)
* 100% локальная работа без телеметрии, трекеров и облачных аккаунтов; все ваши настройки хранятся в `data/state.json`
* Портативные сборки с SHA-256 и проверкой VirusTotal в [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases)

## Возможности (Working Features)

### Порты-розетки и переключение серверов в 1 клик

- Каждый локальный порт работает как независимая **mixed HTTP + SOCKS5** розетка на `127.0.0.1:<port>` (с поддержкой UDP и sniffing TLS/HTTP/QUIC).
- Новые розетки можно создавать сразу «пустыми» и подключать нужную страну за 1 клик в выпадающем списке с поиском — или вернуть розетку в состояние `⭕ Пусто (не подключено)`, чтобы освободить порт, не удаляя его из таблицы.
- Тумблеры включения на каждый порт, сортировка перетаскиванием (Drag & Drop), быстрое копирование `127.0.0.1:PORT`, `http://` и `socks5://` из ПКМ-меню и 40 встроенных офлайн SVG-флагов стран.

### 5 языков (включая RTL) и 4 темы оформления

- Мгновенный переключатель языка в шапке и в настройках: **English**, **Русский**, **简体中文**, **繁體中文** и **فارسی (фарси)** с автоматическим переключением раскладки `dir="rtl"` (при сохранении корректного LTR-формата для IP, портов и логов).
- 4 темы с быстрым переключением кнопкой в шапке: **⚡ Неон** (кислотно-неоновый киберпанк), **☀️ Светлая** (чистая классическая светло-голубая), **🌑 Тёмная** (спокойная благородная чёрно-синяя) и **🖥 Системная** (автоматически следует за темой Windows).

### Каталог профилей и подписки

- Поддержка `vless://` (Reality, TLS, XTLS Vision, TCP/WS/gRPC/HTTPUpgrade), `vmess://`, `trojan://` и `ss://` (SIP002 и legacy Shadowsocks).
- Импорт одиночных ссылок, списков, plain-text и Base64 подписок (включая GitHub Gist raw URL и опциональный `ports-map.json` для закрепления портов и порядка).
- Фоновая автосинхронизация сохраняет привязки всех розеток, пользовательский порядок и статусы включения при ротации IP серверов.

### Живая консоль `LIVE LOGS`

- Встроенная нижняя консоль логов (в стиле Throne) с регулировкой высоты прямо под таблицами «Порты», «Профили» и «Подписки», плюс полноэкранная вкладка «Логи ядра».
- Безопасная подсветка синтаксиса (без `v-html`): свой цвет на каждый маршрут порта (`[in-PORT -> out-PORT]`), подсветка доменов, портов и уровней лога, кольцевой буфер на 500 строк.
- Фильтрация трафика по порту и подстроке домена/IP, пауза/возобновление потока, автоскролл, очистка и копирование видимых строк.

### Системный трей и фоновые уведомления

- Сворачивается в системный трей Windows с живым индикатором состояния на иконке (зелёный — все порты онлайн, жёлтый — есть сбой, серый — остановлен) и опциональным автозапуском Windows (`--minimized`).
- Переключение серверов на каждом порту, отключение розетки (`Пусто`) и тумблеры вкл/выкл прямо из вложенных подменю трея без открытия окна.
- Честный замер TCP-пинга (`ping_ms`) + проверка внешнего IP и страны через сам локальный прокси; опциональный фоновый Health-Check отправляет уведомления о падении/восстановлении в Telegram (антиспам после 2 провалов подряд, с автоматическим фолбеком через живой прокси-порт, если `api.telegram.org` недоступен напрямую).

### Встроенное автообновление (GitHub Releases)

- Нажмите **`NodeFlowPC · обновление`** в статус-баре (или проверьте во вкладке **«Настройки»**), чтобы проверить свежий релиз напрямую или через активный локальный прокси-порт.
- Показывает список изменений в безопасном plain-text формате и устанавливает обновление в 1 клик с защитой от Zip Slip и отложенным обновлением через `robocopy /XD data runtime` — файл `data/state.json` с вашими портами и подписками никогда не перезаписывается.

## Установка и быстрый старт

### Готовая сборка (рекомендуется)

**Windows 10/11 (x64):**
1. Скачайте **`NodeFlowPC-win64.zip`** со страницы [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases).
2. Распакуйте папку `NodeFlowPC` в любое удобное место (например `D:\Apps\NodeFlowPC`).
3. Запустите **`NodeFlowPC.exe`** — установка и права администратора не требуются.

**macOS (Apple Silicon M1–M4 и Intel):**
1. Скачайте **`NodeFlowPC-macos-arm64.dmg`** (Apple Silicon) или **`NodeFlowPC-macos-x64.dmg`** (Intel) со страницы [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases).
2. Откройте `.dmg` и перетащите **NodeFlowPC.app** в папку **Программы (Applications)**.
3. При первом запуске (неподписанная open-source сборка) разрешите запуск в **Системные настройки → Конфиденциальность и безопасность → Открыть всё равно** (или выполните `xattr -dr com.apple.quarantine /Applications/NodeFlowPC.app`). Настройки сохраняются в `~/Library/Application Support/NodeFlowPC/`.

### Запуск и сборка из исходников

Требуется **Python 3.12** (Windows 10/11 x64). Бинарники ядер (`bin/*.exe`) исключены из Git-репозитория.

```powershell
git clone https://github.com/gryuser/nodeflowpc.git
cd nodeflowpc

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Скачайте официальные бинарники для Windows `amd64` и положите их в папку `bin\`:
- `bin\xray.exe` — из [XTLS/Xray-core Releases](https://github.com/XTLS/Xray-core/releases)
- `bin\sing-box.exe` — из [SagerNet/sing-box Releases](https://github.com/SagerNet/sing-box/releases) (опциональный второй движок)

Запуск тестов и приложения в dev-режиме:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe main.py
```

Сборка портативного `NodeFlowPC.exe` через PyInstaller:

```powershell
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onedir --noconsole `
  --name NodeFlowPC --icon ui\nodeflow.ico `
  --add-data "ui;ui" --add-data "bin;bin" `
  --hidden-import pystray._win32 --collect-all webview --collect-all clr_loader main.py
```

## Планы развития (Upcoming Features)

- Импорт подписок в формате Clash / Mihomo YAML
- Счётчики живой скорости и объёма трафика по каждому порту
- Экспорт списка прокси-эндпоинтов

## Благодарности (Credits)

- [Xray-core](https://github.com/XTLS/Xray-core) — высокопроизводительное ядро VLESS / Reality / XTLS
- [sing-box](https://github.com/SagerNet/sing-box) — универсальная прокси-платформа
- [Vue 3](https://vuejs.org/) — реактивный фронтенд-фреймворк (вшит офлайн)
- [pywebview](https://pywebview.flowrl.com/) — лёгкий нативный контейнер Windows WebView2
- [pystray](https://github.com/moses-palmer/pystray) и [Pillow](https://python-pillow.org/) — системный трей Windows и генерация иконок

## Лицензия

Проект распространяется под лицензией [MIT](LICENSE).

**Copyright © 2026 gryuser.**
