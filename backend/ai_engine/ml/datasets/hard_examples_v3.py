
from __future__ import annotations

from collections import Counter

from ai_engine.agents.schemas import SUPPORTED_AGENT_TYPES
from ai_engine.ml.classification.text_normalizer import normalize_text


HARD_EXAMPLES = [
    # =========================================================
    # GENERAL — 10 samples
    # =========================================================
    {"text": "What are the main differences between open-source and proprietary software?", "label": "general"},
    {"text": "مزایا و معایب استفاده از نرم‌افزارهای متن‌باز چیست؟", "label": "general"},
    {"text": "Explain the concept of cloud computing in simple terms.", "label": "general"},
    {"text": "Explain the role of operating systems in managing computer resources.", "label": "general"},
    {"text": "What is the difference between RAM and storage?", "label": "general"},
    {"text": "تفاوت یادگیری عمیق و یادگیری ماشین چیست؟", "label": "general"},
    {"text": "Explain how encryption works at a high level.", "label": "general"},
    {"text": "هوش مصنوعی چه کاربردهایی در زندگی روزمره دارد؟", "label": "general"},
    {"text": "What should I consider before choosing a programming language?", "label": "general"},
    {"text": "معماری نرم‌افزار چیست و چرا اهمیت دارد؟", "label": "general"},

    # =========================================================
    # RESEARCH — 10 samples
    # =========================================================
    {"text": "Compare recent academic studies on large language model hallucinations.", "label": "research"},
    {"text": "مقالات علمی معتبر درباره کاربرد هوش مصنوعی در تشخیص تقلب پیدا کن", "label": "research"},
    {"text": "Investigate the latest findings about cybersecurity threats.", "label": "research"},
    {"text": "یک بررسی منابع علمی درباره روش‌های تشخیص نفوذ انجام بده", "label": "research"},
    {"text": "Find and compare peer-reviewed papers about federated learning.", "label": "research"},
    {"text": "تحقیقات دانشگاهی درباره تأثیر شبکه‌های عصبی در پزشکی را بررسی کن", "label": "research"},
    {"text": "Identify reliable sources discussing recent advances in quantum computing.", "label": "research"},
    {"text": "برای موضوع پردازش زبان طبیعی منابع پژوهشی معتبر جمع‌آوری کن", "label": "research"},
    {"text": "Analyze the methodology and findings of these scientific papers.", "label": "research"},
    {"text": "یک مرور ادبیات درباره روش‌های ارزیابی مدل‌های یادگیری ماشین تهیه کن", "label": "research"},

    # =========================================================
    # CODING — 10 samples
    # =========================================================
    {"text": "Refactor this Python function to reduce its time complexity.", "label": "coding"},
    {"text": "این الگوریتم را با پیچیدگی زمانی کمتر بازنویسی کن", "label": "coding"},
    {"text": "Write unit tests for this authentication module.", "label": "coding"},
    {"text": "خطای race condition را در این کد پیدا و اصلاح کن", "label": "coding"},
    {"text": "Implement a reusable Django middleware for request logging.", "label": "coding"},
    {"text": "کد پایتون من هنگام اجرای درخواست‌های هم‌زمان خطا می‌دهد، دیباگش کن", "label": "coding"},
    {"text": "Review this function and identify potential memory leaks.", "label": "coding"},
    {"text": "یک API endpoint با اعتبارسنجی ورودی و مدیریت خطا پیاده‌سازی کن", "label": "coding"},
    {"text": "Optimize this SQL query and explain the code changes.", "label": "coding"},
    {"text": "برای این کلاس پایتون تست واحد و تست لبه‌ای بنویس", "label": "coding"},

    # =========================================================
    # CONTENT — 10 samples
    # =========================================================
    {"text": "Write a beginner-friendly tutorial about machine learning.", "label": "content"},
    {"text": "یک داستان کوتاه علمی تخیلی درباره هوش مصنوعی بنویس", "label": "content"},
    {"text": "Create an educational article explaining database indexes.", "label": "content"},
    {"text": "یک متن آموزشی ساده درباره مفاهیم پایگاه داده تولید کن", "label": "content"},
    {"text": "Rewrite this paragraph to make it clearer and more engaging.", "label": "content"},
    {"text": "این متن را خلاصه کن و ساختار آن را برای خوانایی بهتر اصلاح کن", "label": "content"},
    {"text": "Translate this technical documentation into fluent Persian.", "label": "content"},
    {"text": "یک راهنمای گام‌به‌گام برای استفاده از نرم‌افزار بنویس", "label": "content"},
    {"text": "Create a structured FAQ document for a software product.", "label": "content"},
    {"text": "یک متن معرفی حرفه‌ای برای صفحه اصلی یک وب‌سایت بنویس", "label": "content"},

    # =========================================================
    # SOCIAL MEDIA — 10 samples
    # =========================================================
    {"text": "Create a seven-day Instagram content calendar for a technology brand.", "label": "social_media"},
    {"text": "برای معرفی محصول جدید یک کپشن جذاب اینستاگرام بنویس", "label": "social_media"},
    {"text": "Generate a LinkedIn post announcing our company's new service.", "label": "social_media"},
    {"text": "برای کمپین تبلیغاتی شبکه‌های اجتماعی ایده و هشتگ پیشنهاد بده", "label": "social_media"},
    {"text": "Plan a social media campaign to increase engagement.", "label": "social_media"},
    {"text": "برای صفحه اینستاگرام فروشگاه یک برنامه محتوایی هفتگی بساز", "label": "social_media"},
    {"text": "Write three short promotional posts for our product launch.", "label": "social_media"},
    {"text": "یک متن تبلیغاتی کوتاه برای انتشار در کانال تلگرام آماده کن", "label": "social_media"},
    {"text": "Suggest hashtags and post ideas for a cybersecurity awareness campaign.", "label": "social_media"},
    {"text": "برای افزایش تعامل کاربران لینکدین چند ایده پست ارائه بده", "label": "social_media"},

    # =========================================================
    # DATA ANALYSIS — 10 samples
    # =========================================================
    {"text": "Calculate the correlation between customer age and purchase amount in this dataset.", "label": "data_analysis"},
    {"text": "روند تغییرات فروش را از روی داده‌ها تحلیل و در نمودار نمایش بده", "label": "data_analysis"},
    {"text": "Extract descriptive statistics from this table and explain the results.", "label": "data_analysis"},
    {"text": "داده‌های ناقص این مجموعه را شناسایی و الگوی مقادیر گمشده را بررسی کن", "label": "data_analysis"},
    {"text": "Identify outliers in this dataset using statistical methods.", "label": "data_analysis"},
    {"text": "میانگین، میانه و انحراف معیار ستون‌های عددی را محاسبه کن", "label": "data_analysis"},
    {"text": "Compare monthly revenue and identify seasonal patterns.", "label": "data_analysis"},
    {"text": "از روی داده‌های کاربران، گروه‌های رفتاری مشابه را شناسایی کن", "label": "data_analysis"},
    {"text": "Build a visualization showing the distribution of transaction values.", "label": "data_analysis"},
    {"text": "عملکرد دو مدل یادگیری ماشین را با معیارهای آماری مقایسه کن", "label": "data_analysis"},

    # =========================================================
    # FILE MANAGEMENT — 10 samples
    # =========================================================
    {"text": "Find all PDF files modified during the last seven days.", "label": "file_management"},
    {"text": "فایل‌های حجیم‌تر از پانصد مگابایت را در پوشه دانلودها پیدا کن", "label": "file_management"},
    {"text": "Move all PDF documents from nested folders into a single archive directory.", "label": "file_management"},
    {"text": "تمام فایل‌های تکراری این پوشه را شناسایی و فهرست کن", "label": "file_management"},
    {"text": "Rename these image files using their creation dates.", "label": "file_management"},
    {"text": "فایل‌های اکسل را از پوشه‌های مختلف جمع‌آوری و در یک پوشه مرتب کن", "label": "file_management"},
    {"text": "Create a backup copy of the project directory.", "label": "file_management"},
    {"text": "فایل‌های موقت قدیمی را پیدا کن و برای حذف آن‌ها فهرست بساز", "label": "file_management"},
    {"text": "Organize these documents into folders based on their file extensions.", "label": "file_management"},
    {"text": "مسیر و اندازه تمام فایل‌های ویدیویی موجود در این پوشه را استخراج کن", "label": "file_management"},

    # =========================================================
    # AUTOMATION — 10 samples
    # =========================================================
    {"text": "Automatically generate a weekly report every Monday morning.", "label": "automation"},
    {"text": "هر روز ساعت هشت صبح اجرای یک فرایند مشخص را به‌صورت خودکار شروع کن", "label": "automation"},
    {"text": "Create an automated workflow that processes incoming invoices.", "label": "automation"},
    {"text": "بعد از تکمیل هر سفارش، مراحل ثبت و ارسال آن را خودکار اجرا کن", "label": "automation"},
    {"text": "Schedule a recurring task that runs without manual intervention.", "label": "automation"},
    {"text": "اگر فضای دیسک کمتر از ده درصد شد، یک هشدار خودکار ایجاد کن", "label": "automation"},
    {"text": "Automatically synchronize these records every thirty minutes.", "label": "automation"},
    {"text": "یک گردش‌کار زمان‌بندی‌شده برای پاک‌سازی داده‌های موقت بساز", "label": "automation"},
    {"text": "Trigger the deployment pipeline whenever changes are merged into the main branch.", "label": "automation"},
    {"text": "پس از دریافت فایل جدید، آن را اعتبارسنجی و به مرحله بعد منتقل کن", "label": "automation"},

    # =========================================================
    # BROWSER — 10 samples
    # =========================================================
    {"text": "Open the official Django documentation and locate the authentication guide.", "label": "browser"},
    {"text": "وب‌سایت رسمی پایتون را باز کن و آخرین نسخه را پیدا کن", "label": "browser"},
    {"text": "Search the web for the official documentation of scikit-learn.", "label": "browser"},
    {"text": "صفحه قیمت‌گذاری این سرویس را در وب‌سایت رسمی آن پیدا کن", "label": "browser"},
    {"text": "Navigate to the GitHub repository and inspect its release page.", "label": "browser"},
    {"text": "این صفحه وب را باز کن و لینک دانلود فایل راهنما را پیدا کن", "label": "browser"},
    {"text": "Find the contact page on the company's official website.", "label": "browser"},
    {"text": "در وب جستجو کن و صفحه ثبت‌نام این رویداد را باز کن", "label": "browser"},
    {"text": "Open the specified website and extract the links to its documentation pages.", "label": "browser"},
    {"text": "وب‌سایت دانشگاه را باز کن و صفحه شرایط پذیرش را پیدا کن", "label": "browser"},

    # =========================================================
    # COMMUNICATION — 10 samples
    # =========================================================
    {"text": "Send a meeting invitation to the development team for tomorrow at 10 AM.", "label": "communication"},
    {"text": "یک ایمیل رسمی برای درخواست تمدید مهلت پروژه آماده کن", "label": "communication"},
    {"text": "Draft a professional response to this customer complaint.", "label": "communication"},
    {"text": "متن تشکر از همکارم بابت کمکش را بنویس", "label": "communication"},
    {"text": "Prepare a concise message informing the team about the schedule change.", "label": "communication"},
    {"text": "یک پیام محترمانه برای پیگیری وضعیت درخواست استخدام بنویس", "label": "communication"},
    {"text": "Compose an email asking a client to confirm the proposed appointment.", "label": "communication"},
    {"text": "برای استاد دانشگاه یک ایمیل رسمی جهت درخواست جلسه بنویس", "label": "communication"},
    {"text": "Write a polite follow-up message after a job interview.", "label": "communication"},
    {"text": "یک پاسخ حرفه‌ای برای اعلام دریافت و بررسی مدارک مشتری آماده کن", "label": "communication"},
]


