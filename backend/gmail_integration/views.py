import logging
import uuid

from django.conf import settings
from django.shortcuts import redirect

from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.db import transaction
from django.utils import timezone
from toolkit.models import ToolExecutionConfirmation
from gmail_integration.models import GmailConnection, GmailDraft, GmailMessage
from gmail_integration.services.send_service import GmailSendService
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from gmail_integration.services.reply_draft_service import (
    GmailReplyDraftService,
    GmailReplyDraftError,
)

from gmail_integration.models import GmailConnection
from gmail_integration.services.oauth_service import GmailOAuthService
from gmail_integration.services.message_service import GmailMessageService
from gmail_integration.services.storage_service import GmailMessageStorageService
from gmail_integration.services.draft_service import GmailDraftService
from gmail_integration.services.encryption import GmailEncryptionService


logger = logging.getLogger(__name__)


def validation_error_response(exc):
    return Response(
        {
            "success": False,
            "detail": exc.messages,
        },
        status=400,
    )


def get_user_gmail_connection(user, connection_id):
    try:
        parsed_id = uuid.UUID(str(connection_id))
    except (ValueError, TypeError, AttributeError):
        return None

    return GmailConnection.objects.filter(
        id=parsed_id,
        user=user,
    ).first()


class GmailOAuthStartView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            authorization_url = GmailOAuthService.start(request.user)

            return Response({
                "success": True,
                "authorization_url": authorization_url,
                "expires_in_seconds": (
                    GmailOAuthService.STATE_TTL_MINUTES * 60
                ),
            })

        except (ImproperlyConfigured, ValidationError):
            logger.exception("Gmail OAuth initialization failed.")
            return Response(
                {
                    "success": False,
                    "detail": "Could not start Gmail connection.",
                },
                status=500,
            )


def enqueue_gmail_initial_sync(connection_id):
    """Queue Gmail's first sync without failing the OAuth callback."""
    try:
        from gmail_integration.tasks import start_gmail_sync

        start_gmail_sync.delay(str(connection_id))
    except Exception:
        logger.exception("Could not enqueue Gmail initial synchronization.")


class GmailOAuthCallbackView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @staticmethod
    def _frontend_redirect(status):
        url = (
            f"{settings.FRONTEND_BASE_URL}"
            f"/agents/social-media/gmail/?gmail_oauth={status}"
        )
        return redirect(url)

    def get(self, request):
        google_error = request.query_params.get("error")

        if google_error:
            return self._frontend_redirect("error")

        state = request.query_params.get("state")
        code = request.query_params.get("code")

        try:
            connection = GmailOAuthService.complete(
                state=state,
                code=code,
            )

            connection_id = str(connection.pk)
            transaction.on_commit(
                lambda: enqueue_gmail_initial_sync(connection_id),
                robust=True,
            )

            return self._frontend_redirect("success")

        except ValidationError:
            return self._frontend_redirect("error")

        except Exception:
            logger.exception("Gmail OAuth callback failed.")
            return self._frontend_redirect("error")


class GmailConnectionListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        connections = GmailConnection.objects.filter(
            user=request.user,
        ).order_by("-connected_at")

        results = []

        for connection in connections:
            results.append({
                "id": str(connection.id),
                "email": connection.email_address,
                "status": connection.status,
                "connected_at": connection.connected_at.isoformat(),
                "updated_at": connection.updated_at.isoformat(),
            })

        return Response({
            "success": True,
            "count": len(results),
            "connections": results,
        })


class GmailConnectionDisconnectView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, connection_id):
        connection = get_user_gmail_connection(request.user, connection_id)

        if connection is None:
            return Response(
                {"success": False, "detail": "Gmail connection was not found."},
                status=404,
            )

        from gmail_integration.services.connection_service import GmailConnectionService

        try:
            result = GmailConnectionService.disconnect(connection)
            if result is None:
                return Response(
                    {"success": False, "detail": "Gmail connection was not found."},
                    status=404,
                )
            return Response(result, status=200)
        except Exception:
            logger.exception("Gmail disconnect operation failed.")
            return Response(
                {"success": False, "detail": "Could not disconnect Gmail account."},
                status=500,
            )

class GmailMessageListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        connection_id = request.query_params.get("connection_id")

        if not connection_id:
            return Response(
                {
                    "success": False,
                    "detail": "connection_id is required.",
                },
                status=400,
            )

        connection = get_user_gmail_connection(
            request.user,
            connection_id,
        )

        if connection is None:
            return Response(
                {
                    "success": False,
                    "detail": "Gmail connection was not found.",
                },
                status=404,
            )

        query = request.query_params.get("q", "")

        raw_max_results = request.query_params.get(
            "max_results",
            "25",
        )

        try:
            max_results = int(raw_max_results)
        except (ValueError, TypeError):
            return Response(
                {
                    "success": False,
                    "detail": "max_results must be an integer.",
                },
                status=400,
            )

        page_token = request.query_params.get("page_token")

        try:
            result = GmailMessageService.list_messages(
                connection=connection,
                query=query,
                max_results=max_results,
                page_token=page_token,
            )

            return Response({
                "success": True,
                "connection_id": str(connection.id),
                "email": connection.email_address,
                **result,
            })

        except ValidationError as exc:
            return validation_error_response(exc)

        except ImproperlyConfigured:
            logger.exception("Gmail message list configuration failed.")
            return Response(
                {
                    "success": False,
                    "detail": "Gmail service is not configured.",
                },
                status=500,
            )

        except Exception:
            logger.exception("Gmail message list request failed.")
            return Response(
                {
                    "success": False,
                    "detail": "Could not retrieve Gmail messages.",
                },
                status=500,
            )


class GmailDraftListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        raw_limit = request.query_params.get("limit", "50")
        try:
            limit = int(raw_limit)
            result = GmailDraftService.list_drafts(
                user=request.user,
                connection_id=request.query_params.get("connection_id"),
                status=request.query_params.get("status"),
                limit=limit,
            )
            return Response({"success": True, **result})
        except ValidationError as exc:
            return validation_error_response(exc)
        except Exception:
            logger.exception("Gmail draft list request failed.")
            return Response(
                {"success": False, "detail": "Could not retrieve drafts."},
                status=500,
            )

    def post(self, request):
        data = request.data
        try:
            required = ("connection_id", "payload")
            if any(key not in data for key in required):
                raise ValidationError(
                    "connection_id and payload are required."
                )

            draft = GmailDraftService.create_draft(
                user=request.user,
                connection_id=data["connection_id"],
                source_message_id=data.get("source_message_id"),
                payload=data["payload"],
                ttl_hours=data.get("ttl_hours", 72),
            )
            return Response(
                {"success": True, "draft": draft},
                status=201,
            )
        except ValidationError as exc:
            return validation_error_response(exc)
        except Exception:
            logger.exception("Gmail draft creation failed.")
            return Response(
                {"success": False, "detail": "Could not create draft."},
                status=500,
            )


class GmailDraftDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, draft_id):
        try:
            draft = GmailDraftService.get_draft(
                user=request.user,
                draft_id=draft_id,
            )
            return Response({"success": True, "draft": draft})
        except ValidationError as exc:
            return validation_error_response(exc)
        except Exception:
            logger.exception("Gmail draft detail request failed.")
            return Response(
                {"success": False, "detail": "Could not retrieve draft."},
                status=500,
            )

    def patch(self, request, draft_id):
        try:
            if "payload" not in request.data:
                raise ValidationError("payload is required.")

            draft = GmailDraftService.update_draft(
                user=request.user,
                draft_id=draft_id,
                payload=request.data["payload"],
            )
            return Response({"success": True, "draft": draft})
        except ValidationError as exc:
            return validation_error_response(exc)
        except Exception:
            logger.exception("Gmail draft update failed.")
            return Response(
                {"success": False, "detail": "Could not update draft."},
                status=500,
            )

    def delete(self, request, draft_id):
        try:
            draft = GmailDraftService.cancel_draft(
                user=request.user,
                draft_id=draft_id,
            )
            return Response({
                "success": True,
                "draft": draft,
            })
        except ValidationError as exc:
            return validation_error_response(exc)
        except Exception:
            logger.exception("Gmail draft cancellation failed.")
            return Response(
                {"success": False, "detail": "Could not cancel draft."},
                status=500,
            )


class GmailMessageDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, message_id):
        connection_id = request.query_params.get("connection_id")

        if not connection_id:
            return Response(
                {
                    "success": False,
                    "detail": "connection_id is required.",
                },
                status=400,
            )

        connection = get_user_gmail_connection(
            request.user,
            connection_id,
        )

        if connection is None:
            return Response(
                {
                    "success": False,
                    "detail": "Gmail connection was not found.",
                },
                status=404,
            )

        try:
            message = GmailMessageService.get_message(
                connection=connection,
                message_id=message_id,
            )

            # Persist the freshly fetched message using encrypted storage.
            GmailMessageStorageService.save_message(
                connection=connection,
                normalized_message=message,
                history_id=message.get("history_id", ""),
            )

            return Response({
                "success": True,
                "connection_id": str(connection.id),
                "email": connection.email_address,
                "message": message,
            })

        except ValidationError as exc:
            return validation_error_response(exc)

        except ImproperlyConfigured:
            logger.exception("Gmail message detail configuration failed.")
            return Response(
                {
                    "success": False,
                    "detail": "Gmail service is not configured.",
                },
                status=500,
            )

        except Exception:
            logger.exception("Gmail message detail request failed.")
            return Response(
                {
                    "success": False,
                    "detail": "Could not retrieve Gmail message.",
                },
                status=500,
            )




class GmailMessageAnalysisView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, message_id):
        connection_id = request.query_params.get("connection_id")

        if not connection_id:
            return Response(
                {
                    "success": False,
                    "detail": "connection_id is required.",
                },
                status=400,
            )

        connection = get_user_gmail_connection(
            request.user,
            connection_id,
        )

        if connection is None:
            return Response(
                {
                    "success": False,
                    "detail": "Gmail connection was not found.",
                },
                status=404,
            )

        message = GmailMessage.objects.filter(
            connection=connection,
            message_id=message_id,
        ).first()

        if message is None:
            return Response(
                {
                    "success": False,
                    "detail": "Gmail message was not found.",
                },
                status=404,
            )

        status = message.processing_status

        if status == GmailMessage.ProcessingStatus.ANALYZED:
            if not message.analysis_payload_encrypted or not message.analysis_sha256:
                logger.error(
                    "Gmail analysis payload is missing for message %s.",
                    message.message_id,
                )
                return Response(
                    {
                        "success": False,
                        "detail": "Stored analysis is unavailable.",
                    },
                    status=500,
                )

            try:
                analysis = GmailEncryptionService.decrypt_json(
                    message.analysis_payload_encrypted,
                    message.analysis_sha256,
                )
            except (ValidationError, ImproperlyConfigured):
                logger.exception(
                    "Gmail analysis could not be decrypted."
                )
                return Response(
                    {
                        "success": False,
                        "detail": "Stored analysis is unavailable.",
                    },
                    status=500,
                )

            return Response({
                "success": True,
                "message_id": message.message_id,
                "status": status,
                "analysis": analysis,
                "analyzed_at": message.analyzed_at,
            })

        if status in {
            GmailMessage.ProcessingStatus.PENDING,
            GmailMessage.ProcessingStatus.PROCESSING,
            GmailMessage.ProcessingStatus.FAILED,
        }:
            return Response({
                "success": True,
                "message_id": message.message_id,
                "status": status,
                "analysis": None,
                "detail": (
                    "Email analysis failed. Please retry."
                    if status == GmailMessage.ProcessingStatus.FAILED
                    else None
                ),
            })

        return Response(
            {
                "success": False,
                "detail": "Analysis status is unavailable.",
            },
            status=409,
        )


    def post(self, request, message_id):
        connection_id = request.data.get("connection_id")

        if not connection_id:
            return Response(
                {"success": False, "detail": "connection_id is required."},
                status=400,
            )

        connection = get_user_gmail_connection(request.user, connection_id)

        if connection is None:
            return Response(
                {"success": False, "detail": "Gmail connection was not found."},
                status=404,
            )

        if connection.status != GmailConnection.Status.CONNECTED:
            return Response(
                {"success": False, "detail": "Gmail connection is not active."},
                status=409,
            )

        message = GmailMessage.objects.filter(
            connection=connection,
            message_id=message_id,
        ).first()

        if message is None:
            return Response(
                {"success": False, "detail": "Gmail message was not found."},
                status=404,
            )

        if message.processing_status == GmailMessage.ProcessingStatus.ANALYZED:
            return Response({
                "success": True,
                "message_id": message.message_id,
                "status": "analyzed",
                "detail": "This email has already been analyzed.",
            })

        if message.processing_status == GmailMessage.ProcessingStatus.PROCESSING:
            return Response({
                "success": True,
                "message_id": message.message_id,
                "status": "processing",
                "detail": "This email is already being analyzed.",
            }, status=202)

        try:
            from gmail_integration.tasks import analyze_gmail_message

            task = analyze_gmail_message.delay(
                str(connection.pk),
                message.message_id,
            )
        except Exception:
            logger.exception("Could not enqueue Gmail message analysis.")
            return Response(
                {
                    "success": False,
                    "detail": "Could not start email analysis. Please try again.",
                },
                status=503,
            )

        return Response({
            "success": True,
            "message_id": message.message_id,
            "status": "queued",
            "task_id": task.id,
            "detail": "Email analysis has been queued.",
        }, status=202)


