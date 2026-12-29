from __future__ import annotations

from collections import Counter

from ai_engine.agents.schemas import SUPPORTED_AGENT_TYPES


"""
OMNI AI - Bilingual Agent Intent Dataset

Version: 2.1.0
Total samples: 240
Classes: 10
Samples per class: 20

This dataset is intended for initial ML development.
It requires further expansion and independent validation
before production deployment.
"""


AGENT_INTENT_DATA = (

    # =========================================================
    # GENERAL - 24 samples
    # =========================================================

    ("هوش مصنوعی چیست و چگونه کار می‌کند؟", "general"),
    ("تفاوت یادگیری ماشین و یادگیری عمیق را توضیح بده", "general"),
    ("برای شروع برنامه نویسی چه مسیری را پیشنهاد می‌کنی؟", "general"),
    ("می‌توانی درباره رایانش ابری اطلاعات بدهی؟", "general"),
    ("What is artificial intelligence and how does it work?", "general"),
    ("Explain the difference between machine learning and deep learning.", "general"),
    ("What should I learn before starting software development?", "general"),
    ("Can you explain the concept of cloud computing?", "general"),
    ("مفهوم اینترنت اشیا را به زبان ساده توضیح بده", "general"),
    ("تفاوت نرم افزار متن باز و تجاری چیست؟", "general"),
    ("چرا امنیت اطلاعات در دنیای دیجیتال اهمیت دارد؟", "general"),
    ("معماری کامپیوتر به چه معناست؟", "general"),
    ("What are the main differences between RAM and ROM?", "general"),
    ("Explain how the internet works at a high level.", "general"),
    ("What is the purpose of an operating system?", "general"),
    ("How does blockchain technology work?", "general"),
    ("Explain the difference between hardware and software.", "general"),
    ("What are the basic concepts of object oriented programming?", "general"),
    ("رایانش لبه‌ای چیست و چه کاربردی دارد؟", "general"),
    ("مفهوم API را با یک مثال ساده توضیح بده", "general"),
    ("به زبان ساده توضیح بده تفاوت سیستم‌عامل و نرم‌افزار کاربردی چیست", "general"),
    ("Explain what a database is and why applications use one.", "general"),
    ("رایانش ابری چه تفاوتی با ذخیره‌سازی محلی دارد؟", "general"),
    ("What is the role of an API in software systems?", "general"),

    # =========================================================
    # RESEARCH - 24 samples
    # =========================================================

    ("درباره کاربرد شبکه‌های عصبی در پزشکی تحقیق کن", "research"),
    ("چند منبع علمی معتبر درباره یادگیری تقویتی پیدا کن", "research"),
    ("تاریخچه توسعه زبان‌های برنامه نویسی را با تکیه بر منابع معتبر بررسی کن", "research"),
    ("مزایا و معایب معماری میکروسرویس را با منابع بررسی کن", "research"),
    ("Research recent applications of neural networks in healthcare.", "research"),
    ("Find academic sources about reinforcement learning.", "research"),
    ("Find and summarize historical sources about the evolution of programming languages.", "research"),
    ("Compare microservices architectures using reliable sources.", "research"),
    ("بررسی کن که مدل‌های زبانی بزرگ چگونه توسعه پیدا کردند", "research"),
    ("مقالات جدید درباره تشخیص تقلب با یادگیری ماشین را پیدا کن", "research"),
    ("یک بررسی جامع درباره الگوریتم‌های خوشه‌بندی انجام بده", "research"),
    ("مطالعات علمی مرتبط با امنیت سایبری در اینترنت اشیا را جمع‌آوری کن", "research"),
    ("Investigate recent research on autonomous AI agents.", "research"),
    ("Find peer-reviewed papers about explainable artificial intelligence.", "research"),
    ("Conduct a literature review on graph neural networks.", "research"),
    ("Compare published studies on federated learning.", "research"),
    ("بررسی تاریخی تحول پایگاه‌های داده رابطه‌ای را انجام بده", "research"),
    ("منابع دانشگاهی درباره پردازش زبان طبیعی پیدا کن", "research"),
    ("Review published papers about explainable AI and summarize their findings.", "research"),
    ("Find credible studies about software defect prediction.", "research"),
    ("Find peer-reviewed studies comparing supervised and unsupervised learning methods.", "research"),
    ("منابع پژوهشی معتبر درباره امنیت مدل‌های زبانی را جمع‌آوری و مقایسه کن", "research"),
    ("Conduct a literature review on privacy-preserving machine learning.", "research"),
    ("بر اساس مقالات علمی، روندهای پژوهش در عامل‌های هوشمند را بررسی کن", "research"),

    # =========================================================
    # CODING - 24 samples
    # =========================================================

    ("یک تابع پایتون برای مرتب کردن اعداد بنویس", "coding"),
    ("کد این برنامه را دیباگ کن و خطاهایش را برطرف کن", "coding"),
    ("برای این کلاس پایتون تست واحد بنویس", "coding"),
    ("ساختار این کد را بازنویسی و بهینه کن", "coding"),
    ("Write a Python function that sorts a list of numbers.", "coding"),
    ("Debug this Django application and fix the exception.", "coding"),
    ("Create unit tests for this Python class.", "coding"),
    ("Refactor this code to improve readability and performance.", "coding"),
    ("یک API با استفاده از Django REST Framework پیاده‌سازی کن", "coding"),
    ("برای این پروژه یک الگوریتم جستجوی دودویی بنویس", "coding"),
    ("خطای اجرای این کد جاوااسکریپت را پیدا کن", "coding"),
    ("یک کلاس برای مدیریت کاربران در پایتون طراحی کن", "coding"),
    ("Implement a binary search algorithm in Python.", "coding"),
    ("Write a REST API endpoint using Django REST Framework.", "coding"),
    ("Review this function and identify potential bugs.", "coding"),
    ("Optimize this SQL query for better performance.", "coding"),
    ("Create a Python decorator for measuring execution time.", "coding"),
    ("Implement authentication middleware in Django.", "coding"),
    ("کد مربوط به اتصال به پایگاه داده را اصلاح کن", "coding"),
    ("یک اسکریپت پایتون برای پردازش فایل JSON بنویس", "coding"),
    ("یک تابع پایتون بنویس که داده‌های ورودی را اعتبارسنجی کند", "coding"),
    ("Implement pagination in a Django REST Framework endpoint.", "coding"),
    ("برای این ماژول یک تست خودکار با pytest پیاده‌سازی کن", "coding"),
    ("Fix the type errors in this Python code and show the corrected implementation.", "coding"),

    # =========================================================
    # CONTENT - 24 samples
    # =========================================================

    ("یک مقاله آموزشی درباره امنیت سایبری بنویس", "content"),
    ("این متن را به شکل حرفه‌ای بازنویسی کن", "content"),
    ("یک خلاصه از این گزارش تهیه کن", "content"),
    ("متن زیر را از فارسی به انگلیسی ترجمه کن", "content"),
    ("Write an educational article about cybersecurity.", "content"),
    ("Rewrite this paragraph in a professional tone.", "content"),
    ("Summarize the following report.", "content"),
    ("Translate this document from English to Persian.", "content"),
    ("یک متن آموزشی درباره الگوریتم‌های مرتب‌سازی تهیه کن", "content"),
    ("این پاراگراف را از نظر نگارشی اصلاح کن", "content"),
    ("برای این موضوع یک مقدمه دانشگاهی بنویس", "content"),
    ("متن طولانی زیر را به چند بخش خلاصه تبدیل کن", "content"),
    ("Write a detailed tutorial about Python programming.", "content"),
    ("Edit this text for grammar, spelling, clarity, and writing style.", "content"),
    ("Turn these notes into a well-structured article with headings and paragraphs.", "content"),
    ("Write a concluding section for this technical report using the provided material.", "content"),
    ("Translate this technical manual into English.", "content"),
    ("Rewrite this document to make it easier to understand.", "content"),
    ("یک توضیح جامع درباره معماری نرم افزار بنویس", "content"),
    ("این متن تخصصی را به زبان ساده تبدیل کن", "content"),
    ("این متن را خلاصه و با تیترهای مناسب برای انتشار در وبلاگ بازنویسی کن", "content"),
    ("Write a step-by-step user guide based only on the supplied product notes.", "content"),
    ("این پاراگراف را از نظر انسجام، دستور زبان و خوانایی ویرایش کن", "content"),
    ("Translate the supplied user manual while preserving its original meaning.", "content"),

    # =========================================================
    # SOCIAL MEDIA - 24 samples
    # =========================================================

    ("برای پست اینستاگرام درباره هوش مصنوعی کپشن بنویس", "social_media"),
    ("یک تقویم محتوایی هفتگی برای اینستاگرام طراحی کن", "social_media"),
    ("برای کانال تلگرامم چند ایده پست پیشنهاد بده", "social_media"),
    ("متن تبلیغاتی کوتاهی برای شبکه‌های اجتماعی آماده کن", "social_media"),
    ("Write an Instagram caption for an AI technology post.", "social_media"),
    ("Create a weekly Instagram content calendar.", "social_media"),
    ("Suggest engaging post ideas for a Telegram channel.", "social_media"),
    ("Prepare a short promotional post for social media.", "social_media"),
    ("برای معرفی محصول جدید یک پست لینکدین بنویس", "social_media"),
    ("ایده‌هایی برای افزایش تعامل دنبال‌کنندگان ارائه بده", "social_media"),
    ("برای استوری اینستاگرام یک متن کوتاه همراه با دعوت به تعامل بنویس", "social_media"),
    ("یک برنامه انتشار محتوا برای شبکه‌های اجتماعی تنظیم کن", "social_media"),
    ("Create a LinkedIn post announcing our new product.", "social_media"),
    ("Suggest hashtags for a technology Instagram post.", "social_media"),
    ("Plan a social media campaign for a product launch.", "social_media"),
    ("Write a short script for an Instagram Reel.", "social_media"),
    ("Generate engaging content ideas for a YouTube community.", "social_media"),
    ("Create a monthly posting schedule for our social accounts.", "social_media"),
    ("برای معرفی دوره آموزشی یک پست شبکه اجتماعی طراحی کن", "social_media"),
    ("متن نظرسنجی برای استوری اینستاگرام آماده کن", "social_media"),
    ("برای کمپین اینستاگرام سه ایده ریلز همراه با هشتگ پیشنهاد بده", "social_media"),
    ("Create a content calendar for LinkedIn posts for the next two weeks.", "social_media"),
    ("برای کانال تلگرام یک پست تعاملی با سؤال و دعوت به کامنت بنویس", "social_media"),
    ("Write an Instagram story sequence to promote a new online course.", "social_media"),

    # =========================================================
    # DATA ANALYSIS - 24 samples
    # =========================================================

    ("ستون‌های عددی فایل CSV فروش را تحلیل کن و روند رشد ماهانه را محاسبه کن", "data_analysis"),
    ("میانگین و انحراف معیار این داده‌ها را محاسبه کن", "data_analysis"),
    ("داده‌های مشتریان را بررسی و الگوهای مهم را استخراج کن", "data_analysis"),
    ("برای این مجموعه داده نمودار مناسب پیشنهاد بده", "data_analysis"),
    ("Analyze this sales CSV file and identify important trends.", "data_analysis"),
    ("Calculate the mean and standard deviation of these values.", "data_analysis"),
    ("Find meaningful patterns in this customer dataset.", "data_analysis"),
    ("Recommend suitable visualizations for this dataset.", "data_analysis"),
    ("داده‌های ناقص را شناسایی و میزان مقادیر گمشده را محاسبه کن", "data_analysis"),
    ("همبستگی بین متغیرهای این مجموعه داده را بررسی کن", "data_analysis"),
    ("عملکرد مدل یادگیری ماشین را با معیارهای آماری ارزیابی کن", "data_analysis"),
    ("توزیع سنی مشتریان را با نمودار نمایش بده", "data_analysis"),
    ("Perform exploratory data analysis on this dataset.", "data_analysis"),
    ("Calculate the correlation matrix between numerical features.", "data_analysis"),
    ("Calculate and compare accuracy, precision, recall, and F1 for these model results.", "data_analysis"),
    ("Detect statistical outliers in the provided dataset.", "data_analysis"),
    ("Analyze monthly revenue and calculate its growth rate.", "data_analysis"),
    ("Create a histogram showing the distribution of these values.", "data_analysis"),
    ("ویژگی‌های مهم این مجموعه داده را از نظر آماری بررسی کن", "data_analysis"),
    ("نتایج آزمایش را با استفاده از داده‌های عددی تحلیل کن", "data_analysis"),
    ("از داده‌های فروش نرخ تبدیل و میانگین ارزش سفارش را محاسبه کن", "data_analysis"),
    ("Build a confusion matrix and calculate precision, recall, and F1 from these labels.", "data_analysis"),
    ("رابطه آماری بین هزینه تبلیغات و درآمد را با داده‌های موجود بسنج", "data_analysis"),
    ("Segment these customers using their numerical behavior features.", "data_analysis"),

    # =========================================================
    # FILE MANAGEMENT - 24 samples
    # =========================================================

    ("فایل‌های پوشه دانلود را بر اساس پسوند دسته‌بندی کن", "file_management"),
    ("نام فایل‌های موجود در این پوشه را فهرست کن", "file_management"),
    ("فایل‌های تکراری را در این مسیر شناسایی کن", "file_management"),
    ("فایل گزارش را در پوشه اسناد ذخیره کن", "file_management"),
    ("Organize the files in my downloads folder by extension.", "file_management"),
    ("List all filenames in the specified directory.", "file_management"),
    ("Identify duplicate files in this folder.", "file_management"),
    ("Save the report file inside the documents directory.", "file_management"),
    ("تمام فایل‌های PDF این پوشه را پیدا کن", "file_management"),
    ("نام چند فایل را طبق یک الگوی مشخص تغییر بده", "file_management"),
    ("ساختار پوشه‌های پروژه را نمایش بده", "file_management"),
    ("فایل‌های قدیمی‌تر از یک سال را فهرست کن", "file_management"),
    ("Move all image files into a separate folder.", "file_management"),
    ("Rename these documents using a consistent naming convention.", "file_management"),
    ("List the directory structure of this project.", "file_management"),
    ("Find files larger than one hundred megabytes.", "file_management"),
    ("Copy the selected documents into the backup directory.", "file_management"),
    ("Show all files with a specific extension.", "file_management"),
    ("فایل‌های متنی را از سایر فایل‌ها جدا کن", "file_management"),
    ("محتویات پوشه پروژه را به صورت درختی نمایش بده", "file_management"),
    ("فایل‌های بزرگ‌تر از ۵۰ مگابایت را در این پوشه پیدا کن", "file_management"),
    ("Move the selected project documents into the archive folder.", "file_management"),
    ("فایل‌های دارای پسوند موقت را از پوشه مشخص‌شده حذف کن", "file_management"),
    ("Rename the files in this directory using their creation dates.", "file_management"),

    # =========================================================
    # AUTOMATION - 24 samples
    # =========================================================

    ("هر روز ساعت هشت صبح اجرای این کار را برنامه‌ریزی کن", "automation"),
    ("یک فرایند خودکار برای تهیه نسخه پشتیبان بساز", "automation"),
    ("یک گردش کار رویدادمحور بساز که پس از پایان دانلود، فایل را خودکار منتقل کند", "automation"),
    ("این کارها را به ترتیب و بدون دخالت دستی اجرا کن", "automation"),
    ("Schedule this task to run every morning at eight.", "automation"),
    ("Create an automated workflow for database backups.", "automation"),
    ("Create an event-triggered workflow that moves a file automatically after a download completes.", "automation"),
    ("Orchestrate these steps as an unattended workflow and run them automatically in sequence.", "automation"),
    ("هر هفته گزارش عملکرد سیستم را به صورت خودکار تولید کن", "automation"),
    ("فرایند ارسال گزارش روزانه را خودکارسازی کن", "automation"),
    ("اگر فضای دیسک کم شد یک هشدار خودکار ایجاد کن", "automation"),
    ("یک گردش کار برای اجرای منظم وظایف تعریف کن", "automation"),
    ("Automatically generate a backup every night.", "automation"),
    ("Run this script automatically when the computer starts.", "automation"),
    ("Schedule a recurring unattended workflow for routine system maintenance.", "automation"),
    ("Automatically send a notification when a task is completed.", "automation"),
    ("Trigger the next workflow step after successful completion.", "automation"),
    ("Set up an automated process to monitor system health.", "automation"),
    ("اجرای دوره‌ای این وظیفه را برای روزهای کاری تنظیم کن", "automation"),
    ("پس از دریافت فایل جدید یک فرایند پردازش خودکار اجرا کن", "automation"),
    ("هر زمان یک رکورد جدید ثبت شد، مراحل تأیید و اطلاع‌رسانی را خودکار اجرا کن", "automation"),
    ("Automatically retry a failed background job and notify the administrator.", "automation"),
    ("هر شب اجرای زنجیره‌ای وظایف پاک‌سازی و تهیه پشتیبان را زمان‌بندی کن", "automation"),
    ("Trigger an automated approval workflow when a new request is submitted.", "automation"),

    # =========================================================
    # BROWSER - 24 samples
    # =========================================================

    ("آخرین اخبار فناوری را در اینترنت جستجو کن", "browser"),
    ("وب‌سایت رسمی جنگو را باز کن و مستندات را پیدا کن", "browser"),
    ("قیمت فعلی لپ‌تاپ‌های مناسب برنامه نویسی را در وب بررسی کن", "browser"),
    ("اطلاعات این موضوع را از چند صفحه وب استخراج کن", "browser"),
    ("Search the web for the latest technology news.", "browser"),
    ("Open the official Django website and find its documentation.", "browser"),
    ("Look up current prices for programming laptops online.", "browser"),
    ("Extract relevant information from these web pages.", "browser"),
    ("وب‌سایت‌های معتبر آموزش پایتون را پیدا کن", "browser"),
    ("صفحه رسمی این محصول را در اینترنت باز کن", "browser"),
    ("جدیدترین نسخه منتشرشده یک کتابخانه را در وب پیدا کن", "browser"),
    ("اطلاعات ساعات کاری این سازمان را از وب‌سایتش بررسی کن", "browser"),
    ("Find the official documentation for the latest Python release.", "browser"),
    ("Search online for current cybersecurity announcements.", "browser"),
    ("Open this URL and inspect the available page content.", "browser"),
    ("Find the official website of this software company.", "browser"),
    ("Compare information published across these websites.", "browser"),
    ("Browse the web to find the latest framework updates.", "browser"),
    ("آخرین اطلاعیه‌های منتشرشده در وب‌سایت دانشگاه را پیدا کن", "browser"),
    ("اطلاعات موردنیاز را از صفحات وب استخراج و لینک منابع را ارائه کن", "browser"),
    ("وب‌سایت رسمی یک شرکت را باز کن و صفحه تماس با ما را پیدا کن", "browser"),
    ("Search the web for the current official release notes of Django.", "browser"),
    ("از چند صفحه وب قیمت‌های فعلی یک محصول را استخراج و لینک هر صفحه را ثبت کن", "browser"),
    ("Open the provided website, navigate to its FAQ page, and extract the answers.", "browser"),

    # =========================================================
    # COMMUNICATION - 24 samples
    # =========================================================

    ("یک ایمیل رسمی برای درخواست همکاری بنویس", "communication"),
    ("پاسخ محترمانه‌ای برای این پیام آماده کن", "communication"),
    ("یک نامه اداری برای مدیر شرکت تنظیم کن", "communication"),
    ("متن دعوت به جلسه را برای همکاران آماده کن", "communication"),
    ("Draft a formal email requesting a business partnership.", "communication"),
    ("Prepare a polite reply to this message.", "communication"),
    ("Write a professional letter to the company manager.", "communication"),
    ("Prepare a meeting invitation for my colleagues.", "communication"),
    ("یک پیام پیگیری برای مشتری آماده کن", "communication"),
    ("برای درخواست مرخصی یک ایمیل رسمی تنظیم کن", "communication"),
    ("متن پاسخ به شکایت مشتری را بنویس", "communication"),
    ("یک پیام تشکر رسمی برای مدیر پروژه آماده کن", "communication"),
    ("Draft a follow-up email after a job interview.", "communication"),
    ("Write a professional response to a customer complaint.", "communication"),
    ("Prepare an email requesting a meeting with the team.", "communication"),
    ("Compose a polite message declining an invitation.", "communication"),
    ("Draft a formal business email asking a project stakeholder to provide missing information.", "communication"),
    ("Prepare a business email confirming the meeting details.", "communication"),
    ("یک متن رسمی برای اعلام تغییر زمان جلسه بنویس", "communication"),
    ("برای هماهنگی جلسه با اعضای تیم یک پیام آماده کن", "communication"),
    ("یک ایمیل رسمی برای پیگیری وضعیت درخواست استخدام بنویس", "communication"),
    ("Draft a concise message to a client confirming the agreed delivery date.", "communication"),
    ("برای مدیر پروژه نامه‌ای محترمانه درباره تأخیر در تحویل ارسال کن", "communication"),
    ("Write a professional email asking a colleague to review the attached proposal.", "communication"),
)


