import os
import uuid
import zipfile
from pathlib import Path

from sandbox.services.workspace_service import SandboxWorkspaceService
from sandbox.services.file_service import SandboxFileService
from sandbox.services.artifact_service import SandboxArtifactService

job_id = str(uuid.uuid4())
workspace_service = SandboxWorkspaceService()
workspace_path = None
artifact_path = None

try:
    print("1. CREATE WORKSPACE")
    workspace_path = workspace_service.create_workspace(job_id)
    assert workspace_service.workspace_exists(job_id)
    print("WORKSPACE:", workspace_path)

    print("2. WRITE TEST FILES")
    files = SandboxFileService(workspace_path)
    files.write_file("README.md", "# OmniAI Sandbox Test\n")
    files.write_file("src/main.py", "print('OmniAI artifact test passed')\n")
    files.write_file("assets/sample.bin", bytes(range(256)))

    print("3. CREATE ZIP")
    result = SandboxArtifactService().create_zip(job_id)
    print("RESULT:", result)

    if isinstance(result, dict):
        artifact_path = result.get("path") or result.get("artifact_path")
    elif isinstance(result, (str, Path)):
        artifact_path = result

    assert artifact_path, "Artifact path missing from result"
    artifact_path = Path(artifact_path)
    assert artifact_path.is_file(), f"ZIP not found: {artifact_path}"

    print("4. VERIFY ARCHIVE")
    assert zipfile.is_zipfile(artifact_path), "Invalid ZIP archive"

    with zipfile.ZipFile(artifact_path, "r") as archive:
        names = sorted(archive.namelist())
        print("FILES:", names)
        assert names == ["README.md", "assets/sample.bin", "src/main.py"]
        assert archive.testzip() is None, "ZIP integrity check failed"

    print("ARCHIVE SIZE:", artifact_path.stat().st_size)
    print("ZIP INTEGRITY: OK")

    print("5. CHECK TEMPORARY FILES")
    temp_files = list(artifact_path.parent.glob(".artifact-*.tmp"))
    assert not temp_files, f"Temporary files remain: {temp_files}"

    print("ALL ARTIFACT INTEGRATION TESTS PASSED")

finally:
    if artifact_path and Path(artifact_path).exists():
        Path(artifact_path).unlink()

    if workspace_service.workspace_exists(job_id):
        workspace_service.delete_workspace(job_id)

    print("TEST DATA CLEANED")
