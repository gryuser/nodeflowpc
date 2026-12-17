<p align="center">
  <a href="README.md">English</a> · <a href="README.ru.md">Русский</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.zh-TW.md">繁體中文</a> · <strong>فارسی</strong>
</p>

<p align="center">
  <img src="ui/nodeflow.png" alt="لوگوی NodeFlowPC" height="160">
</p>

<h1 align="center">NodeFlowPC</h1>

<p align="center">
  <strong>NodeFlowPC: کلاینت پروکسی و VPN مبتنی بر Xray-core و sing-box که همه‌چیز حول پورت‌های محلی می‌چرخد، نه لیست مناطق و سرورها.</strong>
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
  <img src="docs/banner.jpg" alt="بنر NodeFlowPC" width="760">
</p>

---

<div dir="rtl">

> [!IMPORTANT]
> **تفاوت اصلی NodeFlowPC:** بیشتر کلاینت‌های پراکسی (مانند Throne، v2rayN و NekoBox) **پروفایل‌محور** هستند — هر زمان که بخواهید کشور خروجی را برای یک پروفایل کروم، تلگرام یا مرورگر آنتی‌دیتکت عوض کنید، باید دوباره میانبرها، فلگ‌ها یا فایل‌های JSON مسیریابی را دستکاری کنید.
> **NodeFlowPC با معماری پورت‌محور (Port-First) ساخته شده است.** شما تنها یک‌بار پورت محلی ثابت (`127.0.0.1:PORT`) را در مرورگر یا برنامه تنظیم می‌کنید و پس از آن با **یک کلیک** کشور خروجی هر پورت را عوض می‌کنید — بدون آن‌که هرگز نیازی به ویرایش تنظیمات مرورگر داشته باشید!

## ⚡ معماری پورت‌محور (Port-First Architecture)

- **یک‌بار تنظیم کنید، برای همیشه با ۱ کلیک کشور عوض کنید:** پروفایل اول کروم را به `127.0.0.1:20846`، پروفایل دوم را به `127.0.0.1:10801` و تلگرام را به `127.0.0.1:10803` وصل کنید و هرکدام را با یک کلیک بین سوئد، آمریکا، تایوان یا حالت **`⭕ خالی (متصل نیست)`** جابه‌جا کنید.
- **بدون تداخل پورت یا تگ:** چندین پورت محلی می‌توانند **به‌طور همزمان از یک سرور VPN مشترک** استفاده کنند، یا تا زمان نیاز در حالت خالی (`⭕ خالی`) باقی بمانند.
- **مقاوم در برابر تغییر IP اشتراک:** هنگام تغییر IP یا کلید سرورها در لینک اشتراک (یا GitHub Gist)، تمام پورت‌ها شماره پورت، برچسب، ترتیب و وضعیت خود را به‌طور خودکار حفظ می‌کنند.

### پیش‌نمایش رابط کاربری

<p align="center">
  <a href="docs/screenshot-ui-dark.png">
    <img src="docs/screenshot-ui-dark.png" alt="NodeFlowPC UI (Dark)" width="49%">
  </a>
  <a href="docs/screenshot-ui-light.png">
    <img src="docs/screenshot-ui-light.png" alt="NodeFlowPC UI (Light)" width="49%">
  </a>
</p>

---

* ساخته‌شده با Python 3.12 و رابط کاربری بومی دسکتاپ **Qt 6 (`PySide6-Essentials`)** همراه با اجرای پس‌زمینه در سینی سیستم (بدون نیاز به WebView یا موتور مرورگر)
* پشتیبانی همزمان از دو هسته قدرتمند **Xray-core** (پیش‌فرض، سازگاری کامل با Reality و uTLS) و **sing-box** همراه با اعتبارسنجی خودکار پیکربندی پیش از اجرا
* **فایل تکی `.exe` در ویندوز (`--onefile`)**: در هر پوشه‌ای قرار دهید — هیچ پوشه اضافی کنار فایل ساخته نمی‌شود (تنظیمات در `%LOCALAPPDATA%\NodeFlowPC` ذخیره می‌شوند؛ حالت قابل‌حمل اختیاری با قرار دادن `data/` یا `portable.flag` در کنار فایل)
* **۵ زبان داخلی** (`English`، `Русский`، `简体中文`، `繁體中文` و `فارسی`) و **۲ پوسته تمیز** (`☀️ روشن`، `🌑 تیره`)
* ۱۰۰٪ محلی، بدون تبلیغات، بدون ردیابی (Telemetry) و بدون حساب ابری؛ تمام تنظیمات در `state.json` ذخیره می‌شود
* نسخه‌های قابل‌حمل همراه با هش SHA-256 و لینک بررسی VirusTotal در [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases)

> [!NOTE]
> **نسخه بتا (Neon WebView):** نسخه قبلی مبتنی بر `pywebview` و Vue 3 با پوسته نئون (`main.py`، ۴ پوسته) اکنون به‌عنوان **Beta Pre-release** (`beta-*`) نگهداری می‌شود.

## امکانات آماده (Working Features)

### پورت‌های محلی و تعویض سرور با ۱ کلیک

