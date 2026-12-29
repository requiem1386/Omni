import io
import tempfile
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from toolkit.models import CreativeMediaAsset, Tool
from toolkit.services.creative_media import (
    CreativeMediaError,
    _creative_image_handler,
    _validate_image_input,
)


class CreativeMediaValidationTests(TestCase):

    def test_accepts_valid_prompt(self):
        self.assertEqual(
            _validate_image_input({
                "prompt": "A cinematic mountain landscape",
                "steps": 4,
            }),
            ("A cinematic mountain landscape", 4),
        )

    def test_rejects_empty_prompt(self):
        with self.assertRaises(CreativeMediaError):
            _validate_image_input({"prompt": " "})

    def test_rejects_missing_prompt(self):
        with self.assertRaises(CreativeMediaError):
            _validate_image_input({})

    def test_rejects_prompt_over_limit(self):
        with self.assertRaises(CreativeMediaError):
            _validate_image_input({"prompt": "A" * 2049})

    def test_rejects_boolean_steps(self):
        with self.assertRaises(CreativeMediaError):
            _validate_image_input({
                "prompt": "Test",
                "steps": True,
            })

    def test_rejects_steps_above_limit(self):
        with self.assertRaises(CreativeMediaError):
            _validate_image_input({
                "prompt": "Test",
                "steps": 9,
            })


