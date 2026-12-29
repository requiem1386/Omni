
from __future__ import annotations

from collections import Counter

from ai_engine.agents.schemas import SUPPORTED_AGENT_TYPES
from ai_engine.ml.classification.text_normalizer import normalize_text


EXPECTED_TOTAL_SAMPLES = 100
EXPECTED_CLASSES = 10
EXPECTED_SAMPLES_PER_CLASS = 10


HARD_EXAMPLES_V4 = [
    # =========================================================
    # GENERAL
    # =========================================================
    {
    "text": "Explain how an operating system manages CPU scheduling and running processes.",
    "label": "general",
},
    {"text": "تفاوت سیستم‌عامل و نرم‌افزار کاربردی چیست؟", "label": "general"},
    {"text": "Explain how the internet works in simple terms.", "label": "general"},
    {"text": "رایانش ابری چه کاربردهایی در زندگی روزمره دارد؟", "label": "general"},
    {"text": "What is the difference between artificial intelligence and machine learning?", "label": "general"},
    {"text": "مفهوم متن‌باز بودن یک نرم‌افزار را توضیح بده", "label": "general"},
    {"text": "Why do computers use binary numbers?", "label": "general"},
    {"text": "شبکه کامپیوتری چیست و چه انواعی دارد؟", "label": "general"},
    {"text": "Explain the purpose of an operating system kernel.", "label": "general"},
    {"text": "مفهوم احراز هویت و تفاوت آن با مجوز دسترسی چیست؟", "label": "general"},

    # =========================================================
    # RESEARCH
    # =========================================================
    {"text": "Compare recent academic approaches to detecting phishing attacks.", "label": "research"},
    {"text": "برای بررسی علمی تأثیر یادگیری عمیق بر تشخیص بیماری‌ها منابع معتبر پیدا کن", "label": "research"},
    {"text": "Investigate the advantages and limitations of federated learning using published studies.", "label": "research"},
    {"text": "مطالعات معتبر درباره مصرف انرژی مراکز داده را جمع‌آوری و مقایسه کن", "label": "research"},
    {"text": "Find peer-reviewed papers comparing transformer and recurrent neural network architectures.", "label": "research"},
    {"text": "روندهای پژوهشی جدید در امنیت زنجیره تأمین نرم‌افزار را بررسی کن", "label": "research"},
    {"text": "Analyze the evidence presented in these scientific papers and identify conflicting findings.", "label": "research"},
    {"text": "منابع دانشگاهی درباره روش‌های ارزیابی کیفیت مدل‌های زبانی را بررسی کن", "label": "research"},
    {"text": "Research the historical development of distributed database systems.", "label": "research"},
    {"text": "یک مرور ادبیات درباره کاربرد یادگیری ماشین در پیش‌بینی تقاضا تهیه کن", "label": "research"},

    # =========================================================
    # CODING
    # =========================================================
    {"text": "Implement a thread-safe cache in Python with an expiration policy.", "label": "coding"},
    {"text": "این تابع پایتون را طوری تغییر بده که ورودی‌های نامعتبر را مدیریت کند", "label": "coding"},
    {"text": "Find and fix the SQL injection vulnerability in this Django view.", "label": "coding"},
    {"text": "برای این API در جنگو احراز هویت مبتنی بر توکن پیاده‌سازی کن", "label": "coding"},
    {"text": "Write an asynchronous Python function that retries failed HTTP requests.", "label": "coding"},
    {"text": "این کد را به چند ماژول مستقل با وابستگی کمتر تقسیم کن", "label": "coding"},
    {"text": "Implement a custom permission class in Django REST Framework.", "label": "coding"},
    {"text": "خطای مدیریت حافظه در این قطعه کد را پیدا کن و اصلاحش کن", "label": "coding"},
    {"text": "Create a database migration and update the corresponding Django model.", "label": "coding"},
    {"text": "برای این الگوریتم پیچیدگی زمانی و حافظه‌ای را بهبود بده و کد اصلاح‌شده را بنویس", "label": "coding"},

    # =========================================================
    # CONTENT
    # =========================================================
    {"text": "Turn the supplied technical notes into a detailed chapter for a user manual.", "label": "content"},
    {"text": "این متن دانشگاهی را بدون تغییر مفهوم، روان‌تر و منسجم‌تر بازنویسی کن", "label": "content"},
    {"text": "Write a fictional short story about a city where nobody can use the internet.", "label": "content"},
    {"text": "از اطلاعات ارائه‌شده یک گزارش مدیریتی با مقدمه و نتیجه‌گیری تهیه کن", "label": "content"},
    {"text": "Proofread this document and correct its punctuation, grammar, and sentence structure.", "label": "content"},
    {"text": "این راهنمای فنی را به فارسی دقیق و قابل فهم ترجمه کن", "label": "content"},
    {"text": "Create a glossary of technical terms from the supplied documentation.", "label": "content"},
    {"text": "محتوای این فایل را در قالب یک راهنمای آموزشی مرحله‌به‌مرحله تنظیم کن", "label": "content"},
    {"text": "Rewrite this business report in a concise executive-summary format.", "label": "content"},
    {"text": "برای این موضوع یک متن توضیحی مستقل با مثال‌های قابل فهم تولید کن", "label": "content"},

    # =========================================================
    # SOCIAL MEDIA
    # =========================================================
    {"text": "Create an Instagram carousel explaining five practical cybersecurity tips.", "label": "social_media"},
    {"text": "برای معرفی قابلیت جدید محصول، مجموعه استوری اینستاگرام طراحی کن", "label": "social_media"},
    {"text": "Write a LinkedIn post encouraging software developers to join our webinar.", "label": "social_media"},
    {"text": "برای کمپین آگاهی‌رسانی امنیت سایبری، هشتگ و ایده پست پیشنهاد بده", "label": "social_media"},
    {"text": "Develop a month-long TikTok content strategy for a technology channel.", "label": "social_media"},
    {"text": "برای افزایش کامنت‌های صفحه اینستاگرام چند سؤال تعاملی طراحی کن", "label": "social_media"},
    {"text": "Prepare a YouTube community poll to learn what tutorials followers want next.", "label": "social_media"},
    {"text": "برای رونمایی محصول در لینکدین، متن پست و فراخوان اقدام بنویس", "label": "social_media"},
    {"text": "Suggest a series of short-form video ideas for a software company's social accounts.", "label": "social_media"},
    {"text": "برای کانال تلگرام یک برنامه انتشار هفتگی همراه با موضوع هر پست بساز", "label": "social_media"},

    # =========================================================
    # DATA ANALYSIS
    # =========================================================
    {"text": "Calculate the correlation between customer age and monthly spending in this dataset.", "label": "data_analysis"},
    {"text": "داده‌های فروش را بر اساس منطقه گروه‌بندی کن و میانگین درآمد را محاسبه کن", "label": "data_analysis"},
    {"text": "Detect outliers in the uploaded numerical dataset and report their positions.", "label": "data_analysis"},
    {"text": "روند ماهانه نرخ خطای سرور را محاسبه و با ماه قبل مقایسه کن", "label": "data_analysis"},
    {"text": "Build a regression model to estimate house prices from the provided features.", "label": "data_analysis"},
    {"text": "توزیع مقادیر گمشده در ستون‌های این جدول را تحلیل کن", "label": "data_analysis"},
    {"text": "Compare conversion rates across the three marketing experiment groups.", "label": "data_analysis"},
    {"text": "از داده‌های تراکنش، مشتریان با بیشترین مجموع خرید را استخراج کن", "label": "data_analysis"},
    {"text": "Evaluate the classification model using precision, recall, and a confusion matrix.", "label": "data_analysis"},
    {"text": "رابطه بین ساعات مطالعه و نمرات دانشجویان را با تحلیل آماری بررسی کن", "label": "data_analysis"},

    # =========================================================
    # FILE MANAGEMENT
    # =========================================================
    {"text": "Move all PDF invoices from the downloads folder into the finance archive.", "label": "file_management"},
    {"text": "فایل‌های تکراری این پوشه را شناسایی کن و فهرست آن‌ها را نمایش بده", "label": "file_management"},
    {"text": "Rename these project documents using their creation dates and existing filenames.", "label": "file_management"},
    {"text": "محتویات چند فایل متنی را در یک فایل خروجی ادغام کن", "label": "file_management"},
    {"text": "Extract the contents of this ZIP archive into a new directory.", "label": "file_management"},
    {"text": "فایل‌های حجیم‌تر از پانصد مگابایت را در این مسیر پیدا کن", "label": "file_management"},
    {"text": "Organize these images into folders based on their file extensions.", "label": "file_management"},
    {"text": "فهرست فایل‌های یک پوشه را همراه با اندازه و تاریخ آخرین تغییر استخراج کن", "label": "file_management"},
    {"text": "Copy the selected configuration files into the deployment backup directory.", "label": "file_management"},
    {"text": "پسوند فایل‌های انتخاب‌شده را طبق یک الگوی مشخص تغییر بده", "label": "file_management"},

    # =========================================================
    # AUTOMATION
    # =========================================================
    {"text": "Whenever a new support ticket arrives, assign it to the appropriate processing queue.", "label": "automation"},
    {"text": "هر روز ساعت مشخصی گزارش پایگاه داده را تولید و در مسیر تعیین‌شده ذخیره کن", "label": "automation"},
    {"text": "Create a workflow that retries a failed task three times before marking it for review.", "label": "automation"},
    {"text": "پس از موفقیت مرحله پرداخت، فرایند صدور فاکتور را به‌صورت خودکار اجرا کن", "label": "automation"},
    {"text": "Run a scheduled health check every thirty minutes and trigger recovery when necessary.", "label": "automation"},
    {"text": "وقتی فضای دیسک از حد تعیین‌شده کمتر شد، پاک‌سازی خودکار را آغاز کن", "label": "automation"},
    {"text": "Automatically execute the data import workflow whenever a new CSV file appears.", "label": "automation"},
    {"text": "پس از پایان پردازش هر سفارش، وضعیت آن را تغییر بده و مرحله بعد را شروع کن", "label": "automation"},
    {"text": "Schedule a recurring workflow that checks certificate expiration and creates renewal tasks.", "label": "automation"},
    {"text": "اگر اجرای یک وظیفه ناموفق بود، آن را ثبت کن و پس از فاصله زمانی مشخص دوباره اجرا کن", "label": "automation"},

    # =========================================================
    # BROWSER
    # =========================================================
    {"text": "Open the official documentation page and locate the section about API authentication.", "label": "browser"},
    {"text": "در وب‌سایت رسمی دانشگاه، صفحه شرایط پذیرش دانشجویان بین‌المللی را پیدا کن", "label": "browser"},
    {"text": "Search the web for the official release notes of the latest Django version.", "label": "browser"},
    {"text": "صفحه قیمت‌گذاری سه سرویس ابری را باز کن و اطلاعات نمایش‌داده‌شده را استخراج کن", "label": "browser"},
    {"text": "Navigate to the specified website and download its publicly available user guide.", "label": "browser"},
    {"text": "در سایت فروشنده، صفحه مشخصات فنی این مدل لپ‌تاپ را پیدا کن", "label": "browser"},
    {"text": "Find the contact page on the company's official website and report its published email address.", "label": "browser"},
    {"text": "در چند صفحه وب مشخص، عبارت مربوط به سیاست حفظ حریم خصوصی را جست‌وجو کن", "label": "browser"},
    {"text": "Open the provided URL, follow the documentation links, and locate the installation instructions.", "label": "browser"},
    {"text": "آخرین اطلاعیه منتشرشده در وب‌سایت رسمی سازمان را پیدا و نشانی صفحه آن را ارائه کن", "label": "browser"},

    # =========================================================
    # COMMUNICATION
    # =========================================================
    {"text": "Draft an email to a supplier asking for an updated delivery estimate.", "label": "communication"},
    {"text": "برای مشتری ایمیلی بنویس و درباره جزئیات ناقص سفارش او سؤال کن", "label": "communication"},
    {"text": "Prepare a diplomatic reply to a colleague who disagrees with the proposed project plan.", "label": "communication"},
    {"text": "یک پیام رسمی برای اطلاع‌رسانی تغییر مسئولیت‌ها به اعضای تیم آماده کن", "label": "communication"},
    {"text": "Write a follow-up email asking the recruiter about the status of my application.", "label": "communication"},
    {"text": "برای استاد راهنما ایمیلی بنویس و درخواست بازخورد درباره پایان‌نامه کن", "label": "communication"},
    {"text": "Compose a professional apology to a client for a delayed response.", "label": "communication"},
    {"text": "یک پاسخ محترمانه برای رد پیشنهاد همکاری تجاری آماده کن", "label": "communication"},
    {"text": "Draft a message to the project team requesting confirmation of their availability.", "label": "communication"},
    {"text": "برای مدیر شرکت نامه‌ای رسمی درباره درخواست تمدید مهلت تحویل پروژه بنویس", "label": "communication"},
]


