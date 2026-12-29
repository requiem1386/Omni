import uuid

from sandbox.services.docker_runner import DockerSandboxRunner
from sandbox.services.workspace_service import SandboxWorkspaceService

job_id = str(uuid.uuid4())
ws = SandboxWorkspaceService()
runner = DockerSandboxRunner()

try:
    workspace = ws.create_workspace(job_id)

    commands = [
        ["sh", "-c", "echo HELLO"],
        ["sh", "-c", "i=0; while [ $i -lt 100 ]; do echo 1234567890; i=$((i+1)); done"],
        ["sh", "-c", "echo OUT; echo ERR >&2"],
    ]

    for index, command in enumerate(commands, 1):
        print(f"\nTEST {index}: {command}")

        result = runner.execute(
            job_id=job_id,
            workspace_path=workspace,
            image="alpine:latest",
            command=command,
            timeout_seconds=20,
        )

        print("SUCCESS:", result.success)
        print("EXIT CODE:", result.exit_code)
        print("TIMED OUT:", result.timed_out)
        print("STDOUT:", repr(result.stdout))
        print("STDERR:", repr(result.stderr))
        print("ERROR:", repr(result.error))

finally:
    if ws.workspace_exists(job_id):
        ws.delete_workspace(job_id)
        print("\nWORKSPACE CLEANED")
