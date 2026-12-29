import time
import uuid

from sandbox.services.docker_runner import DockerSandboxRunner
from sandbox.services.workspace_service import SandboxWorkspaceService

job_id = str(uuid.uuid4())
workspace_service = SandboxWorkspaceService()
runner = DockerSandboxRunner()

workspace = None

try:
    print("1. CREATE WORKSPACE")
    workspace = workspace_service.create_workspace(job_id)

    print("2. NORMAL EXECUTION AND NON-ROOT CHECK")
    result = runner.execute(
        job_id=job_id,
        workspace_path=workspace,
        image="alpine:latest",
        command=["id"],
        timeout_seconds=20,
    )

    print("SUCCESS:", result.success)
    print("OUTPUT:", result.stdout.strip())

    assert result.success
    assert "uid=65532" in result.stdout
    assert not result.timed_out

    print("3. BOUNDED OUTPUT TEST")
    flood_command = [
        "sh",
        "-c",
        "i=0; while [ $i -lt 20000 ]; do echo 1234567890; i=$((i+1)); done",
    ]

    result = runner.execute(
        job_id=job_id,
        workspace_path=workspace,
        image="alpine:latest",
        command=flood_command,
        timeout_seconds=30,
    )

    stdout_size = len(result.stdout.encode("utf-8"))
    stderr_size = len(result.stderr.encode("utf-8"))

    print("SUCCESS:", result.success)
    print("STDOUT BYTES:", stdout_size)
    print("STDERR BYTES:", stderr_size)

    assert result.success
    assert stdout_size <= runner.MAX_OUTPUT_BYTES
    assert stderr_size <= runner.MAX_OUTPUT_BYTES
    assert stdout_size == runner.MAX_OUTPUT_BYTES

    print("4. TIMEOUT TEST")
    started = time.monotonic()

    result = runner.execute(
        job_id=job_id,
        workspace_path=workspace,
        image="alpine:latest",
        command=["sh", "-c", "sleep 10"],
        timeout_seconds=2,
    )

    elapsed = time.monotonic() - started

    print("TIMED OUT:", result.timed_out)
    print("ELAPSED:", round(elapsed, 2), "seconds")
    print("ERROR:", result.error)

    assert result.timed_out
    assert not result.success
    assert elapsed < 15

    print("ALL DOCKER RUNNER HARDENING TESTS PASSED")

finally:
    if workspace_service.workspace_exists(job_id):
        workspace_service.delete_workspace(job_id)
        print("TEST WORKSPACE CLEANED")
