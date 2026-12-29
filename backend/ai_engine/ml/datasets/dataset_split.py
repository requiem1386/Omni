
from __future__ import annotations

from sklearn.model_selection import train_test_split

from ai_engine.ml.datasets.agent_intents import get_dataset


RANDOM_STATE = 42
TEST_SIZE = 0.20


def split_dataset(
    test_size: float = TEST_SIZE,
    random_state: int = RANDOM_STATE,
) -> dict:
    """
    Create a reproducible stratified train/test split.
    """

    if not 0 < test_size < 1:
        raise ValueError("test_size must be between 0 and 1.")

    dataset = get_dataset()

    texts = [item["text"] for item in dataset]
    labels = [item["label"] for item in dataset]

    if not texts or len(texts) != len(labels):
        raise ValueError("Dataset is empty or inconsistent.")

    (
        train_texts,
        test_texts,
        train_labels,
        test_labels,
    ) = train_test_split(
        texts,
        labels,
        test_size=test_size,
        random_state=random_state,
        stratify=labels,
    )

    if set(train_texts) & set(test_texts):
        raise ValueError("Train/test data leakage detected.")

    if set(train_labels) != set(labels):
        raise ValueError("Some classes are missing from training data.")

    if set(test_labels) != set(labels):
        raise ValueError("Some classes are missing from test data.")

    return {
        "train_texts": train_texts,
        "test_texts": test_texts,
        "train_labels": train_labels,
        "test_labels": test_labels,
        "train_samples": len(train_texts),
        "test_samples": len(test_texts),
        "random_state": random_state,
        "test_size": test_size,
    }
