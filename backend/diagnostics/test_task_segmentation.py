
from pprint import pprint

from ai_engine.ml.services.task_segmentation import (
    TaskSegmentationService,
)


service = TaskSegmentationService()


TEST_CASES = [
    {
        "name": "Persian research and LinkedIn post",
        "text": "تحقیق کن و سپس یک پست لینکدین درباره نتایج آماده کن",
        "expected_tasks": 2,
    },
    {
        "name": "Persian research summary and email",
        "text": "تحقیق کن و نتایج را خلاصه کن و برای مدیر ایمیل بفرست",
        "expected_tasks": 3,
    },
    {
        "name": "Persian analysis and chart",
        "text": "این گزارش را تحلیل کن و نمودار فروش را رسم کن",
        "expected_tasks": 2,
    },
    {
    "name": "English coding and scheduling",
    "text": "Write a Python script to organize files and then schedule it to run every night.",
    "expected_tasks": 2,
},
    {
        "name": "Single coding task",
        "text": "برای من یک برنامه پایتون بنویس",
        "expected_tasks": 1,
    },
]


for case in TEST_CASES:
    print("\n" + "=" * 75)
    print("TEST:", case["name"])
    print("INPUT:", case["text"])

    result = service.segment(case["text"])

    print("SUCCESS:", result["success"])
    print("SEGMENTED:", result["segmented"])
    print("TASK COUNT:", result["task_count"])
    print("EXPECTED:", case["expected_tasks"])

    print("\nSTEPS:")

    for step in result["steps"]:
        print("-" * 60)

        print("ID:", step["id"])
        print("ORDER:", step["order"])
        print("TEXT:", step["text"])
        print("INTENT:", step["intent"])
        print("CONFIDENCE:", round(step["intent_confidence"], 4))
        print("AMBIGUOUS:", step["is_ambiguous"])
        print("CLARIFICATION:", step["requires_clarification"])
        print("DEPENDS ON:", step["depends_on"])
        print("CONNECTOR:", step["connector_to_next"])

    print("\nTASK COUNT CHECK:",
          result["task_count"] == case["expected_tasks"])

    print("FULL RESULT:")
    pprint(result)


print("\nALL SEGMENTATION TESTS COMPLETED")