- هر پورت محلی به‌عنوان یک سوکت مستقل **mixed HTTP + SOCKS5** روی `127.0.0.1:<port>` (یا `0.0.0.0:<port>` با احراز هویت اختیاری LAN و محافظت ضد SSRF) اجرا می‌شود.
- انتخاب سرور مستقیماً از **منوی کشویی داخل ردیف جدول پورت‌ها** (یا از سینی سیستم)، و امکان خالی کردن پورت (`— خالی —`) با حفظ شماره پورت و برچسب.
- انتخاب چندگانه پورت‌ها، سرورها و اشتراک‌ها با `Shift`، `Ctrl` / `Cmd` یا `Ctrl+A` / `Cmd+A` و حذف با کلید `Delete` / `Backspace` یا منوی کلیک راست.

### رابط کاربری تمیز، ۵ زبان و ۲ پوسته

- ۴ تب اصلی در یک پنجره یکپارچه: **پورت‌ها**، **سرورها**، **اشتراک‌ها** و **تنظیمات** همراه با پنل زنده **لاگ‌های هسته** در پایین.
- دکمه تغییر زبان **`En / 中文 ▾`** و دکمه تک‌رنگ خورشید/ماه برای جابه‌جایی بین پوسته‌های **روشن** و **تیره**.

### پروفایل‌ها و اشتراک‌ها (Subscriptions)

- پشتیبانی کامل از `vless://` (Reality، TLS، XTLS Vision، TCP / WS / gRPC / xhttp)، `vmess://`، `trojan://`، `ss://` (SIP002 و قدیمی) و لینک‌های `socks5://` / `http://`.
- دکمه **+ افزودن اشتراک** فرم کاملی را برای وارد کردن آدرس اشتراک، GitHub Gist و لینک‌های پراکسی چندخطی همراه با نام اختیاری باز می‌کند.

## نصب و شروع سریع

### نسخه‌های آماده (پیشنهادی)

**Windows 10/11 (x64):**
1. فایل تکی **`NodeFlowPC-v1.0.0-win64.exe`** را از [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases) دانلود کنید.
2. در هر جایی قرار دهید و اجرا کنید — بدون نیاز به نصب و بدون ایجاد پوشه اضافه.

**macOS (Apple Silicon M1–M4 و Intel):**
1. فایل **`NodeFlowPC-v1.0.0-macos-arm64.dmg`** (برای Apple Silicon) یا **`NodeFlowPC-v1.0.0-macos-x64.dmg`** (برای Intel) را از [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases) دانلود کنید.
2. فایل `.dmg` را باز کرده و **NodeFlowPC.app** را به پوشه **Applications** بکشید.
3. در اولین اجرا، از **System Settings → Privacy & Security → Open Anyway** اجازه اجرا بدهید (یا `xattr -dr com.apple.quarantine /Applications/NodeFlowPC.app`). تنظیمات در `~/Library/Application Support/NodeFlowPC/` ذخیره می‌شوند.

### اجرا و ساخت از سورس‌کد

نیازمند **Python 3.12**. فایل‌های باینری هسته برای سبک ماندن مخزن در Git قرار ندارند.

</div>

```powershell
git clone https://github.com/gryuser/nodeflowpc.git
cd nodeflowpc

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install certifi PySide6-Essentials pyinstaller
```

<div dir="rtl">

فایل‌های رسمی ویندوز `amd64` را دانلود کرده و در پوشه `bin\` قرار دهید:
- `bin\xray.exe` — از [XTLS/Xray-core Releases](https://github.com/XTLS/Xray-core/releases)
- `bin\sing-box.exe` — از [SagerNet/sing-box Releases](https://github.com/SagerNet/sing-box/releases) (هسته دوم اختیاری)

اجرای تست‌ها و نسخه توسعه:

</div>

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe lite_main.py
```

<div dir="rtl">

ساخت فایل تکی ویندوز `NodeFlowPC.exe` با PyInstaller:

</div>

```powershell
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onefile --noconsole `
  --name NodeFlowPC --icon ui\nodeflow.ico `
  --add-data "ui\nodeflow.ico;ui" --add-data "ui\nodeflow.png;ui" --add-data "bin;bin" `
  --collect-data certifi lite_main.py
```

<div dir="rtl">

*(برای اجرای نسخه بتا Neon WebView: پکیج‌های `requirements.txt` را نصب و `python main.py` را اجرا کنید.)*

## برنامه‌های آینده (Upcoming Features)

- پشتیبانی از اشتراک‌های Clash / Mihomo YAML
- شمارنده زنده سرعت و حجم ترافیک برای هر پورت
- خروجی گرفتن از لیست پراکسی‌ها

## قدردانی (Credits)

- [Xray-core](https://github.com/XTLS/Xray-core) — هسته پرسرعت VLESS / Reality / XTLS
- [sing-box](https://github.com/SagerNet/sing-box) — پلتفرم جامع پراکسی
- [Qt 6 / PySide6](https://doc.qt.io/qtforpython-6/) — رابط کاربری بومی دسکتاپ
- [Vue 3](https://vuejs.org/) و [pywebview](https://pywebview.flowrl.com/) — نسخه بتا Neon WebView

## مجوز (License)

منتشرشده تحت مجوز [MIT License](LICENSE).

**Copyright © 2026 gryuser.**

</div>
