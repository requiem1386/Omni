
from __future__ import annotations

from collections import Counter

from ai_engine.agents.schemas import SUPPORTED_AGENT_TYPES
from ai_engine.ml.classification.text_normalizer import normalize_text


EXTERNAL_EVALUATION_DATASET = [
    # --------------------------------------------------
    # AUTOMATION - 10
    # --------------------------------------------------
    {"text": "هر روز ساعت شش صبح گزارش فروش را تولید و ذخیره کن", "label": "automation"},
    {"text": "بعد از دریافت ایمیل جدید، فایل پیوست را خودکار دانلود کن", "label": "automation"},
    {"text": "این فرایند را هر جمعه به صورت خودکار اجرا کن", "label": "automation"},
    {"text": "وقتی پشتیبان‌گیری تمام شد سیستم را خاموش کن", "label": "automation"},
    {"text": "برای اجرای خودکار این وظیفه یک زمان‌بندی بساز", "label": "automation"},
    {"text": "Automatically run the backup process every night.", "label": "automation"},
    {"text": "Create an automated workflow for processing incoming files.", "label": "automation"},
    {"text": "Run this task every Monday without manual intervention.", "label": "automation"},
    {"text": "Trigger the next operation when the previous task finishes.", "label": "automation"},
    {"text": "Schedule a recurring job to clean temporary files.", "label": "automation"},

    # --------------------------------------------------
    # BROWSER - 10
    # --------------------------------------------------
    {"text": "صفحه اصلی وب‌سایت پایتون را در مرورگر باز کن", "label": "browser"},
    {"text": "آدرس این سایت را باز کن و عنوان صفحه را استخراج کن", "label": "browser"},
    {"text": "در اینترنت دنبال وب‌سایت رسمی شرکت بگرد", "label": "browser"},
    {"text": "صفحات باز مرورگر را بررسی کن و لینک‌ها را استخراج کن", "label": "browser"},
    {"text": "وارد وب‌سایت شو و صفحه تماس با ما را پیدا کن", "label": "browser"},
    {"text": "Open the official Django documentation website.", "label": "browser"},
    {"text": "Visit this webpage and extract all available links.", "label": "browser"},
    {"text": "Search the web for the official company homepage.", "label": "browser"},
    {"text": "Open the product page and read its displayed price.", "label": "browser"},
    {"text": "Navigate to the website and capture the page title.", "label": "browser"},

    # --------------------------------------------------
    # CODING - 10
    # --------------------------------------------------
    {"text": "یک کلاس پایتون برای مدیریت کاربران پیاده‌سازی کن", "label": "coding"},
    {"text": "خطای این کد را پیدا کن و اصلاحش کن", "label": "coding"},
    {"text": "برای این API یک تست واحد بنویس", "label": "coding"},
    {"text": "ساختار این کد پایتون را به چند تابع مستقل و قابل‌آزمایش تقسیم کن", "label": "coding"},
    {"text": "یک تابع بازگشتی برای محاسبه فاکتوریل بنویس", "label": "coding"},
    {"text": "Implement a REST API endpoint using Django.", "label": "coding"},
    {"text": "Refactor this Python function to improve its performance.", "label": "coding"},
    {"text": "Find and fix the syntax errors in this source code.", "label": "coding"},
    {"text": "Add input validation and exception handling to this Flask data-import routine.", "label": "coding"},
    {"text": "Trace a Python generator and fix its unexpected termination behavior.", "label": "coding"},

    # --------------------------------------------------
    # COMMUNICATION - 10
    # --------------------------------------------------
    {"text": "یک ایمیل برای درخواست مرخصی به مدیرم بنویس", "label": "communication"},
    {"text": "به این پیام مشتری یک پاسخ محترمانه بده", "label": "communication"},
    {"text": "یک نامه رسمی برای پیگیری درخواست استخدام آماده کن", "label": "communication"},
    {"text": "برای مشتری بابت تأخیر در پاسخ‌گویی یک عذرخواهی رسمی بنویس", "label": "communication"},
    {"text": "یک پیام یادآوری جلسه برای اعضای تیم آماده کن", "label": "communication"},
    {"text": "Draft a professional email to request a meeting.", "label": "communication"},
    {"text": "Write a polite reply to this customer complaint.", "label": "communication"},
    {"text": "Prepare a formal letter to the department manager.", "label": "communication"},
    {"text": "Send a short thank-you message to my colleague.", "label": "communication"},
    {"text": "Write a response to confirm the appointment.", "label": "communication"},

    # --------------------------------------------------
    # CONTENT - 10
    # --------------------------------------------------
    {"text": "برای یک محصول نرم‌افزاری متن راهنمای شروع سریع تهیه کن", "label": "content"},
    {"text": "این پاراگراف را خلاصه و روان‌تر کن", "label": "content"},
    {"text": "یک متن آموزشی درباره مفاهیم پایگاه داده تولید کن", "label": "content"},
    {"text": "این متن انگلیسی را به فارسی ترجمه کن", "label": "content"},
    {"text": "برای این موضوع یک راهنمای گام به گام بنویس", "label": "content"},
    {"text": "Turn these technical notes into an onboarding handbook for new employees.", "label": "content"},
    {"text": "Rewrite this paragraph in a more professional tone.", "label": "content"},
    {"text": "Summarize this document in five bullet points.", "label": "content"},
    {"text": "Translate the following article into Persian.", "label": "content"},
    {"text": "Create an educational explanation of database indexes.", "label": "content"},

    # --------------------------------------------------
    # DATA ANALYSIS - 10
    # --------------------------------------------------
    {"text": "میانگین درآمد ماهانه مشتریان را از فایل CSV محاسبه کن", "label": "data_analysis"},
    {"text": "روند تغییرات فروش را در نمودار نمایش بده", "label": "data_analysis"},
    {"text": "مقادیر پرت را در مجموعه داده شناسایی کن", "label": "data_analysis"},
    {"text": "همبستگی بین سن و درآمد کاربران را محاسبه کن", "label": "data_analysis"},
    {"text": "آمار توصیفی این جدول را استخراج کن", "label": "data_analysis"},
    {"text": "Analyze the customer dataset and calculate average spending.", "label": "data_analysis"},
    {"text": "Find outliers in this numerical dataset.", "label": "data_analysis"},
    {"text": "Calculate the correlation between sales and advertising costs.", "label": "data_analysis"},
    {"text": "Generate a chart showing monthly revenue trends.", "label": "data_analysis"},
    {"text": "Compare the statistical distributions of these two datasets.", "label": "data_analysis"},

    # --------------------------------------------------
    # FILE MANAGEMENT - 10
    # --------------------------------------------------
    {"text": "فایل‌های PDF را از پوشه دانلود به پوشه اسناد منتقل کن", "label": "file_management"},
    {"text": "نام تمام فایل‌های موجود در این مسیر را فهرست کن", "label": "file_management"},
    {"text": "فایل‌های تکراری این پوشه را پیدا کن", "label": "file_management"},
    {"text": "نام فایل‌های عکس را بر اساس تاریخ مرتب کن", "label": "file_management"},
    {"text": "یک پوشه جدید برای فایل‌های پروژه بساز", "label": "file_management"},
    {"text": "Move all PDF files into the documents folder.", "label": "file_management"},
    {"text": "List every file inside the specified directory.", "label": "file_management"},
    {"text": "Find duplicate files and report their locations.", "label": "file_management"},
    {"text": "Rename these files using their creation dates.", "label": "file_management"},
    {"text": "Create a new directory for archived project files.", "label": "file_management"},

    # --------------------------------------------------
    # GENERAL - 10
    # --------------------------------------------------
    {"text": "تفاوت هوش مصنوعی و یادگیری ماشین چیست؟", "label": "general"},
    {"text": "برای یادگیری برنامه‌نویسی از کجا شروع کنم؟", "label": "general"},
    {"text": "رایانش ابری به چه معناست؟", "label": "general"},
    {"text": "مزایای استفاده از نرم‌افزارهای متن‌باز چیست؟", "label": "general"},
    {"text": "چرا امنیت اطلاعات در اینترنت اهمیت دارد؟", "label": "general"},
    {"text": "Explain the difference between AI and machine learning.", "label": "general"},
    {"text": "What is cloud computing?", "label": "general"},
    {"text": "How does a relational database work?", "label": "general"},
    {"text": "What are the benefits of open-source software?", "label": "general"},
    {"text": "Explain the concept of object-oriented programming.", "label": "general"},

    # --------------------------------------------------
    # RESEARCH - 10
    # --------------------------------------------------
    {"text": "تحقیقات علمی درباره کاربرد یادگیری عمیق در پزشکی را بررسی کن", "label": "research"},
    {"text": "چند مقاله معتبر درباره امنیت شبکه پیدا و مقایسه کن", "label": "research"},
    {"text": "شواهد علمی درباره تأثیر هوش مصنوعی بر بازار کار را بررسی کن", "label": "research"},
    {"text": "تاریخچه و روند پیشرفت رایانش کوانتومی را با منابع معتبر تحلیل کن", "label": "research"},
    {"text": "مطالعات منتشرشده درباره معماری میکروسرویس را مقایسه کن", "label": "research"},
    {"text": "Research recent scientific publications about neural networks.", "label": "research"},
    {"text": "Compare academic studies on renewable energy technologies.", "label": "research"},
    {"text": "Synthesize peer-reviewed findings on privacy-preserving machine learning.", "label": "research"},
    {"text": "Find reliable research papers about reinforcement learning.", "label": "research"},
    {"text": "Review the scientific evidence on large language models.", "label": "research"},

    # --------------------------------------------------
    # SOCIAL MEDIA - 10
    # --------------------------------------------------
    {"text": "برای صفحه اینستاگرام یک کپشن جذاب درباره برنامه‌نویسی بنویس", "label": "social_media"},
    {"text": "برای کانال تلگرامم یک تقویم محتوایی طراحی کن", "label": "social_media"},
    {"text": "پنج ایده برای پست لینکدین درباره هوش مصنوعی پیشنهاد بده", "label": "social_media"},
    {"text": "یک متن تبلیغاتی برای انتشار در شبکه‌های اجتماعی آماده کن", "label": "social_media"},
    {"text": "برای ویدیوی یوتیوب عنوان و توضیحات جذاب بنویس", "label": "social_media"},
    {"text": "Create an Instagram caption for a technology post.", "label": "social_media"},
    {"text": "Plan a weekly content calendar for my Telegram channel.", "label": "social_media"},
    {"text": "Suggest LinkedIn post ideas for a software developer.", "label": "social_media"},
    {"text": "Write promotional copy for a social media campaign.", "label": "social_media"},
    {"text": "Create a YouTube title and description for this video.", "label": "social_media"},
]


