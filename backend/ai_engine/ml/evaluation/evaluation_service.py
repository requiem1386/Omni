
from __future__ import annotations

from pathlib import Path
from typing import Any

import joblib

from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
)

from ai_engine.ml.evaluation.external_intents import (
    get_external_evaluation_dataset,
    validate_external_dataset,
)

from ai_engine.ml.training.training_service import DEFAULT_MODEL_PATH


class ExternalEvaluationError(Exception):
    """Raised when external model evaluation fails."""


class AgentClassifierEvaluationService:
    """
    Evaluates a previously trained agent classifier
    on a separate external evaluation dataset.

    This service never trains or modifies the model.
    """

    def __init__(
        self,
        model_path: str | Path | None = None,
    ) -> None:
        self.model_path = Path(
            model_path or DEFAULT_MODEL_PATH
        )

    def load_model(self) -> dict[str, Any]:
        if not self.model_path.exists():
            raise ExternalEvaluationError(
                f"Model artifact does not exist: {self.model_path}"
            )

        try:
            artifact = joblib.load(self.model_path)

            if not isinstance(artifact, dict):
                raise ExternalEvaluationError(
                    "Invalid model artifact format."
                )

            if "model" not in artifact or "metadata" not in artifact:
                raise ExternalEvaluationError(
                    "Model artifact is missing model or metadata."
                )

            model = artifact["model"]

            if not hasattr(model, "predict"):
                raise ExternalEvaluationError(
                    "Loaded artifact does not contain a valid classifier."
                )

            return artifact

        except ExternalEvaluationError:
            raise

        except Exception as exc:
            raise ExternalEvaluationError(
                f"Could not load model: {exc}"
            ) from exc

    def evaluate(self) -> dict[str, Any]:
        try:
            validation = validate_external_dataset()

            if not validation["valid"]:
                raise ExternalEvaluationError(
                    f"External dataset validation failed: {validation}"
                )

            dataset = get_external_evaluation_dataset()

            texts = [item["text"] for item in dataset]
            actual_labels = [item["label"] for item in dataset]

            artifact = self.load_model()

            model = artifact["model"]
            metadata = artifact["metadata"]

            predictions = model.predict(texts)

            probabilities = None

            if hasattr(model, "predict_proba"):
                probabilities = model.predict_proba(texts)

            classes = list(model.classes_)

            accuracy = accuracy_score(
                actual_labels,
                predictions,
            )

            macro_f1 = f1_score(
                actual_labels,
                predictions,
                labels=classes,
                average="macro",
                zero_division=0,
            )

            report = classification_report(
                actual_labels,
                predictions,
                labels=classes,
                target_names=classes,
                output_dict=True,
                zero_division=0,
            )

            matrix = confusion_matrix(
                actual_labels,
                predictions,
                labels=classes,
            )

            errors = []

            for index, (text, actual, predicted) in enumerate(
                zip(texts, actual_labels, predictions)
            ):
                if actual == predicted:
                    continue

                error = {
                    "text": text,
                    "actual_label": str(actual),
                    "predicted_label": str(predicted),
                }

                if probabilities is not None:
                    probability_row = probabilities[index]

                    ranked = sorted(
                        [
                            {
                                "label": str(label),
                                "probability": float(probability),
                            }
                            for label, probability in zip(
                                classes,
                                probability_row,
                            )
                        ],
                        key=lambda item: item["probability"],
                        reverse=True,
                    )

                    error["predicted_confidence"] = next(
                        (
                            item["probability"]
                            for item in ranked
                            if item["label"] == str(predicted)
                        ),
                        0.0,
                    )

                    error["top_predictions"] = ranked[:3]

                errors.append(error)

            return {
                "success": True,
                "model_version": metadata.get("model_version"),
                "model_path": str(self.model_path),
                "evaluation_samples": len(texts),
                "evaluation_classes": len(classes),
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
                "correct_predictions": (
                    len(texts) - len(errors)
                ),
                "misclassified_count": len(errors),
                "classification_report": report,
                "confusion_matrix": matrix.tolist(),
                "confusion_matrix_labels": [
                    str(label) for label in classes
                ],
                "misclassified_samples": errors,
            }

        except ExternalEvaluationError:
            raise

        except Exception as exc:
            raise ExternalEvaluationError(
                f"External evaluation failed: {exc}"
            ) from exc


def evaluate_agent_classifier() -> dict[str, Any]:
    return AgentClassifierEvaluationService().evaluate()
