
from __future__ import annotations

import json
import os
import tempfile

from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import sklearn

from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
)
from sklearn.model_selection import train_test_split

from ai_engine.agents.schemas import SUPPORTED_AGENT_TYPES

from ai_engine.ml.classification.model import build_classifier
from ai_engine.ml.classification.text_normalizer import normalize_text

from ai_engine.ml.datasets.combined_intents import (
    DATASET_VERSION,
    get_validated_combined_dataset,
    validate_combined_dataset,
)


# =============================================================
# CONFIGURATION
# =============================================================

RANDOM_STATE = 42
TEST_SIZE = 0.20

MODEL_VERSION = "4.0.0"

MODEL_FILENAME = "agent_classifier.joblib"
ERROR_REPORT_FILENAME = "agent_classifier_misclassifications.json"

ARTIFACTS_DIR = Path(__file__).resolve().parents[1] / "artifacts"

DEFAULT_MODEL_PATH = ARTIFACTS_DIR / MODEL_FILENAME
DEFAULT_ERROR_REPORT_PATH = ARTIFACTS_DIR / ERROR_REPORT_FILENAME


# =============================================================
# EXCEPTIONS
# =============================================================

class TrainingServiceError(Exception):
    """Raised when the ML training process fails."""


# =============================================================
# TRAINING SERVICE
# =============================================================

