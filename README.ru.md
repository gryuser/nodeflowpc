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
  <a href="docs/screenshot-ui-dark.png">
    <img src="docs/screenshot-ui-dark.png" alt="NodeFlowPC UI (Тёмная тема)" width="49%">
  </a>
  <a href="docs/screenshot-ui-light.png">
    <img src="docs/screenshot-ui-light.png" alt="NodeFlowPC UI (Светлая тема)" width="49%">
  </a>
</p>

---

* Python 3.12 и нативный десктопный интерфейс **Qt 6 (`PySide6-Essentials`)** с фоновой работой в системном трее (без тяжёлого WebView / браузерного движка)
* Двойное ядро — **Xray-core** (по умолчанию, полная совместимость с Reality / uTLS) и **sing-box** — с валидацией конфига перед запуском
* **Один `.exe` файл на Windows (`--onefile`)**: можно положить в любую папку или на Рабочий стол — рядом не создаётся никаких лишних папок (настройки хранятся в `%LOCALAPPDATA%\NodeFlowPC`; при желании portable-режима достаточно положить рядом `data/` или `portable.flag`)
* **5 языков интерфейса** (`English`, `Русский`, `简体中文`, `繁體中文`, `فارسی`) и **2 строгие темы оформления** (`☀️ Светлая`, `🌑 Тёмная`)
* 100% локальная работа без телеметрии, трекеров и облачных аккаунтов; все ваши настройки хранятся в `state.json`
* Готовые сборки с SHA-256 и проверкой VirusTotal в [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases)

> [!NOTE]
> **Beta-версия (Neon WebView):** прежняя неоновая версия на `pywebview` + Vue 3 (`main.py`, 4 темы оформления) теперь выпускается как **Beta Pre-release** (`beta-*`).

## Возможности (Working Features)

### Порты-розетки и переключение серверов в 1 клик

- Каждый локальный порт работает как независимая **mixed HTTP + SOCKS5** розетка на `127.0.0.1:<port>` (или `0.0.0.0:<port>` с опциональной авторизацией для LAN и защитой от SSRF).
- Выбор сервера прямо из **выпадающего списка в строке таблицы «Порты»** (или из меню трея), либо отключение розетки (`— Пусто —`) с сохранением номера порта и подписи.
- Множественное выделение портов, серверов и подписок через `Shift`, `Ctrl` / `Cmd`, `Ctrl+A` / `Cmd+A` и удаление по клавише `Delete` / `Backspace` или через контекстное меню ПКМ.

### Минималистичный интерфейс, 5 языков и 2 темы

- 4 лаконичные вкладки в одном окне: **Порты**, **Серверы**, **Подписки** и **Настройки** — плюс встроенная нижняя консоль **Логи ядра**.
- Мгновенный переключатель языка **`En / 中文 ▾`** в шапке (**English**, **Русский**, **简体中文**, **繁體中文**, **فارسی**) и монохромный переключатель темы (солнце / луна) для **Светлой** и **Тёмной** тем.

### Каталог серверов и подписки

- Поддержка `vless://` (Reality, TLS, XTLS Vision, TCP/WS/gRPC/xhttp), `vmess://`, `trojan://`, `ss://` (SIP002 и legacy) и прокси-ссылок `socks5://` / `http://`.
- Кнопка **+ Добавить подписку** открывает удобную форму для вставки URL подписок, GitHub Gist и списков прокси-ссылок с опциональным названием.
- Фоновая автосинхронизация сохраняет привязки всех розеток, пользовательский порядок и статусы включения при ротации IP серверов.

### Живая консоль логов ядра

- Регулируемая по высоте нижняя консоль с кнопками «Пауза», «Копировать» и «Очистить» (кольцевой буфер на 500 строк).

### Системный трей и встроенное автообновление

- Сворачивается в системный трей с живым индикатором состояния и подменю переключения серверов на каждом порту.
- Компактное окно **Обновление NodeFlowPC** с кнопками «Проверить снова», «Скачать обновление», «GitHub» и сворачиваемой кнопкой **Credits** (список изменений).

## Установка и быстрый старт

### Готовая сборка (рекомендуется)

**Windows 10/11 (x64):**
1. Скачайте **`NodeFlowPC-v1.0.0-win64.exe`** (один самостоятельный файл) со страницы [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases).
2. Положите его куда угодно (Рабочий стол, Загрузки, флешка) и запустите — установка и лишние папки рядом не нужны.

**macOS (Apple Silicon M1–M4 и Intel):**
1. Скачайте **`NodeFlowPC-v1.0.0-macos-arm64.dmg`** (Apple Silicon) или **`NodeFlowPC-v1.0.0-macos-x64.dmg`** (Intel) со страницы [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases).
2. Откройте `.dmg` и перетащите **NodeFlowPC.app** в папку **Программы (Applications)**.
3. При первом запуске (неподписанная open-source сборка) разрешите запуск в **Системные настройки → Конфиденциальность и безопасность → Открыть всё равно** (или выполните `xattr -dr com.apple.quarantine /Applications/NodeFlowPC.app`). Настройки сохраняются в `~/Library/Application Support/NodeFlowPC/`.

### Запуск и сборка из исходников

Требуется **Python 3.12**. Бинарники ядер (`bin/*.exe`) исключены из Git-репозитория.

```powershell
git clone https://github.com/gryuser/nodeflowpc.git
cd nodeflowpc

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install certifi PySide6-Essentials pyinstaller
```

Скачайте официальные бинарники для Windows `amd64` и положите их в папку `bin\`:
- `bin\xray.exe` — из [XTLS/Xray-core Releases](https://github.com/XTLS/Xray-core/releases)
- `bin\sing-box.exe` — из [SagerNet/sing-box Releases](https://github.com/SagerNet/sing-box/releases) (опциональный второй движок)

Запуск тестов и приложения в dev-режиме:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe lite_main.py
```

Сборка одного `.exe` файла `NodeFlowPC.exe` через PyInstaller:

```powershell
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onefile --noconsole `
  --name NodeFlowPC --icon ui\nodeflow.ico `
  --add-data "ui\nodeflow.ico;ui" --add-data "ui\nodeflow.png;ui" --add-data "bin;bin" `
  --collect-data certifi lite_main.py
```

*(Для запуска Neon WebView Beta-версии из исходников установите `requirements.txt` и запустите `python main.py`.)*

## Планы развития (Upcoming Features)

- Импорт подписок в формате Clash / Mihomo YAML
- Счётчики живой скорости и объёма трафика по каждому порту
- Экспорт списка прокси-эндпоинтов

## Благодарности (Credits)

- [Xray-core](https://github.com/XTLS/Xray-core) — высокопроизводительное ядро VLESS / Reality / XTLS
- [sing-box](https://github.com/SagerNet/sing-box) — универсальная прокси-платформа
- [Qt 6 / PySide6](https://doc.qt.io/qtforpython-6/) — нативный кроссплатформенный десктоп-интерфейс
- [Vue 3](https://vuejs.org/) и [pywebview](https://pywebview.flowrl.com/) — неоновая Beta-версия (WebView)

## Лицензия

Проект распространяется под лицензией [MIT](LICENSE).

**Copyright © 2026 gryuser.**
