from pprint import pprint

from ai_engine.ml.services.intent_intelligence import (
    IntentIntelligenceService,
)

service = IntentIntelligenceService()

test_cases = [
    "برای من یک برنامه پایتون بنویس که فایل های تکراری را پیدا کند",
    "Search online for recent machine learning research papers.",
    "این گزارش فروش را تحلیل کن و نمودار آن را رسم کن",
    "هر شب به صورت خودکار از فایل های پروژه پشتیبان گیری کن",
    "یک پست لینکدین درباره نتایج این تحقیق علمی آماده کن",
    "سلام، حالت چطوره؟",
]

for index, text in enumerate(test_cases, start=1):
    print("\n" + "=" * 70)
    print(f"TEST {index}: {text}")
    print("=" * 70)

    result = service.analyze(text)
    pprint(result, sort_dicts=False)

print("\nALL TESTS COMPLETED")
