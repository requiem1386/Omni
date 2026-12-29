import json
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError


OLLAMA_BASE_URL = "http://127.0.0.1:11434"
OLLAMA_MODEL = "qwen2.5:0.5b"


class OllamaError(Exception):
    """Raised when communication with Ollama fails."""


def generate_response(prompt, system_prompt=None):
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
        "model": OLLAMA_MODEL,
        "messages": messages,
        "stream": False,
    }

    request = Request(
        url=f"{OLLAMA_BASE_URL}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urlopen(request, timeout=180) as response:
            result = json.loads(response.read().decode("utf-8"))

        content = result.get("message", {}).get("content", "").strip()

        if not content:
            raise OllamaError("Ollama returned an empty response.")

        return content

    except (HTTPError, URLError, TimeoutError) as exc:
        raise OllamaError(f"Ollama connection failed: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise OllamaError("Ollama returned invalid JSON.") from exc