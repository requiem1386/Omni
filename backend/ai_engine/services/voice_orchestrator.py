import re
import unicodedata


ROUTES = {
    "gmail": "/agents/gmail",
    "creative_studio": "/agents/creative-studio",
    "coding": "/agents/coding",
    "workflows": "/workflows",
    "automation": "/workflows",
    "general": "/chat",
    "agents": "/agents",
}


IMAGE_WORDS = (
    "تصویر", "عکس", "عکسی", "نقاشی", "پوستر",
    "تصویرسازی", "image", "picture",
)

RESEARCH_WORDS = (
    "تحقیق", "جستجو", "جست‌وجو", "بررسی کن",
    "درباره", "منبع", "مقاله", "research",
)

PDF_WORDS = (
    "pdf", "پی دی اف", "پی‌دی‌اف",
)

DOCUMENT_WORDS = (
    "سند", "فایل ورد", "ورد", "word",
    "document", "docx",
)

GMAIL_WORDS = (
    "ایمیل", "ایمیل‌ها", "جیمیل", "نامه",
    "صندوق ورودی", "inbox", "gmail",
)

BUILD_WORDS = (
    "بساز", "ایجاد کن", "درست کن", "تولید کن",
    "طراحی کن", "برنامه بنویس", "کدنویسی کن",
)

SENSITIVE_WORDS = (
    "ارسال کن", "بفرست", "حذف کن", "پاک کن",
    "منتشر کن", "پرداخت کن", "انتقال بده",
)