def get_hard_examples() -> list[dict[str, str]]:
    """
    Return a copy of the hard-example dataset.
    """
    return [sample.copy() for sample in HARD_EXAMPLES]


def validate_hard_examples() -> dict:
    """
    Validate the hard-example dataset.

    Checks:
        - Dataset is not empty.
        - Every label is supported.
        - Every text is a non-empty string.
        - No normalized duplicate texts exist.
        - All supported classes are represented.
        - Every class has exactly 10 samples.
        - Total dataset size is exactly 100.
    """

    dataset = get_hard_examples()

    errors = []
    normalized_texts = []
    class_counts = Counter()

    if not dataset:
        errors.append("Dataset is empty.")

    for index, sample in enumerate(dataset):
        if not isinstance(sample, dict):
            errors.append(f"Sample {index} is not a dictionary.")
            continue

        text = sample.get("text")
        label = sample.get("label")

        if not isinstance(text, str) or not text.strip():
            errors.append(f"Sample {index} has invalid or empty text.")
            continue

        if not isinstance(label, str) or label not in SUPPORTED_AGENT_TYPES:
            errors.append(f"Sample {index} has unsupported label: {label!r}.")
            continue

        normalized = normalize_text(text)

        if not normalized:
            errors.append(f"Sample {index} becomes empty after normalization.")
            continue

        normalized_texts.append(normalized)
        class_counts[label] += 1

    duplicate_count = len(normalized_texts) - len(set(normalized_texts))

    if duplicate_count:
        errors.append(
            f"Dataset contains {duplicate_count} duplicate normalized texts."
        )

    missing_classes = sorted(
        SUPPORTED_AGENT_TYPES - set(class_counts.keys())
    )

    if missing_classes:
        errors.append(f"Missing classes: {missing_classes}")

    incorrect_class_counts = {
        label: count
        for label, count in class_counts.items()
        if count != 10
    }

    if incorrect_class_counts:
        errors.append(
            f"Each class must have exactly 10 samples: "
            f"{incorrect_class_counts}"
        )

    if len(dataset) != 100:
        errors.append(
            f"Expected exactly 100 samples, found {len(dataset)}."
        )

    return {
        "valid": len(errors) == 0,
        "total_samples": len(dataset),
        "total_classes": len(class_counts),
        "samples_per_class": dict(sorted(class_counts.items())),
        "duplicate_samples": duplicate_count,
        "missing_classes": missing_classes,
        "errors": errors,
    }
