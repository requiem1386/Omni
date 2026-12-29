
from __future__ import annotations

from pathlib import Path
from typing import Any

import joblib

from ai_engine.ml.training.training_service import DEFAULT_MODEL_PATH
from ai_engine.ml.classification.intent_rules import (
    analyze_request_structure,
)


class IntentIntelligenceError(Exception):
    """Raised when intent intelligence processing fails."""


class IntentIntelligenceService:
    """
    Analyzes user requests using ML classification and rule-based
    request structure analysis.

    Responsibilities:
    - Primary intent prediction
    - Secondary intent detection
    - Confidence analysis
    - Ambiguity detection
    - Greeting and casual conversation detection
    - Multi-task request detection
    - Candidate workflow identification

    This service does not select or execute agents.
    """

    DEFAULT_MIN_CONFIDENCE = 0.45
    DEFAULT_SECONDARY_THRESHOLD = 0.20
    DEFAULT_SECONDARY_MARGIN = 0.25
    DEFAULT_AMBIGUITY_MARGIN = 0.12

    MAX_TEXT_LENGTH = 10000

    def __init__(
        self,
        model_path: str | Path | None = None,
        min_confidence: float = DEFAULT_MIN_CONFIDENCE,
        secondary_threshold: float = DEFAULT_SECONDARY_THRESHOLD,
        secondary_margin: float = DEFAULT_SECONDARY_MARGIN,
        ambiguity_margin: float = DEFAULT_AMBIGUITY_MARGIN,
    ) -> None:
        self.model_path = Path(model_path or DEFAULT_MODEL_PATH)

        self.min_confidence = min_confidence
        self.secondary_threshold = secondary_threshold
        self.secondary_margin = secondary_margin
        self.ambiguity_margin = ambiguity_margin

        self._artifact: dict[str, Any] | None = None
        self._model = None
        self._metadata: dict[str, Any] = {}

        self._validate_thresholds()

    def _validate_thresholds(self) -> None:
        thresholds = {
            "min_confidence": self.min_confidence,
            "secondary_threshold": self.secondary_threshold,
            "secondary_margin": self.secondary_margin,
            "ambiguity_margin": self.ambiguity_margin,
        }

        for name, value in thresholds.items():
            if not isinstance(value, (int, float)):
                raise ValueError(f"{name} must be numeric.")

            if not 0 <= value <= 1:
                raise ValueError(
                    f"{name} must be between 0 and 1."
                )

    def load_model(self) -> dict[str, Any]:
        if self._artifact is not None:
            return self._artifact

        if not self.model_path.exists():
            raise IntentIntelligenceError(
                f"Model artifact does not exist: {self.model_path}"
            )

        try:
            artifact = joblib.load(self.model_path)

            if not isinstance(artifact, dict):
                raise IntentIntelligenceError(
                    "Invalid model artifact format."
                )

            if "model" not in artifact or "metadata" not in artifact:
                raise IntentIntelligenceError(
                    "Artifact must contain model and metadata."
                )

            model = artifact["model"]
            metadata = artifact["metadata"]

            if not hasattr(model, "predict_proba"):
                raise IntentIntelligenceError(
                    "Classifier does not support predict_proba."
                )

            if not hasattr(model, "classes_"):
                raise IntentIntelligenceError(
                    "Classifier does not expose classes_."
                )

            if not isinstance(metadata, dict):
                raise IntentIntelligenceError(
                    "Invalid model metadata."
                )

            self._artifact = artifact
            self._model = model
            self._metadata = metadata

            return artifact

        except IntentIntelligenceError:
            raise

        except Exception as exc:
            raise IntentIntelligenceError(
                f"Could not load intent classifier: {exc}"
            ) from exc

    def analyze(self, text: str) -> dict[str, Any]:
        if not isinstance(text, str):
            raise IntentIntelligenceError(
                "Input text must be a string."
            )

        text = text.strip()

        if not text:
            raise IntentIntelligenceError(
                "Input text cannot be empty."
            )

        if len(text) > self.MAX_TEXT_LENGTH:
            raise IntentIntelligenceError(
                f"Input exceeds maximum length of {self.MAX_TEXT_LENGTH}."
            )

        self.load_model()

        try:
            # --------------------------------------------------
            # 1. ML-based intent prediction
            # --------------------------------------------------

            probabilities = self._model.predict_proba([text])[0]
            classes = self._model.classes_

            predictions = [
                {
                    "intent": str(label),
                    "confidence": float(probability),
                }
                for label, probability in zip(classes, probabilities)
            ]

            predictions.sort(
                key=lambda item: item["confidence"],
                reverse=True,
            )

            if not predictions:
                raise IntentIntelligenceError(
                    "Classifier returned no predictions."
                )

            primary = predictions[0]
            ml_primary_intent = primary["intent"]

            # --------------------------------------------------
            # 2. Secondary intent detection
            # --------------------------------------------------

            secondary = [
                item
                for item in predictions[1:]
                if (
                    item["confidence"] >= self.secondary_threshold
                    and primary["confidence"] - item["confidence"]
                    <= self.secondary_margin
                )
            ]

            second_confidence = (
                predictions[1]["confidence"]
                if len(predictions) > 1
                else 0.0
            )

            confidence_margin = (
                primary["confidence"] - second_confidence
            )

            # --------------------------------------------------
            # 3. ML uncertainty detection
            # --------------------------------------------------

            ambiguous = (
                primary["confidence"] < self.min_confidence
                or confidence_margin <= self.ambiguity_margin
            )

            # --------------------------------------------------
            # 4. Rule-based request structure analysis
            # --------------------------------------------------

            request_structure = analyze_request_structure(text)

            conversational = request_structure[
                "is_conversational"
            ]
            # Conversational messages should not be routed
