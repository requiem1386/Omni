import uuid

from django.contrib.auth import get_user_model
from projects.models import Workspace, Project
from sandbox.models import SandboxJob
from sandbox.services.job_service import SandboxJobService
from sandbox.services.workspace_service import SandboxWorkspaceService
from sandbox.services.docker_runner import DockerSandboxRunner

user = None
project = None
job = None
workspace_service = SandboxWorkspaceService()
workspace_path = None

try:
    suffix = uuid.uuid4().hex[:10]
    User = get_user_model()

    user = User.objects.create_user(
        username=f"uid_test_{suffix}",
        email=f"uid_test_{suffix}@example.test",
        password=f"Test-{suffix}-Secure!",
    )

    workspace = Workspace.objects.create(user=user)
    project = Project.objects.create(
        workspace=workspace,
        name=f"UID Test {suffix}",
        slug=f"uid-test-{suffix}",
    )

    job = SandboxJobService.create_job(
        user=user,
        project_id=project.id,
        instruction="Verify Docker runtime UID",
    )

    workspace_path = workspace_service.create_workspace(job.id)

    print("JOB:", job.id)
    print("RUNNING LIVE DOCKER UID TEST")

    result = DockerSandboxRunner().execute(
        job_id=job.id,
        workspace_path=workspace_path,
        command=["id"],
        image="alpine:latest",
        timeout_seconds=30,
        memory_limit_mb=128,
        cpu_limit=0.5,
        pids_limit=32,
    )

    print("SUCCESS:", result.success)
    print("EXIT CODE:", result.exit_code)
    print("STDOUT:", result.stdout)
    print("STDERR:", result.stderr)
    print("ERROR:", result.error)

    assert result.success, result.error or result.stderr
    assert "uid=65532" in result.stdout, (
        f"Unexpected container UID: {result.stdout!r}"
    )

    print("LIVE UID TEST PASSED")

finally:
    if job is not None:
        if workspace_path and workspace_service.workspace_exists(job.id):
            workspace_service.delete_workspace(job.id)
        job.delete()

    if project is not None:
        project.delete()

    if user is not None:
        user.delete()

    print("TEST DATA CLEANED")
