from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from sandbox.services.dependency_service import SandboxDependencyService


class SandboxDependencyValidationTests(SimpleTestCase):
    def setUp(self):
        self.service = SandboxDependencyService()

    def test_accepts_normal_pinned_requirements(self):
        result = self.service.validate_requirements(
            "Django==6.1.4\nrequests>=2.31,<3\n"
        )
        self.assertEqual(result, ["Django==6.1.4", "requests<3,>=2.31"])

    def test_accepts_comments_and_blank_lines(self):
        result = self.service.validate_requirements(
            "# dependencies\n\nDjango>=5\n"
        )
        self.assertEqual(result, ["Django>=5"])

    def test_ignores_python_standard_library_modules(self):
        result = self.service.validate_requirements(
            "tkinter\nsqlite3\nunittest\nrequests>=2.31\n"
        )
        self.assertEqual(result, ["requests>=2.31"])

    def test_returns_empty_for_standard_library_only_requirements(self):
        result = self.service.validate_requirements(
            "tkinter\nsqlite3\nunittest\n"
        )
        self.assertEqual(result, [])

    def test_rejects_direct_url(self):
        with self.assertRaisesRegex(ValueError, "UNSAFE_REQUIREMENT_DIRECTIVE"):
            self.service.validate_requirements(
                "https://example.com/package.whl\n"
            )

    def test_rejects_git_requirement(self):
        with self.assertRaisesRegex(ValueError, "UNSAFE_REQUIREMENT_DIRECTIVE"):
            self.service.validate_requirements(
                "git+https://example.com/repo.git\n"
            )

    def test_rejects_pip_options(self):
        with self.assertRaisesRegex(ValueError, "UNSAFE_REQUIREMENT_DIRECTIVE"):
            self.service.validate_requirements("--index-url https://example.com\n")

    def test_rejects_local_paths(self):
        with self.assertRaisesRegex(ValueError, "UNSAFE_REQUIREMENT_DIRECTIVE"):
            self.service.validate_requirements("../local-package\n")

    def test_rejects_invalid_requirement(self):
        with self.assertRaisesRegex(ValueError, "INVALID_REQUIREMENT"):
            self.service.validate_requirements("not a valid requirement !!!\n")

    def test_rejects_duplicate_packages(self):
        with self.assertRaisesRegex(ValueError, "DUPLICATE_REQUIREMENT"):
            self.service.validate_requirements("Django>=5\ndjango<7\n")

    def test_rejects_non_text_input(self):
        with self.assertRaisesRegex(ValueError, "REQUIREMENTS_MUST_BE_TEXT"):
            self.service.validate_requirements(["Django>=5"])

    def test_rejects_oversized_file(self):
        with self.assertRaisesRegex(ValueError, "REQUIREMENTS_FILE_TOO_LARGE"):
            self.service.validate_requirements("A" * 32769)

    @patch.object(SandboxDependencyService, "_execute")
    def test_creates_dedicated_dependency_directory(self, execute):
        execute.return_value = {"created": True}
        result = self.service.create_dependencies(
            "11111111-1111-4111-8111-111111111111"
        )
        self.assertEqual(
            result,
            "/opt/omniai-sandbox/dependencies/11111111-1111-4111-8111-111111111111",
        )
        execute.assert_called_once_with(
            "create-deps",
            "11111111-1111-4111-8111-111111111111",
        )

    def test_rejects_invalid_job_id(self):
        with self.assertRaises(ValueError):
            self.service.dependencies_exist("../../outside")


    @patch("sandbox.services.file_service.SandboxFileService.__init__", return_value=None)
    @patch("sandbox.services.file_service.SandboxFileService.read_file")
    @patch.object(SandboxDependencyService, "create_dependencies")
    @patch.object(SandboxDependencyService, "dependencies_exist")
    @patch("sandbox.services.dependency_service.subprocess.run")
    def test_installs_only_validated_requirements(
        self, run, dependencies_exist, create_dependencies, read_file, file_service_init
    ):
        read_file.return_value = (
            "tkinter\nsqlite3\nunittest\nrequests>=2.31\n"
        )
        dependencies_exist.return_value = False
        create_dependencies.return_value = "/opt/deps/test-job"
        run.return_value = Mock(returncode=0, stdout="", stderr="")

        result = self.service.install_requirements(
            "11111111-1111-4111-8111-111111111111",
            "/opt/omniai-sandbox/jobs/11111111-1111-4111-8111-111111111111",
        )

        self.assertEqual(result, "/opt/deps/test-job")
        self.assertEqual(run.call_count, 2)

        command = run.call_args_list[1].args[0]
        stdin_content = run.call_args_list[1].kwargs["input"]

        self.assertIn("omniai-validated-requirements.txt", " ".join(command))
        self.assertNotIn("/workspace/requirements.txt", command)
        self.assertEqual(stdin_content, "requests>=2.31\n")
        self.assertNotIn("tkinter", stdin_content)
        self.assertNotIn("sqlite3", stdin_content)
        self.assertNotIn("unittest", stdin_content)
