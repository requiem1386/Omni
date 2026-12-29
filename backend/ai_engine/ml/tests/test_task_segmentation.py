from unittest import TestCase
from unittest.mock import patch

from ai_engine.ml.services.task_segmentation import (
    TaskSegmentationError,
    TaskSegmentationService,
)


class FakeIntentService:
    def analyze(self, text):
        normalized = text.casefold()

        if "تحقیق" in normalized or "research" in normalized:
            intent = "research"
        elif "کدنویسی" in normalized or "code" in normalized:
            intent = "coding"
        else:
            intent = "general"

        return {
            "success": True,
            "primary_intent": intent,
            "primary_confidence": 0.90,
            "is_ambiguous": False,
            "requires_clarification": False,
        }


class FailingIntentService:
    def analyze(self, text):
        raise RuntimeError("Simulated intent failure")


class TaskSegmentationTests(TestCase):

    def setUp(self):
        self.service = TaskSegmentationService(
            intent_service=FakeIntentService()
        )

    def test_persian_multi_task_request(self):
        text = "تحقیق کن و سپس نتایج را خلاصه کن"

        result = self.service.segment(text)

        self.assertTrue(result["success"])
        self.assertTrue(result["segmented"])
        self.assertEqual(result["task_count"], 2)

        self.assertEqual(
            [step["id"] for step in result["steps"]],
            ["step_1", "step_2"],
        )

        self.assertEqual(
            result["steps"][0]["intent"],
            "research",
        )

        self.assertEqual(
            result["steps"][1]["depends_on"],
            ["step_1"],
        )

        self.assertEqual(
            result["connectors"],
            ["و سپس"],
        )

    def test_english_multi_task_request(self):
        text = (
            "Research the topic and then "
            "summarize the findings."
        )

        result = self.service.segment(text)

        self.assertTrue(result["segmented"])
        self.assertEqual(result["task_count"], 2)
        self.assertEqual(
            result["connectors"],
            ["and then"],
        )

        self.assertEqual(
            result["steps"][0]["intent"],
            "research",
        )

        self.assertEqual(
            result["steps"][1]["depends_on"],
            ["step_1"],
        )

    def test_single_task_is_not_segmented(self):
        result = self.service.segment(
            "یک برنامه پایتون بنویس"
        )

        self.assertTrue(result["success"])
        self.assertFalse(result["segmented"])
        self.assertEqual(result["task_count"], 1)
        self.assertEqual(len(result["steps"]), 1)
        self.assertEqual(
            result["steps"][0]["depends_on"],
            [],
        )

    def test_step_order_and_sequential_dependencies(self):
        text = (
            "تحقیق کن و سپس کدنویسی کن "
            "و در نهایت نتایج را خلاصه کن"
        )

        result = self.service.segment(text)

        self.assertEqual(result["task_count"], 3)

        self.assertEqual(
            [step["order"] for step in result["steps"]],
            [1, 2, 3],
        )

        self.assertEqual(
            result["steps"][0]["depends_on"],
            [],
        )

        self.assertEqual(
            result["steps"][1]["depends_on"],
            ["step_1"],
        )

        self.assertEqual(
            result["steps"][2]["depends_on"],
            ["step_2"],
        )

        self.assertEqual(
            result["connectors"],
            ["و سپس", "و در نهایت"],
        )

    def test_empty_input_raises_error(self):
        with self.assertRaises(TaskSegmentationError):
            self.service.segment("   ")

    def test_non_string_input_raises_error(self):
        with self.assertRaises(TaskSegmentationError):
            self.service.segment(123)

    def test_text_length_limit(self):
        text = "الف" * (
            TaskSegmentationService.MAX_TEXT_LENGTH + 1
        )

        with self.assertRaises(TaskSegmentationError):
            self.service.segment(text)

    def test_too_many_tasks_raises_error(self):
        text = " و ".join(
            f"task {index}"
            for index in range(16)
        )

        with (
            patch(
                "ai_engine.ml.services.task_segmentation."
                "analyze_request_structure",
                return_value={"potential_multi_task": True},
            ),
            patch(
                "ai_engine.ml.services.task_segmentation."
                "count_action_indicators",
                return_value=1,
            ),
        ):
            with self.assertRaises(TaskSegmentationError):
                self.service.segment(text)

    def test_intent_failure_is_wrapped(self):
        service = TaskSegmentationService(
            intent_service=FailingIntentService()
        )

        with self.assertRaises(TaskSegmentationError):
            service.segment("سلام")