class HardExamplesV4Error(Exception):
    """Raised when the v4 hard examples dataset is invalid."""


def get_hard_examples_v4() -> list[dict[str, str]]:
    return [sample.copy() for sample in HARD_EXAMPLES_V4]


def validate_hard_examples_v4() -> dict:
    dataset = get_hard_examples_v4()
    errors = []
    normalized_texts = []
    class_counts = Counter()
    invalid_samples = 0

    if not dataset:
        errors.append("Hard examples v4 dataset is empty.")

    for index, sample in enumerate(dataset):
        if not isinstance(sample, dict):
            errors.append(f"Sample {index} is not a dictionary.")
            invalid_samples += 1
            continue

        text = sample.get("text")
        label = sample.get("label")

        if not isinstance(text, str) or not text.strip():
            errors.append(f"Sample {index} has invalid or empty text.")
            invalid_samples += 1
            continue

        if not isinstance(label, str):
            errors.append(f"Sample {index} has an invalid label type.")
            invalid_samples += 1
            continue

        if label not in SUPPORTED_AGENT_TYPES:
            errors.append(f"Sample {index} has unsupported label: {label!r}.")
            invalid_samples += 1
            continue

        normalized = normalize_text(text)

        if not normalized:
            errors.append(f"Sample {index} becomes empty after normalization.")
            invalid_samples += 1
            continue

        normalized_texts.append(normalized)
        class_counts[label] += 1

    duplicate_count = len(normalized_texts) - len(set(normalized_texts))

    if duplicate_count:
        errors.append(
            f"Found {duplicate_count} duplicate normalized samples."
        )

    missing_classes = sorted(
        SUPPORTED_AGENT_TYPES - set(class_counts.keys())
    )

    if missing_classes:
        errors.append(f"Missing supported classes: {missing_classes}")

    incorrect_class_counts = {
        label: class_counts.get(label, 0)
        for label in sorted(SUPPORTED_AGENT_TYPES)
        if class_counts.get(label, 0) != EXPECTED_SAMPLES_PER_CLASS
    }

    if incorrect_class_counts:
        errors.append(
            "Incorrect samples per class: "
            f"{incorrect_class_counts}"
        )

    if len(dataset) != EXPECTED_TOTAL_SAMPLES:
        errors.append(
            f"Expected {EXPECTED_TOTAL_SAMPLES} samples, "
            f"found {len(dataset)}."
        )

    if len(SUPPORTED_AGENT_TYPES) != EXPECTED_CLASSES:
        errors.append(
            f"Expected {EXPECTED_CLASSES} supported classes, "
            f"found {len(SUPPORTED_AGENT_TYPES)}."
        )

    return {
        "valid": len(errors) == 0,
        "total_samples": len(dataset),
        "total_classes": len(class_counts),
        "samples_per_class": dict(sorted(class_counts.items())),
        "duplicate_samples": duplicate_count,
        "invalid_samples": invalid_samples,
        "missing_classes": missing_classes,
        "incorrect_class_counts": incorrect_class_counts,
        "errors": errors,
    }
