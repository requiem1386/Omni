
from rest_framework.permissions import BasePermission


class IsWorkflowOwner(BasePermission):
    """
    Allow access only to the owner of a workflow or workflow run.
    """

    def has_object_permission(self, request, view, obj):
        if hasattr(obj, "workflow"):
            workflow = obj.workflow
        else:
            workflow = obj

        return (
            workflow.user_id == request.user.pk
            and obj.user_id == request.user.pk
            if hasattr(obj, "user_id")
            else workflow.user_id == request.user.pk
        )
