
import json
import uuid
from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIClient
from django.test import override_settings
from datetime import timedelta

from django.utils import timezone

from toolkit.models import (
    Tool,
    ToolExecutionLog,
    ToolExecutionConfirmation,
)
from toolkit.services.execution_engine import ToolExecutionEngine

from accounts.models import User
from tasks.models import Task
from tasks.tasks import (
    _map_agent_status,
    _sanitize_agent_result,
    dispatch_task,
)


class TaskTestBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="omni_test_user",
            email="omni_test@example.com",
            password="TestPassword123!",
        )

    def create_task(self, **kwargs):
        defaults = {
            "user": self.user,
            "title": "OMNI AI test task",
            "description": "Generate a professional introduction.",
            "agent_type": Task.AgentType.GENERAL,
            "status": Task.Status.PENDING,
        }

        defaults.update(kwargs)

        return Task.objects.create(**defaults)


class TaskLifecycleTests(TaskTestBase):

    def test_agent_status_mapping(self):
        cases = {
            "completed": Task.Status.COMPLETED,
            "partially_completed": Task.Status.PARTIALLY_COMPLETED,
            "awaiting_confirmation": Task.Status.AWAITING_CONFIRMATION,
            "needs_user_input": Task.Status.NEEDS_USER_INPUT,
            "failed": Task.Status.FAILED,
        }

        for agent_status, expected_status in cases.items():
            with self.subTest(agent_status=agent_status):
                self.assertEqual(
                    _map_agent_status(agent_status),
                    expected_status,
                )

    def test_unknown_agent_status_maps_to_failed(self):
        self.assertEqual(
            _map_agent_status("unknown_status"),
            Task.Status.FAILED,
        )

    def test_task_default_status(self):
        task = self.create_task()

        self.assertEqual(
            task.status,
            Task.Status.PENDING,
        )

    def test_task_uuid_primary_key(self):
        task = self.create_task()

        self.assertIsInstance(task.id, uuid.UUID)

    def test_cancelled_task_is_not_claimed(self):
        task = self.create_task(
            status=Task.Status.CANCELLED,
        )

        result = dispatch_task.run(str(task.id))

        task.refresh_from_db()

        self.assertEqual(result["status"], "skipped")
        self.assertEqual(task.status, Task.Status.CANCELLED)


class TaskResultSecurityTests(TestCase):

    def test_confirmation_token_is_removed(self):
        result = {
            "status": "awaiting_confirmation",
            "confirmation_token": "secret-confirmation-token",
            "confirmation_id": "confirmation-123",
            "result": {
                "content": "Generated content",
                "access_token": "secret-access-token",
            },
        }

        sanitized = _sanitize_agent_result(result)

        self.assertNotIn(
            "confirmation_token",
            sanitized,
        )

        self.assertNotIn(
            "access_token",
            sanitized["result"],
        )

        self.assertEqual(
            sanitized["confirmation_id"],
            "confirmation-123",
        )

    def test_nested_secrets_are_removed(self):
        result = {
            "steps": [
                {
                    "result": {
                        "password": "secret",
                        "content": "Safe content",
                    }
                }
            ]
        }

        sanitized = _sanitize_agent_result(result)

        self.assertNotIn(
            "password",
            sanitized["steps"][0]["result"],
        )

        self.assertEqual(
            sanitized["steps"][0]["result"]["content"],
            "Safe content",
        )


