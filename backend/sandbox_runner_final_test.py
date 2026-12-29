import time
import uuid

from sandbox.services.docker_runner import DockerSandboxRunner
from sandbox.services.workspace_service import SandboxWorkspaceService

job_id = str(uuid.uuid4())
ws = SandboxWorkspaceService()
runner = DockerSandboxRunner()

try:
    workspace = ws.create_workspace(job_id)

    print("1. BOUNDED OUTPUT TEST")

    result = runner.execute(
        job_id=job_id,
        workspace_path=workspace,
        image="alpine:latest",
        command=["sh", "-c", "yes X | head -c 100000"],
        timeout_seconds=20,
    )

    output_size = len(result.stdout.encode("utf-8"))

    print("SUCCESS:", result.success)
    print("EXIT CODE:", result.exit_code)
    print("STDOUT BYTES:", output_size)
    print("STDERR:", repr(result.stderr))
    print("ERROR:", result.error)

    assert result.success
    assert output_size == runner.MAX_OUTPUT_BYTES

    print("OUTPUT LIMIT TEST PASSED")

    print("\n2. TIMEOUT TEST")

    started = time.monotonic()

    result = runner.execute(
        job_id=job_id,
        workspace_path=workspace,
        image="alpine:latest",
        command=["sleep", "10"],
        timeout_seconds=2,
    )

    elapsed = time.monotonic() - started

    print("TIMED OUT:", result.timed_out)
    print("ELAPSED:", round(elapsed, 2))
    print("ERROR:", result.error)

    assert result.timed_out
    assert not result.success
    assert elapsed < 15

    print("TIMEOUT TEST PASSED")
    print("\nALL TESTS PASSED")

finally:
    if ws.workspace_exists(job_id):
        ws.delete_workspace(job_id)
        print("WORKSPACE CLEANED")
