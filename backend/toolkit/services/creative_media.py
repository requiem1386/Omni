import base64
import binascii
import json
import logging
import uuid
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.files.base import ContentFile
from django.urls import reverse
from ai_engine.services.llm_router import LLMRouter, LLMRouterError

from toolkit.models import CreativeMediaAsset, Tool
from toolkit.services.registry_instance import tool_registry
from toolkit.services.tool_registry import ToolDefinition, ToolNotFound


logger = logging.getLogger(__name__)

IMAGE_TOOL_NAME = "creative_studio.image.generate"
MAX_PROMPT_LENGTH = 2048
MAX_IMAGE_BYTES = getattr(
    settings,
    "CREATIVE_STUDIO_IMAGE_MAX_BYTES",
    15 * 1024 * 1024,
)


class CreativeMediaError(Exception):
    """Raised when Creative Studio media generation fails."""


def _validate_image_input(input_data):
    if not isinstance(input_data, dict):
        raise CreativeMediaError("Image input must be an object.")

    prompt = input_data.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise CreativeMediaError("An image prompt is required.")

    prompt = prompt.strip()
    if len(prompt) > MAX_PROMPT_LENGTH:
        raise CreativeMediaError("Image prompt is too long.")

    steps = input_data.get("steps", 4)
    if isinstance(steps, bool) or not isinstance(steps, int):
        raise CreativeMediaError("Image steps must be an integer.")

    if not 1 <= steps <= 8:
        raise CreativeMediaError("Image steps must be between 1 and 8.")

    return prompt, steps



def _prepare_image_prompt(prompt):
    """Translate Persian image requests into faithful English prompts."""
    has_arabic_script = any(
        "\u0600" <= character <= "\u06ff"
        or "\u0750" <= character <= "\u077f"
        or "\u08a0" <= character <= "\u08ff"
        for character in prompt
    )

    if not has_arabic_script:
        return prompt

    system_prompt = (
        "You are an expert image-prompt translator. "
        "Convert the user's request into one clear, natural, detailed "
        "English prompt suitable for a text-to-image model. "
        "Understand Persian and other Arabic-script languages. "
        "Preserve every concrete detail, subject, action, setting, "
        "location, and relationship requested by the user. "
        "Do not omit requested details or invent unrelated objects, "
        "people, events, styles, or scenery. "
        "Improve clarity only when it does not change the user's intent. "
        "Return only the final English image prompt. "
        "Do not include explanations, labels, quotation marks, or markdown."
    )

    try:
        prepared = LLMRouter().generate_cloud(
            prompt=(
                "Translate this user's image request into an accurate "
                "English image-generation prompt:\n\n" + prompt
            ),
            system_prompt=system_prompt,
        )
    except LLMRouterError as exc:
        logger.warning(
            "Cloud image prompt preparation failed: %s",
            type(exc).__name__,
        )
        raise CreativeMediaError(
            "Could not understand the image prompt. Please try again."
        ) from exc

    if not isinstance(prepared, str) or not prepared.strip():
        raise CreativeMediaError(
            "Could not prepare the image prompt. Please try again."
        )

    prepared = prepared.strip().strip('"').strip("'").strip()

    if not prepared or len(prepared) > MAX_PROMPT_LENGTH:
        raise CreativeMediaError(
            "The prepared image prompt is invalid or too long."
        )

    return prepared

