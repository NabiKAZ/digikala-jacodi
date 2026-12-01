# 🎯 Jacodi Hunter — شکارچی کدهای جاکدی دیجی‌کالا

<div dir="rtl">

بات پایتونی برای شرکت خودکار در کمپین «جاکدی» (کدبازی) دیجی‌کالا:
در رأس ساعت‌های راند، کدهای از پیش تعریف‌شده را با چند حساب (کوکی‌محور) به‌صورت موازی ثبت می‌کند،
منتظر راند بعد می‌ماند، جوایز ناخواسته را خودکار رد می‌کند و لاگ رنگی و کاربرپسند چاپ می‌کند.

مسابقه‌ی جاکدی بخشی از رویداد **بلک‌فرایدی دیجی‌کالا** است؛ جزئیات را در
[صفحه‌ی رسمی جاکدی](https://www.digikala.com/landings/prize-catcher) ببینید.

</div>

**Jacodi Hunter** — an unfancy Python bot for Digikala's prize-catcher campaign:
fires configured codes through multiple accounts (cookie-based) right at each round's start hour,
waits for the next round, auto-dismisses unwanted prizes, and prints colorful, emoji-rich logs.
The contest is part of Digikala's **Black Friday** event; see the
[official Prize Catcher page](https://www.digikala.com/landings/prize-catcher).

<img width="1079" height="797" alt="firefox_yVYxzyoSIx" src="https://github.com/user-attachments/assets/f3075d26-502e-484e-b079-3b64ad7287ed" />

> ⚠️ **هشدار / Warning**
> <div dir="rtl">
> این ابزار فقط برای **حساب‌های خودتان** و مقاصد آموزشی است. استفاده از چند حسابِ دیگران یا نقض
> شرایط استفاده‌ی دیجی‌کالا می‌تواند منجر به مسدودی حساب‌ها شود. مسئولیتِ هر استفاده بر عهده‌ی خود شماست.
> </div>
>
> This tool is for **your own accounts** and educational purposes only. Using other people's
> accounts or violating Digikala's Terms of Service may get accounts banned. You bear all responsibility.

## ✨ امکانات / Features

- ⏰ **زمان‌بندی رأس‌ساعت** — در ثانیه‌های اول هر راند شلیک می‌کند (تشخیص خودکار پنجره‌ی راند از یادداشت کد)
- 👥 **چند اکانت موازی** — هر حساب با thread-pool خودش؛ خطای یک اکانت بقیه را نمی‌شکند
- 🎁 **فیلتر جایزه** — مودهای `all` / `whitelist` / `blacklist` + رد خودکار (`dismiss`) آفرهای ناخواسته
- ✅ **پذیرش خودکار ووچر** — کد تخفیف و انقضا استخراج و لاگ می‌شود
- 🎟️ **نمایش گیفت‌کارت‌ها** — موجودی به تومان، اعتبار اولیه، مدت اعتبار و وضعیت ادغام در `status`
- 🔁 **مدیریت محدودیت‌ها** — صبر تا `resets_at` در `HOURLY_LIMIT`، ریت‌رای با جیتر، تشخیص `INVALID_CODE`
- 🎨 **لاگ رنگی + ایموجی** — جعبه‌ی جایزه، شمارش معکوس راند، خلاصه‌ی پایانی
- 🔒 **کوکی‌ها در `config.json`** — در `.gitignore` است و هرگز commit نمی‌شود

## 🖼️ تصاویر / Screenshots

https://github.com/user-attachments/assets/b212d106-76a8-44d3-9054-d4188fb54677

<img width="953" height="657" alt="Code_E9nv1qAzmg" src="https://github.com/user-attachments/assets/f221d73c-57da-405f-a5e9-646a5a80aa73" />

<img width="963" height="357" alt="Code_I8BzRDAToX" src="https://github.com/user-attachments/assets/e41dd9f9-b739-485f-ab5d-673fc2080486" />

<img width="957" height="877" alt="Code_ykSTcgDr25" src="https://github.com/user-attachments/assets/a5a3533f-b7cc-4287-89c9-06aede6785b8" />

<img width="961" height="423" alt="Code_wwpwOrFIMt" src="https://github.com/user-attachments/assets/141423d8-4e72-48ac-8ab0-999bd9eac8b6" />

<img width="959" height="869" alt="Code_IEXaF8PbOi" src="https://github.com/user-attachments/assets/65a4b1b3-bf7d-4572-9ca0-8f5acb1189e9" />


## 📦 نصب و شروع سریع / Install & Quick start

```powershell
git clone https://github.com/NabiKAZ/digikala-jacodi.git
cd digikala-jacodi
pip install -r requirements.txt

py bot.py init          # ساخت config.json با قالب
py bot.py add-account   # افزودن اکانت (کوکی)
py bot.py add-code      # افزودن کد (مثلا DKLIVE)
py bot.py add-gift-card --account main --serial YOUR_SERIAL # افزودن گیفت‌کارت
py bot.py run --dry-run # تست بدون تماس شبکه‌ای
py bot.py status        # وضعیت، سهمیه و جوایز هر اکانت
py bot.py status --account main # نمایش وضعیت فقط یک اکانت
py bot.py status --redact-personal # سانسور نام و شماره در خروجی
py bot.py run           # اجرای زمان‌بندی‌شده با شمارش معکوس جداگانه
py bot.py run --now     # یک شلیک فوری، سپس ادامه‌ی زمان‌بندی عادی
py bot.py run --redact-personal    # اجرای زمان‌بندی‌شده با خروجی سانسورشده
py bot.py list          # نمایش کانفیگ
```

اگر سهمیه‌ی روزانه‌ی اکانتی تمام شده باشد، اجرای عادی تا زمان `resets_at` همان اکانت صبر می‌کند؛ اکانت‌های دیگر زمان‌بندی مستقل خودشان را دارند. `--now` فقط اولین شلیک را فوری می‌کند و بعد برنامه مثل اجرای عادی ادامه می‌دهد.
به‌صورت پیش‌فرض نام و شماره‌ی کامل پروفایل نمایش داده می‌شود؛ برای پنهان‌کردن آن‌ها از `--redact-personal` استفاده کنید.
فرمان `status` علاوه بر سهمیه، گیفت‌کارت‌های دریافتی را با موجودی، تاریخ/وضعیت و ادغام‌پذیری نمایش می‌دهد. برای دیدن یک اکانت مشخص از `--account NAME` استفاده کنید.
برای افزودن گیفت‌کارت، می‌توانید `--serial` را در همان فرمان وارد کنید؛ مقدار این آرگومان ممکن است در تاریخچه‌ی shell ذخیره شود. با حذف `--serial`، سریال به‌صورت پنهان پرسیده می‌شود.

### گرفتن کوکی از مرورگر / Grabbing the cookie

<div dir="rtl">

۱. وارد حساب دیجی‌کالا شوید ← DevTools (F12) ← تب **Network**
۲. یک درخواست به `api.digikala.com` باز کنید ← **Request Headers** ← مقدار کامل `Cookie:` را کپی کنید
۳. در `config.json` در فیلد `cookie` ی اکانت بچسبانید

</div>

1. Log in at digikala.com → open DevTools (F12) → **Network** tab
2. Click any request to `api.digikala.com` → **Request Headers** → copy the whole `Cookie:` value
3. Paste it as `cookie` for your account in `config.json`

### ساختار کانفیگ / Config shape

See [`config.example.json`](./config.example.json) for a complete annotated sample.

```jsonc
{
  "accounts": [
    { "name": "main", "cookie": "Digikala:User:Token:v2=...; REFRESH_TOKEN_V2=...", "enabled": true }
  ],
  "codes": ["DKLIVE", "1234"],
  "prizes": {
    "mode": "blacklist",        // all | whitelist | blacklist
    "include": [],              // whitelist: فقط این‌ها را بگیر
    "exclude": ["تخفیف"],       // blacklist: این‌ها را نخواه
    "exclude_kinds": []         // فیلتر بر اساس نوع جایزه (مثلا voucher)
  },
  "settings": { "…": "…" }      // see config.example.json
}
```

`codes` یک آرایه‌ی ساده از رشته‌هاست. قالب قدیمیِ آبجکتی (`text` و گزینه‌هایش) هم برای سازگاری پذیرفته می‌شود.

## 🧪 تست / Testing

```powershell
# از ریشه‌ی پروژه — تست سرتاسری روی سرور HTTP فیک (بدون تماس با دیجی‌کالا):
py _selftest.py
```

Expected: probe shows 🟢 for the fake accounts, then a round fires on a local fake server —
a 🎉 win (voucher accepted) and a 🚫 filtered prize (auto-dismissed) are both exercised, ending in a 🏁 summary.

## 🗂 ساختار / Layout

```
digikala-jacodi/
├── bot.py              ← CLI، فرمان‌ها و راهنمای برنامه
├── config.py           ← مدل تنظیمات، قالب نمونه و بارگذاری/اعتبارسنجی
├── digikala.py         ← کلاینت API دیجی‌کالا
├── scheduler.py        ← بررسی حساب‌ها، شلیک موازی و زمان‌بندی
├── ui.py               ← خروجی ترمینال و شمارش معکوس
├── wins_logger.py      ← ثبت جایزه‌های برنده‌شده
├── _selftest.py        ← تست سرتاسری با سرور ساختگی محلی
├── config.example.json ← نمونه‌ی قابل‌اشتراک تنظیمات
├── config.json         ← تنظیمات و کوکی‌های شخصی (نادیده‌گرفته‌شده در Git)
├── wins.jsonl          ← لاگ محلی جوایز و کدهای ووچر (نادیده‌گرفته‌شده در Git)
├── requirements.txt    ← وابستگی‌های پایتون
├── LICENSE             ← مجوز GPL-3.0
└── .gitignore          ← جلوگیری از ثبت فایل‌های خصوصی و موقت
```

## 🌟 حمایت از پروژه

اگر این پروژه برایتان مفید بود، می‌توانید:

- ⭐ **استار** بدهید در [گیت‌هاب](https://github.com/NabiKAZ/digikala-jacodi)
- 💎 ولت در شبکه تن جهت **دونیت**: `nabikaz.ton`

---

## 📧 تماس

- 🐦 Twitter: [twitter.com/NabiKAZ](https://twitter.com/NabiKAZ)
- 💬 Telegram: [t.me/BotSorati](https://t.me/BotSorati)
- 💻 GitHub: [github.com/NabiKAZ](https://github.com/NabiKAZ)

## 📜 مجوز / License

[GPL-3.0](./LICENSE) — see [LICENSE](./LICENSE).