def get_external_evaluation_dataset() -> list[dict[str, str]]:
    """Return a copy of the external evaluation dataset."""
    return [item.copy() for item in EXTERNAL_EVALUATION_DATASET]


def validate_external_dataset() -> dict:
    """
    Validate the external evaluation dataset.

    Checks:
        - Exactly 100 samples.
        - All supported classes are represented.
        - Exactly 10 samples per class.
        - Every sample has valid text and label.
        - No normalized duplicate texts exist.
    """

    dataset = get_external_evaluation_dataset()

    errors = []
    normalized_texts = []
    class_counts = Counter()

    for index, item in enumerate(dataset):
        if not isinstance(item, dict):
            errors.append(f"Sample {index} is not a dictionary.")
            continue

        text = item.get("text")
        label = item.get("label")

        if not isinstance(text, str) or not text.strip():
            errors.append(f"Sample {index} has invalid text.")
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

    duplicate_count = (
        len(normalized_texts) - len(set(normalized_texts))
    )

    if duplicate_count:
        errors.append(
            f"Dataset contains {duplicate_count} duplicate normalized texts."
        )

    missing_classes = sorted(
        SUPPORTED_AGENT_TYPES - set(class_counts)
    )

    if missing_classes:
        errors.append(f"Missing classes: {missing_classes}")

    incorrect_class_counts = {
        label: class_counts.get(label, 0)
        for label in sorted(SUPPORTED_AGENT_TYPES)
        if class_counts.get(label, 0) != 10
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
        "incorrect_class_counts": incorrect_class_counts,
        "invalid_samples": len(errors),
        "errors": errors,
    }
