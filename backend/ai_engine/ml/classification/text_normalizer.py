
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable


# Arabic characters that should be normalized to Persian equivalents.
CHARACTER_TRANSLATION = str.maketrans({
    "ي": "ی",
    "ى": "ی",
    "ك": "ک",
    "ۀ": "ه",
    "ة": "ه",
    "ؤ": "و",
    "إ": "ا",
    "أ": "ا",
})

# Persian and Arabic digits are converted to English digits.
DIGIT_TRANSLATION = str.maketrans(
    "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
    "01234567890123456789",
)

# Arabic diacritics and Quranic annotation marks.
DIACRITICS_PATTERN = re.compile(
    "[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED]"
)

# Multiple whitespace characters.
WHITESPACE_PATTERN = re.compile(r"\s+")

# Repeated ZWNJ characters.
ZWNJ_PATTERN = re.compile("\u200c+")


def normalize_text(text: str) -> str:
    """
    Normalize Persian and English text before ML processing.

    Operations:
        1. Validate input.
        2. Apply Unicode normalization.
        3. Normalize Arabic/Persian characters.
        4. Convert Persian and Arabic digits to English digits.
        5. Remove Arabic diacritics.
        6. Remove Arabic tatweel.
        7. Normalize zero-width non-joiner characters.
        8. Normalize whitespace.
        9. Convert English characters to lowercase.

    Punctuation is intentionally preserved.
    """

    if not isinstance(text, str):
        raise TypeError(
            f"text must be str, received {type(text).__name__}"
        )

    if not text:
        return ""

    # Unicode compatibility normalization.
    text = unicodedata.normalize("NFKC", text)

    # Normalize Arabic and Persian character variants.
    text = text.translate(CHARACTER_TRANSLATION)

    # Normalize digits.
    text = text.translate(DIGIT_TRANSLATION)

    # Remove Arabic diacritics.
    text = DIACRITICS_PATTERN.sub("", text)

    # Remove Arabic tatweel.
    text = text.replace("ـ", "")

    # Preserve ZWNJ, but remove repeated occurrences.
    text = ZWNJ_PATTERN.sub("\u200c", text)

    # Remove spaces immediately surrounding ZWNJ.
    text = re.sub(r"\s*\u200c\s*", "\u200c", text)

    # Normalize whitespace.
    text = WHITESPACE_PATTERN.sub(" ", text)

    # Normalize English casing.
    text = text.casefold()

    return text.strip()


def normalize_texts(texts: Iterable[str]) -> list[str]:
    """
    Normalize a collection of text samples.
    """

    return [
        normalize_text(text)
        for text in texts
    ]