class TaskExecutionTests(TaskTestBase):

    @patch("tasks.tasks.MemoryCaptureService.capture_from_text")
    @patch("tasks.tasks.MemoryService.retrieve_memories")
    @patch("tasks.tasks.AgentToolkitAdapter.attach_to_registry")
    @patch("tasks.tasks.AgentCore.run")
    def test_successful_task_execution(
        self,
        mock_agent_run,
        mock_attach,
        mock_retrieve_memories,
        mock_capture_memories,
    ):
        task = self.create_task()

        mock_retrieve_memories.return_value = []
        mock_attach.return_value = ["content"]

        mock_agent_run.return_value = {
            "status": "completed",
            "goal": "Generate content",
            "steps": [
                {
                    "step_id": "step_1",
                    "status": "completed",
                    "result": {
                        "content": "OMNI AI generated content."
                    },
                }
            ],
            "results": {},
        }

        mock_capture_memories.return_value = []

        result = dispatch_task.run(str(task.id))

        task.refresh_from_db()

        self.assertEqual(
            task.status,
            Task.Status.COMPLETED,
        )

        self.assertEqual(
            result["status"],
            Task.Status.COMPLETED,
        )

        self.assertIsNotNone(task.started_at)
        self.assertIsNotNone(task.completed_at)

        stored_result = json.loads(task.result)

        self.assertEqual(
            stored_result["status"],
            "completed",
        )

        mock_agent_run.assert_called_once()
        mock_capture_memories.assert_called_once()

    @patch("tasks.tasks.MemoryService.retrieve_memories")
    @patch("tasks.tasks.AgentToolkitAdapter.attach_to_registry")
    @patch("tasks.tasks.AgentCore.run")
    def test_confirmation_status_is_preserved(
        self,
        mock_agent_run,
        mock_attach,
        mock_retrieve_memories,
    ):
        task = self.create_task()

        mock_retrieve_memories.return_value = []
        mock_attach.return_value = ["content"]

        mock_agent_run.return_value = {
            "status": "awaiting_confirmation",
            "steps": [
                {
                    "step_id": "step_1",
                    "status": "awaiting_confirmation",
                    "result": {
                        "status": "requires_confirmation",
                        "confirmation_id": "confirmation-123",
                        "confirmation_token": "secret-token",
                    },
                }
            ],
            "results": {},
        }

        result = dispatch_task.run(str(task.id))

        task.refresh_from_db()

        self.assertEqual(
            task.status,
            Task.Status.AWAITING_CONFIRMATION,
        )

        self.assertEqual(
            result["status"],
            Task.Status.AWAITING_CONFIRMATION,
        )

        self.assertNotIn(
            "confirmation_token",
            task.result,
        )

        self.assertNotIn(
            "secret-token",
            task.result,
        )

    @patch("tasks.tasks.MemoryService.retrieve_memories")
    @patch("tasks.tasks.AgentToolkitAdapter.attach_to_registry")
    @patch("tasks.tasks.AgentCore.run")
    def test_needs_user_input_status_is_preserved(
        self,
        mock_agent_run,
        mock_attach,
        mock_retrieve_memories,
    ):
        task = self.create_task()

        mock_retrieve_memories.return_value = []
        mock_attach.return_value = ["content"]

        mock_agent_run.return_value = {
            "status": "needs_user_input",
            "message": "Please provide more information.",
            "steps": [],
            "results": {},
        }

        result = dispatch_task.run(str(task.id))

        task.refresh_from_db()

        self.assertEqual(
            task.status,
            Task.Status.NEEDS_USER_INPUT,
        )

        self.assertEqual(
            result["status"],
            Task.Status.NEEDS_USER_INPUT,
        )

        self.assertIsNone(task.completed_at)

    @patch("tasks.tasks.MemoryService.retrieve_memories")
    @patch("tasks.tasks.AgentToolkitAdapter.attach_to_registry")
    @patch("tasks.tasks.AgentCore.run")
    def test_agent_failure_marks_task_failed(
        self,
        mock_agent_run,
        mock_attach,
        mock_retrieve_memories,
    ):
        task = self.create_task()

        mock_retrieve_memories.return_value = []
        mock_attach.return_value = ["content"]

        mock_agent_run.return_value = {
            "status": "failed",
            "steps": [],
            "results": {},
        }

        result = dispatch_task.run(str(task.id))

        task.refresh_from_db()

        self.assertEqual(
            task.status,
            Task.Status.FAILED,
        )

        self.assertEqual(
            result["status"],
            "failed",
        )

        self.assertTrue(task.error_message)
        self.assertIsNotNone(task.completed_at)

    @patch("tasks.tasks.MemoryService.retrieve_memories")
    @patch("tasks.tasks.AgentToolkitAdapter.attach_to_registry")
    @patch("tasks.tasks.AgentCore.run")
    def test_agent_exception_marks_task_failed(
        self,
        mock_agent_run,
        mock_attach,
        mock_retrieve_memories,
    ):
        task = self.create_task()

        mock_retrieve_memories.return_value = []
        mock_attach.return_value = ["content"]

        mock_agent_run.side_effect = RuntimeError(
            "Simulated agent failure"
        )

        result = dispatch_task.run(str(task.id))

        task.refresh_from_db()

        self.assertEqual(
            task.status,
            Task.Status.FAILED,
        )

        self.assertEqual(
            result["status"],
            "failed",
        )

        self.assertIn(
            "RuntimeError",
            task.error_message,
        )





