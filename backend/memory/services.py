
from django.db.models import Q
from django.utils import timezone

from .models import Memory


class MemoryService:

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
        """
        Save a long-term memory for a specific user.
        """

        if not title or not title.strip():
            raise ValueError("Memory title cannot be empty.")

        if not content or not content.strip():
            raise ValueError("Memory content cannot be empty.")

        if not 0 <= confidence <= 1:
            raise ValueError("Confidence must be between 0 and 1.")

        if not 1 <= importance <= 5:
            raise ValueError("Importance must be between 1 and 5.")

        return Memory.objects.create(
            user=user,
            title=title.strip(),
            content=content.strip(),
            memory_type=memory_type,
            category=category,
            source=source,
            confidence=confidence,
            importance=importance,
            expires_at=expires_at,
        )

    @staticmethod
    def retrieve_memories(user, query=None, limit=10):
        """
        Retrieve active memories belonging to a specific user.
        """

        now = timezone.now()

        memories = Memory.objects.filter(
            user=user,
            is_active=True,
        ).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=now)
        )

        if query:
            words = query.strip().split()

            if words:
                search_filter = Q()

                for word in words:
                    search_filter |= (
                        Q(title__icontains=word)
                        | Q(content__icontains=word)
                        | Q(category__icontains=word)
                    )

                memories = memories.filter(search_filter)

        return memories.order_by(
            "-importance",
            "-created_at",
        )[:limit]

    @staticmethod
    def deactivate_memory(user, memory_id):
        """
        Deactivate a memory without permanently deleting it.
        """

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
    def delete_memory(user, memory_id):
        """
        Permanently delete a memory owned by the user.
        """

        deleted, _ = Memory.objects.filter(
            id=memory_id,
            user=user,
        ).delete()

        return deleted > 0
