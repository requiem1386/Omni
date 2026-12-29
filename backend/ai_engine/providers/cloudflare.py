
import json

from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

from .base import BaseLLMProvider


class CloudflareError(Exception):
    """Raised when Cloudflare Workers AI fails."""


class CloudflareTruncationError(CloudflareError):
    """Raised when Cloudflare reports a truncated completion."""


class CloudflareProvider(BaseLLMProvider):

    def __init__(
        self,
        account_id,
        api_token,
        model,
        timeout=120,
    ):
        self.account_id = account_id
        self.api_token = api_token
        self.model = model
        self.timeout = timeout

        self.base_url = (
            "https://api.cloudflare.com/client/v4/"
            f"accounts/{self.account_id}/ai/v1"
        )

    def generate(
        self,
        prompt,
        system_prompt=None,
        **kwargs,
    ):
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
            "max_tokens": kwargs.get("max_tokens", 2048),
            "chat_template_kwargs": {
                "enable_thinking": False,
            },
        }

        request = Request(
            url=f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )

        try:
            with urlopen(
                request,
                timeout=self.timeout,
            ) as response:

                result = json.loads(
                    response.read().decode("utf-8")
                )

            choices = result.get("choices") or []

            if not choices:
                raise CloudflareError(
                    "Cloudflare returned no completion choices."
                )

            finish_reason = choices[0].get("finish_reason")
            if isinstance(finish_reason, str) and finish_reason.lower() == "length":
                raise CloudflareTruncationError(
                    "Cloudflare completion was truncated by the token limit."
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

                finish_reason = choices[0].get("finish_reason")

                raise CloudflareError(
                    "Cloudflare returned no final answer. "
                    f"Finish reason: {finish_reason}"
                )

            return content.strip()

        except HTTPError as exc:
            raise CloudflareError(
                f"Cloudflare HTTP error: {exc.code}"
            ) from None

        except (URLError, TimeoutError):
            raise CloudflareError(
                "Cloudflare connection failed."
            ) from None

        except (json.JSONDecodeError, IndexError, KeyError):
            raise CloudflareError(
                "Cloudflare returned an invalid response."
            ) from None

    def health_check(self):
        return bool(
            self.account_id
            and self.api_token
            and self.model
        )
