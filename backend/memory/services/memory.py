
import logging
import math

from django.db import models
from django.db.models import Q
from django.utils import timezone

from ..models import Memory
from .embedding import EmbeddingService


logger = logging.getLogger(__name__)


class MemoryService:

    SEMANTIC_THRESHOLD = 0.55

    WEIGHTS = {
        "semantic": 0.60,
        "importance": 0.20,
        "confidence": 0.10,
        "recency": 0.10,
    }

    RECENCY_DECAY_DAYS = 90

    LIFECYCLE_STALE_DAYS = 180
    LOW_USAGE_ACCESS_THRESHOLD = 1
    PROTECTED_IMPORTANCE = 4

    # --------------------------------------------------
    # SAFE LOGGING
    # --------------------------------------------------

    @staticmethod
    def _log_embedding_error(operation, error):
        """
        Logs only the exception type.
        Avoids exposing memory content, prompts,
        credentials or personal information.
        """

        error_type = type(error).__name__

        logger.warning(
            "Memory embedding operation failed. "
            "Operation=%s ErrorType=%s",
            operation,
            error_type,
        )

    # --------------------------------------------------
    # SAVE MEMORY
    # --------------------------------------------------

    @staticmethod
    def save_memory(
        user,
        title,
        content,
        memory_type=Memory.MemoryType.FACT,
        category="",
        source=Memory.Source.USER,
        confidence=1.0,
        importance=3,
        expires_at=None,
    ):

        if not title or not title.strip():
            raise ValueError("Memory title cannot be empty.")

        if not content or not content.strip():
            raise ValueError("Memory content cannot be empty.")

        if not 0 <= confidence <= 1:
            raise ValueError("Confidence must be between 0 and 1.")

        if not 1 <= importance <= 5:
            raise ValueError("Importance must be between 1 and 5.")

        title = title.strip()
        content = content.strip()

        embedding = None

        embedding_text = (
            f"search_document: "
            f"Title: {title}\n"
            f"Content: {content}\n"
            f"Category: {category}\n"
            f"Type: {memory_type}"
        )

        try:
            embedding = EmbeddingService.generate(
                embedding_text
            )

        except Exception as error:
            MemoryService._log_embedding_error(
                "save_memory",
                error,
            )

        return Memory.objects.create(
            user=user,
            title=title,
            content=content,
            memory_type=memory_type,
            category=category,
            source=source,
            confidence=confidence,
            importance=importance,
            expires_at=expires_at,
            embedding=embedding,
        )

    # --------------------------------------------------
    # COSINE SIMILARITY
    # --------------------------------------------------

    @staticmethod
    def cosine_similarity(vector_a, vector_b):

        if not vector_a or not vector_b:
            return 0.0

        if len(vector_a) != len(vector_b):
            return 0.0

        try:
            dot_product = math.fsum(
                a * b
                for a, b in zip(vector_a, vector_b)
            )

            norm_a = math.sqrt(
                math.fsum(a * a for a in vector_a)
            )

            norm_b = math.sqrt(
                math.fsum(b * b for b in vector_b)
            )

            if norm_a == 0 or norm_b == 0:
                return 0.0

            similarity = dot_product / (norm_a * norm_b)

            if not math.isfinite(similarity):
                return 0.0

            return max(-1.0, min(1.0, similarity))

        except (TypeError, ValueError, OverflowError):
            return 0.0

    # --------------------------------------------------
    # MEMORY RANKING
    # --------------------------------------------------

    @staticmethod
    def calculate_ranking_score(
        memory,
        semantic_score,
        now=None,
    ):

        if now is None:
            now = timezone.now()

        importance_score = (
            max(1, min(5, memory.importance)) - 1
        ) / 4

        confidence_score = max(
            0.0,
            min(1.0, memory.confidence),
        )

        activity_time = (
            memory.last_accessed_at
            or memory.created_at
        )

        age_days = max(
            0.0,
            (now - activity_time).total_seconds() / 86400,
        )

        recency_score = math.exp(
            -age_days / MemoryService.RECENCY_DECAY_DAYS
        )

        weights = MemoryService.WEIGHTS

        final_score = (
            semantic_score * weights["semantic"]
            + importance_score * weights["importance"]
            + confidence_score * weights["confidence"]
            + recency_score * weights["recency"]
        )

        return round(final_score, 6)

    # --------------------------------------------------
    # MEMORY ACCESS TRACKING
    # --------------------------------------------------

    @staticmethod
    def track_memory_access(user, memory_ids):

        if not memory_ids:
            return 0

        now = timezone.now()

        updated = Memory.objects.filter(
            user=user,
            id__in=memory_ids,
            is_active=True,
        ).filter(
            Q(expires_at__isnull=True)
            | Q(expires_at__gt=now)
        ).update(
            access_count=models.F("access_count") + 1,
            last_accessed_at=now,
        )

        return updated

    @staticmethod
    def _track_selected_memories(user, selected_memories):

        if not selected_memories:
            return

        MemoryService.track_memory_access(
            user=user,
            memory_ids=[
                memory.id
                for memory in selected_memories
            ],
        )

    # --------------------------------------------------
    # LEXICAL SEARCH
    # --------------------------------------------------

    @staticmethod
    def _lexical_search(memories, query, limit, user):

        words = query.strip().split()

        if not words:
            return []

        search_filter = Q()

        for word in words:
            search_filter |= (
                Q(title__icontains=word)
                | Q(content__icontains=word)
                | Q(category__icontains=word)
            )

        selected_memories = list(
            memories.filter(search_filter).order_by(
                "-importance",
                "-created_at",
            )[:limit]
        )

        MemoryService._track_selected_memories(
            user,
            selected_memories,
        )

        return selected_memories

    # --------------------------------------------------
    # SEMANTIC MEMORY RETRIEVAL
    # --------------------------------------------------

    @staticmethod
    def retrieve_memories(user, query=None, limit=10):

        if limit <= 0:
            return []

        now = timezone.now()

        memories = Memory.objects.filter(
            user=user,
            is_active=True,
        ).filter(
            Q(expires_at__isnull=True)
            | Q(expires_at__gt=now)
        )

        if not query or not query.strip():

            selected_memories = list(
                memories.order_by(
                    "-importance",
                    "-created_at",
                )[:limit]
            )

            MemoryService._track_selected_memories(
                user,
                selected_memories,
            )

            return selected_memories

        try:
            query_vector = EmbeddingService.generate(
                f"search_query: {query.strip()}"
            )

        except Exception as error:

            MemoryService._log_embedding_error(
                "retrieve_query",
                error,
            )

            return MemoryService._lexical_search(
                memories,
                query,
                limit,
                user,
            )

        memory_list = list(memories)

        scored_memories = []

        for memory in memory_list:

            if memory.embedding is None:

                try:
                    document_text = (
                        f"search_document: "
                        f"Title: {memory.title}\n"
                        f"Content: {memory.content}\n"
                        f"Category: {memory.category}\n"
                        f"Type: {memory.memory_type}"
                    )

                    memory.embedding = EmbeddingService.generate(
                        document_text
                    )

                    memory.save(
                        update_fields=["embedding"]
                    )

                except Exception as error:

                    MemoryService._log_embedding_error(
                        "generate_missing_embedding",
                        error,
                    )

                    continue

            similarity = MemoryService.cosine_similarity(
                query_vector,
                memory.embedding,
            )

            if similarity < MemoryService.SEMANTIC_THRESHOLD:
                continue

            ranking_score = (
                MemoryService.calculate_ranking_score(
                    memory=memory,
                    semantic_score=similarity,
                    now=now,
                )
            )

            scored_memories.append(
                (memory, similarity, ranking_score)
            )

        scored_memories.sort(
            key=lambda item: (
                item[2],
                item[1],
                item[0].created_at,
            ),
            reverse=True,
        )

        selected_memories = [
            memory
            for memory, similarity, score
            in scored_memories[:limit]
        ]

        MemoryService._track_selected_memories(
            user,
            selected_memories,
        )

        return selected_memories

    # --------------------------------------------------
    # MEMORY LIFECYCLE
    # --------------------------------------------------

    @staticmethod
    def get_memory_age_days(memory, now=None):

        if now is None:
            now = timezone.now()

        activity_time = (
            memory.last_accessed_at
            or memory.created_at
        )

        return max(
            0,
            (now - activity_time).days,
        )

    @staticmethod
    def calculate_memory_decay(memory, now=None):

        if now is None:
            now = timezone.now()

        age_days = MemoryService.get_memory_age_days(
            memory,
            now,
        )

        decay = math.exp(
            -age_days / MemoryService.RECENCY_DECAY_DAYS
        )

        return round(decay, 6)

    @staticmethod
    def get_memory_lifecycle_status(memory, now=None):

        if now is None:
            now = timezone.now()

        if (
            memory.expires_at is not None
            and memory.expires_at <= now
        ):
            return "expired"

        if not memory.is_active:
            return "inactive"

        if memory.importance >= MemoryService.PROTECTED_IMPORTANCE:
            return "protected"

        age_days = MemoryService.get_memory_age_days(
            memory,
            now,
        )

        if age_days >= MemoryService.LIFECYCLE_STALE_DAYS:

            if (
                memory.access_count
                <= MemoryService.LOW_USAGE_ACCESS_THRESHOLD
            ):
                return "deactivation_candidate"

            return "stale"

        return "active"

    @staticmethod
    def get_lifecycle_report(user):

        now = timezone.now()

        memories = Memory.objects.filter(
            user=user,
        ).order_by(
            "-importance",
            "-created_at",
        )

        report = {
            "active": [],
            "protected": [],
            "stale": [],
            "deactivation_candidates": [],
            "expired": [],
            "inactive": [],
        }

        for memory in memories:

            status = MemoryService.get_memory_lifecycle_status(
                memory,
                now,
            )

            if status == "expired":
                report["expired"].append(memory)

            elif status == "inactive":
                report["inactive"].append(memory)

            elif status == "protected":
                report["protected"].append(memory)

            elif status == "stale":
                report["stale"].append(memory)

            elif status == "deactivation_candidate":
                report["deactivation_candidates"].append(memory)

            else:
                report["active"].append(memory)

        return report

    @staticmethod
    def get_deactivation_candidates(user):

        report = MemoryService.get_lifecycle_report(user)

        return report["deactivation_candidates"]

    # --------------------------------------------------
    # MEMORY MANAGEMENT
    # --------------------------------------------------

    @staticmethod
    def deactivate_memory(user, memory_id):

        updated = Memory.objects.filter(
            id=memory_id,
            user=user,
            is_active=True,
        ).update(
            is_active=False,
            updated_at=timezone.now(),
        )

        return updated > 0

    @staticmethod
    def reactivate_memory(
        user,
        memory_id,
        clear_expiration=False,
    ):

        now = timezone.now()

        memory = Memory.objects.filter(
            id=memory_id,
            user=user,
        ).first()

        if memory is None:
            return False

        if (
            memory.expires_at is not None
            and memory.expires_at <= now
        ):

            if not clear_expiration:
                return False

            memory.expires_at = None

        memory.is_active = True

        memory.save(
            update_fields=[
                "is_active",
                "expires_at",
                "updated_at",
            ]
        )

        return True

    @staticmethod
    def delete_memory(user, memory_id):

        deleted, _ = Memory.objects.filter(
            id=memory_id,
            user=user,
        ).delete()

        return deleted > 0
