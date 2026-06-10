# PortFlow 🌊

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python Version](https://img.shields.io/badge/Python-3.8%2B-blue.svg)](https://www.python.org/)
[![OS Support](https://img.shields.io/badge/OS-Ubuntu%20%2F%20Debian-orange.svg)](https://ubuntu.com/)

**PortFlow** is a premium, versatile, btop-inspired interactive terminal dashboard and background daemon designed to monitor and limit network traffic (upload and download) on specific ports on Ubuntu/Debian. 

Developed with a clean and gorgeous TUI, it is ideal for Iran-Kharej server tunnels where individual users are allocated specific ports, allowing administrators to manage, track, and restrict traffic usage seamlessly with zero external dependencies.

**PortFlow** یک داشبورد تعاملی پرمیوم و همه‌فن‌حریف (الهام گرفته از btop) به همراه دیمون پس‌زمینه برای پایش، مدیریت و اعمال محدودیت ترافیک مصرفی به تفکیک پورت در ابونتو و دبین است. این ابزار به صورت کاملاً بومی و بدون نیاز به پیش‌نیازهای خارجی طراحی شده و بهترین گزینه برای سرورهای تانل ایران است که در آن‌ها هر پورت به یک کاربر اختصاص داده می‌شود.

---

## Features (ویژگی‌ها)

* **btop-Inspired TUI**: Solid unicode panels, double-line boxes, and block progress bars (`████░░░░`) offering an incredibly premium CLI look.
  * **داشبورد الهام‌گرفته از btop**: کادربندی‌های حرفه‌ای دوخطی یونیکد و نوارهای پیشرفت بلاکی بسیار شیک و چشم‌نواز.
* **Separated Upload & Download Traffic**: Logs incoming (download) and outgoing (upload) bytes separately for each monitored port.
  * **تفکیک کامل ترافیک**: محاسبه مجزای حجم دانلود و آپلود برای هر پورت به صورت کاملاً تفکیک‌شده.
* **Real-time Port & Server Bandwidth (Live Sparklines)**: Refreshes every 1 second, rendering live sparkline trend graphs (`▂▃▄▆▇█`) for each port and the entire server network interfaces.
  * **نمودارهای زنده و پهنای باند لحظه‌ای (Sparklines)**: به‌روزرسانی ثانیه‌ای به همراه ترسیم نمودارهای متنی زنده از تغییرات سرعت برای هر پورت و کل پهنای باند شبکه سرور.
* **Advanced Multi-Day Reports (Double-Column)**: Choose custom dates using a clean two-column grid. Supports fast shortcuts like `t` (Today), `y` (Yesterday), `w` (Week), or `all` to see aggregated reports.
  * **گزارشات چندروزه پیشرفته دو ستونه**: سیستم هوشمند انتخاب تاریخ‌ها به همراه کلیدهای میانبر سریع مانند `t` (امروز)، `y` (دیروز)، `w` (هفته اخیر) یا `all` (همه روزها) برای مشاهده مصارف ترکیبی.
* **In-App Auto-Updater (Hot-Reload)**: Check and upgrade PortFlow directly from the TUI. Code is pulled from GitHub, verified, installed, and hot-reloaded dynamically without exiting the dashboard.
  * **بروزرسانی درون‌برنامه‌ای هوشمند (با قابلیت Hot-Reload)**: بروزرسانی مستقیم از داخل برنامه؛ دریافت کد جدید از گیت‌هاب، کامپایل سنجی امن، جایگزینی و بارگذاری مجدد زنده بدون نیاز به خروج از داشبورد.
* **Limit Enforcement & Auto-Suspension**: Suspend ports using `iptables` when traffic limits (MB/GB/TB) are exceeded, and reactivate them automatically when counter resets.
  * **سقف مصرف و تعلیق خودکار**: مسدودسازی پورت بلافاصله پس از اتمام ترافیک مجاز به کمک `iptables` و باز شدن خودکار پس از بازنشانی دوره مصرف.
* **Zero Dependencies**: Runs entirely on Python 3 standard libraries and system iptables.
  * **بدون وابستگی خارجی**: اجرا به صورت کاملاً پرتابل و بدون نیاز به نصب پکیج‌های پایتونی جانبی.

---

## Installation, Update & Maintenance (نصب، بروزرسانی و نگهداری)

You can install, update, reinstall, or completely uninstall PortFlow using the same convenient one-liner command:

شما می‌توانید برای نصب اولیه، بروزرسانی نسخه فعلی، نصب مجدد و یا حذف کامل ابزار از روی سرور خود، دستور تک‌خطی زیر را با دسترسی روت اجرا کنید:

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/AmirMff/PortFlow/main/install.sh)"
```

### Installation Options (گزینه‌های اسکریپت نصب):
* **Update (بروزرسانی)**: Upgrades the script to the latest version while strictly preserving your SQLite database containing all user history.
  * کد برنامه را به آخرین نسخه ارتقا می‌دهد بدون اینکه دیتابیس مصرف کاربران و تنظیمات پورت‌ها حذف شود.
* **Reinstall (نصب مجدد)**: Overwrites existing files, offering an option to wipe the database if you want to start fresh.
  * نصب دوباره فایل‌ها با امکان پاکسازی کامل دیتابیس در صورت نیاز.
* **Uninstall (حذف کامل)**: Removes all system binaries, stops and deletes systemd service units, and **cleans up all custom firewall rules** (unblocking any suspended ports automatically).
  * حذف تمام فایل‌های سیستمی و غیرفعال‌سازی سرویس پس‌زمینه به همراه پاکسازی هوشمند فایروال برای جلوگیری از مسدود ماندن پورت‌ها.

---

## Usage (نحوه استفاده)

Open the interactive management dashboard from **anywhere** on the server using:
برای باز کردن داشبورد تعاملی مدیریت در هر جای سیستم، دستور زیر را تایپ کنید:

```bash
portflow
```

### Menu Options (گزینه‌های منو):
1. **Real-Time Speed Dashboard**: Visual live speeds and trend sparklines for each port and the overall server.
   * **سرعت در لحظه (زنده)**: نمایش سرعت آنلاین دانلود/آپلود پورت‌ها و کل سرور به همراه نمودارهای زنده.
2. **Detailed Port Reports**: Summary stats (Today, Yesterday, Month) and ASCII history charts + Custom Multi-Day selection.
   * **گزارشات پورت**: مصارف دوره‌ای، نمودارهای مصرفی و فیلترهای چندروزه دلخواه.
3. **Add New Monitored Port**: Register a new port, owner label, and traffic limit.
   * **افزودن پورت جدید**: ثبت پورت، نام کاربر و سقف مصرف مجاز.
4. **Modify Monitored Port**: Modify name label or traffic limits.
   * **ویرایش مشخصات**: تغییر مشخصات یا حجم ترافیک مجاز پورت مانیتور شده.
5. **Delete Monitored Port**: Delete port and clean up iptables structures.
   * **حذف پورت**: توقف مانیتورینگ و پاکسازی خودکار رول‌های فیلترینگ و پایش.
6. **Reset Traffic Counter**: Start a new billing cycle for a user and automatically restore blocked ports.
   * **صفر کردن مصرف (شروع دوره جدید)**: بازنشانی مصرف به صفر و رفع مسدودی خودکار پورت.
7. **Restart Daemon**: Restarts the background monitor service.
   * **راه‌اندازی مجدد دیمون پس‌زمینه**: لود مجدد سرویس پایشگر.
8. **Check for Updates**: Upgrade codebases directly from GitHub.
   * **بروزرسانی مستقیم**: آپگرید زنده برنامه به آخرین نسخه گیت‌هاب.
9. **Uninstall PortFlow**: Completely uninstalls the tool directly from the dashboard.
   * **حذف کامل برنامه**: حذف مستقیم و هوشمند برنامه از داخل منوی تعاملی.

---

## Systemd Daemon Controls (کنترل سرویس پس‌زمینه)

* **Check Status (بررسی وضعیت)**:
  ```bash
  sudo systemctl status portflow
  ```
* **View logs and suspends (مشاهده لاگ‌ها و گزارشات مسدودسازی)**:
  ```bash
  sudo journalctl -u portflow -f
  ```
* **Direct Sync (همگام‌سازی دستی قوانین فایروال)**:
  ```bash
  portflow sync
  ```

---
Created by **[@AmirMff](https://github.com/AmirMff)**.