class GmailDraftSendRequestView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, draft_id):
        expired = False
        result = None

        try:
            parsed_id = uuid.UUID(str(draft_id))
        except (ValueError, TypeError, AttributeError):
            return Response(
                {"success": False, "detail": "Draft is unavailable."},
                status=404,
            )

        try:
            with transaction.atomic():
                draft = (
                    GmailDraft.objects
                    .select_for_update()
                    .select_related("connection")
                    .get(id=parsed_id, user=request.user)
                )

                if draft.status != GmailDraft.Status.DRAFT:
                    return Response(
                        {
                            "success": False,
                            "detail": "Draft is not available for sending.",
                        },
                        status=400,
                    )

                if draft.expires_at and draft.expires_at <= timezone.now():
                    draft.status = GmailDraft.Status.EXPIRED
                    draft.save(update_fields=["status", "updated_at"])
                    expired = True

                elif (
                    draft.connection.status
                    != GmailConnection.Status.CONNECTED
                    or GmailSendService.SEND_SCOPE
                    not in draft.connection.granted_scopes
                ):
                    return Response(
                        {
                            "success": False,
                            "detail": "Gmail connection lacks send permission.",
                        },
                        status=403,
                    )

                else:
                    # Keep the operation and confirmation creation atomic.
                    draft.status = GmailDraft.Status.PENDING_CONFIRMATION
                    draft.save(update_fields=["status", "updated_at"])

                    # Lazy import avoids coupling Gmail URL loading to toolkit views.
                    from toolkit.views import get_execution_engine

                    from toolkit.services.bootstrap import initialize_builtin_tools
                    initialize_builtin_tools()
                    result = get_execution_engine().execute(
                        user=request.user,
                        tool_name="gmail.send_draft",
                        input_data={
                            "draft_id": str(draft.id),
                            "payload_sha256": draft.payload_sha256,
                        },
                        force_confirmation=True,
                    )

        except GmailDraft.DoesNotExist:
            return Response(
                {"success": False, "detail": "Draft is unavailable."},
                status=404,
            )
        except Exception:
            logger.exception("Gmail send confirmation request failed.")
            return Response(
                {
                    "success": False,
                    "detail": "Unable to create send confirmation.",
                },
                status=400,
            )

        if expired:
            return Response(
                {"success": False, "detail": "Draft has expired."},
                status=400,
            )

        # Never expose the raw confirmation token.
        return Response(
            {
                "success": True,
                "status": result.get("status"),
                "confirmation_id": result.get("confirmation_id"),
                "expires_at": result.get("expires_at"),
                "message": result.get("message"),
            },
            status=202,
        )