def get_dataset() -> list[dict[str, str]]:
    """
    Return dataset samples in dictionary format.
    """

    return [
        {
            "text": text,
            "label": label,
        }
        for text, label in AGENT_INTENT_DATA
    ]


def validate_dataset() -> dict:
    """
    Validate dataset structure, labels, duplicates and balance.
    """

    if not AGENT_INTENT_DATA:
        raise ValueError("Agent intent dataset is empty.")

    invalid_labels = {
        label
        for _, label in AGENT_INTENT_DATA
        if label not in SUPPORTED_AGENT_TYPES
    }

    if invalid_labels:
        raise ValueError(
            f"Dataset contains unsupported labels: {sorted(invalid_labels)}"
        )

    empty_samples = [
        index
        for index, (text, _) in enumerate(AGENT_INTENT_DATA)
        if not isinstance(text, str) or not text.strip()
    ]

    if empty_samples:
        raise ValueError(
            f"Dataset contains empty samples at indexes: {empty_samples}"
        )

    normalized_texts = [
        text.strip().casefold()
        for text, _ in AGENT_INTENT_DATA
    ]

    duplicate_count = (
        len(normalized_texts) - len(set(normalized_texts))
    )

    label_counts = Counter(
        label for _, label in AGENT_INTENT_DATA
    )

    missing_labels = (
        SUPPORTED_AGENT_TYPES - set(label_counts.keys())
    )

    if missing_labels:
        raise ValueError(
            f"Dataset is missing agent classes: {sorted(missing_labels)}"
        )

    return {
        "valid": True,
        "total_samples": len(AGENT_INTENT_DATA),
        "total_classes": len(label_counts),
        "duplicate_samples": duplicate_count,
        "samples_per_class": dict(sorted(label_counts.items())),
    }
