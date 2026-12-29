
import math

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from ..models import Memory, MemoryVersion
from ..security import MemorySecurityService
from .memory import MemoryService
from .consolidation import MemoryConsolidationService


class MemoryConflictService:

    CONFLICT_THRESHOLD = 0.78
    MAX_CANDIDATES = 5

    @staticmethod
    def normalize_text(text):
        if not isinstance(text, str):
            return ""
        return " ".join(text.casefold().split())

    @staticmethod
    def validate_safe_text(value, field_name):
        if not isinstance(value, str):
            raise ValueError(f"{field_name} must be a string.")

        if MemorySecurityService.contains_sensitive_data(value):
            raise ValueError(
                f"{field_name} contains sensitive information."
            )

        if MemorySecurityService.redact_secrets(value) != value:
            raise ValueError(
                f"{field_name} contains a secret."
            )

    @staticmethod
    def validate_embedding(vector):
        if not isinstance(vector, (list, tuple)) or not vector:
            raise RuntimeError("Invalid embedding generated.")

        if not all(
            isinstance(value, (int, float))
            and math.isfinite(value)
            for value in vector
        ):
            raise RuntimeError("Invalid embedding values.")

        return list(vector)

    @staticmethod
    def save_version(memory, action):
        return MemoryVersion.objects.create(
            memory=memory,
            title=memory.title,
            content=memory.content,
            memory_type=memory.memory_type,
            category=memory.category,
            source=memory.source,
            confidence=memory.confidence,
            importance=memory.importance,
            is_active=memory.is_active,
            expires_at=memory.expires_at,
            action=action,
        )

    @classmethod
    def detect_conflicts(
        cls,
        user,
        title,
        content,
        category="",
        memory_type=Memory.MemoryType.FACT,
        exclude_memory_id=None,
    ):
        if not isinstance(title, str) or not title.strip():
            raise ValueError("Memory title cannot be empty.")

        if not isinstance(content, str) or not content.strip():
            raise ValueError("Memory content cannot be empty.")

        cls.validate_safe_text(title, "Title")
        cls.validate_safe_text(content, "Content")
        cls.validate_safe_text(category, "Category")

        now = timezone.now()

        memories = Memory.objects.filter(
            user=user,
            is_active=True,
            memory_type=memory_type,
        ).filter(
            Q(expires_at__isnull=True)
            | Q(expires_at__gt=now)
        )

        if exclude_memory_id:
            memories = memories.exclude(id=exclude_memory_id)

        query_vector = cls.validate_embedding(
            MemoryConsolidationService.generate_memory_embedding(
                title=title,
                content=content,
                category=category,
                memory_type=memory_type,
            )
        )

        candidates = []

        normalized_title = cls.normalize_text(title)
        normalized_content = cls.normalize_text(content)

        for memory in memories:
            if memory.embedding is None:
                continue

            similarity = MemoryService.cosine_similarity(
                query_vector,
                memory.embedding,
            )

            if similarity < cls.CONFLICT_THRESHOLD:
                continue

            if (
                cls.normalize_text(memory.title) == normalized_title
                and cls.normalize_text(memory.content)
                == normalized_content
            ):
                continue

            candidates.append({
                "memory": memory,
                "similarity": round(similarity, 6),
                "conflict_type": "potential",
            })

        candidates.sort(
            key=lambda item: item["similarity"],
            reverse=True,
        )

        return candidates[:cls.MAX_CANDIDATES]

    @classmethod
    def update_memory(
        cls,
        user,
        memory_id,
        title=None,
        content=None,
        category=None,
        confidence=None,
        importance=None,
        confirm=False,
    ):
        with transaction.atomic():

            memory = Memory.objects.select_for_update().filter(
                id=memory_id,
                user=user,
            ).first()

            if memory is None:
                return {
                    "status": "not_found",
                    "memory": None,
                    "conflicts": [],
                    "proposed_changes": {},
                }

            if not memory.is_active:
                return {
                    "status": "inactive",
                    "memory": memory,
                    "conflicts": [],
                    "proposed_changes": {},
                }

            new_title = title if title is not None else memory.title
            new_content = content if content is not None else memory.content
            new_category = category if category is not None else memory.category

            new_confidence = (
                confidence if confidence is not None else memory.confidence
            )

            new_importance = (
                importance if importance is not None else memory.importance
            )

            if not isinstance(new_title, str) or not new_title.strip():
                raise ValueError("Memory title cannot be empty.")

            if not isinstance(new_content, str) or not new_content.strip():
                raise ValueError("Memory content cannot be empty.")

            if not isinstance(new_category, str):
                raise ValueError("Category must be a string.")

            new_title = new_title.strip()
            new_content = new_content.strip()
            new_category = new_category.strip()

            if len(new_title) > 200:
                raise ValueError("Title is too long.")

            if len(new_category) > 100:
                raise ValueError("Category is too long.")

            cls.validate_safe_text(new_title, "Title")
            cls.validate_safe_text(new_content, "Content")
            cls.validate_safe_text(new_category, "Category")

            if (
                isinstance(new_confidence, bool)
                or not isinstance(new_confidence, (int, float))
                or not math.isfinite(new_confidence)
                or not 0 <= new_confidence <= 1
            ):
                raise ValueError("Invalid confidence.")

            if (
                isinstance(new_importance, bool)
                or not isinstance(new_importance, int)
                or not 1 <= new_importance <= 5
            ):
                raise ValueError("Invalid importance.")

            proposed_changes = {}

            values = {
                "title": (memory.title, new_title),
                "content": (memory.content, new_content),
                "category": (memory.category, new_category),
                "confidence": (memory.confidence, new_confidence),
                "importance": (memory.importance, new_importance),
            }

            for field, (old_value, new_value) in values.items():
                if old_value != new_value:
                    proposed_changes[field] = {
                        "old": old_value,
                        "new": new_value,
                    }

            if not proposed_changes:
                return {
                    "status": "unchanged",
                    "memory": memory,
                    "conflicts": [],
                    "proposed_changes": {},
                }

            conflicts = cls.detect_conflicts(
                user=user,
                title=new_title,
                content=new_content,
                category=new_category,
                memory_type=memory.memory_type,
                exclude_memory_id=memory.id,
            )

            conflict_summary = [
                {
                    "id": str(item["memory"].id),
                    "title": item["memory"].title,
                    "similarity": item["similarity"],
                    "conflict_type": item["conflict_type"],
                }
                for item in conflicts
            ]

            if confirm is not True:
                return {
                    "status": "confirmation_required",
                    "memory": memory,
                    "conflicts": conflict_summary,
                    "proposed_changes": proposed_changes,
                }

            new_embedding = cls.validate_embedding(
                MemoryConsolidationService.generate_memory_embedding(
                    title=new_title,
                    content=new_content,
                    category=new_category,
                    memory_type=memory.memory_type,
                )
            )

            # Preserve the previous version before updating.
            cls.save_version(
                memory,
                MemoryVersion.Action.UPDATE,
            )

            memory.title = new_title
            memory.content = new_content
            memory.category = new_category
            memory.confidence = new_confidence
            memory.importance = new_importance
            memory.embedding = new_embedding

            memory.save(
                update_fields=[
                    "title",
                    "content",
                    "category",
                    "confidence",
                    "importance",
                    "embedding",
                    "updated_at",
                ]
            )

            return {
                "status": "updated",
                "memory": memory,
                "conflicts": conflict_summary,
                "proposed_changes": proposed_changes,
            }

    @classmethod
    def get_history(cls, user, memory_id):
        memory = Memory.objects.filter(
            id=memory_id,
            user=user,
        ).first()

        if memory is None:
            return {
                "status": "not_found",
                "history": [],
            }

        versions = memory.versions.all()

        history = [
            {
                "id": str(version.id),
                "title": version.title,
                "content": version.content,
                "memory_type": version.memory_type,
                "category": version.category,
                "source": version.source,
                "confidence": version.confidence,
                "importance": version.importance,
                "is_active": version.is_active,
                "expires_at": version.expires_at,
                "action": version.action,
                "created_at": version.created_at,
            }
            for version in versions
        ]

        return {
            "status": "success",
            "memory_id": str(memory.id),
            "current": {
                "title": memory.title,
                "content": memory.content,
                "updated_at": memory.updated_at,
            },
            "history": history,
            "count": len(history),
        }

    @classmethod
    def restore_version(
        cls,
        user,
        memory_id,
        version_id,
        confirm=False,
    ):
        if confirm is not True:
            return {
                "status": "confirmation_required",
                "memory": None,
                "version": None,
            }

        with transaction.atomic():

            memory = Memory.objects.select_for_update().filter(
                id=memory_id,
                user=user,
            ).first()

            if memory is None:
                return {
                    "status": "not_found",
                    "memory": None,
                    "version": None,
                }

            version = MemoryVersion.objects.filter(
                id=version_id,
                memory=memory,
                memory__user=user,
            ).first()

            if version is None:
                return {
                    "status": "version_not_found",
                    "memory": memory,
                    "version": None,
                }

            cls.validate_safe_text(version.title, "Title")
            cls.validate_safe_text(version.content, "Content")
            cls.validate_safe_text(version.category, "Category")

            new_embedding = cls.validate_embedding(
                MemoryConsolidationService.generate_memory_embedding(
                    title=version.title,
                    content=version.content,
                    category=version.category,
                    memory_type=version.memory_type,
                )
            )

            # Preserve the current state before restoring.
            cls.save_version(
                memory,
                MemoryVersion.Action.RESTORE,
            )

            memory.title = version.title
            memory.content = version.content
            memory.memory_type = version.memory_type
            memory.category = version.category
            memory.source = version.source
            memory.confidence = version.confidence
            memory.importance = version.importance
            memory.is_active = version.is_active
            memory.expires_at = version.expires_at
            memory.embedding = new_embedding

            memory.save(
                update_fields=[
                    "title",
                    "content",
                    "memory_type",
                    "category",
                    "source",
                    "confidence",
                    "importance",
                    "is_active",
                    "expires_at",
                    "embedding",
                    "updated_at",
                ]
            )

            return {
                "status": "restored",
                "memory": memory,
                "version": version,
            }

    @classmethod
    def resolve_conflict(
        cls,
        user,
        memory_id,
        new_title,
        new_content,
        confirm=False,
    ):
        return cls.update_memory(
            user=user,
            memory_id=memory_id,
            title=new_title,
            content=new_content,
            confirm=confirm,
        )
