import json

from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

from .base import BaseLLMProvider


class ZaiError(Exception):
    """Raised when the Z.ai API request fails."""


class ZaiTruncationError(ZaiError):
    """Raised when Z.ai reports that the completion was truncated."""


class ZaiProvider(BaseLLMProvider):
    def __init__(self, api_key, model, base_url, timeout=120):
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def generate(self, prompt, system_prompt=None, **kwargs):
        if not self.api_key:
            raise ZaiError("Z.ai API key is not configured.")

        messages = []
        if system_prompt:
            messages.append({
                "role": "system",
                "content": system_prompt,
            })

        messages.append({
            "role": "user",
            "content": prompt,
        })

        payload = {
            "model": self.model,
            "messages": messages,
            "max_tokens": kwargs.get("max_tokens", 4096),
            "thinking": {"type": "disabled"},
        }

        for key in ("temperature", "top_p"):
            if key in kwargs and kwargs[key] is not None:
                payload[key] = kwargs[key]

        request = Request(
            url=f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )

        try:
            with urlopen(request, timeout=self.timeout) as response:
                result = json.loads(response.read().decode("utf-8"))

            choices = result.get("choices") or []
            if not choices:
                raise ZaiError("Z.ai returned no completion choices.")

            finish_reason = choices[0].get("finish_reason")
            if isinstance(finish_reason, str) and finish_reason.lower() == "length":
                raise ZaiTruncationError(
                    "Z.ai completion was truncated by the token limit."
                )

            message = choices[0].get("message") or {}
            content = message.get("content")

            if isinstance(content, list):
                content = "".join(
                    item.get("text", "")
                    for item in content
                    if isinstance(item, dict)
                )

            if not isinstance(content, str) or not content.strip():
                raise ZaiError("Z.ai returned an empty completion.")

            return content.strip()

        except HTTPError as exc:
            raise ZaiError(
                f"Z.ai HTTP error: {exc.code}"
            ) from None
        except (URLError, TimeoutError):
            raise ZaiError("Z.ai connection failed.") from None
        except (json.JSONDecodeError, IndexError, KeyError, TypeError):
            raise ZaiError("Z.ai returned an invalid response.") from None

    def health_check(self):
        return bool(self.api_key and self.model and self.base_url)
