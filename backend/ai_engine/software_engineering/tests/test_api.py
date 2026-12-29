from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from ai_engine.software_engineering.schemas import (
    EngineeringPhase,
    EngineeringResult,
    EngineeringTaskStatus,
)
from projects.services.workspace_service import WorkspaceService

User = get_user_model()


class CodePlanningAPITests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="coding-owner",
            email="coding-owner@example.com",
            password="test-password-123",
        )
        self.other_user = User.objects.create_user(
            username="coding-other",
            email="coding-other@example.com",
            password="test-password-123",
        )

        self.project = WorkspaceService.create_project(
            self.user,
            "Code Planning Project",
        )
        self.other_project = WorkspaceService.create_project(
            self.other_user,
            "Private Coding Project",
        )

        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

        self.url = (
            f"/api/ai/coding/projects/{self.project.id}/plan/"
        )

    def successful_result(self):
        return EngineeringResult(
            request_id="test-request",
            project_id=str(self.project.id),
            status=EngineeringTaskStatus.READY,
            phase=EngineeringPhase.PLANNING,
            summary="Test plan created.",
            metadata={
                "planning_only": True,
                "execution_enabled": False,
            },
        )

    def test_anonymous_user_cannot_create_plan(self):
        self.client.force_authenticate(user=None)

        response = self.client.post(
            self.url,
            {"goal": "Build a Python application"},
            format="json",
        )

        self.assertEqual(response.status_code, 401)

    @patch("ai_engine.views.SoftwareEngineeringEngine")
    def test_owner_can_create_project_plan(self, engine_class):
        engine_class.return_value.plan.return_value = (
            self.successful_result()
        )

        response = self.client.post(
            self.url,
            {
                "goal": "Build a Python application",
                "mode": "guided",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "ready")
        self.assertEqual(
            response.data["summary"],
            "Test plan created.",
        )
        self.assertTrue(
            response.data["metadata"]["planning_only"]
        )
        self.assertFalse(
            response.data["metadata"]["execution_enabled"]
        )

        engine_class.return_value.plan.assert_called_once()
        call_kwargs = (
            engine_class.return_value.plan.call_args.kwargs
        )
        self.assertEqual(
            call_kwargs["goal"],
            "Build a Python application",
        )
        self.assertFalse(call_kwargs["include_file_contents"])

    @patch("ai_engine.views.SoftwareEngineeringEngine")
    def test_user_cannot_plan_another_users_project(
        self,
        engine_class,
    ):
        response = self.client.post(
            f"/api/ai/coding/projects/{self.other_project.id}/plan/",
            {"goal": "Inspect another user's project"},
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        engine_class.assert_not_called()

    @patch("ai_engine.views.SoftwareEngineeringEngine")
    def test_blank_goal_is_rejected(self, engine_class):
        response = self.client.post(
            self.url,
            {"goal": "   "},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        engine_class.assert_not_called()
