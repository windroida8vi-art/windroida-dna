<div align="center">

<img src="assets/banner.png" alt="windroida dns" width="100%">

# windroida dns

**محافظت از DNS و عبور سریع‌تر از دستکاری · Fast, glass-styled DoH tunnel for Windows**

[Instagram](https://www.instagram.com/windroida?jplx=bmh2ZW5nbjA0OGxj) ·
[Telegram](https://t.me/windroida) ·
[YouTube](https://youtube.com/@windroida?si=FT5U4vSW0u8MSApy) ·
[❤ حمایت / Donate](https://reymit.ir/windroida)

</div>

---

## فارسی

**windroida dns** نسخه‌ی بهبودیافته‌ی پروژه‌ی متن‌باز
[Web Immortal Guards](https://github.com/mahdisml/webimmortalguards) (ساخته‌ی mahdisml) برای ویندوز است.
این برنامه فیلترشکن (VPN) نیست و IP شما را مخفی نمی‌کند؛ فقط جلوی دستکاری DNS را می‌گیرد
و با DoH و تکه‌تکه‌کردن امن درخواست TLS، سایت‌ها را باز می‌کند.

### چه چیزهایی اضافه / بهتر شد؟

- **حالت تونل (کل سیستم)** با اصلاحات:
  - شروع و خاموش‌شدن سریع‌تر (تماس‌های PowerShell کمتر و موازی).
  - بازیابی خودکار بعد از بسته‌شدن ناگهانی برنامه (DNS و تونل قبلی برمی‌گردند).
  - مسدودکردن QUIC (UDP 443) تا مرورگر بلافاصله به TCP سریع برگردد.
  - تنظیم بافرهای tun2socks (اگر نسخه‌ی exe پشتیبانی نکند، خودکار بدون آن اجرا می‌شود).
  - اگر tun2socks خودش بسته شود، برنامه همه‌چیز را به حالت اول برمی‌گرداند.
- **عبور عادی ترافیک عادی:**
  - سایت‌هایی که مشکلی ندارند ابتدا **بدون هیچ دستکاری** وصل می‌شوند؛ ترفند فقط وقتی لازم شد اجرا می‌شود و برای همان سایت یادآوری می‌شود.
  - سایت‌های `.ir` و آدرس‌های محلی کاملاً مستقیم و با DNS خود سیستم رد می‌شوند.
- **باز شدن سریع‌تر یوتوب و Kick:** اتصال‌های آماده‌ی از‌پیش‌ساخته (یک رفت‌وبرگشت کمتر برای هر اتصال جدید)، DNS چند ده دامنه‌ی مهم از قبل گرم می‌شود، کش DNS ماندگارتر است و DoH از اول دو سرور را هم‌زمان می‌پرسد.
- **سرعت یوتوب و Kick:** این میزبان‌ها (YouTube، googlevideo، Kick و ...) مستقیم با روش یادگرفته‌شده شروع می‌کنند، DNS آن‌ها از قبل گرم می‌شود و بعد از دست‌دادن هندشیک، جریان ویدیو بدون هیچ تکه‌تکه‌سازی عبور می‌کند.
- **رابط شیشه‌ای آبی (Glassmorphism)** با لوگو و تصاویر جدید، سوئیچ متحرک، انیمیشن چرخان هنگام اتصال، دکمه‌ی حمایت متحرک و لینک‌های شبکه‌های اجتماعی.

### نصب و اجرا

1. پوشه را از گیت‌هاب دانلود کنید (Code ← Download ZIP) و از حالت فشرده خارج کنید.
2. روی `start.bat` دو بار کلیک کنید. اولین بار پایتون و کتابخانه‌ها خودکار نصب می‌شوند (اینترنت لازم است).
3. حالت **تونل** را بزنید و سوئیچ را روشن کنید. تونل به دسترسی Administrator نیاز دارد؛ برنامه خودش اجازه می‌گیرد.

اگر برنامه بد بسته شد و اینترنت قطع ماند، `reset_all.bat` را اجرا کنید.

### مشکل‌یابی

- لاگ تونل: `tunnel.log` و `tun2socks.log`  ·  خطای برنامه: `error.log`
- «پورت 53 در دسترس نیست»: برنامه‌ی دیگری (مثلاً ابزار DNS یا VPN) آن را گرفته است.
- آنتی‌ویروس ممکن است `tun2socks.exe` را مسدود کند؛ آن را استثنا کنید.

---

## English

**windroida dns** is an improved Windows build of the open-source
[Web Immortal Guards](https://github.com/mahdisml/webimmortalguards) by mahdisml.
It is **not a VPN** and does not hide your IP. It protects against DNS manipulation using
DNS-over-HTTPS (hedged across several providers) and TLS ClientHello fragmentation.

### What's new

- **Tunnel mode** (whole system via wintun + tun2socks + a fake-IP DNS server), now with faster start/stop,
  automatic crash recovery (DNS and routes are restored on the next start), QUIC blocking (UDP 443) so browsers fall
  back to TCP immediately, tuned tun2socks buffers (with automatic fallback) and a watchdog.
- **Ordinary traffic stays ordinary:** unknown sites first connect with *no tricks*; fragmentation only kicks in when a
  site needs it and is remembered per site. `.ir` and local names bypass everything (system DNS, no fragmentation).
- **YouTube / Kick speed:** streaming hosts start directly with the learned strategy, their DNS is pre-warmed, and only
  the first packet of a connection is ever touched, so video throughput is unaffected.
- **Glassmorphism UI**, new logo and artwork, animated switch, social links and a support button.

### Run

1. Download the repo and unzip it.
2. Double-click `start.bat` (installs Python 3.12 and `requirements.txt` on first run).
3. Choose **Tunnel**, flip the switch (Administrator rights are requested automatically).

If the app is killed and the internet stays broken, run `reset_all.bat`.

### How it works

```
apps ──TCP──▶ wintun ─▶ tun2socks ─▶ local proxy (127.0.0.1:4525) ─▶ internet (pinned to the real NIC)
apps ──DNS──▶ fake-IP DNS (127.0.0.1:53) ─▶ real name → DoH resolver (cached, hedged)
```

Files: `gui.py` / `glass.py` (UI) · `tunnel.py` (tunnel mode) · `proxy_core.py` (proxy, DoH, strategies) ·
`fakedns.py` · `sysproxy.py` (system-proxy mode).

---

## Support · حمایت

If windroida dns helps you, you can support the project here: **https://reymit.ir/windroida**

| | |
|---|---|
| Instagram | https://www.instagram.com/windroida?jplx=bmh2ZW5nbjA0OGxj |
| Telegram | https://t.me/windroida |
| YouTube | https://youtube.com/@windroida?si=FT5U4vSW0u8MSApy |
| Donate | https://reymit.ir/windroida |

## Credits & licenses

- Original project: **[Web Immortal Guards](https://github.com/mahdisml/webimmortalguards)** by mahdisml (MIT). windroida dns is a derivative work and keeps that license.
- [tun2socks](https://github.com/xjasonlyu/tun2socks) (GPL-3.0) and [Wintun](https://www.wintun.net/) (see `bin/wintun-LICENSE.txt`) are bundled as unmodified binaries.
- Ubuntu font (Ubuntu Font License) for the title text.
