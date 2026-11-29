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
  <img src="docs/screenshot-ui.png" alt="NodeFlowPC UI" width="880">
</p>

---

* ساخته‌شده با Python 3.12، Vue 3 و پنجره بومی Windows WebView2 (`pywebview`) همراه با اجرای پس‌زمینه در سینی سیستم (`pystray`)
* پشتیبانی همزمان از دو هسته قدرتمند **Xray-core** (پیش‌فرض، سازگاری کامل با Reality و uTLS) و **sing-box** همراه با اعتبارسنجی خودکار پیکربندی پیش از اجرا
* **۵ زبان داخلی** (`English`، `Русский`، `简体中文`، `繁體中文` و `فارسی` با پشتیبانی کامل RTL) و **۴ پوسته** (`⚡ نئون`، `☀️ روشن`، `🌑 تیره`، `🖥 سیستم`)
* ۱۰۰٪ محلی، بدون تبلیغات، بدون ردیابی (Telemetry) و بدون حساب ابری؛ تمام تنظیمات در `data/state.json` ذخیره می‌شود
* نسخه‌های قابل‌حمل همراه با هش SHA-256 و لینک بررسی VirusTotal در [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases)

## امکانات آماده (Working Features)

### پورت‌های محلی و تعویض سرور با ۱ کلیک

- هر پورت محلی به‌عنوان یک سوکت مستقل **mixed HTTP + SOCKS5** روی `127.0.0.1:<port>` اجرا می‌شود (با پشتیبانی از UDP و تشخیص ترافیک TLS / HTTP / QUIC).
- پورت‌های جدید به‌صورت پیش‌فرض «خالی» ساخته می‌شوند تا هر زمان خواستید سرور دلخواه را با ۱ کلیک از لیست کشویی دارای جستجو انتخاب کنید — یا دوباره به حالت `⭕ خالی (متصل نیست)` برگردانید.
- کلید روشن/خاموش جداگانه برای هر پورت، مرتب‌سازی با کشیدن و رها کردن (Drag & Drop)، منوی کلیک راست برای کپی سریع `127.0.0.1:PORT` / `http://` / `socks5://` و ۴۰ پرچم SVG آفلاین.

### ۵ زبان (با پشتیبانی RTL) و ۴ پوسته ظاهری

- تغییر فوری زبان از نوار بالا و تنظیمات: **English**، **Русский**، **简体中文**، **繁體中文** و **فارسی** همراه با جهت‌دهی خودکار `dir="rtl"` در حالی‌که آدرس‌های IP، پورت‌ها و لاگ‌ها خوانا و چپ‌به‌راست باقی می‌مانند.
- ۴ پوسته با تعویض سریع از نوار بالا: **⚡ نئون** (سایبرپانک)، **☀️ روشن** (کلاسیک آبی-سفید با کنتراست بالا)، **🌑 تیره** (سرمه‌ای کلاسیک) و **🖥 سیستم** (هماهنگ با حالت روشن/تیره ویندوز).

### پروفایل‌ها و اشتراک‌ها (Subscriptions)

- پشتیبانی کامل از `vless://` (Reality، TLS، XTLS Vision، TCP / WS / gRPC / HTTPUpgrade)، `vmess://`، `trojan://` و `ss://` (SIP002 و Shadowsocks قدیمی).
- ورود لینک تکی، فهرست چندخطی، لینک اشتراک متنی یا Base64 (از جمله GitHub Gist Raw و فایل اختیاری `ports-map.json`).
- همگام‌سازی خودکار پس‌زمینه با حفظ کامل اتصال پورت‌ها و ترتیب دلخواه هنگام تغییر IP سرورها.

### کنسول زنده `LIVE LOGS`

- پنل لاگ زنده با قابلیت تغییر ارتفاع (به سبک Throne) در پایین صفحه و همچنین تب تمام‌صفحه «لاگ هسته».
- رنگ‌آمیزی ایمن (بدون `v-html`) با رنگ اختصاصی برای هر مسیر پورت (`[in-PORT -> out-PORT]`)، دامنه‌ها و سطح لاگ با بافر ۵۰۰ خطی.
- فیلتر بر اساس پورت یا دامنه/IP، توقف/ادامه، اسکرول خودکار، پاک کردن و کپی با یک کلیک.

### سینی سیستم و هشدارهای پس‌زمینه

