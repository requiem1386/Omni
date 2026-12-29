import os
import sys
import django
from pathlib import Path
from unittest.mock import patch

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.contrib.auth import get_user_model
from django.db import transaction

from ai_engine.services.llm_router import LLMRouter
from memory.capture import MemoryCaptureService
from memory.models import Memory, MemoryPreference
from memory.services.consolidation import MemoryConsolidationService


def run_test():

    User = get_user_model()
    user = User.objects.get(username="parsa")

    preference = MemoryPreference.objects.get(user=user)

    before_count = Memory.objects.filter(user=user).count()
    original_setting = preference.auto_capture_enabled

    fake_response = """
    {
        "memories": [
            {
                "title": "Oceanic Research Platform Test",
                "content": "A new software project for testing memory capture failure handling.",
                "memory_type": "project",
                "category": "Testing",
                "importance": 3,
                "confidence": 0.9
            }
        ]
    }
    """

    report = None

    try:
        with transaction.atomic():

            MemoryPreference.objects.filter(user=user).update(
                auto_capture_enabled=True
            )

            try:
                with patch.object(
                    LLMRouter,
                    "generate",
                    return_value=fake_response,
                ):
                    with patch.object(
                        MemoryConsolidationService,
                        "generate_memory_embedding",
                        side_effect=Exception(
                            "SIMULATED EMBEDDING FAILURE"
                        ),
                    ):
                        report = MemoryCaptureService.capture_with_report(
                            user=user,
                            text="A new project is being developed.",
                        )

            finally:
                # Always roll back every database change made by this test.
                transaction.set_rollback(True)

    finally:
        preference.refresh_from_db()

    after_count = Memory.objects.filter(user=user).count()

    print("\n========== CAPTURE FAILURE TEST ==========")
    print("STATUS:", report["status"] if report else "NO REPORT")
    print("MESSAGE:", report["message"] if report else "No report generated")
    print("SUMMARY:", report["summary"] if report else {})
    print("ITEMS:", report["items"] if report else [])
    print(
        "SAVED COUNT:",
        len(report["saved_memories"]) if report else 0,
    )
    print("MEMORIES BEFORE:", before_count)
    print("MEMORIES AFTER:", after_count)
    print("MEMORY COUNT RESTORED:", before_count == after_count)
    print("AUTO CAPTURE:", preference.auto_capture_enabled)
    print(
        "AUTO CAPTURE RESTORED:",
        preference.auto_capture_enabled == original_setting,
    )
    print("==========================================\n")


if __name__ == "__main__":
    run_test()
