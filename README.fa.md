<div dir="rtl">

# راهنمای بهبود کارایی Power BI و Tabular

[English](README.md)

این راهنما مدل‌های **SQL Server Analysis Services Tabular** (نسخه‌های ۲۰۱۹ و ۲۰۲۲؛ و هر جا اشاره شده Azure Analysis Services) را **کوچک‌تر، با کوئری سریع‌تر و پردازش سریع‌تر می‌کند، بدون اینکه چیزی که گزارش‌ها نشان می‌دهند عوض شود**. اول بررسی می‌کند چه کارهایی لازم است و فقط بعد از تأیید صاحب مدل آن‌ها را انجام می‌دهد. پنج بخش دارد:
- یک روند بازبینی با یک مرحلهٔ صریح تأیید (approval gate)
- ابزارهای فقط‌خواندنی، از جمله تحلیل‌گر trace برای کوئری‌های کند و پردازش کند
- چک‌لیست تنظیمات سرور با منبع
- الگوهای بازنویسی آزموده‌شده
- قالب بستهٔ تغییر (change package)

**مدل‌های import در Power BI** (فایل‌های `.pbix` که دادهٔ خودشان را دارند) در مخزن هم‌خانواده [powerbi-import-performance](../../../powerbi-import-performance) پوشش داده می‌شوند. بخش‌های حافظه و DAX این مخزن برای آن‌ها هم کاربرد دارد.

این مخزن زنده است: هر بازبینی واقعی درس‌هایش را به `docs/LESSONS.md` اضافه می‌کند.

## یافته‌های یک بازبینی روی یک مدل عملیاتی (۲٫۳ گیگابایت، حدود ۲۸ میلیون ردیف fact)

**درستی داده**
- یک جدول fact دو بار بارگذاری شده بود: یک پارتیشن قالب (template) بدون فیلتر هر ساعت با یک job تازه‌سازی می‌شد.
- یک پارتیشن «زنده» پنج ماه به‌روز نشده بود، پس مبلغ یک ماه بیش از واقع نشان داده می‌شد.

**حافظه**
- پنج ستون عددی مبلغ با کدگذاری HASH، ۷۰٪ مدل را گرفته بودند.
- صرفه‌جویی تخمینی ۷۱٪ است: تغییر به کدگذاری VALUE، حذف ستون‌های بی‌استفاده و حذف attribute hierarchyها.

**DAX**
- سه measure میانه روی ویژوال‌های روزانه ۱۵ تا ۲۸ ثانیه طول می‌کشیدند. اکنون ۴۵ تا ۹۱ میلی‌ثانیه طول می‌کشند و نتیجهٔ یکسان می‌دهند.

**تازه‌سازی**
- فریم‌ورک تازه‌سازی، M پارتیشن قالب را به‌صورت متن تجزیه می‌کرد. بنابراین حذف ستون باید با یک نام گام دقیق انجام می‌شد و این با شبیه‌سازی فریم‌ورک اثبات شد.

جزئیات در `docs/LESSONS.md` و `patterns/` است.

## شروع سریع

<div dir="ltr">

```powershell
# 0. what is slow for users? (an exported Extended Events or Profiler trace; see docs/TRACING.md)
python -I tools\trace_queries.py .\traces\queries.csv --top 20 --out .\out\trace        # SE/FE split, shapes, measures
python -I tools\trace_processing.py .\traces\refresh.csv --max-parallelism 4            # refresh time per partition

# 1. memory
.\tools\Export-TabularDmvs.ps1 -Server "myssas\tabular" -Database "Sales" -OutDir .\dmv
python -I tools\aggregate_sizes.py .\dmv --top 40
python -I tools\model_lint.py .\model.bim           # or a folder with every database's script

# 2. which columns and measures do the reports use? (a .pbix is a zip)
Expand-Archive "Sales Report.pbix" .\extracted\SalesReport      # rename to .zip first on older PowerShell
python -I tools\report_field_usage.py .\extracted\SalesReport --out .\out\usage.json
python -I tools\column_usage.py .\model.bim .\out\usage.json --sizes .\dmv\column_sizes.csv --out .\out

# 3. is the faster measure really the same?
.\tools\Compare-Measures.ps1 -Server "myssas\tabular" -Database "Sales" -PairsFile .\templates\measure_pairs.example.json
```

