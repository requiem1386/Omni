
import logging

from django.db.models import Q
from django.utils import timezone

from ..models import Memory
from .embedding import EmbeddingService
from .memory import MemoryService


logger = logging.getLogger(__name__)


class MemoryConsolidationService:

    DUPLICATE_THRESHOLD = 0.92
    RELATED_THRESHOLD = 0.78

    MAX_CANDIDATES = 5

    @staticmethod
    def normalize_text(text):
        if not isinstance(text, str):
            return ""

        return " ".join(text.casefold().split())

    @staticmethod
    def generate_memory_embedding(
        title,
        content,
        category="",
        memory_type="fact",
    ):
        document_text = (
            f"search_document: "
            f"Title: {title}\n"
            f"Content: {content}\n"
            f"Category: {category}\n"
            f"Type: {memory_type}"
        )

        return EmbeddingService.generate(document_text)

    @classmethod
    def find_similar_memories(
        cls,
        user,
        title,
        content,
        category="",
        memory_type="fact",
    ):
        if not isinstance(title, str) or not title.strip():
            raise ValueError("Memory title cannot be empty.")

        if not isinstance(content, str) or not content.strip():
            raise ValueError("Memory content cannot be empty.")

        now = timezone.now()

        existing_memories = Memory.objects.filter(
            user=user,
            is_active=True,
        ).filter(
            Q(expires_at__isnull=True)
            | Q(expires_at__gt=now)
        )

        normalized_title = cls.normalize_text(title)
        normalized_content = cls.normalize_text(content)

        # Exact duplicate detection
        exact_matches = []

        for memory in existing_memories:
            existing_title = cls.normalize_text(memory.title)
            existing_content = cls.normalize_text(memory.content)

            if (
                existing_title == normalized_title
                or existing_content == normalized_content
            ):
                exact_matches.append({
                    "memory": memory,
                    "similarity": 1.0,
                    "match_type": "exact",
                })

        if exact_matches:
            return exact_matches[:cls.MAX_CANDIDATES]

        # Generate embedding for the new memory.
        # Fail closed if embedding generation fails.
        try:
            query_vector = cls.generate_memory_embedding(
                title=title,
                content=content,
                category=category,
                memory_type=memory_type,
            )

            if not isinstance(query_vector, (list, tuple)):
                raise ValueError(
                    "Embedding service returned an invalid vector."
                )

            if not query_vector:
                raise ValueError(
                    "Embedding service returned an empty vector."
                )

            if not all(
                isinstance(value, (int, float))
                for value in query_vector
            ):
                raise ValueError(
                    "Embedding vector contains invalid values."
                )

        except Exception as exc:
            logger.exception(
                "Failed to generate embedding for memory consolidation."
            )

            raise RuntimeError(
                "Memory consolidation failed because "
                "embedding generation was unsuccessful."
            ) from exc

        candidates = []

        # Semantic similarity detection
        for memory in existing_memories:

            if memory.embedding is None:
                continue

            try:
                similarity = MemoryService.cosine_similarity(
                    query_vector,
                    memory.embedding,
                )
            except Exception:
                logger.exception(
                    "Failed to calculate similarity for memory %s.",
                    memory.id,
                )
                continue

            if similarity < cls.RELATED_THRESHOLD:
                continue

            if similarity >= cls.DUPLICATE_THRESHOLD:
                match_type = "possible_duplicate"
            else:
                match_type = "related"

            candidates.append({
                "memory": memory,
                "similarity": round(similarity, 6),
                "match_type": match_type,
            })

        candidates.sort(
            key=lambda item: item["similarity"],
            reverse=True,
        )

        return candidates[:cls.MAX_CANDIDATES]

    @classmethod
    def analyze_candidate(
        cls,
        user,
        title,
        content,
        category="",
        memory_type="fact",
    ):
        """
        Analyzes a new memory before saving it.

        This method never modifies, merges, deactivates,
        or deletes existing memories.

        Embedding failures are propagated to the caller.
        They must never be interpreted as a new memory.
        """

        candidates = cls.find_similar_memories(
            user=user,
            title=title,
            content=content,
            category=category,
            memory_type=memory_type,
        )

        if not candidates:
            return {
                "status": "new",
                "requires_review": False,
                "candidates": [],
            }

        has_exact_match = any(
            item["match_type"] == "exact"
            for item in candidates
        )

        if has_exact_match:
            status = "exact_duplicate"
            requires_review = True

        elif candidates[0]["match_type"] == "possible_duplicate":
            status = "possible_duplicate"
            requires_review = True

        else:
            status = "related"
            requires_review = True

        return {
            "status": status,
            "requires_review": requires_review,
            "candidates": candidates,
        }

    @staticmethod
    def get_candidate_summary(analysis):
        """
        Returns a safe summary without modifying memories.
        """

        return {
            "status": analysis["status"],
            "requires_review": analysis["requires_review"],
            "candidate_count": len(analysis["candidates"]),
            "candidates": [
                {
                    "id": str(item["memory"].id),
                    "title": item["memory"].title,
                    "similarity": item["similarity"],
                    "match_type": item["match_type"],
                }
                for item in analysis["candidates"]
            ],
        }
