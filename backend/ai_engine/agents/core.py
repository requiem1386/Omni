import logging
from concurrent.futures import ThreadPoolExecutor, as_completed

from django.db import close_old_connections

from ai_engine.ml.services.task_segmentation import (
    TaskSegmentationError,
    TaskSegmentationService,
)

from .action_contracts import get_action_contract
from .capability_matcher import (
    CapabilityMatchingError,
    CapabilityMatcher,
)
from .planner import AgentPlanner, PlannerError
from .registry import AgentRegistry, AgentRegistryError
from .schemas import (
    ExecutionPlan,
    PlanValidationError,
)


logger = logging.getLogger(__name__)


class AgentCoreError(Exception):
    """Raised when the Agent Core cannot process a request."""


class AgentCore:
    """
    Central coordinator of OMNI AI agents.

    Features:
    - Execution plan generation and validation.
    - ML-based task segmentation.
    - Contract-based action validation.
    - Dependency-aware DAG orchestration.
    - Bounded parallel execution of independent agents.
    - Toolkit-managed permission and confirmation delegation.
    - Failure isolation between independent steps.
    - Checkpoint restoration and safe resume.
    """

    MAX_PARALLEL_AGENTS = 4

    CONFIRMATION_KEYWORDS = {
        "publish", "post", "send", "delete", "remove",
        "purchase", "buy", "pay", "transfer", "submit",
        "share", "schedule", "update_account",
        "change_password", "Ø§Ø±Ø³Ø§Ù„", "Ø§Ù†ØªØ´Ø§Ø±", "Ù…Ù†ØªØ´Ø±",
        "Ø­Ø°Ù", "Ù¾Ø§Ú©", "Ø®Ø±ÛŒØ¯", "Ù¾Ø±Ø¯Ø§Ø®Øª", "Ø§Ù†ØªÙ‚Ø§Ù„", "Ø«Ø¨Øª",
    }

    HANDLER_STATUSES = {
        "success": "completed",
        "completed": "completed",
        "requires_confirmation": "awaiting_confirmation",
        "awaiting_confirmation": "awaiting_confirmation",
        "denied": "denied",
        "failed": "failed",
        "unsupported_action": "unavailable",
    }

    RESTORABLE_STATUSES = {
        "completed",
        "awaiting_confirmation",
        "needs_user_input",
        "failed",
        "denied",
        "unavailable",
        "blocked",
    }

    def __init__(
        self,
        planner=None,
        registry=None,
        capability_matcher=None,
        segmentation_service=None,
        toolkit_adapter=None,
    ):
        self.planner = planner or AgentPlanner()
        self.registry = registry or AgentRegistry()
        self.toolkit_adapter = toolkit_adapter
        self.capability_matcher = (
            capability_matcher or CapabilityMatcher(self.registry)
        )
        self.segmentation_service = (
            segmentation_service or TaskSegmentationService()
        )


        matcher_methods = (
            "infer_required_capabilities",
            "match",
        )
        if not all(
            callable(getattr(self.capability_matcher, method, None))
            for method in matcher_methods
        ):
            raise AgentCoreError(
                "Invalid capability matcher interface."
            )

        min_coverage = getattr(
            self.capability_matcher,
            "DEFAULT_MIN_COVERAGE",
            None,
        )
        if (
            isinstance(min_coverage, bool)
            or not isinstance(min_coverage, (int, float))
            or not 0 <= min_coverage <= 1
        ):
            raise AgentCoreError(
                "Invalid capability matcher coverage threshold."
            )

        self._min_capability_coverage = float(min_coverage)

    def run(
        self,
        user_request,
        user=None,
        context=None,
        provider_name=None,
        confirmed_steps=None,
        execution_plan=None,
        previous_step_reports=None,
        resumed_step_id=None,
        resumed_step_result=None,
    ):
        """Execute a new plan or safely resume a saved execution."""
        if not isinstance(user_request, str) or not user_request.strip():
            raise AgentCoreError("User request cannot be empty.")

        confirmed_steps = set(confirmed_steps or [])

        plan = self._load_plan(
            user_request=user_request,
            context=context,
            provider_name=provider_name,
            execution_plan=execution_plan,
        )

        if plan.requires_user_input:
            return {
                "status": "needs_user_input",
                "goal": plan.goal,
                "summary": plan.summary,
                "message": plan.user_message,
                "plan": plan.to_dict(),
                "steps": [],
                "results": {},
            }

        execution_results = self._restore_step_reports(
            plan=plan,
            previous_step_reports=previous_step_reports,
        )

        if resumed_step_id is not None:
            self._apply_resumed_step(
                plan=plan,
                execution_results=execution_results,
                resumed_step_id=resumed_step_id,
                resumed_step_result=resumed_step_result,
            )

        self._route_pending_steps(
            plan=plan,
            execution_results=execution_results,
        )

        self._execute_plan(
            plan=plan,
            execution_results=execution_results,
            user=user,
            context=context or {},
            confirmed_steps=confirmed_steps,
        )

        step_reports = [
            execution_results[step.step_id]
            for step in plan.steps
            if step.step_id in execution_results
        ]
        final_status = self._get_final_status(step_reports)

        return {
            "status": final_status,
            "goal": plan.goal,
            "summary": plan.summary,
            "message": "",
            "plan": plan.to_dict(),
            "steps": step_reports,
            "results": {
                step_id: report.get("result")
                for step_id, report in execution_results.items()
                if report.get("status") == "completed"
            },
        }

    def _load_plan(
        self,
        user_request,
        context,
        provider_name,
        execution_plan,
    ):
        """Load a saved plan or generate a new plan."""
        if execution_plan is not None:
            try:
                if isinstance(execution_plan, ExecutionPlan):
                    plan = ExecutionPlan.from_dict(
                        execution_plan.to_dict()
                    )
                elif isinstance(execution_plan, dict):
                    plan = ExecutionPlan.from_dict(execution_plan)
                else:
                    raise AgentCoreError(
                        "Invalid saved execution plan."
                    )
            except (
                PlanValidationError,
                AttributeError,
                TypeError,
            ) as exc:
                raise AgentCoreError(
                    "Saved execution plan is invalid."
                ) from exc
            return plan

        task_segments = None
        try:
            segmentation_result = self.segmentation_service.segment(
                user_request
            )

            if not isinstance(segmentation_result, dict):
                logger.warning(
                    "Task segmentation returned an invalid result. "
                    "Using the standard Planner path."
                )
            elif segmentation_result.get("segmented") is True:
                candidate_segments = segmentation_result.get("steps")
                if (
                    isinstance(candidate_segments, list)
                    and len(candidate_segments) >= 2
                ):
                    task_segments = candidate_segments
                    logger.info(
                        "Task segmentation completed. "
                        "Detected %s task segments.",
                        len(task_segments),
                    )
                else:
                    logger.warning(
                        "Task segmentation reported an invalid segment list. "
                        "Using the standard Planner path."
                    )

        except TaskSegmentationError:
            logger.warning(
                "Task segmentation failed. Using the standard Planner path.",
                exc_info=True,
            )
        except Exception:
            logger.exception(
                "Unexpected task segmentation error. "
                "Using the standard Planner path."
            )

        try:
            planner_kwargs = {
                "user_request": user_request,
                "context": context,
                "provider_name": provider_name,
            }
            if task_segments is not None:
                planner_kwargs["task_segments"] = task_segments

            plan = self.planner.create_plan(**planner_kwargs)
        except PlannerError as exc:
            raise AgentCoreError(
                "Could not create an execution plan."
            ) from exc

        if not isinstance(plan, ExecutionPlan):
            raise AgentCoreError(
                "Planner returned an invalid execution plan."
            )

        try:
            plan.validate()
            plan = ExecutionPlan.from_dict(plan.to_dict())
        except PlanValidationError as exc:
            raise AgentCoreError(
                "Planner returned an invalid execution plan."
            ) from exc

        return plan

    def _route_pending_steps(self, plan, execution_results):
        """
        Preserve the Planner's agent assignment.

        Capability similarity alone is not sufficient authorization to move
        an action to another agent. The exact agent/action pair must have an
        explicit contract, which is checked again before execution.
        """
        for step in plan.steps:
            existing_report = execution_results.get(step.step_id, {})
            if existing_report.get("status") in {
                "completed",
                "awaiting_confirmation",
            }:
                continue

            if get_action_contract(step.agent_type, step.action) is None:
                logger.warning(
                    "No action contract. Step=%s Agent=%s Action=%s",
                    step.step_id,
                    step.agent_type,
                    step.action,
                )

    def _apply_resumed_step(
        self,
        plan,
        execution_results,
        resumed_step_id,
        resumed_step_result,
    ):
        if not isinstance(resumed_step_id, str):
            raise AgentCoreError(
                "Resumed step ID must be a string."
            )

        resumed_step = next(
            (
                step for step in plan.steps
                if step.step_id == resumed_step_id
            ),
            None,
        )
        if resumed_step is None:
            raise AgentCoreError(
                "Resumed step does not exist in the execution plan."
            )
        if resumed_step_result is None:
            raise AgentCoreError(
                "Resumed step result cannot be empty."
            )

        existing_report = execution_results.get(resumed_step_id)
        if (
            existing_report is not None
            and existing_report.get("status") != "awaiting_confirmation"
        ):
            raise AgentCoreError(
                "Resumed step has already been completed or restored."
            )

        unfinished_dependencies = [
            dependency
            for dependency in resumed_step.depends_on
            if execution_results.get(dependency, {}).get("status")
            != "completed"
        ]
        if unfinished_dependencies:
            raise AgentCoreError(
                "Resumed step dependencies are not completed."
            )

        # This result is trusted only because the resume service obtains it
        # after Toolkit validates and executes the approved confirmation.
        execution_results[resumed_step_id] = {
            "step_id": resumed_step.step_id,
            "agent_type": resumed_step.agent_type,
            "action": resumed_step.action,
            "status": "completed",
            "result": resumed_step_result,
        }

    def _execute_plan(
        self,
        plan,
        execution_results,
        user,
        context,
        confirmed_steps,
    ):
        """Execute dependency-ready steps in bounded concurrent waves."""
        pending = {
            step.step_id
            for step in plan.steps
            if execution_results.get(step.step_id, {}).get("status")
            not in {"completed", "awaiting_confirmation"}
        }
        known_steps = {step.step_id: step for step in plan.steps}

        while pending:
            ready_steps = []
            blocked_steps = []

            for step in plan.steps:
                if step.step_id not in pending:
                    continue

                dependency_statuses = {
                    dependency: execution_results.get(
                        dependency, {}
                    ).get("status")
                    for dependency in step.depends_on
                }

                if all(
                    status == "completed"
                    for status in dependency_statuses.values()
                ):
                    ready_steps.append(step)
                    continue

                failed_dependencies = [
                    dependency
                    for dependency, status in dependency_statuses.items()
                    if (
                        status is not None
                        and status != "completed"
                        and dependency not in pending
                    )
                ]
                if failed_dependencies:
                    blocked_steps.append((step, failed_dependencies))

            for step, blocked_by in blocked_steps:
                execution_results[step.step_id] = {
                    "step_id": step.step_id,
                    "agent_type": step.agent_type,
                    "action": step.action,
                    "status": "blocked",
                    "reason": "Dependencies are not completed.",
                    "blocked_by": blocked_by,
                }
                pending.remove(step.step_id)

            if not ready_steps:
                if pending:
                    for step_id in list(pending):
                        step = known_steps[step_id]
                        execution_results[step_id] = {
                            "step_id": step.step_id,
                            "agent_type": step.agent_type,
                            "action": step.action,
                            "status": "blocked",
                            "reason": "Dependencies could not be resolved.",
                            "blocked_by": list(step.depends_on),
                        }
                        pending.remove(step_id)
                break

            runnable = []
            for step in ready_steps:
                pending.remove(step.step_id)
                prepared = self._prepare_step(
                    step=step,
                    confirmed_steps=confirmed_steps,
                )
                if isinstance(prepared, dict):
                    execution_results[step.step_id] = prepared
                else:
                    runnable.append((step, prepared))

            if not runnable:
                continue

            previous_results = {
                key: value.get("result")
                for key, value in execution_results.items()
                if value.get("status") == "completed"
            }

            self._execute_wave(
                runnable=runnable,
                execution_results=execution_results,
                user=user,
                context=context,
                previous_results=previous_results,
            )

    def _prepare_step(self, step, confirmed_steps):
        """Resolve the correct reasoning or Toolkit-managed handler."""
        contract = get_action_contract(step.agent_type, step.action)

        if contract is None:
            return self._unavailable_report(
                step,
                "No execution contract exists for this agent action.",
            )

        try:
            agent = self.registry.get(step.agent_type)
        except AgentRegistryError:
            return self._unavailable_report(
                step,
                "Agent is not registered or is disabled.",
            )

        if contract.execution_mode == "tool":
            if self.toolkit_adapter is None:
                return self._unavailable_report(
                    step,
                    "No Toolkit adapter is connected to AgentCore.",
                )

            try:
                handler = self.toolkit_adapter.create_handler(
                    step.agent_type
                )
            except Exception:
                logger.exception(
                    "Could not create Toolkit handler. Agent=%s",
                    step.agent_type,
                )
                return self._unavailable_report(
                    step,
                    "Toolkit handler is unavailable.",
                )

            if not callable(handler):
                return self._unavailable_report(
                    step,
                    "Toolkit handler is not callable.",
                )

            if not getattr(handler, "toolkit_managed", False):
                return self._unavailable_report(
                    step,
                    "This action requires a Toolkit-managed handler.",
                )

            if getattr(handler, "toolkit_agent_type", None) != step.agent_type:
                return self._unavailable_report(
                    step,
                    "Toolkit handler agent type does not match the contract.",
                )

            action_mapping = getattr(
                handler,
                "toolkit_action_mapping",
                None,
            )
            if (
                not isinstance(action_mapping, dict)
                or action_mapping.get(step.action) != contract.tool_name
            ):
                return self._unavailable_report(
                    step,
                    "Toolkit handler does not implement the contracted tool.",
                )

            # Toolkit is the sole authority for tool permissions and
            # confirmations. confirmed_steps must never bypass it.
            return handler

        if contract.execution_mode != "reasoning":
            return self._unavailable_report(
                step,
                "Unsupported action execution mode.",
            )

        try:
            handler = self.registry.get_handler(step.agent_type)
        except AgentRegistryError:
            return self._unavailable_report(
                step,
                "Agent reasoning handler is not implemented.",
            )

        if not callable(handler):
            return self._unavailable_report(
                step,
                "Agent reasoning handler is not callable.",
            )

        if getattr(handler, "toolkit_managed", False):
            return self._unavailable_report(
                step,
                "A reasoning action cannot use a Toolkit tool handler.",
            )

        confirmation_required = (
            step.requires_confirmation
            or agent.requires_confirmation
            or contract.requires_confirmation
            or self._requires_confirmation(step.action)
        )

        if (
            confirmation_required
            and step.step_id not in confirmed_steps
        ):
            return {
                "step_id": step.step_id,
                "agent_type": step.agent_type,
                "action": step.action,
                "status": "awaiting_confirmation",
                "reason": "User confirmation is required.",
            }

        return handler

    def _execute_wave(
        self,
        runnable,
        execution_results,
        user,
        context,
        previous_results,
    ):
        """Run one wave concurrently with a bounded worker pool."""
        max_workers = min(
            self.MAX_PARALLEL_AGENTS,
            len(runnable),
        )

        with ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix="omni-agent",
        ) as executor:
            future_to_step = {
                executor.submit(
                    self._execute_handler,
                    handler,
                    step,
                    user,
                    context,
                    previous_results,
                ): step
                for step, handler in runnable
            }

            for future in as_completed(future_to_step):
                step = future_to_step[future]
                try:
                    report = future.result()
                except Exception as exc:
                    logger.exception(
                        "Agent future failed. Agent=%s ErrorType=%s",
                        step.agent_type,
                        type(exc).__name__,
                    )
                    report = self._failed_report(
                        step,
                        type(exc).__name__,
                    )
                execution_results[step.step_id] = report

    def _execute_handler(
        self,
        handler,
        step,
        user,
        context,
        previous_results,
    ):
        """Execute a handler and validate its output against its contract."""
        close_old_connections()
        try:
            result = handler(
                user=user,
                step=step,
                context=context,
                previous_results=dict(previous_results),
            )
            contract = get_action_contract(
                step.agent_type,
                step.action,
            )
            return self._build_handler_report(
                step,
                result,
                contract=contract,
            )
        except Exception as exc:
            logger.exception(
                "Agent step failed. Agent=%s ErrorType=%s",
                step.agent_type,
                type(exc).__name__,
            )
            return self._failed_report(
                step,
                type(exc).__name__,
            )
        finally:
            close_old_connections()

    @staticmethod
    def _sanitize_gmail_tool_result(step, result, contract):
        if (
            step.agent_type != "social_media"
            or contract.execution_mode != "tool"
            or not contract.tool_name.startswith("gmail.")
            or not isinstance(result, dict)
        ):
            return result

        tool_name = contract.tool_name

        if tool_name == "gmail.send_draft":
            allowed_output_keys = {
                "status",
                "draft_id",
                "sent_at",
            }
        elif tool_name == "gmail.create_reply_draft":
            allowed_output_keys = {
                "status",
                "draft_id",
                "sent",
            }
        elif tool_name == "gmail.process_message":
            allowed_output_keys = {
                "status",
                "message_id",
                "analyzed",
            }
        elif tool_name == "gmail.list_messages":
            allowed_output_keys = {
                "messages",
                "items",
                "results",
                "id",
                "thread_id",
                "count",
                "result_size_estimate",
            }
        else:
            allowed_output_keys = set()

        def filter_value(value):
            if isinstance(value, dict):
                return {
                    key: filter_value(item)
                    for key, item in value.items()
                    if key in allowed_output_keys
                }

            if isinstance(value, list):
                return [filter_value(item) for item in value]

            if isinstance(value, (str, int, float, bool)) or value is None:
                return value

            return None

        safe_result = {
            "status": result.get("status"),
            "tool": result.get("tool"),
        }

        execution_time = result.get("execution_time_ms")
        if isinstance(execution_time, (int, float)) and not isinstance(
            execution_time, bool
        ):
            safe_result["execution_time_ms"] = execution_time

        if result.get("status") == "requires_confirmation":
            confirmation_id = result.get("confirmation_id")
            expires_at = result.get("expires_at")
            message = result.get("message")

            if isinstance(confirmation_id, str):
                safe_result["confirmation_id"] = confirmation_id

            if isinstance(expires_at, str):
                safe_result["expires_at"] = expires_at

            if isinstance(message, str):
                safe_result["message"] = message[:300]
        output = result.get("output")
        if isinstance(output, dict):
            safe_result["output"] = filter_value(output)

        return safe_result
    def _build_handler_report(
        self,
        step,
        result,
        contract=None,
    ):
        if contract is None:
            contract = get_action_contract(
                step.agent_type,
                step.action,
            )

        if contract is None:
            return self._unavailable_report(
                step,
                "No execution contract exists for this action.",
            )

        if contract.execution_mode == "tool":
            if not isinstance(result, dict):
                return self._failed_report(
                    step,
                    "InvalidToolResult",
                )

            status = result.get("status")
            reported_tool = result.get("tool")

            if status in {"success", "requires_confirmation"}:
                if reported_tool != contract.tool_name:
                    return self._unavailable_report(
                        step,
                        "Tool result does not match the action contract.",
                    )

            if status not in {
                "success",
                "requires_confirmation",
                "denied",
                "failed",
                "unsupported_action",
            }:
                return self._failed_report(
                    step,
                    "InvalidToolStatus",
                )

            report_status = self._get_handler_status(result)
        elif contract.execution_mode == "reasoning":
            report_status = self._get_handler_status(result)
        else:
            return self._unavailable_report(
                step,
                "Unsupported action execution mode.",
            )

        report = {
            "step_id": step.step_id,
            "agent_type": step.agent_type,
            "action": step.action,
            "status": report_status,
        }

        if report_status in {
            "completed",
            "awaiting_confirmation",
        }:
            safe_result = self._sanitize_gmail_tool_result(
                step,
                result,
                contract,
            )
            report["result"] = safe_result
        elif report_status == "denied":
            report["reason"] = self._get_result_message(
                result,
                "Tool execution was denied.",
            )
        elif report_status == "failed":
            report["reason"] = self._get_result_message(
                result,
                "Agent execution failed.",
            )
        elif report_status == "unavailable":
            report["reason"] = self._get_result_message(
                result,
                "Agent action is not available.",
            )

        return report

    @staticmethod
    def _get_result_message(result, default):
        if isinstance(result, dict):
            message = result.get("message")
            if isinstance(message, str) and message.strip():
                return message[:1000]
        return default

    @staticmethod
    def _unavailable_report(step, reason):
        return {
            "step_id": step.step_id,
            "agent_type": step.agent_type,
            "action": step.action,
            "status": "unavailable",
            "reason": reason,
        }

    @staticmethod
    def _failed_report(step, error_type):
        return {
            "step_id": step.step_id,
            "agent_type": step.agent_type,
            "action": step.action,
            "status": "failed",
            "reason": "Agent execution failed.",
            "error_type": error_type,
        }

    @classmethod
    def _restore_step_reports(
        cls,
        plan,
        previous_step_reports=None,
    ):
        """Restore checkpoint reports using trusted plan metadata."""
        if previous_step_reports is None:
            return {}

        if isinstance(previous_step_reports, dict):
            reports = list(previous_step_reports.values())
        elif isinstance(previous_step_reports, list):
            reports = previous_step_reports
        else:
            raise AgentCoreError(
                "Previous step reports must be a list or dictionary."
            )

        known_steps = {
            step.step_id: step
            for step in plan.steps
        }
        restored = {}

        for report in reports:
            if not isinstance(report, dict):
                raise AgentCoreError(
                    "Checkpoint contains an invalid step report."
                )

            step_id = report.get("step_id")
            status = report.get("status")

            if (
                not isinstance(step_id, str)
                or step_id not in known_steps
            ):
                raise AgentCoreError(
                    "Checkpoint contains an unknown step ID."
                )
            if status not in cls.RESTORABLE_STATUSES:
                raise AgentCoreError(
                    "Checkpoint contains an unsupported step status."
                )
            if step_id in restored:
                raise AgentCoreError(
                    "Checkpoint contains duplicate step reports."
                )

            step = known_steps[step_id]
            restored_report = {
                "step_id": step.step_id,
                "agent_type": step.agent_type,
                "action": step.action,
                "status": status,
            }

            if status in {"completed", "awaiting_confirmation"}:
                if "result" in report:
                    restored_report["result"] = report["result"]

            if status == "blocked":
                blocked_by = report.get("blocked_by", [])
                if not isinstance(blocked_by, list):
                    raise AgentCoreError(
                        "Invalid checkpoint dependency information."
                    )
                restored_report["blocked_by"] = blocked_by

            if "reason" in report:
                restored_report["reason"] = str(report["reason"])[:1000]

            restored[step_id] = restored_report

        return restored

    @classmethod
    def _get_handler_status(cls, result):
        # Legacy LLM handlers are supported for reasoning contracts only.
        if not isinstance(result, dict):
            return "completed"

        handler_status = result.get("status")
        if not isinstance(handler_status, str):
            return "completed"

        normalized_status = handler_status.strip().lower()
        return cls.HANDLER_STATUSES.get(
            normalized_status,
            "failed",
        )

    @classmethod
    def _requires_confirmation(cls, action):
        if not isinstance(action, str):
            return False

        normalized_action = (
            action.lower()
            .replace("-", "_")
            .replace(" ", "_")
        )
        return any(
            keyword in normalized_action
            for keyword in cls.CONFIRMATION_KEYWORDS
        )

    @staticmethod
    def _get_final_status(step_reports):
        if not step_reports:
            return "planned"

        statuses = [step["status"] for step in step_reports]

        if "awaiting_confirmation" in statuses:
            return "awaiting_confirmation"
        if "needs_user_input" in statuses:
            return "needs_user_input"

        completed_count = statuses.count("completed")

        if "failed" in statuses:
            return (
                "partially_completed" if completed_count else "failed"
            )
        if "denied" in statuses:
            return (
                "partially_completed" if completed_count else "denied"
            )
        if "unavailable" in statuses or "blocked" in statuses:
            return (
                "partially_completed" if completed_count else "planned"
            )
        if all(status == "completed" for status in statuses):
            return "completed"

        return "planned"