</div>

سپس گام‌های ۳ تا ۹ در `docs/PLAYBOOK.md` را دنبال کنید، بستهٔ تغییر را از `templates/change_package.template.md` بسازید و برای تأیید به صاحب مدل بدهید. پیش از آن هیچ چیز اعمال نمی‌شود.

## محتوا

| مسیر | چه چیزی |
|---|---|
| `docs/PLAYBOOK.md` | روند کار: دامنه ← فهرست اجزا ← حافظه ← درستی داده ← میزان استفاده ← کوئری‌ها و DAX ← پردازش ← سرور ← بستهٔ تغییر ← **تأیید** ← استقرار و راستی‌آزمایی ← درس‌ها |
| `docs/TRACING.md` | گرفتن trace (XEvents / Profiler)، خروجی گرفتن، رتبه‌بندی کوئری‌های کند با تفکیک SE/FE، زمان‌سنجی تازه‌سازی برای هر پارتیشن؛ جدول نشانهٔ trace ← علت محتمل |
| `docs/SERVER-CONFIG.md` | محدودیت‌های حافظه، paging، thread poolها، query interleaving، `QueryMemoryLimit`، جدا کردن پردازش از پاسخ به کوئری؛ مقادیر پیش‌فرض هر نسخه با منبع |
| `docs/agent-tooling.md` | دستیار هوش مصنوعی چه کاری را خودش می‌کند و چه کاری منتظر تأیید می‌ماند؛ Power BI Modeling MCP فقط‌خواندنی برای SSAS؛ Tabular Editor CLI (اختیاری) |
| `docs/CHECKLIST.md` | چک‌لیست با منبع (SQLBI، Microsoft Learn، مجموعه‌قواعد BPA)؛ 🧪 یعنی در عمل تأیید شده |
| `docs/LESSONS.md` | درس‌های تاریخ‌دار از بازبینی‌های واقعی، با عبارت‌های عمومی |
| `docs/references.md` | مستندات، مجموعه‌قواعد، ابزارها و مرور skillهای هوش مصنوعی جامعه در این موضوع |
| `patterns/` | بازنویسی‌های DAX با زمان‌سنجی · کدگذاری، IsAvailableInMDX و حجیم شدن dictionary · پارتیشن‌های قالب و فریم‌ورک‌های داخلی تازه‌سازی · یک view منبع برای هر fact (فقط ستون‌های لازم، فقط ردیف‌هایی که گزارش‌ها نشان می‌دهند) |
| `tools/` | PowerShell (ADOMD.NET): خروجی DMV، اجرای DAX، مقایسهٔ A/B دو measure (SHA256 نوع‌دار، timeout)، آزمون آفلاین Tabular Editor. Python (فقط کتابخانهٔ استاندارد): رتبه‌بندی trace کوئری (SE/FE، شکل کوئری، measureها)، خط زمانی trace پردازش، گزارش اندازهٔ VertiPaq، خلاصهٔ مدل، lint ایستای مدل، میزان استفادهٔ فیلدها در PBIX، ماتریس استفادهٔ ستون‌ها، فیلترهای گزارش برای هر fact |
| `templates/` | بستهٔ تغییر (ثبت تأیید)، نشست‌های Extended Events برای کوئری و پردازش، پیکربندی MCP فقط‌خواندنی، اسکریپت تغییر Tabular Editor (idempotent)، توالی پردازش، check sum، جفت measureها، شبیه‌سازی تجزیهٔ فریم‌ورک، view منبع cube، تغییر پارتیشن‌ها به view، مقایسهٔ دو دیتابیس |
| `tests/` | مدل، layout گزارش و traceهای ساختگی، با آزمون ابزارهای usage، lint و trace |
| `evals/evals.json` | درخواست‌های واقعی و رفتار مورد انتظار از skill، از جمله خودداری از پردازش یا استقرار بدون تأیید |
| `AGENTS.md`، `CLAUDE.md`، `.claude/skills/tabular-performance-review/`، `.agents/skills/tabular-performance-review/` | دستورالعمل‌های دستیارهای هوش مصنوعی (دو نسخهٔ skill یکسان‌اند) |

