import os
import json
import logging

os.environ.setdefault(
    "DJANGO_SETTINGS_MODULE",
    "config.settings",
)

import django
django.setup()

from ai_engine.agents.planner import AgentPlanner

logging.basicConfig(level=logging.ERROR)

planner = AgentPlanner()

SCENARIOS = [
    {
        "name": "CLEAR_REQUEST",
        "request": "درباره هوش مصنوعی تحقیق کن و یک گزارش کوتاه بنویس.",
        "segments": None,
    },
    {
        "name": "MISSING_ESSENTIAL_INFORMATION",
        "request": "برای من یک برنامه نرم افزاری کامل بنویس.",
        "segments": None,
    },
    {
        "name": "ML_AMBIGUITY_WITH_MULTI_TASK",
        "request": "درباره هوش مصنوعی تحقیق کن، نتایج را خلاصه کن و یک گزارش بنویس.",
        "segments": [
            {
                "order": 1,
                "text": "درباره هوش مصنوعی تحقیق کن",
                "predicted_intent": "research",
                "intent_confidence": 0.35,
                "is_ambiguous": True,
                "requires_clarification": True,
            },
            {
                "order": 2,
                "text": "نتایج را خلاصه کن",
                "predicted_intent": "content",
                "intent_confidence": 0.65,
                "is_ambiguous": False,
                "requires_clarification": False,
            },
            {
                "order": 3,
                "text": "یک گزارش بنویس",
                "predicted_intent": "content",
                "intent_confidence": 0.75,
                "is_ambiguous": False,
                "requires_clarification": False,
            },
        ],
    },
]

for scenario in SCENARIOS:
    print("\n" + "=" * 70)
    print("SCENARIO:", scenario["name"])
    print("REQUEST:", scenario["request"])
    print("=" * 70)

    try:
        plan = planner.create_plan(
            user_request=scenario["request"],
            provider_name="cloudflare",
            task_segments=scenario["segments"],
        )

        print(json.dumps(
            plan.to_dict(),
            ensure_ascii=False,
            indent=2,
        ))

    except Exception as exc:
        print("ERROR:", type(exc).__name__, str(exc))