class GmailDraftSendExecuteView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, draft_id):
        confirmation_id = request.data.get("confirmation_id")

        if not confirmation_id:
            return Response(
                {
                    "success": False,
                    "detail": "Confirmation ID is required.",
                },
                status=400,
            )

        try:
            parsed_draft_id = uuid.UUID(str(draft_id))
            parsed_confirmation_id = uuid.UUID(str(confirmation_id))
        except (ValueError, TypeError, AttributeError):
            return Response(
                {"success": False, "detail": "Invalid request."},
                status=400,
            )

        confirmation = (
            ToolExecutionConfirmation.objects
            .select_related("tool", "execution_log")
            .filter(
                id=parsed_confirmation_id,
                user=request.user,
                tool__name="gmail.send_draft",
            )
            .first()
        )

        if confirmation is None:
            return Response(
                {"success": False, "detail": "Confirmation is unavailable."},
                status=404,
            )

        input_data = confirmation.execution_log.input_data

        if (
            not isinstance(input_data, dict)
            or input_data.get("draft_id") != str(parsed_draft_id)
        ):
            return Response(
                {"success": False, "detail": "Confirmation does not match this draft."},
                status=400,
            )

        if confirmation.status != ToolExecutionConfirmation.Status.APPROVED:
            return Response(
                {
                    "success": False,
                    "detail": "Confirmation must be approved before sending.",
                },
                status=400,
            )

        from toolkit.views import get_execution_engine
        from gmail_integration.services.confirmation_service import (
            GmailConfirmationService,
        )

        try:
            from toolkit.services.bootstrap import initialize_builtin_tools
            initialize_builtin_tools()
            result = get_execution_engine().execute_approved_confirmation(
                user=request.user,
                confirmation_id=parsed_confirmation_id,
            )

            # This only releases a draft if execution failed before SENDING.
            GmailConfirmationService.release_after_execution_failure(
                request.user,
                parsed_confirmation_id,
            )

            return Response(
                {
                    "success": True,
                    "result": result,
                },
                status=200,
            )

        except Exception:
            # Expired confirmations are released; consumed confirmations
            # are released only if the send handler never reached SENDING.
            GmailConfirmationService.release_draft(
                request.user,
                parsed_confirmation_id,
            )
            GmailConfirmationService.release_after_execution_failure(
                request.user,
                parsed_confirmation_id,
            )

            logger.exception("Approved Gmail send execution failed.")
            return Response(
                {
                    "success": False,
                    "detail": (
                        "Execution failed. Check the draft status before "
                        "attempting another send."
                    ),
                },
                status=400,
            )


class GmailReplyDraftCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, message_id):
        connection_id = request.data.get("connection_id")

        if not connection_id:
            return Response(
                {"error": "connection_id is required."},
                status=400,
            )

        try:
            draft = GmailReplyDraftService().create_reply_draft(
                user=request.user,
                connection_id=connection_id,
                message_id=message_id,
            )
        except ValidationError as exc:
            detail = (
                exc.messages[0]
                if getattr(exc, "messages", None)
                else "Invalid request."
            )
            return Response({"error": detail}, status=400)
        except GmailReplyDraftError:
            return Response(
                {"error": "Unable to generate the reply draft."},
                status=502,
            )

        return Response(
            {
                "status": "draft_created",
                "draft": draft,
                "sent": False,
            },
            status=201,
        )


class GmailMessageAutoReplyView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, message_id):
        connection_id = request.data.get("connection_id")

        if not connection_id:
            return Response(
                {"success": False, "detail": "connection_id is required."},
                status=400,
            )

        try:
            from gmail_integration.services.auto_reply_service import (
                GmailAutoReplyService,
            )

            result = GmailAutoReplyService().execute(
                user=request.user,
                connection_id=connection_id,
                message_id=message_id,
            )
            return Response(result, status=200)

        except ValidationError as exc:
            return validation_error_response(exc)

        except Exception:
            logger.exception("Gmail AI auto-reply endpoint failed.")
            return Response(
                {
                    "success": False,
                    "detail": "AI auto-reply failed. Check the server logs.",
                },
                status=500,
            )