- اجرای آرام در سینی سیستم ویندوز با نشانگر رنگی وضعیت روی آیکون (سبز＝سالم، زرد＝خطا، خاکستری＝متوقف) و قابلیت اجرای خودکار با ویندوز (`--minimized`).
- تغییر سرور هر پورت، خالی کردن پورت یا روشن/خاموش کردن مستقیم از زیرمنوی سینی سیستم بدون نیاز به باز کردن پنجره اصلی.
- سنجش واقعی پینگ TCP (`ping_ms`) همراه با بررسی IP خروجی و کشور؛ بررسی سلامت پس‌زمینه با ارسال هشدار قطعی/وصلی به تلگرام (پس از ۲ خطای متوالی، با ارسال خودکار از طریق پورت پراکسی فعال در صورت فیلتر بودن `api.telegram.org`).

### به‌روزرسانی خودکار داخلی (GitHub Releases)

- با کلیک روی **`NodeFlowPC · به‌روزرسانی`** در نوار وضعیت (یا از تب تنظیمات) می‌توانید آخرین نسخه را به‌طور مستقیم یا از طریق پورت پراکسی فعال بررسی کنید.
- نمایش ایمن تغییرات نسخه و نصب با یک کلیک همراه با محافظت در برابر Zip Slip و حفظ کامل `data/state.json`.

## نصب و شروع سریع

### نسخه‌های آماده (پیشنهادی)

**Windows 10/11 (x64):**
1. فایل **`NodeFlowPC-win64.zip`** را از [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases) دانلود کنید.
2. پوشه `NodeFlowPC` را در مسیر دلخواه استخراج کنید (مثلاً `D:\Apps\NodeFlowPC`).
3. **`NodeFlowPC.exe`** را اجرا کنید — بدون نیاز به نصب یا دسترسی ادمین.

**macOS (Apple Silicon M1–M4 و Intel):**
1. فایل **`NodeFlowPC-macos-arm64.dmg`** (برای Apple Silicon) یا **`NodeFlowPC-macos-x64.dmg`** (برای Intel) را از [GitHub Releases](https://github.com/gryuser/nodeflowpc/releases) دانلود کنید.
2. فایل `.dmg` را باز کرده و **NodeFlowPC.app** را به پوشه **Applications** بکشید.
3. در اولین اجرا (نسخه متن‌باز بدون امضای اپل)، از **System Settings → Privacy & Security → Open Anyway** اجازه اجرا بدهید (یا دستور `xattr -dr com.apple.quarantine /Applications/NodeFlowPC.app` را اجرا کنید). تنظیمات در `~/Library/Application Support/NodeFlowPC/` ذخیره می‌شوند.

### اجرا و ساخت از سورس‌کد

نیازمند **Python 3.12** در ویندوز ۱۰/۱۱ (۶۴ بیتی). فایل‌های باینری هسته برای سبک ماندن مخزن در Git قرار ندارند.

</div>

```powershell
git clone https://github.com/gryuser/nodeflowpc.git
cd nodeflowpc

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

<div dir="rtl">

فایل‌های رسمی ویندوز `amd64` را دانلود کرده و در پوشه `bin\` قرار دهید:
- `bin\xray.exe` — از [XTLS/Xray-core Releases](https://github.com/XTLS/Xray-core/releases)
- `bin\sing-box.exe` — از [SagerNet/sing-box Releases](https://github.com/SagerNet/sing-box/releases) (هسته دوم اختیاری)

اجرای تست‌ها و نسخه توسعه:

</div>

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe main.py
```

<div dir="rtl">

ساخت نسخه مستقل ویندوز با PyInstaller:

</div>

```powershell
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onedir --noconsole `
  --name NodeFlowPC --icon ui\nodeflow.ico `
  --add-data "ui;ui" --add-data "bin;bin" `
  --hidden-import pystray._win32 --collect-all webview --collect-all clr_loader main.py
```

<div dir="rtl">

## برنامه‌های آینده (Upcoming Features)

- پشتیبانی از اشتراک‌های Clash / Mihomo YAML
- شمارنده زنده سرعت و حجم ترافیک برای هر پورت
- خروجی گرفتن از لیست پراکسی‌ها

## قدردانی (Credits)

- [Xray-core](https://github.com/XTLS/Xray-core) — هسته پرسرعت VLESS / Reality / XTLS
- [sing-box](https://github.com/SagerNet/sing-box) — پلتفرم جامع پراکسی
- [Vue 3](https://vuejs.org/) — فریم‌ورک رابط کاربری (آفلاین)
- [pywebview](https://pywebview.flowrl.com/) — کانتینر سبک و بومی WebView2
- [pystray](https://github.com/moses-palmer/pystray) و [Pillow](https://python-pillow.org/) — سینی سیستم ویندوز و پردازش آیکون

## مجوز (License)

منتشرشده تحت مجوز [MIT License](LICENSE).

**Copyright © 2026 gryuser.**

</div>
