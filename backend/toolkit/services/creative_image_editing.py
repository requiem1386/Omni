import base64
import binascii
import io
import json
import logging
import uuid
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError

from toolkit.models import CreativeMediaAsset
from toolkit.services.creative_media import (
    CreativeMediaError,
    MAX_IMAGE_BYTES,
    MAX_PROMPT_LENGTH,
    _prepare_image_prompt,
)

logger = logging.getLogger(__name__)

EDIT_MODEL = "@cf/black-forest-labs/flux-2-klein-4b"
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}


class CreativeImageEditError(Exception):
    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.status_code = status_code


def _normalize_uploaded_image(upload):
    if not upload or not getattr(upload, "size", 0):
        raise CreativeImageEditError("Please upload an image.")

    if upload.size > MAX_IMAGE_BYTES:
        raise CreativeImageEditError("The uploaded image is too large.")

    try:
        upload.seek(0)
        with Image.open(upload) as source:
            if source.format not in ALLOWED_FORMATS:
                raise CreativeImageEditError(
                    "Only JPEG, PNG and WebP images are supported."
                )

            source.load()
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.thumbnail((511, 511), Image.Resampling.LANCZOS)

            output = io.BytesIO()
            image.save(output, format="JPEG", quality=92, optimize=True)
            result = output.getvalue()

    except CreativeImageEditError:
        raise
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
    ) as exc:
        raise CreativeImageEditError(
            "The uploaded file is not a valid supported image."
        ) from exc

    if not result or len(result) > MAX_IMAGE_BYTES:
        raise CreativeImageEditError("The processed image is too large.")

    return result, image.width, image.height


def _normalize_generated_image(image_bytes):
    try:
        with Image.open(io.BytesIO(image_bytes)) as source:
            source.load()
            image = ImageOps.exif_transpose(source).convert("RGB")
            output = io.BytesIO()
            image.save(output, format="JPEG", quality=94, optimize=True)
            return output.getvalue(), image.width, image.height
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
    ) as exc:
        raise CreativeImageEditError(
            "The AI provider returned an invalid image.",
            status_code=502,
        ) from exc


def _cloudflare_edit_image(prompt, image_bytes):
    account_id = getattr(settings, "CLOUDFLARE_ACCOUNT_ID", "")
    api_token = getattr(settings, "CLOUDFLARE_API_TOKEN", "")
    model = getattr(
        settings,
        "CREATIVE_STUDIO_IMAGE_EDIT_MODEL",
        EDIT_MODEL,
    )
    timeout = getattr(settings, "CLOUDFLARE_TIMEOUT", 120)

    if not account_id or not api_token:
        raise CreativeImageEditError(
            "Cloud image editing is not configured.",
            status_code=503,
        )

    if not isinstance(model, str) or not model.startswith("@cf/"):
        raise CreativeImageEditError(
            "The configured image editing model is invalid.",
            status_code=503,
        )

    boundary = "----OmniAI" + uuid.uuid4().hex
    chunks = []

    def add_field(name, value):
        chunks.extend([
            f"--{boundary}\r\n".encode(),
            (
                f'Content-Disposition: form-data; name="{name}"\r\n'
                "\r\n"
            ).encode(),
            value.encode("utf-8"),
            b"\r\n",
        ])

    add_field("prompt", prompt)

    chunks.extend([
        f"--{boundary}\r\n".encode(),
        (
            'Content-Disposition: form-data; name="input_image_0"; '
            'filename="input.jpg"\r\n'
            "Content-Type: image/jpeg\r\n\r\n"
        ).encode(),
        image_bytes,
        b"\r\n",
        f"--{boundary}--\r\n".encode(),
    ])

    endpoint = (
        "https://api.cloudflare.com/client/v4/accounts/"
        f"{account_id}/ai/run/{model}"
    )

    request = Request(
        endpoint,
        data=b"".join(chunks),
        headers={
            "Authorization": f"Bearer {api_token}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Accept": "application/json",
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=timeout) as response:
            body = response.read(MAX_IMAGE_BYTES * 2)

        data = json.loads(body.decode("utf-8"))

    except HTTPError as exc:
        logger.warning("Cloud image edit HTTP error: %s", exc.code)
        raise CreativeImageEditError(
            "The AI provider could not edit this image.",
            status_code=502,
        ) from exc
    except (URLError, TimeoutError, OSError) as exc:
        logger.warning(
            "Cloud image edit connection error: %s",
            type(exc).__name__,
        )
        raise CreativeImageEditError(
            "The image editing service is temporarily unavailable.",
            status_code=502,
        ) from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CreativeImageEditError(
            "The AI provider returned an invalid response.",
            status_code=502,
        ) from exc

    result = data.get("result") if isinstance(data, dict) else None
    encoded = result.get("image") if isinstance(result, dict) else None

    if data.get("success") is False or not isinstance(encoded, str):
        raise CreativeImageEditError(
            "The AI provider did not return an edited image.",
            status_code=502,
        )

    try:
        output = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise CreativeImageEditError(
            "The AI provider returned invalid image data.",
            status_code=502,
        ) from exc

    if not output or len(output) > MAX_IMAGE_BYTES:
        raise CreativeImageEditError(
            "The edited image has an invalid file size.",
            status_code=502,
        )

    return output, model, result.get("usage")


def _save_image_asset(
    *,
    user,
    image_bytes,
    prompt,
    provider,
    model,
    width,
    height,
):
    asset = CreativeMediaAsset(
        id=uuid.uuid4(),
        user=user,
        media_type=CreativeMediaAsset.MediaType.IMAGE,
        prompt=prompt,
        provider=provider,
        model=model,
        mime_type="image/jpeg",
        file_size=len(image_bytes),
        width=width,
        height=height,
    )

    asset.file.save(
        f"{asset.pk}.jpg",
        ContentFile(image_bytes),
        save=False,
    )
    asset.save()
    return asset


def edit_creative_image(*, user, upload, prompt):
    if not getattr(user, "is_authenticated", False):
        raise CreativeImageEditError(
            "Authentication is required.",
            status_code=401,
        )

    if not isinstance(prompt, str) or not prompt.strip():
        raise CreativeImageEditError("An editing prompt is required.")

    prompt = prompt.strip()
    if len(prompt) > MAX_PROMPT_LENGTH:
        raise CreativeImageEditError("The editing prompt is too long.")

    original_bytes, original_width, original_height = (
        _normalize_uploaded_image(upload)
    )

    try:
        prepared_prompt = _prepare_image_prompt(prompt)
    except CreativeMediaError as exc:
        raise CreativeImageEditError(
            "Could not understand the editing prompt. Please try again.",
            status_code=502,
        ) from exc

    generated_bytes, model, usage = _cloudflare_edit_image(
        prepared_prompt,
        original_bytes,
    )

    edited_bytes, edited_width, edited_height = (
        _normalize_generated_image(generated_bytes)
    )

    original_asset = None
    edited_asset = None

    try:
        original_asset = _save_image_asset(
            user=user,
            image_bytes=original_bytes,
            prompt="Original uploaded image",
            provider="user_upload",
            model="original",
            width=original_width,
            height=original_height,
        )

        edited_asset = _save_image_asset(
            user=user,
            image_bytes=edited_bytes,
            prompt=prompt,
            provider="cloudflare",
            model=model,
            width=edited_width,
            height=edited_height,
        )
    except Exception:
        if edited_asset:
            edited_asset.delete()
        if original_asset:
            original_asset.delete()
        raise

    return {
        "original": original_asset,
        "edited": edited_asset,
        "usage": usage,
    }
