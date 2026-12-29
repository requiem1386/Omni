
import json

from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

from .base import BaseLLMProvider


class OllamaError(Exception):
    """Raised when communication with Ollama fails."""


class OllamaProvider(BaseLLMProvider):

    def __init__(
        self,
        base_url="http://127.0.0.1:11434",
        model="qwen2.5:1.5b",
        timeout=180,
    ):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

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

        options = {
            "num_predict": 128,
        }

        allowed_options = {
            "temperature",
            "top_p",
            "top_k",
            "num_predict",
            "repeat_penalty",
        }

        for key, value in kwargs.items():
            if key in allowed_options:
                options[key] = value

        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": options,
        }

        request = Request(
            url=f"{self.base_url}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={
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

            content = (
                result.get("message", {})
                .get("content", "")
            )

            if not isinstance(content, str) or not content.strip():
                raise OllamaError(
                    "Ollama returned an empty response."
                )

            return content.strip()

        except HTTPError as exc:
            raise OllamaError(
                f"Ollama HTTP error: {exc.code}"
            ) from None

        except (URLError, TimeoutError, OSError):
            raise OllamaError(
                "Ollama connection failed."
            ) from None

        except json.JSONDecodeError:
            raise OllamaError(
                "Ollama returned invalid JSON."
            ) from None

    def health_check(self):
        request = Request(
            url=f"{self.base_url}/api/tags",
            method="GET",
        )

        try:
            with urlopen(request, timeout=10) as response:
                return response.status == 200

        except (HTTPError, URLError, TimeoutError, OSError):
            return False
