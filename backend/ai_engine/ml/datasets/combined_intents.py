
from __future__ import annotations

from collections import Counter

from ai_engine.agents.schemas import SUPPORTED_AGENT_TYPES
from ai_engine.ml.classification.text_normalizer import normalize_text
from ai_engine.ml.datasets.agent_intents import get_dataset
from ai_engine.ml.datasets.hard_examples_v3 import get_hard_examples
from ai_engine.ml.datasets.hard_examples_v4 import get_hard_examples_v4


DATASET_VERSION = "combined_v2"

EXPECTED_TOTAL_SAMPLES = 440
EXPECTED_CLASSES = 10
EXPECTED_SAMPLES_PER_CLASS = 44


class CombinedDatasetError(Exception):
    """Raised when the combined intent dataset is invalid."""


def get_combined_dataset() -> list[dict[str, str]]:
    original_dataset = get_dataset()
    hard_examples_v3 = get_hard_examples()
    hard_examples_v4 = get_hard_examples_v4()

    combined = [
        sample.copy()
        for dataset in (
            original_dataset,
            hard_examples_v3,
            hard_examples_v4,
        )
        for sample in dataset
    ]

    return combined


def validate_combined_dataset() -> dict:
    dataset = get_combined_dataset()

    errors = []
    normalized_texts = []
    class_counts = Counter()
    invalid_samples = 0

    if not dataset:
        errors.append("Combined dataset is empty.")

    for index, sample in enumerate(dataset):
        if not isinstance(sample, dict):
            errors.append(
                f"Sample {index} is not a dictionary."
            )
            invalid_samples += 1
            continue

        text = sample.get("text")
        label = sample.get("label")

        if not isinstance(text, str) or not text.strip():
            errors.append(
                f"Sample {index} has invalid or empty text."
            )
            invalid_samples += 1
            continue

        if not isinstance(label, str):
            errors.append(
                f"Sample {index} has an invalid label type."
            )
            invalid_samples += 1
            continue

        if label not in SUPPORTED_AGENT_TYPES:
            errors.append(
                f"Sample {index} has unsupported label: {label!r}."
            )
            invalid_samples += 1
            continue

        normalized = normalize_text(text)

        if not normalized:
            errors.append(
                f"Sample {index} becomes empty after normalization."
            )
            invalid_samples += 1
            continue

        normalized_texts.append(normalized)
        class_counts[label] += 1

    duplicate_count = (
        len(normalized_texts) - len(set(normalized_texts))
    )

    if duplicate_count:
        errors.append(
            f"Found {duplicate_count} duplicate normalized samples."
        )

    missing_classes = sorted(
        SUPPORTED_AGENT_TYPES - set(class_counts.keys())
    )

    if missing_classes:
        errors.append(
            f"Missing supported classes: {missing_classes}"
        )

    incorrect_class_counts = {
        label: class_counts.get(label, 0)
        for label in sorted(SUPPORTED_AGENT_TYPES)
        if class_counts.get(label, 0) != EXPECTED_SAMPLES_PER_CLASS
    }

    if incorrect_class_counts:
        errors.append(
            "Incorrect samples per class: "
            f"{incorrect_class_counts}"
        )

    if len(dataset) != EXPECTED_TOTAL_SAMPLES:
        errors.append(
            f"Expected {EXPECTED_TOTAL_SAMPLES} samples, "
            f"found {len(dataset)}."
        )

    if len(SUPPORTED_AGENT_TYPES) != EXPECTED_CLASSES:
        errors.append(
            f"Expected {EXPECTED_CLASSES} supported classes, "
            f"found {len(SUPPORTED_AGENT_TYPES)}."
        )

    return {
        "valid": len(errors) == 0,
        "dataset_version": DATASET_VERSION,
        "total_samples": len(dataset),
        "total_classes": len(class_counts),
        "samples_per_class": dict(sorted(class_counts.items())),
        "duplicate_samples": duplicate_count,
        "invalid_samples": invalid_samples,
        "missing_classes": missing_classes,
        "incorrect_class_counts": incorrect_class_counts,
        "errors": errors,
    }


def get_validated_combined_dataset() -> list[dict[str, str]]:
    validation = validate_combined_dataset()

    if not validation["valid"]:
        raise CombinedDatasetError(
            "Combined dataset validation failed: "
            f"{validation['errors']}"
        )

    return get_combined_dataset()