def _cloudflare_generate_image(prompt, steps):
    account_id = getattr(settings, "CLOUDFLARE_ACCOUNT_ID", "")
    api_token = getattr(settings, "CLOUDFLARE_API_TOKEN", "")
    model = getattr(
        settings,
        "CREATIVE_STUDIO_IMAGE_MODEL",
        "@cf/black-forest-labs/flux-1-schnell",
    )
    timeout = getattr(settings, "CLOUDFLARE_TIMEOUT", 120)

    if not account_id or not api_token:
        raise CreativeMediaError(
            "Cloudflare image generation is not configured."
        )

    if not isinstance(model, str) or not model.startswith("@cf/"):
        raise CreativeMediaError("The configured image model is invalid.")

    endpoint = (
        "https://api.cloudflare.com/client/v4/accounts/"
        f"{account_id}/ai/run/{model}"
    )

    payload = json.dumps({
        "prompt": prompt,
        "steps": steps,
    }).encode("utf-8")

    request = Request(
        endpoint,
        data=payload,
        headers={
            "Authorization": f"Bearer {api_token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=timeout) as response:
            response_body = response.read(MAX_IMAGE_BYTES * 2)

        data = json.loads(response_body.decode("utf-8"))

    except HTTPError as exc:
        # Do not expose provider response bodies or credentials.
        logger.warning(
            "Cloudflare image request failed. HTTP status=%s",
            exc.code,
        )
        raise CreativeMediaError(
            "Cloudflare could not generate the requested image."
        ) from exc

    except (URLError, TimeoutError, OSError) as exc:
        logger.warning(
            "Cloudflare image request failed. ErrorType=%s",
            type(exc).__name__,
        )
        raise CreativeMediaError(
            "Cloudflare image generation is temporarily unavailable."
        ) from exc

    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CreativeMediaError(
            "Cloudflare returned an invalid response."
        ) from exc

    if not isinstance(data, dict) or data.get("success") is False:
        raise CreativeMediaError(
            "Cloudflare did not complete image generation."
        )

    result = data.get("result")
    if not isinstance(result, dict):
        raise CreativeMediaError(
            "Cloudflare returned no image result."
        )

    encoded = result.get("image")
    if not isinstance(encoded, str) or not encoded:
        raise CreativeMediaError(
            "Cloudflare returned no image data."
        )

    try:
        image_bytes = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise CreativeMediaError(
            "Cloudflare returned invalid image data."
        ) from exc

    if not image_bytes or len(image_bytes) > MAX_IMAGE_BYTES:
        raise CreativeMediaError(
            "The generated image has an invalid file size."
        )

    # Flux Schnell's expected output is JPEG.
    if not image_bytes.startswith(b"\xff\xd8\xff"):
        raise CreativeMediaError(
            "The provider output is not a valid JPEG image."
        )

    return image_bytes, model, data.get("result", {}).get("usage")


def _creative_image_handler(*, user, input_data):
    if not getattr(user, "is_authenticated", False):
        raise CreativeMediaError("Authentication is required.")

    prompt, steps = _validate_image_input(input_data)
    generation_prompt = _prepare_image_prompt(prompt)

    image_bytes, model, usage = _cloudflare_generate_image(
        generation_prompt,
        steps,
    )

    asset = CreativeMediaAsset(
        id=uuid.uuid4(),
        user=user,
        media_type=CreativeMediaAsset.MediaType.IMAGE,
        prompt=prompt,
        provider="cloudflare",
        model=model,
        mime_type="image/jpeg",
        file_size=len(image_bytes),
        width=None,
        height=None,
    )

    asset.file.save(
        f"{asset.pk}.jpg",
        ContentFile(image_bytes),
        save=False,
    )
    asset.save()

    file_url = reverse(
        "creative-media-file",
        kwargs={"asset_id": asset.pk},
    )

    return {
        "asset_id": str(asset.pk),
        "media_type": "image",
        "file_url": file_url,
        "prompt": asset.prompt,
        "provider": asset.provider,
        "model": asset.model,
        "mime_type": asset.mime_type,
        "file_size": asset.file_size,
        "usage": usage,
    }


def register_creative_image_tool():
    definition = ToolDefinition(
        name=IMAGE_TOOL_NAME,
        display_name="Creative Studio Image Generation",
        description=(
            "Generate an image using Cloudflare-hosted Flux Schnell "
            "and save it to the authenticated user's private media library."
        ),
        category="creative_studio",
        risk_level=Tool.RiskLevel.LOW,
        requires_confirmation=False,
        handler=_creative_image_handler,
    )

    Tool.objects.get_or_create(
        name=definition.name,
        defaults={
            "display_name": definition.display_name,
            "description": definition.description,
            "category": definition.category,
            "risk_level": definition.risk_level,
            "requires_confirmation": definition.requires_confirmation,
        },
    )

    try:
        tool_registry.get_handler(definition.name)
    except ToolNotFound:
        tool_registry.register_existing(definition)

    return [definition.name]