class CreativeMediaAPITests(TestCase):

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
            username="media_owner",
            email="media_owner@test.local",
            password="test-password-123",
        )

        self.other_user = User.objects.create_user(
            username="media_other",
            email="media_other@test.local",
            password="test-password-123",
        )

        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def create_asset(self, user=None):
        user = user or self.user

        asset = CreativeMediaAsset(
            user=user,
            media_type=CreativeMediaAsset.MediaType.IMAGE,
            prompt="Test image",
            provider="cloudflare",
            model="@cf/black-forest-labs/flux-1-schnell",
            mime_type="image/jpeg",
            file_size=7,
        )

        asset.file.save(
            "test.jpg",
            ContentFile(b"\xff\xd8\xffTEST"),
            save=False,
        )
        asset.save()

        return asset

    def test_list_returns_only_current_users_assets(self):
        own_asset = self.create_asset()
        self.create_asset(user=self.other_user)

        response = self.client.get(
            reverse("creative-media-list")
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(
            response.data["results"][0]["id"],
            str(own_asset.pk),
        )

    def test_image_type_filter(self):
        self.create_asset()

        response = self.client.get(
            reverse("creative-media-list"),
            {"type": "image"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

    def test_rejects_invalid_media_type(self):
        response = self.client.get(
            reverse("creative-media-list"),
            {"type": "audio"},
        )

        self.assertEqual(response.status_code, 400)

    def test_owner_can_download_file(self):
        asset = self.create_asset()

        response = self.client.get(
            reverse(
                "creative-media-file",
                kwargs={"asset_id": asset.pk},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            b"".join(response.streaming_content),
            b"\xff\xd8\xffTEST",
        )
        self.assertEqual(
            response["X-Content-Type-Options"],
            "nosniff",
        )

    def test_other_user_cannot_download_file(self):
        asset = self.create_asset(user=self.other_user)

        response = self.client.get(
            reverse(
                "creative-media-file",
                kwargs={"asset_id": asset.pk},
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_other_user_cannot_delete_asset(self):
        asset = self.create_asset(user=self.other_user)
        file_path = Path(asset.file.path)

        response = self.client.delete(
            reverse(
                "creative-media-detail",
                kwargs={"asset_id": asset.pk},
            )
        )

        self.assertEqual(response.status_code, 404)
        self.assertTrue(file_path.exists())
        self.assertTrue(
            CreativeMediaAsset.objects.filter(pk=asset.pk).exists()
        )

    def test_owner_can_delete_asset_and_physical_file(self):
        asset = self.create_asset()
        file_path = Path(asset.file.path)

        self.assertTrue(file_path.exists())

        response = self.client.delete(
            reverse(
                "creative-media-detail",
                kwargs={"asset_id": asset.pk},
            )
        )

        self.assertEqual(response.status_code, 204)
        self.assertFalse(file_path.exists())
        self.assertFalse(
            CreativeMediaAsset.objects.filter(pk=asset.pk).exists()
        )

    def test_requires_authentication(self):
        self.client.force_authenticate(user=None)

        response = self.client.get(
            reverse("creative-media-list")
        )

        self.assertEqual(response.status_code, 401)


class CreativeMediaGenerationTests(CreativeMediaAPITests):

    @patch(
        "toolkit.services.creative_media._cloudflare_generate_image"
    )
    def test_generation_saves_image_to_current_users_library(
        self,
        mock_generate,
    ):
        image_bytes = b"\xff\xd8\xffTEST"
        mock_generate.return_value = (
            image_bytes,
            "@cf/black-forest-labs/flux-1-schnell",
            {"image_size": "512x512"},
        )

        result = _creative_image_handler(
            user=self.user,
            input_data={
                "prompt": "A cinematic futuristic city",
                "steps": 4,
            },
        )

        asset = CreativeMediaAsset.objects.get(
            pk=result["asset_id"],
            user=self.user,
        )

        self.assertEqual(asset.media_type, "image")
        self.assertEqual(asset.provider, "cloudflare")
        self.assertEqual(asset.mime_type, "image/jpeg")
        self.assertEqual(asset.file_size, len(image_bytes))
        self.assertTrue(Path(asset.file.path).exists())
        self.assertEqual(result["usage"]["image_size"], "512x512")

        mock_generate.assert_called_once_with(
            "A cinematic futuristic city",
            4,
        )



    @patch("toolkit.services.creative_media.LLMRouter")
    @patch(
        "toolkit.services.creative_media._cloudflare_generate_image"
    )
    def test_persian_prompt_is_translated_before_generation(
        self,
        mock_generate,
        mock_router_class,
    ):
        original_prompt = (
            "یه عکس بساز که تو گیلان باشه تو جنگل "
            "که چند تا ادم اتیش درست کردن دور هم"
        )
        translated_prompt = (
            "A realistic scene in a lush forest in Gilan, northern Iran, "
            "with several people gathered around a campfire."
        )

        mock_router = mock_router_class.return_value
        mock_router.generate_cloud.return_value = translated_prompt
        mock_generate.return_value = (
            b"\xff\xd8\xffTEST",
            "@cf/black-forest-labs/flux-1-schnell",
            {"image_size": "512x512"},
        )

        result = _creative_image_handler(
            user=self.user,
            input_data={"prompt": original_prompt, "steps": 4},
        )

        asset = CreativeMediaAsset.objects.get(
            pk=result["asset_id"],
            user=self.user,
        )

        mock_router.generate_cloud.assert_called_once()
        mock_generate.assert_called_once_with(translated_prompt, 4)
        self.assertEqual(asset.prompt, original_prompt)
        self.assertEqual(result["prompt"], original_prompt)

    @patch("toolkit.services.creative_media.LLMRouter")
    @patch(
        "toolkit.services.creative_media._cloudflare_generate_image"
    )
    def test_english_prompt_skips_translation(
        self,
        mock_generate,
        mock_router_class,
    ):
        english_prompt = "A cinematic mountain landscape"
        mock_generate.return_value = (
            b"\xff\xd8\xffTEST",
            "@cf/black-forest-labs/flux-1-schnell",
            None,
        )

        _creative_image_handler(
            user=self.user,
            input_data={"prompt": english_prompt, "steps": 4},
        )

        mock_router_class.assert_not_called()
        mock_generate.assert_called_once_with(english_prompt, 4)



class CreativeImageEditingAPITests(CreativeMediaAPITests):

    def make_image(self):
        output = io.BytesIO()
        Image.new("RGB", (64, 48), (120, 80, 160)).save(
            output, format="JPEG"
        )
        return output.getvalue()

    @patch(
        "toolkit.services.creative_image_editing._prepare_image_prompt"
    )
    @patch(
        "toolkit.services.creative_image_editing._cloudflare_edit_image"
    )
    def test_edit_saves_original_and_edited_assets(
        self, mock_cloudflare, mock_prepare
    ):
        generated = self.make_image()
        mock_prepare.return_value = "Add cinematic lighting"
        mock_cloudflare.return_value = (
            generated,
            "@cf/black-forest-labs/flux-2-klein-4b",
            {"test": True},
        )

        upload = SimpleUploadedFile(
            "original.jpg",
            self.make_image(),
            content_type="image/jpeg",
        )

        response = self.client.post(
            reverse("creative-media-edit"),
            {"image": upload, "prompt": "Add cinematic lighting"},
            format="multipart",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "success")
        self.assertEqual(response.data["usage"], {"test": True})

        original_id = response.data["original"]["id"]
        edited_id = response.data["edited"]["id"]

        self.assertNotEqual(original_id, edited_id)

        original = CreativeMediaAsset.objects.get(
            pk=original_id, user=self.user
        )
        edited = CreativeMediaAsset.objects.get(
            pk=edited_id, user=self.user
        )

        self.assertEqual(original.provider, "user_upload")
        self.assertEqual(original.model, "original")
        self.assertEqual(edited.provider, "cloudflare")
        self.assertEqual(
            edited.model, "@cf/black-forest-labs/flux-2-klein-4b"
        )
        self.assertEqual(edited.prompt, "Add cinematic lighting")
        self.assertTrue(Path(original.file.path).exists())
        self.assertTrue(Path(edited.file.path).exists())

        self.assertEqual(
            CreativeMediaAsset.objects.filter(user=self.user).count(),
            2,
        )

        mock_prepare.assert_called_once_with("Add cinematic lighting")
        mock_cloudflare.assert_called_once()

    @patch(
        "toolkit.services.creative_image_editing._cloudflare_edit_image"
    )
    def test_edit_rejects_invalid_image(self, mock_cloudflare):
        upload = SimpleUploadedFile(
            "invalid.jpg",
            b"not-an-image",
            content_type="image/jpeg",
        )

        response = self.client.post(
            reverse("creative-media-edit"),
            {"image": upload, "prompt": "Improve this image"},
            format="multipart",
        )

        self.assertEqual(response.status_code, 400)
        mock_cloudflare.assert_not_called()
        self.assertEqual(
            CreativeMediaAsset.objects.filter(user=self.user).count(),
            0,
        )

    @patch(
        "toolkit.services.creative_image_editing._cloudflare_edit_image"
    )
    def test_edit_rejects_missing_prompt(self, mock_cloudflare):
        upload = SimpleUploadedFile(
            "original.jpg",
            self.make_image(),
            content_type="image/jpeg",
        )

        response = self.client.post(
            reverse("creative-media-edit"),
            {"image": upload, "prompt": ""},
            format="multipart",
        )

        self.assertEqual(response.status_code, 400)
        mock_cloudflare.assert_not_called()

    def test_edit_requires_authentication(self):
        self.client.force_authenticate(user=None)

        upload = SimpleUploadedFile(
            "original.jpg",
            self.make_image(),
            content_type="image/jpeg",
        )

        response = self.client.post(
            reverse("creative-media-edit"),
            {"image": upload, "prompt": "Improve this image"},
            format="multipart",
        )

        self.assertEqual(response.status_code, 401)
