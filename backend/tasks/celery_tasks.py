from celery import shared_task
from datetime import datetime, timezone


@shared_task
def omni_test_task(message):
    print(f"OMNI AI WORKER RECEIVED: {message}")

    return {
        "status": "success",
        "message": message,
        "processed_at": datetime.now(timezone.utc).isoformat(),
    }
