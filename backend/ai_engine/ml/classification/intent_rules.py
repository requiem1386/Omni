from __future__ import annotations

import re


GREETING_PATTERNS = (
    r"^(سلام|درود|صبح بخیر|عصر بخیر|شب بخیر)[!.؟? ]*$",
    r"^(سلام|درود)[،, ]*(حالت چطوره|خوبی|چه خبر)[؟?!. ]*$",
    r"^(hi|hello|hey|good morning|good afternoon|good evening)[!.? ]*$",
    r"^(how are you|how's it going|what's up)[!.? ]*$",
)

CASUAL_CONVERSATION_PATTERNS = (
    r"^(ممنون|مرسی|متشکرم|سپاسگزارم)[!.؟? ]*$",
    r"^(thanks|thank you|thx)[!.? ]*$",
    r"^(خداحافظ|فعلاً|بدرود)[!.؟? ]*$",
    r"^(goodbye|bye|see you)[!.? ]*$",
)

MULTI_TASK_CONNECTORS = (
    "و سپس",
    "و بعد",
    "بعد از آن",
    "و در نهایت",
    "علاوه بر این",
    "همچنین",
    "سپس",
    "بعد",
    "و",
    "and then",
    "after that",
    "additionally",
    "finally",
    "then",
    "also",
    "and",
)

ACTION_PATTERNS = (
    r"(?<!\w)بنویس(?!\w)",
    r"(?<!\w)ایجاد کن(?!\w)",
    r"(?<!\w)بساز(?!\w)",
    r"(?<!\w)تولید کن(?!\w)",
    r"(?<!\w)تحلیل کن(?!\w)",
    r"(?<!\w)بررسی کن(?!\w)",
    r"(?<!\w)جستجو کن(?!\w)",
    r"(?<!\w)پیدا کن(?!\w)",
    r"(?<!\w)استخراج کن(?!\w)",
    r"(?<!\w)مقایسه کن(?!\w)",
    r"(?<!\w)ترجمه کن(?!\w)",
    r"(?<!\w)خلاصه کن(?!\w)",
    r"(?<!\w)ارسال کن(?!\w)",
    r"(?<!\w)ذخیره کن(?!\w)",
    r"(?<!\w)مرتب کن(?!\w)",
    r"(?<!\w)اجرا کن(?!\w)",
    r"(?<!\w)زمان.?بندی کن(?!\w)",
    r"(?<!\w)خودکار کن(?!\w)",
    r"(?<!\w)رسم کن(?!\w)",
    r"(?<!\w)مستند کن(?!\w)",
    r"(?<!\w)تحقیق کن(?!\w)",
    r"(?<!\w)پژوهش کن(?!\w)",
    r"(?<!\w)آماده کن(?!\w)",
    r"(?<!\w)پشتیبان.?گیری کن(?!\w)",
    r"(?<!\w)پشتیبان.?گیری(?!\w)",
    r"(?<!\w)زمان.?بندی(?!\w)",
    r"(?<!\w)write(?!\w)",
    r"(?<!\w)create(?!\w)",
    r"(?<!\w)build(?!\w)",
    r"(?<!\w)generate(?!\w)",
    r"(?<!\w)analyze(?!\w)",
    r"(?<!\w)analyse(?!\w)",
    r"(?<!\w)review(?!\w)",
    r"(?<!\w)search(?!\w)",
    r"(?<!\w)find(?!\w)",
    r"(?<!\w)extract(?!\w)",
    r"(?<!\w)compare(?!\w)",
    r"(?<!\w)translate(?!\w)",
    r"(?<!\w)summarize(?!\w)",
    r"(?<!\w)summarise(?!\w)",
    r"(?<!\w)send(?!\w)",
    r"(?<!\w)save(?!\w)",
    r"(?<!\w)organize(?!\w)",
    r"(?<!\w)organise(?!\w)",
    r"(?<!\w)execute(?!\w)",
    r"(?<!\w)schedule(?!\w)",
    r"(?<!\w)automate(?!\w)",
    r"(?<!\w)plot(?!\w)",
    r"(?<!\w)document(?!\w)",
    r"(?<!\w)research(?!\w)",
        r"(?<!\w)بفرست(?!\w)",
    r"(?<!\w)ارسال کن(?!\w)",
    r"(?<!\w)آماده کن(?!\w)",
    r"(?<!\w)خلاصه کن(?!\w)",
    r"(?<!\w)تحقیق کن(?!\w)",
    r"(?<!\w)پیدا کن(?!\w)",
    r"(?<!\w)رسم کن(?!\w)",
    r"(?<!\w)مدیریت کن(?!\w)",
    r"(?<!\w)برنامه.?ریزی کن(?!\w)",
)


def normalize_rule_text(text: str) -> str:
    if not isinstance(text, str):
        raise TypeError("text must be a string")

    return " ".join(text.casefold().strip().split())


def matches_any_pattern(
    text: str,
    patterns: tuple[str, ...],
) -> bool:
    normalized = normalize_rule_text(text)

    return any(
        re.search(pattern, normalized, flags=re.IGNORECASE)
        for pattern in patterns
    )


def is_greeting(text: str) -> bool:
    return matches_any_pattern(text, GREETING_PATTERNS)


def is_casual_conversation(text: str) -> bool:
    return matches_any_pattern(
        text,
        CASUAL_CONVERSATION_PATTERNS,
    )



def count_action_indicators(text: str) -> int:
    normalized = normalize_rule_text(text)

    matches = []

    for pattern in ACTION_PATTERNS:
        for match in re.finditer(
            pattern,
            normalized,
            flags=re.IGNORECASE,
        ):
            matches.append({
                "start": match.start(),
                "end": match.end(),
                "length": match.end() - match.start(),
            })

    # Longest matches take priority.
    matches.sort(
        key=lambda item: item["length"],
        reverse=True,
    )

    accepted_spans = []

    for match in matches:
        start = match["start"]
        end = match["end"]

        overlaps = any(
            start < accepted_end and end > accepted_start
            for accepted_start, accepted_end in accepted_spans
        )

        if not overlaps:
            accepted_spans.append((start, end))

    return len(accepted_spans)


def detect_task_connectors(text: str) -> list[str]:
    normalized = normalize_rule_text(text)

    matches = []

    for connector in MULTI_TASK_CONNECTORS:
        pattern = (
            r"(?<!\w)"
            + re.escape(connector)
            + r"(?!\w)"
        )

        if re.search(pattern, normalized, flags=re.IGNORECASE):
            matches.append(connector)

    return [
        connector
        for connector in matches
        if not any(
            connector != other
            and connector in other
            for other in matches
        )
    ]


def analyze_request_structure(text: str) -> dict:
    if not isinstance(text, str):
        raise TypeError("text must be a string")

    normalized = normalize_rule_text(text)

    if not normalized:
        raise ValueError("text cannot be empty")

    greeting = is_greeting(normalized)
    casual = is_casual_conversation(normalized)

    connectors = detect_task_connectors(normalized)
    action_count = count_action_indicators(normalized)

    conversational = greeting or casual

    potential_multi_task = (
        not conversational
        and action_count >= 2
        and bool(connectors)
    )

    return {
        "is_greeting": greeting,
        "is_casual_conversation": casual,
        "is_conversational": conversational,
        "action_indicator_count": action_count,
        "task_connectors": connectors,
        "has_task_connector": bool(connectors),
        "has_multiple_action_indicators": action_count >= 2,
        "potential_multi_task": potential_multi_task,
    }
