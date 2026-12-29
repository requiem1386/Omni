
import logging

from django.db import transaction
from django.utils import timezone

from ai_engine.agents.schemas import ExecutionPlan

from toolkit.models import ToolExecutionConfirmation
from toolkit.services.agent_adapter import AgentToolkitAdapter

from workflows.models import (
    WorkflowRun,
    WorkflowStepRun,
    WorkflowExecutionLog,
)
from workflows.services.execution import (
    WorkflowExecutionService,
)


logger = logging.getLogger(__name__)


class WorkflowResumeError(Exception):
    """Raised when a workflow run cannot be resumed."""


class WorkflowResumeService:

    @classmethod
    def resume(cls, *, run_id, confirmation_id):
        """
        Resume a workflow after its owner approved a Toolkit confirmation.

        Completed steps are restored and never executed again.
        The approved Toolkit operation is consumed at most once.
        """

        # ---------------------------------------------
        # 1. Validate and claim the run atomically.
        # ---------------------------------------------

        try:
            with transaction.atomic():
                run = (
                    WorkflowRun.objects
                    .select_for_update()
                    .select_related("workflow", "user")
                    .get(pk=run_id)
                )

                if run.status != WorkflowRun.Status.AWAITING_CONFIRMATION:
                    return {
                        "status": "skipped",
                        "message": (
                            "Workflow run is not awaiting confirmation."
                        ),
                        "run_id": str(run.pk),
                    }

                result = run.result

                if not isinstance(result, dict):
                    raise WorkflowResumeError(
                        "Saved workflow result is invalid."
                    )

                plan_data = result.get("plan")
                reports = result.get("steps")

                if not isinstance(plan_data, dict):
                    raise WorkflowResumeError(
                        "Saved execution plan is missing."
                    )

                if not isinstance(reports, list):
                    raise WorkflowResumeError(
                        "Saved execution reports are invalid."
                    )

                try:
                    plan = ExecutionPlan.from_dict(plan_data)
                except Exception as exc:
                    raise WorkflowResumeError(
                        "Saved execution plan is invalid."
                    ) from exc

                confirmation_id_str = str(confirmation_id)
                matching_reports = []

                for report in reports:
                    if not isinstance(report, dict):
                        continue

                    if report.get("status") != "awaiting_confirmation":
                        continue

                    step_result = report.get("result")

                    if not isinstance(step_result, dict):
                        continue

                    if (
                        str(step_result.get("confirmation_id", ""))
                        == confirmation_id_str
                    ):
                        matching_reports.append(report)

                if len(matching_reports) != 1:
                    raise WorkflowResumeError(
                        "Confirmation does not match this workflow run."
                    )

                step_id = matching_reports[0].get("step_id")

                if not isinstance(step_id, str):
                    raise WorkflowResumeError(
                        "Confirmation step ID is invalid."
                    )

                matching_steps = [
                    step
                    for step in plan.steps
                    if step.step_id == step_id
                ]

                if len(matching_steps) != 1:
                    raise WorkflowResumeError(
                        "Confirmation step does not exist in the saved plan."
                    )

                scheduled = result.get("scheduled_confirmations", [])

                if not isinstance(scheduled, list):
                    raise WorkflowResumeError(
                        "Scheduled confirmation data is invalid."
                    )

                if confirmation_id_str not in scheduled:
                    raise WorkflowResumeError(
                        "Confirmation has not been approved for resumption."
                    )

                confirmation = (
                    ToolExecutionConfirmation.objects
                    .select_for_update()
                    .select_related("execution_log")
                    .get(
                        pk=confirmation_id,
                        user=run.user,
                    )
                )

                if (
                    confirmation.status
                    != ToolExecutionConfirmation.Status.APPROVED
                ):
                    raise WorkflowResumeError(
                        "Toolkit confirmation is not approved."
                    )

                if confirmation.execution_log.user_id != run.user_id:
                    raise WorkflowResumeError(
                        "Confirmation ownership validation failed."
                    )

                step_run = (
                    WorkflowStepRun.objects
                    .select_for_update()
                    .get(
                        run=run,
                        step_id=matching_steps[0].step_id,
                    )
                )

                if (
                    step_run.status
                    != WorkflowStepRun.Status.AWAITING_CONFIRMATION
                ):
                    raise WorkflowResumeError(
                        "Workflow step is not awaiting confirmation."
                    )

                # -----------------------------------------
                # Validate dependencies.
                # PlanStep.depends_on is a list of step IDs.
                # -----------------------------------------

                dependency_ids = matching_steps[0].depends_on

                if not isinstance(dependency_ids, (list, tuple)):
                    raise WorkflowResumeError(
                        "Workflow dependency data is invalid."
                    )

                for dependency_id in dependency_ids:
                    dependency_run = (
                        WorkflowStepRun.objects
                        .select_for_update()
                        .filter(
                            run=run,
                            step_id=dependency_id,
                        )
                        .first()
                    )

                    if dependency_run is None:
                        raise WorkflowResumeError(
                            "Workflow dependency execution record is missing."
                        )

                    if (
                        dependency_run.status
                        != WorkflowStepRun.Status.COMPLETED
                    ):
                        raise WorkflowResumeError(
                            "Confirmation step dependencies are incomplete."
                        )

                # -----------------------------------------
                # Claim the workflow run.
                # -----------------------------------------

                run.status = WorkflowRun.Status.RUNNING
                run.error_message = ""
                run.completed_at = None

                run.save(
                    update_fields=[
                        "status",
                        "error_message",
                        "completed_at",
                        "updated_at",
                    ]
                )

                # -----------------------------------------
                # Mark the confirmation step as running.
                # -----------------------------------------

                step_run.status = WorkflowStepRun.Status.RUNNING
                step_run.started_at = timezone.now()
                step_run.attempt_count += 1
                step_run.error_message = ""
                step_run.completed_at = None

                step_run.save(
                    update_fields=[
                        "status",
                        "started_at",
                        "attempt_count",
                        "error_message",
                        "completed_at",
                        "updated_at",
                    ]
                )

        except (
            WorkflowRun.DoesNotExist,
            ToolExecutionConfirmation.DoesNotExist,
            WorkflowStepRun.DoesNotExist,
            ValueError,
            TypeError,
        ) as exc:
            logger.warning(
                "Workflow resume validation failed. RunID=%s ErrorType=%s",
                run_id,
                type(exc).__name__,
            )

            return {
                "status": "error",
                "message": "Workflow resume validation failed.",
                "error_type": type(exc).__name__,
            }

        except WorkflowResumeError as exc:
            logger.warning(
                "Workflow resume rejected. RunID=%s",
                run_id,
            )

            return {
                "status": "error",
                "message": str(exc),
                "run_id": str(run_id),
            }

        # ---------------------------------------------
        # 2. Rebuild the shared execution environment.
        # ---------------------------------------------

        try:
            adapter = AgentToolkitAdapter()

            context = run.context

            if not isinstance(context, dict):
                context = {}

            memory_context = context.get(
                "conversation_summary",
                "No relevant long-term memories found.",
            )

            core = WorkflowExecutionService._build_agent_core(
                memory_context=memory_context,
                adapter=adapter,
                workflow_goal=run.workflow.goal,
            )

            # -----------------------------------------
            # 3. Execute the approved Toolkit operation.
            # -----------------------------------------

            approved_result = adapter.execute_approved_confirmation(
                user=run.user,
                confirmation_id=str(confirmation_id),
            )

            if (
                not isinstance(approved_result, dict)
                or approved_result.get("status") != "success"
            ):
                raise WorkflowResumeError(
                    "Approved tool execution did not succeed."
                )

            # -----------------------------------------
            # 4. Resume the saved Agent Core plan.
            # -----------------------------------------

            agent_result = core.run(
                user_request=run.workflow.goal,
                user=run.user,
                context={
                    **context,
                    "workflow_id": str(run.workflow_id),
                    "workflow_run_id": str(run.pk),
                    "workflow_title": run.workflow.title,
                },
                execution_plan=plan,
                previous_step_reports=reports,
                resumed_step_id=step_id,
                resumed_step_result=approved_result,
            )

            if not isinstance(agent_result, dict):
                raise WorkflowResumeError(
                    "Agent Core returned an invalid resume result."
                )

            # -----------------------------------------
            # 5. Persist resumed execution state.
            # -----------------------------------------

            WorkflowExecutionService._persist_execution_result(
                run=run,
                result=agent_result,
            )

            run.refresh_from_db()

            logger.info(
                "Workflow resumed. RunID=%s Status=%s",
                run.pk,
                run.status,
            )

            return {
                "status": run.status,
                "run_id": str(run.pk),
                "resumed_step_id": step_id,
            }

        except Exception as exc:
            logger.error(
                "Workflow resume failed. RunID=%s ErrorType=%s",
                run_id,
                type(exc).__name__,
            )

            now = timezone.now()

            with transaction.atomic():
                locked_run = (
                    WorkflowRun.objects
                    .select_for_update()
                    .filter(pk=run_id)
                    .first()
                )

                if (
                    locked_run
                    and locked_run.status == WorkflowRun.Status.RUNNING
                ):
                    locked_run.status = WorkflowRun.Status.FAILED
                    locked_run.error_message = "Workflow resume failed."
                    locked_run.completed_at = now

                    locked_run.save(
                        update_fields=[
                            "status",
                            "error_message",
                            "completed_at",
                            "updated_at",
                        ]
                    )

                    WorkflowExecutionLog.objects.create(
                        run=locked_run,
                        level=WorkflowExecutionLog.Level.ERROR,
                        event="workflow_resume_failed",
                        message="Workflow resume failed.",
                        metadata={
                            "error_type": type(exc).__name__,
                        },
                    )

                    WorkflowStepRun.objects.filter(
                        run=locked_run,
                        status=WorkflowStepRun.Status.RUNNING,
                    ).update(
                        status=WorkflowStepRun.Status.FAILED,
                        error_message="Workflow resume failed.",
                        completed_at=now,
                        updated_at=now,
                    )

            return {
                "status": "failed",
                "run_id": str(run_id),
                "error_type": type(exc).__name__,
            }
