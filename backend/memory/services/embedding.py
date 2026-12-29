
import logging

import requests
from django.conf import settings


logger = logging.getLogger(__name__)


class EmbeddingService:
    """
    Generates semantic embeddings using a local Ollama model.
    """

    MODEL = "nomic-embed-text"
    DEFAULT_URL = "http://127.0.0.1:11434/api/embed"
    TIMEOUT = 60

    @classmethod
    def generate(cls, text: str) -> list[float]:
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Text cannot be empty.")

        url = getattr(
            settings,
            "OLLAMA_EMBEDDING_URL",
            cls.DEFAULT_URL,
        )

        response = requests.post(
            url,
            json={
                "model": cls.MODEL,
                "input": text.strip(),
            },
            timeout=cls.TIMEOUT,
        )

        response.raise_for_status()

        data = response.json()
        embeddings = data.get("embeddings")

        if not embeddings or not embeddings[0]:
            raise ValueError("Ollama returned an empty embedding.")

        vector = embeddings[0]

        if len(vector) != 768:
            raise ValueError(
                f"Expected 768 dimensions, received {len(vector)}."
            )

        return [float(value) for value in vector]
