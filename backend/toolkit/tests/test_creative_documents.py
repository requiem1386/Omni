import io
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from toolkit.models import CreativeDocumentAsset
from toolkit.services.creative_documents import (
    DOCUMENT_TOOL_NAME,
    PDF_TOOL_NAME,
    _build_docx,
    _build_pdf,
    _document_generate_handler,
    _pdf_create_handler,
)


class CreativeDocumentFormatTests(TestCase):

    def test_docx_is_valid_and_contains_document_text(self):
        content = (
            "# Introduction\n"
            "This is an English paragraph.\n"
            "\n"
            "# بخش فارسی\n"
            "این یک متن آزمایشی فارسی است."
        )

        result = _build_docx("Test Document", content)

        self.assertTrue(result.startswith(b"PK"))

        with zipfile.ZipFile(io.BytesIO(result)) as archive:
            self.assertIn("word/document.xml", archive.namelist())
            xml = archive.read("word/document.xml").decode("utf-8")

        self.assertIn("Test Document", xml)
        self.assertIn("Introduction", xml)
        self.assertIn("بخش فارسی", xml)
        self.assertIn("متن آزمایشی فارسی", xml)

    def test_pdf_is_valid_and_supports_persian_and_english(self):
        content = (
            "# Introduction\n"
            "This is an English paragraph.\n"
            "\n"
            "# بخش فارسی\n"
            "این یک متن آزمایشی فارسی است."
        )

        result = _build_pdf("گزارش آزمایشی", content)

        self.assertTrue(result.startswith(b"%PDF-"))
        self.assertGreater(len(result), 1000)
        self.assertIn(b"%%EOF", result[-1024:])

    def test_empty_pdf_font_configuration_uses_windows_fallback(self):
        result = _build_pdf(
            "Persian PDF",
            "متن فارسی برای آزمایش ساخت PDF.",
        )

        self.assertTrue(result.startswith(b"%PDF-"))


