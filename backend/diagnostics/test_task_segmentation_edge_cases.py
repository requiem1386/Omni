from pprint import pprint

from ai_engine.ml.services.task_segmentation import TaskSegmentationService


service = TaskSegmentationService()

test_cases = [
    {
        "name": "Persian noun conjunction: AI and ML",
        "text": "یک مقاله درباره هوش مصنوعی و یادگیری ماشین بنویس",
        "expected_tasks": 1,
    },
    {
        "name": "Persian noun conjunction: sales and marketing",
        "text": "یک گزارش درباره فروش و بازاریابی تهیه کن",
        "expected_tasks": 1,
    },
    {
        "name": "Persian coding purpose",
        "text": "برای تحلیل داده‌های فروش یک اسکریپت پایتون بنویس",
        "expected_tasks": 1,
    },
    {
        "name": "Persian greeting",
        "text": "سلام، خوبی؟",
        "expected_tasks": 1,
    },
    {
        "name": "Persian two distinct tasks",
        "text": "تحقیق کن و سپس نتایج را خلاصه کن",
        "expected_tasks": 2,
    },
    {
        "name": "Persian analysis and chart",
        "text": "گزارش فروش را تحلیل کن و نمودار آن را رسم کن",
        "expected_tasks": 2,
    },
    {
        "name": "English noun conjunction",
        "text": "Write an article about artificial intelligence and machine learning.",
        "expected_tasks": 1,
    },
    {
        "name": "English two distinct tasks",
        "text": "Research the topic and then summarize the findings.",
        "expected_tasks": 2,
    },
]


all_passed = True

for case in test_cases:
    print("\n" + "=" * 75)
    print("TEST:", case["name"])
    print("INPUT:", case["text"])

    result = service.segment(case["text"])

    actual = result["task_count"]
    expected = case["expected_tasks"]

    count_ok = actual == expected
    steps = result["steps"]
    connectors = result["connectors"]

    connector_alignment_ok = (
        len(connectors) == max(0, len(steps) - 1)
        and all(
            steps[index]["connector_to_next"] == connectors[index]
            for index in range(len(connectors))
        )
    )

    print("SUCCESS:", result["success"])
    print("SEGMENTED:", result["segmented"])
    print("EXPECTED TASKS:", expected)
    print("ACTUAL TASKS:", actual)
    print("TASK COUNT CHECK:", count_ok)
    print("CONNECTOR ALIGNMENT CHECK:", connector_alignment_ok)

    print("\nSTEPS:")
    for step in steps:
        print(
            f'{step["id"]}: {step["text"]} '
            f'| intent={step["intent"]} '
            f'| confidence={step["intent_confidence"]:.4f} '
            f'| connector={step["connector_to_next"]}'
        )

    case_passed = (
        result["success"]
        and count_ok
        and connector_alignment_ok
    )

    print("\nRESULT:", "PASS" if case_passed else "FAIL")

    if not case_passed:
        all_passed = False

print("\n" + "=" * 75)
print("ALL EDGE CASES PASSED:", all_passed)