# to specialized task agents.
            if conversational:
                 primary_intent = "general"
            else:
                primary_intent = ml_primary_intent

            # --------------------------------------------------
            # 5. Confidence level
            # --------------------------------------------------

            if primary["confidence"] >= 0.70:
                confidence_level = "high"

            elif primary["confidence"] >= self.min_confidence:
                confidence_level = "medium"

            else:
                confidence_level = "low"

            # --------------------------------------------------
            # 6. Clarification decision
            # --------------------------------------------------

            requires_clarification = (
                ambiguous and not conversational
            )

            # --------------------------------------------------
            # 7. Multi-task and workflow detection
            # --------------------------------------------------

            potential_multi_intent = (
                len(secondary) > 0
                and confidence_margin <= self.secondary_margin
            )

            potential_multi_task = request_structure[
                "potential_multi_task"
            ]

            is_candidate_workflow = potential_multi_task

            # --------------------------------------------------
            # 8. Model metadata
            # --------------------------------------------------

            model_version = self._metadata.get(
                "model_version",
                "unknown",
            )

            dataset_metadata = self._metadata.get(
                "dataset",
                {},
            )

            dataset_version = (
                dataset_metadata.get("version", "unknown")
                if isinstance(dataset_metadata, dict)
                else "unknown"
            )

            # --------------------------------------------------
            # 9. Final response
            # --------------------------------------------------

            return {
                "success": True,

                # ML predictions
                "primary_intent": primary_intent,
"ml_primary_intent": ml_primary_intent,
                "primary_confidence": primary["confidence"],
                "secondary_intents": secondary,
                "top_predictions": predictions[:3],

                # Confidence and ambiguity
                "confidence_margin": confidence_margin,
                "confidence_level": confidence_level,
                "is_ambiguous": ambiguous,
                "requires_clarification": requires_clarification,

                # Conversation detection
                "is_conversational": conversational,
                "is_greeting": request_structure["is_greeting"],
                "is_casual_conversation": request_structure[
                    "is_casual_conversation"
                ],

                # Multi-intent and multi-task
                "potential_multi_intent": potential_multi_intent,
                "potential_multi_task": potential_multi_task,
                "is_candidate_workflow": is_candidate_workflow,

                # Request structure
                "request_structure": request_structure,

                # Model metadata
                "model_version": model_version,
                "dataset_version": dataset_version,
            }

        except IntentIntelligenceError:
            raise

        except Exception as exc:
            raise IntentIntelligenceError(
                f"Intent analysis failed: {exc}"
            ) from exc

    def analyze_batch(
        self,
        texts: list[str],
    ) -> list[dict[str, Any]]:
        if not isinstance(texts, list):
            raise IntentIntelligenceError(
                "texts must be a list."
            )

        return [
            self.analyze(text)
            for text in texts
        ]