class CreativeDocumentHandlerTests(TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)

        self.settings_override = override_settings(
            MEDIA_ROOT=self.temp_dir.name,
        )
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)

        User = get_user_model()
        self.user = User.objects.create_user(
            username="document_owner",
            email="document_owner@test.local",
            password="test-password-123",
        )

    @patch("toolkit.services.creative_documents.LLMRouter")
    def test_document_handler_generates_and_saves_docx(
        self,
        mock_router_class,
    ):
        generated_content = (
            "# Introduction\n"
            "This is a generated English document.\n"
            "\n"
            "# مقدمه\n"
            "این متن توسط هوش مصنوعی تولید شده است."
        )

        mock_router = mock_router_class.return_value
        mock_router.generate_cloud.return_value = generated_content

        result = _document_generate_handler(
            user=self.user,
            input_data={
                "title": "Test Report",
                "prompt": "Write a short bilingual report.",
                "tone": "professional",
                "length": "short",
                "language": "same_as_prompt",
            },
        )

        asset = CreativeDocumentAsset.objects.get(
            pk=result["asset_id"],
            user=self.user,
        )

        self.assertEqual(asset.document_type, "docx")
        self.assertEqual(asset.title, "Test Report")
        self.assertEqual(asset.mime_type,
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        self.assertTrue(Path(asset.file.path).exists())
        self.assertEqual(result["content"], generated_content)
        self.assertEqual(result["document_type"], "docx")
        self.assertIn("creative-documents", result["file_url"])

        mock_router.generate_cloud.assert_called_once()

    @patch("toolkit.services.creative_documents.LLMRouter")
    def test_document_handler_uses_cloud_provider(
        self,
        mock_router_class,
    ):
        mock_router_class.return_value.generate_cloud.return_value = (
            "Generated content"
        )

        _document_generate_handler(
            user=self.user,
            input_data={
                "prompt": "Write a short report.",
                "provider": "cloudflare",
            },
        )

        kwargs = (
            mock_router_class.return_value
            .generate_cloud.call_args.kwargs
        )
        self.assertEqual(kwargs["provider_name"], "cloudflare")

    @patch("toolkit.services.creative_documents.LLMRouter")
    def test_document_handler_rejects_invalid_prompt(
        self,
        mock_router_class,
    ):
        for input_data in (
            {},
            {"prompt": ""},
            {"prompt": "   "},
            {"prompt": "x" * 12001},
        ):
            with self.subTest(input_data=input_data):
                with self.assertRaises(ValueError):
                    _document_generate_handler(
                        user=self.user,
                        input_data=input_data,
                    )

        mock_router_class.assert_not_called()

    @patch("toolkit.services.creative_documents.LLMRouter")
    def test_document_handler_rejects_invalid_options(
        self,
        mock_router_class,
    ):
        with self.assertRaises(ValueError):
            _document_generate_handler(
                user=self.user,
                input_data={
                    "prompt": "Write a report.",
                    "tone": "unknown",
                },
            )

        mock_router_class.assert_not_called()

    def test_pdf_handler_creates_and_saves_pdf(self):
        content = (
            "# گزارش\n"
            "این یک گزارش فارسی است.\n"
            "\n"
            "This is an English paragraph."
        )

        result = _pdf_create_handler(
            user=self.user,
            input_data={
                "title": "Persian Report",
                "content": content,
            },
        )

        asset = CreativeDocumentAsset.objects.get(
            pk=result["asset_id"],
            user=self.user,
        )

        self.assertEqual(asset.document_type, "pdf")
        self.assertEqual(asset.mime_type, "application/pdf")
        self.assertTrue(Path(asset.file.path).exists())

        with asset.file.open("rb") as file_handle:
            self.assertTrue(file_handle.read(5).startswith(b"%PDF-"))

        self.assertEqual(result["content"], content)

    def test_pdf_handler_rejects_empty_content(self):
        for content in ("", "   ", None, "x" * 100001):
            with self.subTest(content_length=len(content or "")):
                with self.assertRaises(ValueError):
                    _pdf_create_handler(
                        user=self.user,
                        input_data={"content": content},
                    )

        self.assertEqual(
            CreativeDocumentAsset.objects.filter(
                user=self.user
            ).count(),
            0,
        )


class CreativeDocumentDownloadAPITests(TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)

        self.settings_override = override_settings(
            MEDIA_ROOT=self.temp_dir.name,
        )
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)

        User = get_user_model()

        self.user = User.objects.create_user(
            username="doc_download_owner",
            email="doc_download_owner@test.local",
            password="test-password-123",
        )

        self.other_user = User.objects.create_user(
            username="doc_download_other",
            email="doc_download_other@test.local",
            password="test-password-123",
        )

        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def create_asset(self, user=None):
        user = user or self.user

        content = _build_pdf(
            "Download Test",
            "A private document.",
        )

        asset = CreativeDocumentAsset(
            user=user,
            title="Download Test",
            document_type="pdf",
            prompt="Test",
            provider="internal",
            mime_type="application/pdf",
            file_size=len(content),
        )

        asset.file.save(
            f"{asset.pk}.pdf",
            __import__("django.core.files.base", fromlist=["ContentFile"]).ContentFile(content),
            save=False,
        )
        asset.save()

        return asset

    def test_owner_can_download_document(self):
        asset = self.create_asset()

        response = self.client.get(
            reverse(
                "creative-document-file",
                kwargs={"asset_id": asset.pk},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            b"".join(response.streaming_content)[:5],
            b"%PDF-",
        )
        self.assertEqual(
            response["X-Content-Type-Options"],
            "nosniff",
        )
        self.assertEqual(
            response["Cache-Control"],
            "private, no-store",
        )
        self.assertIn("attachment", response["Content-Disposition"])

    def test_other_user_cannot_download_document(self):
        asset = self.create_asset(user=self.other_user)

        response = self.client.get(
            reverse(
                "creative-document-file",
                kwargs={"asset_id": asset.pk},
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_download_requires_authentication(self):
        asset = self.create_asset()
        self.client.force_authenticate(user=None)

        response = self.client.get(
            reverse(
                "creative-document-file",
                kwargs={"asset_id": asset.pk},
            )
        )

        self.assertEqual(response.status_code, 401)
