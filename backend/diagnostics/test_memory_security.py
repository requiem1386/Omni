import os
import sys
import django
import logging
from pathlib import Path
from unittest.mock import patch

# Add backend root to Python import path.
BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.contrib.auth import get_user_model

from memory.models import MemoryPreference
from memory.capture import MemoryCaptureService
from ai_engine.services.llm_router import LLMRouter


captured_logs = []


class TestLogHandler(logging.Handler):

    def emit(self, record):
        captured_logs.append(record.getMessage())


def fake_generate(self, prompt, system_prompt=None):
    raise RuntimeError("SECRET_VALUE_12345")


def run_test():

    global captured_logs
    captured_logs = []

    User = get_user_model()
    user = User.objects.get(username="parsa")

    preference = MemoryPreference.objects.get(user=user)
    original_auto_capture = preference.auto_capture_enabled

    logger = logging.getLogger("memory.capture")
    handler = TestLogHandler()

    report = None

    logger.addHandler(handler)

    try:
        preference.auto_capture_enabled = True
        preference.save(update_fields=["auto_capture_enabled"])

        with patch.object(LLMRouter, "generate", fake_generate):
            report = MemoryCaptureService.capture_with_report(
                user=user,
                text="The user is building an AI assistant.",
            )

        print("STATUS:", report["status"])
        print("ERROR COUNT:", report["summary"]["error"])

        print(
            "SECRET IN LOGS:",
            any(
                "SECRET_VALUE_12345" in message
                for message in captured_logs
            ),
        )

    finally:
        try:
            MemoryPreference.objects.filter(user=user).update(
                auto_capture_enabled=original_auto_capture
            )
        finally:
            logger.removeHandler(handler)

    preference.refresh_from_db()

    print("ORIGINAL AUTO CAPTURE:", original_auto_capture)
    print("CURRENT AUTO CAPTURE:", preference.auto_capture_enabled)
    print(
        "AUTO CAPTURE RESTORED:",
        preference.auto_capture_enabled == original_auto_capture,
    )


if __name__ == "__main__":
    run_test()
