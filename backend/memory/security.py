
import re


class MemorySecurityService:

    REDACTION = "[REDACTED]"

    SECRET_PATTERNS = [

        # API keys, tokens and client secrets
        re.compile(
            r"""(?i)\b(api[_-]?key|access[_-]?token|refresh[_-]?token|"""
            r"""auth[_-]?token|secret[_-]?key|client[_-]?secret)"""
            r"""(\s*(?:[:=]|\bis\b)\s*)["']?([^\s"'&,;]+)["']?"""
        ),

        # Passwords
        re.compile(
            r"""(?i)\b(password|passwd|pwd)"""
            r"""\s*(?:[:=]|\bis\b)\s*["']?([^\s"'&,;]+)["']?"""
        ),

        # Bearer tokens
        re.compile(
            r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+"
        ),

        # GitHub tokens
        re.compile(
            r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"
        ),

        # OpenAI-style API keys
        re.compile(
            r"\bsk-[A-Za-z0-9_-]{20,}\b"
        ),

        # AWS access key IDs
        re.compile(
            r"\bAKIA[0-9A-Z]{16}\b"
        ),

        # PEM private keys
        re.compile(
            r"-----BEGIN [A-Z ]*PRIVATE KEY-----"
            r".*?"
            r"-----END [A-Z ]*PRIVATE KEY-----",
            re.DOTALL,
        ),

        # JWT tokens
        re.compile(
            r"\beyJ[A-Za-z0-9_-]{5,}\."
            r"[A-Za-z0-9_-]{5,}\."
            r"[A-Za-z0-9_-]{5,}\b"
        ),
    ]

    SENSITIVE_PATTERNS = [

        # Email addresses
        re.compile(
            r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
        ),

        # Phone numbers
        re.compile(
            r"(?<!\w)(?:\+?\d[\d\s().-]{7,}\d)(?!\w)"
        ),

        # IPv4 addresses
        re.compile(
            r"\b(?:\d{1,3}\.){3}\d{1,3}\b"
        ),
    ]

    @classmethod
    def redact_secrets(cls, text):

        if not isinstance(text, str):
            return ""

        result = text

        for index, pattern in enumerate(cls.SECRET_PATTERNS):

            if index in (0, 1):
                result = pattern.sub(
                    lambda match: (
                        f"{match.group(1)}={cls.REDACTION}"
                    ),
                    result,
                )
            else:
                result = pattern.sub(
                    cls.REDACTION,
                    result,
                )

        return result

    @classmethod
    def redact_sensitive_data(cls, text):

        if not isinstance(text, str):
            return ""

        result = text

        for pattern in cls.SENSITIVE_PATTERNS:
            result = pattern.sub(
                cls.REDACTION,
                result,
            )

        return result

    @classmethod
    def contains_sensitive_data(cls, text):

        if not isinstance(text, str):
            return True

        return any(
            pattern.search(text)
            for pattern in cls.SENSITIVE_PATTERNS
        )

    @classmethod
    def sanitize_text(cls, text):

        if not isinstance(text, str):
            return ""

        result = cls.redact_secrets(text)
        result = cls.redact_sensitive_data(result)

        return result
