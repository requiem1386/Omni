
from __future__ import annotations

import re
from typing import Any

from ai_engine.ml.classification.intent_rules import (
    analyze_request_structure,
    count_action_indicators,
)
from ai_engine.ml.services.intent_intelligence import (
    IntentIntelligenceService,
)


class TaskSegmentationError(Exception):
    """Raised when task segmentation fails."""


class TaskSegmentationService:
    """
    Splits multi-task user requests into ordered tasks.

    Responsibilities:
    - Detect candidate multi-task requests
    - Split requests using task connectors
    - Classify each extracted task independently
    - Preserve task ordering
    - Build sequential dependencies

    This service does not execute tasks or create workflows.
    """

    CONNECTORS = (
        # Persian compound connectors
        "و در نهایت",
        "و سپس",
        "و بعد",
        "بعد از آن",
        "علاوه بر این",
        "همچنین",

        # English compound connectors
        "and after that",
        "and finally",
        "and then",
        "after that",
        "additionally",

        # Simple connectors
        "finally",
        "then",
        "also",
        "and",
        "و",
    )

    MAX_TASKS = 15
    MAX_TEXT_LENGTH = 10000

    def __init__(
        self,
        intent_service: IntentIntelligenceService | None = None,
    ) -> None:
        self.intent_service = (
            intent_service or IntentIntelligenceService()
        )

        alternatives = sorted(
            self.CONNECTORS,
            key=len,
            reverse=True,
        )

        connector_pattern = "|".join(
            re.escape(connector)
            for connector in alternatives
        )

        self.connector_regex = re.compile(
            r"(?<!\w)("
            + connector_pattern
            + r")(?!\w)",
            flags=re.IGNORECASE,
        )

    @staticmethod
    def _normalize_spacing(text: str) -> str:
        return " ".join(text.strip().split())

    def _split_request(
        self,
        text: str,
    ) -> tuple[list[str], list[str]]:
        """
        Split text into task segments and return connectors.
        """

        segments = []
        connectors = []

        last_position = 0

        for match in self.connector_regex.finditer(text):
            segment = text[last_position:match.start()].strip()

            if segment:
                segments.append(segment)

            connectors.append(match.group(1))

            last_position = match.end()

        final_segment = text[last_position:].strip()

        if final_segment:
            segments.append(final_segment)

        return segments, connectors

    @staticmethod
    def _is_valid_segmentation(
        segments: list[str],
    ) -> bool:
        """
        Require at least two meaningful action-bearing segments.
        """

        if len(segments) < 2:
            return False

        action_segments = sum(
            count_action_indicators(segment) > 0
            for segment in segments
        )

        return action_segments >= 2

    def _build_steps(
        self,
        segments: list[str],
        connectors: list[str],
    ) -> list[dict[str, Any]]:
        steps = []

        for index, segment in enumerate(segments):

            try:
                intelligence = self.intent_service.analyze(
                    segment
                )

            except Exception as exc:
                raise TaskSegmentationError(
                    f"Could not analyze task {index + 1}: {exc}"
                ) from exc

            depends_on = []

            if index > 0:
                depends_on.append(f"step_{index}")

            connector_to_next = (
                connectors[index]
                if index < len(connectors)
                else None
            )

            steps.append({
                "id": f"step_{index + 1}",
                "order": index + 1,
                "text": segment,

                "intent": intelligence["primary_intent"],
                "intent_confidence": (
                    intelligence["primary_confidence"]
                ),

                "is_ambiguous": (
                    intelligence["is_ambiguous"]
                ),
                "requires_clarification": (
                    intelligence["requires_clarification"]
                ),

                "depends_on": depends_on,
                "connector_to_next": connector_to_next,
            })

        return steps

    def segment(self, text: str) -> dict[str, Any]:
        """
        Analyze and segment a user request.

        Returns a single task when segmentation is unnecessary.
        """

        if not isinstance(text, str):
            raise TaskSegmentationError(
                "Input text must be a string."
            )

        text = self._normalize_spacing(text)

        if not text:
            raise TaskSegmentationError(
                "Input text cannot be empty."
            )

        if len(text) > self.MAX_TEXT_LENGTH:
            raise TaskSegmentationError(
                f"Input exceeds maximum length of "
                f"{self.MAX_TEXT_LENGTH}."
            )

        try:
            overall_intelligence = (
                self.intent_service.analyze(text)
            )

            request_structure = analyze_request_structure(
                text
            )

            candidate = request_structure[
                "potential_multi_task"
            ]

            connectors = []
            segments = [text]

            if candidate:
                extracted_segments, extracted_connectors = (
                    self._split_request(text)
                )

                if self._is_valid_segmentation(
                    extracted_segments
                ):
                    segments = extracted_segments
                    connectors = extracted_connectors

            if len(segments) > self.MAX_TASKS:
                raise TaskSegmentationError(
                    f"Request contains too many tasks. "
                    f"Maximum allowed: {self.MAX_TASKS}."
                )

            steps = self._build_steps(
                segments,
                connectors,
            )

            return {
                "success": True,

                "segmented": len(steps) > 1,
                "task_count": len(steps),

                "source_text": text,

                "is_candidate_workflow": candidate,

                "connectors": connectors,

                "overall_intelligence": (
                    overall_intelligence
                ),

                "steps": steps,
            }

        except TaskSegmentationError:
            raise

        except Exception as exc:
            raise TaskSegmentationError(
                f"Task segmentation failed: {exc}"
            ) from exc
