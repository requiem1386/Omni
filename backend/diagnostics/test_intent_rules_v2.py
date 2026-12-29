from pprint import pprint

from ai_engine.ml.classification.intent_rules import (
    analyze_request_structure,
)

test_cases = [
    "سلام، حالت چطوره؟",
    "ممنون",
    "برای من یک برنامه پایتون بنویس که فایل های تکراری را پیدا کند",
    "تحقیق کن و سپس یک پست لینکدین درباره نتایج آماده کن",
    "این گزارش را تحلیل کن و نمودار فروش را رسم کن",
    "Search online for recent AI papers and summarize the findings.",
    "هر شب به صورت خودکار از فایل های پروژه پشتیبان گیری کن",
    "Write a Python script to organize files and then schedule it to run every night.",
    "این متن را به انگلیسی ترجمه کن",
    "تحقیق کن و نتایج را خلاصه کن و برای مدیر ایمیل بفرست",
]

for index, text in enumerate(test_cases, start=1):
    print("\n" + "=" * 65)
    print(f"TEST {index}: {text}")
    pprint(analyze_request_structure(text), sort_dicts=False)

print("\nALL V2 RULE TESTS COMPLETED")
