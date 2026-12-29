from ai_engine.ml.services.task_segmentation import TaskSegmentationService


service = TaskSegmentationService()

test_cases = [
    {
        "name": "Persian three-step workflow",
        "text": "تحقیق کن و نتایج را خلاصه کن و سپس برای مدیر ایمیل بفرست",
        "expected_tasks": 3,
    },
    {
        "name": "English three-step workflow",
        "text": "Research the topic and summarize the findings and then email the report.",
        "expected_tasks": 3,
    },
    {
        "name": "English workflow with different connectors",
        "text": "Research the topic, then summarize the findings, and finally create a presentation.",
        "expected_tasks": 3,
    },
    {
        "name": "Persian four-step workflow",
        "text": "تحقیق کن و گزارش را خلاصه کن و نمودار بساز و نتیجه را ایمیل کن",
        "expected_tasks": 4,
    },
]

all_passed = True

for case in test_cases:
    print("\n" + "=" * 75)
    print("TEST:", case["name"])
    print("INPUT:", case["text"])

    result = service.segment(case["text"])

    steps = result["steps"]
    connectors = result["connectors"]

    count_ok = result["task_count"] == case["expected_tasks"]

    dependency_ok = all(
        step["depends_on"] == (
            [] if index == 0 else [steps[index - 1]["id"]]
        )
        for index, step in enumerate(steps)
    )

    connector_count_ok = len(connectors) == max(0, len(steps) - 1)

    connector_alignment_ok = all(
        steps[index]["connector_to_next"] == connectors[index]
        for index in range(len(connectors))
    )

    passed = (
        result["success"]
        and count_ok
        and dependency_ok
        and connector_count_ok
        and connector_alignment_ok
    )

    print("SUCCESS:", result["success"])
    print("EXPECTED TASKS:", case["expected_tasks"])
    print("ACTUAL TASKS:", result["task_count"])
    print("COUNT CHECK:", count_ok)
    print("DEPENDENCY CHECK:", dependency_ok)
    print("CONNECTOR COUNT CHECK:", connector_count_ok)
    print("CONNECTOR ALIGNMENT CHECK:", connector_alignment_ok)

    print("\nSTEPS:")
    for step in steps:
        print(
            step["id"],
            "|",
            step["text"],
            "| intent:",
            step["intent"],
            "| depends_on:",
            step["depends_on"],
            "| connector:",
            step["connector_to_next"],
        )

    print("\nRESULT:", "PASS" if passed else "FAIL")

    if not passed:
        all_passed = False

print("\n" + "=" * 75)
print("ALL ADVANCED TESTS PASSED:", all_passed)