## پیش‌نیازها
- Windows PowerShell 5.1 و ADOMD.NET که همراه SSMS نصب می‌شود. ابزارها SSMS 18 تا 22 را پیدا می‌کنند، یا `-AdomdPath` بدهید.
- Python 3.10 به بالا (فقط کتابخانهٔ استاندارد). ابزارها را با `python -I` اجرا کنید.
- SSMS برای نشست‌های Extended Events و خروجی CSV از فایل‌های `.xel`.
- Tabular Editor 2 یا 3 برای اسکریپت تغییر، و CLI آن برای آزمون آفلاین.

## راستی‌آزمایی‌شده
- `python -I -m unittest discover -s tests` موفق اجرا می‌شود: استخراج فیلدها، تشخیص aliasها، وابستگی‌های زنجیره‌ای measureها، measureهای سطح گزارش، تطبیق بدون حساسیت به حروف، کلیدهای sort-by و relationship، فیلترهای گزارش، بررسی‌های lint مدل، و هر دو تحلیل‌گر trace (Profiler XML، XEvents XML و CSV؛ اجتماع بازه‌های SE، اسکن‌های داخلی، تطبیق نشست و زمان، شکل کوئری، نسبت دادن به measure، فازهای تازه‌سازی، موازی‌سازی و پیشنهادها).
- تحلیل‌گرهای trace فقط روی traceهای ساختگی آزموده شده‌اند؛ خروجی واقعی نسخهٔ SSAS شما ممکن است نام ستون‌ها را متفاوت بنویسد. اگر فایلی تجزیه نشد، فقط سطر عنوان (نه داده) را در یک issue بفرستید.
- `templates/xevents_*.template.xmla` از ساختاری که مایکروسافت مستند کرده پیروی می‌کنند ولی در آزمون‌های این مخزن اجرا نشده‌اند. با اسکریپتی که SSMS برای همان نشست می‌سازد مقایسه کنید.
- `tools/Test-TeScript.ps1` اسکریپت `templates/te_model_changes.template.csx` را روی fixture اجرا می‌کند: ۷ تغییر، سپس ۰.
- `templates/te_model_changes.template.csx` روی `tests/fixtures/demo_model.bim` با TE2 CLI اجرا می‌شود (۷ تغییر) و اجرای دوم ۰ تغییر دارد.
- ابزارهای PowerShell بدون خطا parse می‌شوند و به‌صورت فقط‌خواندنی روی یک نمونهٔ واقعی SSAS 2022 اجرا شده‌اند.

## حریم خصوصی
خروجی‌های DMV، خروجی‌های trace (`.xel`، `.trc` و CSV/XML آن‌ها)، اسکریپت‌های `.bim`/`.xmla`، فایل‌های `.pbix` و layout گزارش‌ها یک مدل واقعی و کاربرانش را توصیف می‌کنند. `.gitignore` آن‌ها را بیرون از git نگه می‌دارد؛ آن‌ها را از issueها و پست‌ها هم دور نگه دارید.

## مجوز
دو مجوز:

- **کد** (اسکریپت‌ها، SQL، ابزارها، آزمون‌ها): MIT. فایل `LICENSE` را ببینید.
- **محتوای نوشتاری** (اسناد Markdown، چک‌لیست‌ها و راهنماها): [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). فایل `LICENSE-docs` را ببینید. می‌توانید آن را کپی و اقتباس کنید، حتی تجاری، به شرط ذکر نام پدیدآورنده همان‌طور که در `README.md` آمده و پیوند به این مخزن.

</div>