def normalize_text(value):
    value = unicodedata.normalize("NFKC", str(value or ""))
    value = value.replace("ي", "ی").replace("ك", "ک")
    value = re.sub(r"[\u064B-\u065F\u0670]", "", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip().lower()


def _contains_any(text, words):
    return any(word in text for word in words)


def _detect_target(text):
    routes = (
        ("gmail", ("جیمیل", "ایمیل", "gmail", "inbox")),
        (
            "creative_studio",
            ("کریتیو استودیو", "creative studio", "استودیو"),
        ),
        (
            "coding",
            ("کدینگ ایجنت", "کدینگ", "coding agent", "برنامه نویسی"),
        ),
        (
            "workflows",
            ("ورک فلو", "ورک‌فلو", "workflow", "اتوماسیون"),
        ),
        (
            "general",
            ("چت عمومی", "گفتگوی عمومی", "general chat"),
        ),
        (
            "agents",
            ("ایجنت ها", "ایجنت‌ها", "عامل ها", "همه ایجنت ها"),
        ),
    )

    for target, phrases in routes:
        if _contains_any(text, phrases):
            return target

    return None


def _detect_tool_intent(text):
    if _contains_any(text, IMAGE_WORDS):
        return "image"

    if _contains_any(text, RESEARCH_WORDS):
        return "research"

    if _contains_any(text, PDF_WORDS):
        return "pdf"

    if _contains_any(text, DOCUMENT_WORDS):
        return "document"

    if _contains_any(text, GMAIL_WORDS):
        return "gmail"

    return None


def resolve_voice_command(transcript):
    text = normalize_text(transcript)

    result = {
        "handled": False,
        "kind": "conversation",
        "target": None,
        "navigate_to": None,
        "command": text,
        "requires_confirmation": False,
        "spoken_response": None,
    }

    if not text:
        return result

    target = _detect_target(text)
    intent = _detect_tool_intent(text)

    # Never claim that a confirmation exists unless the execution
    # engine has actually created a confirmation record.
    if _contains_any(text, SENSITIVE_WORDS):
        result.update({
            "handled": True,
            "kind": "sensitive_action_unsupported",
            "target": target,
            "navigate_to": ROUTES.get(target),
            "requires_confirmation": False,
            "spoken_response": (
                "این عملیات حساس است و هنوز ابزار اجرایی امن آن "
                "به دستیار صوتی متصل نشده است. هیچ تغییری انجام نشد."
            ),
        })
        return result
# A navigation request is navigation-only when no actionable
    # operation is detected in the same utterance.
    navigation_words = (
        "باز کن", "برو به", "برو تو", "برو قسمت",
        "صفحه", "قسمت", "بخش", "نشون بده", "نمایش بده",
    )

    is_navigation = (
        target is not None
        and _contains_any(text, navigation_words)
        and intent is None
        and not _contains_any(text, BUILD_WORDS)
    )

    if is_navigation:
        result.update({
            "handled": True,
            "kind": "navigation",
            "target": target,
            "navigate_to": ROUTES[target],
            "spoken_response": "در حال باز کردن بخش موردنظر هستم.",
        })
        return result

    if target is not None:
        result.update({
            "handled": True,
            "kind": "agent_command",
            "target": target,
            "navigate_to": ROUTES[target],
        })

    if intent is not None:
        result.update({
            "handled": True,
            "kind": "tool_command",
            "tool_intent": intent,
            "target": target or (
                "gmail" if intent == "gmail" else "creative_studio"
            ),
            "navigate_to": ROUTES.get(
                target or (
                    "gmail" if intent == "gmail"
                    else "creative_studio"
                )
            ),
        })

    if not result["handled"] and _contains_any(text, BUILD_WORDS):
        result.update({
            "handled": True,
            "kind": "agent_command",
        })

    return result


def execute_voice_command(user, orchestration):
    if not orchestration or not orchestration.get("handled"):
        return orchestration


    command = orchestration.get("command", "")
    target = orchestration.get("target")

    if target == "coding" and _contains_any(
        normalize_text(command), BUILD_WORDS
    ):
        from projects.services.workspace_service import WorkspaceService
        from ai_engine.software_engineering.execution_service import (
            CodingExecutionService,
        )

        project = WorkspaceService.create_project(
            user=user,
            name="Voice Coding Project",
            description=command,
        )

        try:
            execution = CodingExecutionService().execute(
                user=user,
                project_id=project.id,
                goal=command,
                mode="autonomous",
                constraints=[],
                provider_name=None,
            )
        except Exception:
            project.delete()
            raise

        execution_id = None

        if isinstance(execution, dict):
            execution_id = (
                execution.get("job_id")
                or execution.get("execution_id")
                or execution.get("id")
            )

        orchestration.update({
            "kind": "coding_execution",
            "project_id": str(project.id),
            "execution_id": str(execution_id) if execution_id else None,
            "navigate_to": "/agents/coding",
            "spoken_response": (
                "پروژه ساخته شد و درخواست اجرای کدنویسی ثبت شد."
            ),
        })

    # Workflow creation is intentionally not performed here.
    # A valid workflow action and an explicit activation flow
    # must be established before creating executable workflows.

    return orchestration


def execute_voice_tool_command(user, orchestration):
    if not orchestration or not orchestration.get("handled"):
        return orchestration

    intent = orchestration.get("tool_intent")
    command = orchestration.get("command", "")

    if not intent:
        return orchestration

    try:
        from toolkit.services.bootstrap import initialize_builtin_tools
        from toolkit.services.execution_engine import ToolExecutionEngine
        from toolkit.services.registry_instance import tool_registry

        initialize_builtin_tools()
        engine = ToolExecutionEngine(registry=tool_registry)

        if intent == "image":
            tool_name = "creative_studio.image.generate"
            input_data = {
                "prompt": command,
                "steps": 4,
            }
            destination = "/agents/creative-studio"

        elif intent == "research":
            tool_name = "creative_studio.research"
            input_data = {
                "query": command,
                "max_sources": 5,
                "language": "Persian",
            }
            destination = "/agents/creative-studio"

        elif intent == "pdf":
            tool_name = "creative_studio.pdf.create"
            input_data = {
                "prompt": command,
                "title": "Voice Assistant Document",
                "language": "Persian",
                "tone": "professional",
                "length": "medium",
            }
            destination = "/agents/creative-studio"

        elif intent == "document":
            tool_name = "creative_studio.document.create"
            input_data = {
                "prompt": command,
                "title": "Voice Assistant Document",
                "language": "Persian",
                "tone": "professional",
                "length": "medium",
            }
            destination = "/agents/creative-studio"

        elif intent == "gmail":
            from gmail_integration.models import GmailConnection
            from toolkit.services.gmail_tools import GMAIL_LIST_TOOL_NAME

            connection = GmailConnection.objects.filter(
                user=user,
                status=GmailConnection.Status.CONNECTED,
            ).first()

            if connection is None:
                orchestration.update({
                    "kind": "gmail_not_connected",
                    "navigate_to": "/agents/gmail",
                    "spoken_response": (
                        "حساب جیمیل متصل نیست. ابتدا حساب خود را متصل کنید."
                    ),
                })
                return orchestration

            tool_name = GMAIL_LIST_TOOL_NAME
            input_data = {
                "connection_id": str(connection.pk),
                "max_results": 10,
            }
            destination = "/agents/gmail"

        else:
            return orchestration

        result = engine.execute(
            user=user,
            tool_name=tool_name,
            input_data=input_data,
        )

        orchestration.update({
            "kind": "tool_execution",
            "tool_name": tool_name,
            "tool_result": result,
            "navigate_to": destination,
            "spoken_response": "درخواست شما به ابزار مربوطه ارسال شد.",
        })

        if isinstance(result, dict) and result.get("status") == "requires_confirmation":
            orchestration.update({
                "kind": "confirmation_required",
                "requires_confirmation": True,
                "confirmation_id": result.get("confirmation_id"),
                "tool_name": tool_name,
                "spoken_response": (
                    "برای انجام این عملیات تأیید شما لازم است. "
                    "اگر موافق هستید بگویید تأیید می‌کنم؛ "
                    "برای لغو بگویید لغو می‌کنم."
                ),
            })

    except Exception:
        import logging

        logging.getLogger(__name__).exception(
            "Voice tool execution failed."
        )

        orchestration.update({
            "kind": "execution_error",
            "spoken_response": (
                "اجرای فرمان با خطا مواجه شد. لطفاً دوباره تلاش کنید."
            ),
        })

    return orchestration

def resolve_confirmation_phrase(transcript):
    text = normalize_text(transcript)

    approve_phrases = (
        "تایید میکنم",
        "تایید می کنم",
        "تایید کن",
        "موافقم انجام بده",
        "بله انجام بده",
        "اجازه میدم",
        "اجازه می دهم",
        "approve",
        "confirm",
    )

    reject_phrases = (
        "لغو میکنم",
        "لغو می کنم",
        "لغو کن",
        "انصراف میدم",
        "انصراف می دهم",
        "مخالفم",
        "رد میکنم",
        "رد می کنم",
        "نه لغو",
        "cancel",
        "reject",
    )

    if any(phrase in text for phrase in approve_phrases):
        return "approve"

    if any(phrase in text for phrase in reject_phrases):
        return "reject"

    return None


def execute_voice_confirmation(user, confirmation_id, decision):
    from toolkit.services.bootstrap import initialize_builtin_tools
    from toolkit.services.execution_engine import ToolExecutionEngine
    from toolkit.services.registry_instance import tool_registry

    initialize_builtin_tools()
    engine = ToolExecutionEngine(registry=tool_registry)

    confirmation = engine.decide_confirmation(
        user=user,
        confirmation_id=confirmation_id,
        decision=decision,
    )

    if decision == "reject":
        try:
            from gmail_integration.services.confirmation_service import (
                GmailConfirmationService,
            )
            GmailConfirmationService.release_draft(user, confirmation_id)
        except Exception:
            import logging
            logging.getLogger(__name__).exception(
                "Could not release rejected Gmail draft."
            )

        return {
            "status": "rejected",
            "confirmation": confirmation,
        }

    result = engine.execute_approved_confirmation(
        user=user,
        confirmation_id=confirmation_id,
    )

    return {
        "status": "executed",
        "confirmation": confirmation,
        "tool_result": result,
    }