class AgentClassifierTrainingService:
    """
    OMNI AI bilingual agent intent classification trainer.

    Dataset:
        - Original samples: 240
        - Hard examples V3: 100
        - Hard examples V4: 100
        - Combined samples: 440
        - Supported classes: 10
        - Samples per class: 44

    Training:
        - Stratified train/test split
        - 80% training data
        - 20% test data
        - Reproducible random state

    Evaluation:
        - Accuracy
        - Macro F1
        - Classification report
        - Confusion matrix
        - Misclassification analysis

    Persistence:
        - Atomic model saving
        - Atomic error report saving
        - Versioned model metadata
    """

    def __init__(
        self,
        model_path: str | Path | None = None,
        error_report_path: str | Path | None = None,
        test_size: float = TEST_SIZE,
        random_state: int = RANDOM_STATE,
    ) -> None:

        if not 0 < test_size < 1:
            raise ValueError(
                "test_size must be between 0 and 1."
            )

        self.model_path = Path(
            model_path or DEFAULT_MODEL_PATH
        )

        self.error_report_path = Path(
            error_report_path or DEFAULT_ERROR_REPORT_PATH
        )

        self.test_size = test_size
        self.random_state = random_state

    # =========================================================
    # DATASET PREPARATION
    # =========================================================

    def load_dataset(self) -> dict[str, Any]:
        """
        Validate and load combined_v2.

        Expected:
            Total: 440
            Train: 352
            Test: 88
        """

        try:
            validation = validate_combined_dataset()

            if not validation["valid"]:
                raise TrainingServiceError(
                    "Combined dataset validation failed: "
                    f"{validation['errors']}"
                )

            dataset = get_validated_combined_dataset()

            if not dataset:
                raise TrainingServiceError(
                    "Combined dataset is empty."
                )

            texts = [
                sample["text"]
                for sample in dataset
            ]

            labels = [
                sample["label"]
                for sample in dataset
            ]

            if len(texts) != len(labels):
                raise TrainingServiceError(
                    "Dataset texts and labels have different lengths."
                )

            if set(labels) != SUPPORTED_AGENT_TYPES:
                raise TrainingServiceError(
                    "Dataset does not contain exactly "
                    "the supported agent classes."
                )

            normalized_texts = [
                normalize_text(text)
                for text in texts
            ]

            if len(set(normalized_texts)) != len(texts):
                raise TrainingServiceError(
                    "Duplicate normalized samples detected."
                )

            class_counts = Counter(labels)

            if set(class_counts) != SUPPORTED_AGENT_TYPES:
                raise TrainingServiceError(
                    "Some supported classes are missing."
                )

            insufficient_classes = {
                label: count
                for label, count in class_counts.items()
                if count < 4
            }

            if insufficient_classes:
                raise TrainingServiceError(
                    "Each class needs at least four samples. "
                    f"Insufficient classes: {insufficient_classes}"
                )

            (
                train_texts,
                test_texts,
                train_labels,
                test_labels,
            ) = train_test_split(
                texts,
                labels,
                test_size=self.test_size,
                random_state=self.random_state,
                stratify=labels,
            )

            # -------------------------------------------------
            # Split integrity checks
            # -------------------------------------------------

            if len(train_texts) != len(train_labels):
                raise TrainingServiceError(
                    "Training texts and labels have different lengths."
                )

            if len(test_texts) != len(test_labels):
                raise TrainingServiceError(
                    "Test texts and labels have different lengths."
                )

            train_normalized = {
                normalize_text(text)
                for text in train_texts
            }

            test_normalized = {
                normalize_text(text)
                for text in test_texts
            }

            if train_normalized & test_normalized:
                raise TrainingServiceError(
                    "Train/test data leakage detected."
                )

            if set(train_labels) != SUPPORTED_AGENT_TYPES:
                raise TrainingServiceError(
                    "Training data does not contain all supported classes."
                )

            if set(test_labels) != SUPPORTED_AGENT_TYPES:
                raise TrainingServiceError(
                    "Test data does not contain all supported classes."
                )

            train_counts = Counter(train_labels)
            test_counts = Counter(test_labels)

            if set(train_counts) != set(test_counts):
                raise TrainingServiceError(
                    "Training and test class distributions are inconsistent."
                )

            return {
                "train_texts": train_texts,
                "test_texts": test_texts,
                "train_labels": train_labels,
                "test_labels": test_labels,

                "dataset_samples": len(dataset),
                "dataset_classes": len(class_counts),

                "train_samples": len(train_texts),
                "test_samples": len(test_texts),

                "class_counts": dict(sorted(class_counts.items())),
                "train_class_counts": dict(sorted(train_counts.items())),
                "test_class_counts": dict(sorted(test_counts.items())),

                "random_state": self.random_state,
                "test_size": self.test_size,

                "split_strategy": "stratified",
                "dataset_version": DATASET_VERSION,
            }

        except TrainingServiceError:
            raise

        except Exception as exc:
            raise TrainingServiceError(
                f"Could not load combined training dataset: {exc}"
            ) from exc

    # =========================================================
    # MISCLASSIFICATION ANALYSIS
    # =========================================================

    def analyze_errors(
        self,
        texts: list[str],
        actual_labels: list[str],
        predicted_labels: list[str],
        probabilities: Any,
        classes: list[str],
    ) -> list[dict[str, Any]]:

        errors = []

        for text, actual, predicted, probability_row in zip(
            texts,
            actual_labels,
            predicted_labels,
            probabilities,
        ):

            if actual == predicted:
                continue

            class_probabilities = {
                label: float(probability)
                for label, probability in zip(
                    classes,
                    probability_row,
                )
            }

            predicted_confidence = class_probabilities.get(
                predicted,
                0.0,
            )

            actual_confidence = class_probabilities.get(
                actual,
                0.0,
            )

            top_predictions = sorted(
                class_probabilities.items(),
                key=lambda item: item[1],
                reverse=True,
            )[:3]

            errors.append({
                "text": text,
                "actual_label": actual,
                "predicted_label": predicted,

                "predicted_confidence": round(
                    predicted_confidence,
                    6,
                ),

                "actual_label_confidence": round(
                    actual_confidence,
                    6,
                ),

                "top_predictions": [
                    {
                        "label": label,
                        "probability": round(
                            probability,
                            6,
                        ),
                    }
                    for label, probability in top_predictions
                ],
            })

        return errors

    # =========================================================
    # ATOMIC JSON REPORT SAVING
    # =========================================================

    def save_error_report(
        self,
        report: dict[str, Any],
    ) -> None:

        self.error_report_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        temporary_path = None

        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                prefix="agent_errors_",
                suffix=".tmp",
                dir=self.error_report_path.parent,
                delete=False,
            ) as temporary_file:

                temporary_path = Path(
                    temporary_file.name
                )

                json.dump(
                    report,
                    temporary_file,
                    ensure_ascii=False,
                    indent=4,
                )

            os.replace(
                temporary_path,
                self.error_report_path,
            )

        except Exception as exc:

            if (
                temporary_path is not None
                and temporary_path.exists()
            ):
                temporary_path.unlink()

            raise TrainingServiceError(
                f"Could not save error report: {exc}"
            ) from exc

    # =========================================================
    # MODEL TRAINING AND EVALUATION
    # =========================================================

    def train(self) -> dict[str, Any]:

        try:
            # -------------------------------------------------
            # 1. Load and validate dataset
            # -------------------------------------------------

            dataset = self.load_dataset()

            x_train = dataset["train_texts"]
            x_test = dataset["test_texts"]

            y_train = dataset["train_labels"]
            y_test = dataset["test_labels"]

            dataset_samples = dataset["dataset_samples"]
            dataset_classes = dataset["dataset_classes"]

            # -------------------------------------------------
            # 2. Build classifier
            # -------------------------------------------------

            model = build_classifier()

            # -------------------------------------------------
            # 3. Train exclusively on training data
            # -------------------------------------------------

            model.fit(
                x_train,
                y_train,
            )

            # -------------------------------------------------
            # 4. Evaluate on held-out test data
            # -------------------------------------------------

            predictions = model.predict(x_test)

            probabilities = model.predict_proba(x_test)

            classes = list(model.classes_)

            accuracy = accuracy_score(
                y_test,
                predictions,
            )

            macro_f1 = f1_score(
                y_test,
                predictions,
                labels=classes,
                average="macro",
                zero_division=0,
            )

            classification_metrics = classification_report(
                y_test,
                predictions,
                labels=classes,
                target_names=classes,
                output_dict=True,
                zero_division=0,
            )

            matrix = confusion_matrix(
                y_test,
                predictions,
                labels=classes,
            )

            # -------------------------------------------------
            # 5. Analyze errors
            # -------------------------------------------------

            misclassified = self.analyze_errors(
                texts=x_test,
                actual_labels=y_test,
                predicted_labels=predictions,
                probabilities=probabilities,
                classes=classes,
            )

            correct_predictions = (
                len(y_test) - len(misclassified)
            )

            # -------------------------------------------------
            # 6. Evaluation metadata
            # -------------------------------------------------

            created_at = datetime.now(
                timezone.utc
            ).isoformat()

            evaluation = {
                "accuracy": float(accuracy),
                "accuracy_percent": round(
                    float(accuracy) * 100,
                    2,
                ),

                "macro_f1": float(macro_f1),
                "macro_f1_percent": round(
                    float(macro_f1) * 100,
                    2,
                ),

                "classification_report": classification_metrics,

                "confusion_matrix": matrix.tolist(),
                "confusion_matrix_labels": classes,

                "train_samples": len(y_train),
                "test_samples": len(y_test),

                "correct_predictions": correct_predictions,
                "misclassified_count": len(misclassified),

                "probability_shape": list(
                    probabilities.shape
                ),
            }

            # -------------------------------------------------
            # 7. Model metadata
            # -------------------------------------------------

            metadata = {
                "model_name": (
                    "OMNI AI Agent Intent Classifier"
                ),

                "model_version": MODEL_VERSION,

                "created_at": created_at,

                "sklearn_version": sklearn.__version__,

                "dataset": {
                    "name": "OMNI AI Combined Intent Dataset",
                    "version": dataset["dataset_version"],
                    "total_samples": dataset_samples,
                    "class_count": dataset_classes,
                    "samples_per_class": dataset["class_counts"],
                },

                "classes": classes,

                "training": {
                    "random_state": self.random_state,
                    "test_size": self.test_size,
                    "split_strategy": "stratified",
                    "split_version": "3.0.0",

                    "train_samples": len(x_train),
                    "test_samples": len(x_test),

                    "train_class_counts": dataset["train_class_counts"],
                    "test_class_counts": dataset["test_class_counts"],
                },

                "evaluation": evaluation,
            }

            # -------------------------------------------------
            # 8. Error report
            # -------------------------------------------------

            error_report = {
                "model_name": metadata["model_name"],
                "model_version": MODEL_VERSION,
                "dataset_version": dataset["dataset_version"],
                "created_at": created_at,

                "dataset_samples": dataset_samples,

                "train_samples": len(y_train),
                "test_samples": len(y_test),

                "accuracy": float(accuracy),
                "macro_f1": float(macro_f1),

                "misclassified_count": len(misclassified),

                "misclassified_samples": misclassified,
            }

            # -------------------------------------------------
            # 9. Artifact
            # -------------------------------------------------

            artifact = {
                "model": model,
                "metadata": metadata,
            }

            # -------------------------------------------------
            # 10. Persist reports and model
            # -------------------------------------------------

            self.save_error_report(
                error_report
            )

            self.save_model(
                artifact
            )

            # -------------------------------------------------
            # 11. Return result
            # -------------------------------------------------

            return {
                "success": True,

                "model_version": MODEL_VERSION,

                "metadata": metadata,

                "model_path": str(
                    self.model_path
                ),

                "error_report_path": str(
                    self.error_report_path
                ),

                "dataset_samples": dataset_samples,
                "dataset_classes": dataset_classes,

                "accuracy": float(accuracy),
                "accuracy_percent": round(
                    float(accuracy) * 100,
                    2,
                ),

                "macro_f1": float(macro_f1),
                "macro_f1_percent": round(
                    float(macro_f1) * 100,
                    2,
                ),

                "train_samples": len(x_train),
                "test_samples": len(x_test),

                "correct_predictions": correct_predictions,
                "misclassified_count": len(misclassified),

                "probability_shape": list(
                    probabilities.shape
                ),
            }

        except TrainingServiceError:
            raise

        except Exception as exc:
            raise TrainingServiceError(
                f"Agent classifier training failed: {exc}"
            ) from exc

    # =========================================================
    # ATOMIC MODEL PERSISTENCE
    # =========================================================

    def save_model(
        self,
        artifact: dict[str, Any],
    ) -> None:

        self.model_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        temporary_path = None

        try:
            with tempfile.NamedTemporaryFile(
                prefix="agent_classifier_",
                suffix=".tmp",
                dir=self.model_path.parent,
                delete=False,
            ) as temporary_file:

                temporary_path = Path(
                    temporary_file.name
                )

            joblib.dump(
                artifact,
                temporary_path,
                compress=3,
            )

            os.replace(
                temporary_path,
                self.model_path,
            )

        except Exception as exc:

            if (
                temporary_path is not None
                and temporary_path.exists()
            ):
                temporary_path.unlink()

            raise TrainingServiceError(
                f"Could not save trained model: {exc}"
            ) from exc


# =============================================================
# PUBLIC TRAINING ENTRY POINT
# =============================================================

def train_agent_classifier() -> dict[str, Any]:
    """
    Convenient entry point for training the OMNI AI classifier.
    """

    service = AgentClassifierTrainingService()

    return service.train()