class TaskAPITests(TaskTestBase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def task_url(self, task):
        return f"/api/tasks/{task.id}/"

    def test_authenticated_user_can_list_own_tasks(self):
        own_task = self.create_task(title="My task")

        other_user = User.objects.create_user(
            username="another_user",
            email="another@example.com",
            password="TestPassword123!",
        )
        Task.objects.create(
            user=other_user,
            title="Other user's task",
            description="Private task",
        )

        response = self.client.get("/api/tasks/")

        self.assertEqual(response.status_code, 200)

        data = response.data
        if isinstance(data, dict) and "results" in data:
            data = data["results"]

        returned_ids = {str(item["id"]) for item in data}
        self.assertIn(str(own_task.id), returned_ids)
        self.assertEqual(len(returned_ids), 1)

    def test_user_can_create_task(self):
        response = self.client.post(
            "/api/tasks/",
            {
                "title": "New OMNI task",
                "description": "Generate a professional report.",
                "agent_type": Task.AgentType.GENERAL,
                "priority": Task.Priority.HIGH,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)

        task = Task.objects.get(title="New OMNI task")
        self.assertEqual(task.user, self.user)
        self.assertEqual(task.status, Task.Status.PENDING)

    def test_user_can_retrieve_own_task(self):
        task = self.create_task()

        response = self.client.get(self.task_url(task))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(str(response.data["id"]), str(task.id))

    def test_user_cannot_retrieve_another_users_task(self):
        other_user = User.objects.create_user(
            username="private_user",
            email="private@example.com",
            password="TestPassword123!",
        )

        task = Task.objects.create(
            user=other_user,
            title="Private task",
            description="Must not be accessible.",
        )

        response = self.client.get(self.task_url(task))

        self.assertEqual(response.status_code, 404)

    def test_user_can_update_own_task_description(self):
        task = self.create_task()

        response = self.client.patch(
            self.task_url(task),
            {"description": "Updated task description"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        task.refresh_from_db()
        self.assertEqual(
            task.description,
            "Updated task description",
        )

    def test_task_status_is_read_only_in_detail_api(self):
        task = self.create_task()

        response = self.client.patch(
            self.task_url(task),
            {"status": Task.Status.COMPLETED},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        task.refresh_from_db()
        self.assertEqual(task.status, Task.Status.PENDING)

    def test_user_can_cancel_pending_task(self):
        task = self.create_task()

        response = self.client.post(
            f"/api/tasks/{task.id}/status/",
            {"status": Task.Status.CANCELLED},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        task.refresh_from_db()
        self.assertEqual(task.status, Task.Status.CANCELLED)
        self.assertIsNotNone(task.completed_at)

    def test_user_cannot_change_status_to_completed(self):
        task = self.create_task()

        response = self.client.post(
            f"/api/tasks/{task.id}/status/",
            {"status": Task.Status.QUEUED},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

        task.refresh_from_db()
        self.assertEqual(task.status, Task.Status.PENDING)

    def test_running_task_cannot_be_cancelled(self):
        task = self.create_task(status=Task.Status.RUNNING)

        response = self.client.post(
            f"/api/tasks/{task.id}/status/",
            {"status": Task.Status.CANCELLED},
            format="json",
        )

        self.assertEqual(response.status_code, 409)

        task.refresh_from_db()
        self.assertEqual(task.status, Task.Status.RUNNING)

    def test_user_cannot_cancel_another_users_task(self):
        other_user = User.objects.create_user(
            username="task_owner",
            email="owner@example.com",
            password="TestPassword123!",
        )

        task = Task.objects.create(
            user=other_user,
            title="Another user's task",
            description="Private task",
        )

        response = self.client.post(
            f"/api/tasks/{task.id}/status/",
            {"status": Task.Status.CANCELLED},
            format="json",
        )

        self.assertEqual(response.status_code, 404)

        task.refresh_from_db()
        self.assertEqual(task.status, Task.Status.PENDING)

    @override_settings(AGENT_SERVICE_API_KEY="test-agent-service-key")
    def test_agent_service_cannot_submit_result_without_key(self):
        task = self.create_task(status=Task.Status.RUNNING)

        response = self.client.post(
            f"/api/tasks/{task.id}/result/",
            {"result": "Generated result"},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

        task.refresh_from_db()
        self.assertEqual(task.status, Task.Status.RUNNING)

    @override_settings(AGENT_SERVICE_API_KEY="test-agent-service-key")
    def test_agent_service_can_submit_successful_result(self):
        task = self.create_task(status=Task.Status.RUNNING)

        response = self.client.post(
            f"/api/tasks/{task.id}/result/",
            {"result": "OMNI AI generated result."},
            format="json",
            HTTP_X_AGENT_SERVICE_KEY="test-agent-service-key",
        )

        self.assertEqual(response.status_code, 200)

        task.refresh_from_db()
        self.assertEqual(task.status, Task.Status.COMPLETED)
        self.assertEqual(task.result, "OMNI AI generated result.")
        self.assertEqual(task.error_message, "")
        self.assertIsNotNone(task.completed_at)

    @override_settings(AGENT_SERVICE_API_KEY="test-agent-service-key")
    def test_agent_service_can_submit_failure_result(self):
        task = self.create_task(status=Task.Status.RUNNING)

        response = self.client.post(
            f"/api/tasks/{task.id}/result/",
            {"error_message": "Agent execution failed."},
            format="json",
            HTTP_X_AGENT_SERVICE_KEY="test-agent-service-key",
        )

        self.assertEqual(response.status_code, 200)

        task.refresh_from_db()
        self.assertEqual(task.status, Task.Status.FAILED)
        self.assertEqual(
            task.error_message,
            "Agent execution failed.",
        )
        self.assertIsNotNone(task.completed_at)

    @override_settings(AGENT_SERVICE_API_KEY="test-agent-service-key")
    def test_agent_service_cannot_submit_result_for_non_running_task(self):
        task = self.create_task(status=Task.Status.PENDING)

        response = self.client.post(
            f"/api/tasks/{task.id}/result/",
            {"result": "Unexpected result"},
            format="json",
            HTTP_X_AGENT_SERVICE_KEY="test-agent-service-key",
        )

        self.assertEqual(response.status_code, 400)

        task.refresh_from_db()
        self.assertEqual(task.status, Task.Status.PENDING)
        self.assertEqual(task.result, "")




class TaskConfirmationDecisionAPITests(TaskTestBase):

    def setUp(self):
        super().setUp()

        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

        self.tool = Tool.objects.create(
            name="test_confirmation_tool",
            display_name="Test Confirmation Tool",
            description="Tool used for task confirmation tests.",
            category="testing",
            risk_level=Tool.RiskLevel.HIGH,
            is_enabled=True,
            requires_confirmation=True,
        )

    def create_confirmation(self, task, step_id="step_1"):
        execution_log = ToolExecutionLog.objects.create(
            user=self.user,
            tool=self.tool,
            status=ToolExecutionLog.Status.REQUIRES_CONFIRMATION,
            input_data={"prompt": "Test operation"},
        )

        confirmation = ToolExecutionConfirmation.objects.create(
            user=self.user,
            tool=self.tool,
            execution_log=execution_log,
            token_hash="a" * 64,
            status=ToolExecutionConfirmation.Status.PENDING,
            expires_at=timezone.now() + timedelta(minutes=5),
        )

        task.status = Task.Status.AWAITING_CONFIRMATION
        task.execution_checkpoint = {
            "version": 1,
            "plan": {},
            "step_reports": [
                {
                    "step_id": step_id,
                    "status": "awaiting_confirmation",
                    "result": {
                        "confirmation_id": str(confirmation.pk),
                        "tool": self.tool.name,
                    },
                }
            ],
            "pending_confirmations": [
                {
                    "step_id": step_id,
                    "confirmation_id": str(confirmation.pk),
                    "tool": self.tool.name,
                    "expires_at": confirmation.expires_at.isoformat(),
                }
            ],
            "context": {},
        }
        task.save(
            update_fields=[
                "status",
                "execution_checkpoint",
                "updated_at",
            ]
        )

        return confirmation

    def approve_url(self, task, confirmation):
        return (
            f"/api/tasks/{task.id}/confirmations/"
            f"{confirmation.id}/decision/"
        )

    @patch("tasks.views.resume_task_after_confirmation.delay")
    def test_approval_schedules_task_resumption_once(self, enqueue):
        task = self.create_task()
        confirmation = self.create_confirmation(task)

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                self.approve_url(task, confirmation),
                {"decision": "approve"},
                format="json",
            )

        self.assertEqual(response.status_code, 202)

        confirmation.refresh_from_db()
        task.refresh_from_db()

        self.assertEqual(
            confirmation.status,
            ToolExecutionConfirmation.Status.APPROVED,
        )
        self.assertEqual(
            task.status,
            Task.Status.AWAITING_CONFIRMATION,
        )
        self.assertIn(
            str(confirmation.id),
            task.execution_checkpoint["scheduled_confirmations"],
        )
        enqueue.assert_called_once_with(
            str(task.id),
            str(confirmation.id),
            "step_1",
        )

    @patch("tasks.views.resume_task_after_confirmation.delay")
    def test_duplicate_approval_does_not_schedule_again(self, enqueue):
        task = self.create_task()
        confirmation = self.create_confirmation(task)

        with self.captureOnCommitCallbacks(execute=True):
            first_response = self.client.post(
                self.approve_url(task, confirmation),
                {"decision": "approve"},
                format="json",
            )

        self.assertEqual(first_response.status_code, 202)
        enqueue.assert_called_once()

        second_response = self.client.post(
            self.approve_url(task, confirmation),
            {"decision": "approve"},
            format="json",
        )

        self.assertEqual(second_response.status_code, 409)
        enqueue.assert_called_once()

    @patch("tasks.views.resume_task_after_confirmation.delay")
    def test_previously_approved_confirmation_can_be_scheduled(self, enqueue):
        task = self.create_task()
        confirmation = self.create_confirmation(task)

        engine = ToolExecutionEngine()
        engine.decide_confirmation(
            user=self.user,
            confirmation_id=confirmation.pk,
            decision="approve",
        )

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                self.approve_url(task, confirmation),
                {"decision": "approve"},
                format="json",
            )

        self.assertEqual(response.status_code, 202)
        enqueue.assert_called_once_with(
            str(task.id),
            str(confirmation.id),
            "step_1",
        )

    @patch("tasks.views.resume_task_after_confirmation.delay")
    def test_rejection_stops_task_without_scheduling(self, enqueue):
        task = self.create_task()
        confirmation = self.create_confirmation(task)

        response = self.client.post(
            self.approve_url(task, confirmation),
            {"decision": "reject"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        confirmation.refresh_from_db()
        task.refresh_from_db()

        self.assertEqual(
            confirmation.status,
            ToolExecutionConfirmation.Status.REJECTED,
        )
        self.assertEqual(
            task.status,
            Task.Status.FAILED,
        )
        self.assertEqual(
            task.error_message,
            "A required operation was rejected by the user.",
        )
        self.assertIsNotNone(task.completed_at)
        enqueue.assert_not_called()

    @patch("tasks.views.resume_task_after_confirmation.delay")
    def test_user_cannot_decide_another_users_task_confirmation(self, enqueue):
        other_user = User.objects.create_user(
            username="confirmation_owner",
            email="confirmation_owner@example.com",
            password="TestPassword123!",
        )

        other_task = Task.objects.create(
            user=other_user,
            title="Another user's task",
            description="Private task",
            status=Task.Status.AWAITING_CONFIRMATION,
        )

        response = self.client.post(
            f"/api/tasks/{other_task.id}/confirmations/"
            f"{uuid.uuid4()}/decision/",
            {"decision": "approve"},
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        enqueue.assert_not_called()

