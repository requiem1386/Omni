
from datetime import timedelta
from unittest.mock import patch
from rest_framework import status
from rest_framework.test import APITestCase
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from memory.models import Memory, MemoryVersion
from memory.services.memory import MemoryService
from memory.services.conflict import MemoryConflictService


User = get_user_model()
UNSET = object()


class MemoryServiceTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="memory_test_user",
            email="memory_test_user@example.com",
            password="TestPassword_123",
        )

        self.other_user = User.objects.create_user(
            username="other_memory_user",
            email="other_memory_user@example.com",
            password="TestPassword_456",
        )

        self.vector = [1.0] + [0.0] * 767
        self.opposite_vector = [-1.0] + [0.0] * 767
        self.orthogonal_vector = [0.0, 1.0] + [0.0] * 766

    def create_memory(
        self,
        title="Python",
        content="The user works with Python.",
        user=None,
        embedding=UNSET,
        importance=3,
        confidence=1.0,
        is_active=True,
        expires_at=None,
        access_count=0,
    ):
        return Memory.objects.create(
            user=user or self.user,
            title=title,
            content=content,
            embedding=(
                self.vector if embedding is UNSET else embedding
            ),
            importance=importance,
            confidence=confidence,
            is_active=is_active,
            expires_at=expires_at,
            access_count=access_count,
        )

    # COSINE SIMILARITY TESTS

    def test_identical_vectors_similarity_is_one(self):
        score = MemoryService.cosine_similarity(
            self.vector,
            self.vector,
        )
        self.assertAlmostEqual(score, 1.0)

    def test_opposite_vectors_similarity_is_negative_one(self):
        score = MemoryService.cosine_similarity(
            self.vector,
            self.opposite_vector,
        )
        self.assertAlmostEqual(score, -1.0)

    def test_orthogonal_vectors_similarity_is_zero(self):
        score = MemoryService.cosine_similarity(
            self.vector,
            self.orthogonal_vector,
        )
        self.assertAlmostEqual(score, 0.0)

    def test_invalid_vectors_return_zero(self):
        self.assertEqual(
            MemoryService.cosine_similarity([], self.vector),
            0.0,
        )

        self.assertEqual(
            MemoryService.cosine_similarity(
                [1.0, 0.0],
                [1.0],
            ),
            0.0,
        )

        self.assertEqual(
            MemoryService.cosine_similarity(
                [0.0],
                [0.0],
            ),
            0.0,
        )

    # SEMANTIC RETRIEVAL TESTS

    @patch("memory.services.memory.EmbeddingService.generate")
    def test_semantic_retrieval_finds_relevant_memory(
        self,
        mock_generate,
    ):
        mock_generate.return_value = self.vector

        memory = self.create_memory(
            title="Programming",
            content="The user is a Python developer.",
        )

        results = MemoryService.retrieve_memories(
            user=self.user,
            query="Python programming",
        )

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].id, memory.id)

        memory.refresh_from_db()

        self.assertEqual(memory.access_count, 1)
        self.assertIsNotNone(memory.last_accessed_at)

    @patch("memory.services.memory.EmbeddingService.generate")
    def test_unrelated_memory_is_not_retrieved(
        self,
        mock_generate,
    ):
        mock_generate.return_value = self.vector

        self.create_memory(
            title="Unrelated",
            content="Unrelated information.",
            embedding=self.opposite_vector,
        )

        results = MemoryService.retrieve_memories(
            user=self.user,
            query="Python",
        )

        self.assertEqual(results, [])

    @patch("memory.services.memory.EmbeddingService.generate")
    def test_semantic_threshold_is_respected(
        self,
        mock_generate,
    ):
        mock_generate.return_value = self.vector

        self.create_memory(
            title="Below threshold",
            embedding=self.orthogonal_vector,
        )

        results = MemoryService.retrieve_memories(
            user=self.user,
            query="Python",
        )

        self.assertEqual(results, [])

    @patch("memory.services.memory.EmbeddingService.generate")
    def test_retrieval_respects_limit(
        self,
        mock_generate,
    ):
        mock_generate.return_value = self.vector

        for index in range(5):
            self.create_memory(title=f"Memory {index}")

        results = MemoryService.retrieve_memories(
            user=self.user,
            query="Python",
            limit=2,
        )

        self.assertEqual(len(results), 2)

    @patch("memory.services.memory.EmbeddingService.generate")
    def test_zero_limit_returns_empty_list(
        self,
        mock_generate,
    ):
        results = MemoryService.retrieve_memories(
            user=self.user,
            query="Python",
            limit=0,
        )

        self.assertEqual(results, [])
        mock_generate.assert_not_called()

    # OWNERSHIP TESTS

    @patch("memory.services.memory.EmbeddingService.generate")
    def test_user_cannot_retrieve_other_users_memories(
        self,
        mock_generate,
    ):
        mock_generate.return_value = self.vector

        self.create_memory(
            title="Private Memory",
            user=self.other_user,
        )

        results = MemoryService.retrieve_memories(
            user=self.user,
            query="Python",
        )

        self.assertEqual(results, [])

    # MEMORY LIFECYCLE FILTERING

    @patch("memory.services.memory.EmbeddingService.generate")
    def test_inactive_memory_is_not_retrieved(
        self,
        mock_generate,
    ):
        mock_generate.return_value = self.vector

        self.create_memory(
            title="Inactive Memory",
            is_active=False,
        )

        results = MemoryService.retrieve_memories(
            user=self.user,
            query="Python",
        )

        self.assertEqual(results, [])

    @patch("memory.services.memory.EmbeddingService.generate")
    def test_expired_memory_is_not_retrieved(
        self,
        mock_generate,
    ):
        mock_generate.return_value = self.vector

        self.create_memory(
            title="Expired Memory",
            expires_at=timezone.now() - timedelta(days=1),
        )

        results = MemoryService.retrieve_memories(
            user=self.user,
            query="Python",
        )

        self.assertEqual(results, [])

    # RANKING TESTS

    def test_higher_importance_increases_ranking_score(self):
        low_importance = self.create_memory(
            title="Low Importance",
            importance=1,
        )

        high_importance = self.create_memory(
            title="High Importance",
            importance=5,
        )

        low_score = MemoryService.calculate_ranking_score(
            low_importance,
            semantic_score=0.9,
        )

        high_score = MemoryService.calculate_ranking_score(
            high_importance,
            semantic_score=0.9,
        )

        self.assertGreater(high_score, low_score)

    def test_ranking_score_is_bounded(self):
        memory = self.create_memory(
            importance=5,
            confidence=1.0,
        )

        score = MemoryService.calculate_ranking_score(
            memory,
            semantic_score=1.0,
        )

        self.assertGreaterEqual(score, 0.0)
        self.assertLessEqual(score, 1.0)

    # LEXICAL FALLBACK TESTS

    @patch(
        "memory.services.memory.EmbeddingService.generate",
        side_effect=RuntimeError("Embedding unavailable"),
    )
    def test_lexical_fallback_works_when_embedding_fails(
        self,
        mock_generate,
    ):
        memory = self.create_memory(
            title="Python Developer",
            content="The user develops applications with Python.",
        )

        results = MemoryService.retrieve_memories(
            user=self.user,
            query="Python",
        )

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].id, memory.id)

        memory.refresh_from_db()

        self.assertEqual(memory.access_count, 1)

    # MISSING EMBEDDING TESTS

    @patch("memory.services.memory.EmbeddingService.generate")
    def test_missing_embedding_is_generated(
        self,
        mock_generate,
    ):
        mock_generate.side_effect = [
            self.vector,
            self.vector,
        ]

        memory = self.create_memory(
            title="Missing Embedding",
            embedding=None,
        )

        results = MemoryService.retrieve_memories(
            user=self.user,
            query="Python",
        )

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].id, memory.id)

        memory.refresh_from_db()

        self.assertEqual(memory.embedding, self.vector)
        self.assertEqual(mock_generate.call_count, 2)

    @patch("memory.services.memory.EmbeddingService.generate")
    def test_missing_embedding_failure_skips_memory(
        self,
        mock_generate,
    ):
        mock_generate.side_effect = [
            self.vector,
            RuntimeError("Embedding generation failed"),
        ]

        memory = self.create_memory(
            title="Broken Embedding",
            embedding=None,
        )

        results = MemoryService.retrieve_memories(
            user=self.user,
            query="Python",
        )

        self.assertEqual(results, [])

        memory.refresh_from_db()

        self.assertIsNone(memory.embedding)
        self.assertEqual(memory.access_count, 0)

    # ACCESS TRACKING TESTS

    def test_track_memory_access_updates_only_owner_memories(self):
        own_memory = self.create_memory(
            title="Own Memory",
        )

        other_memory = self.create_memory(
            title="Other Memory",
            user=self.other_user,
        )

        updated = MemoryService.track_memory_access(
            user=self.user,
            memory_ids=[
                own_memory.id,
                other_memory.id,
            ],
        )

        own_memory.refresh_from_db()
        other_memory.refresh_from_db()

        self.assertEqual(updated, 1)
        self.assertEqual(own_memory.access_count, 1)
        self.assertEqual(other_memory.access_count, 0)

    # LIFECYCLE REPORT TESTS

    def test_high_importance_memory_is_protected(self):
        memory = self.create_memory(
            title="Protected Memory",
            importance=5,
        )

        status = MemoryService.get_memory_lifecycle_status(
            memory,
        )

        self.assertEqual(status, "protected")

    def test_expired_status_has_priority(self):
        memory = self.create_memory(
            title="Expired Memory",
            importance=5,
            expires_at=timezone.now() - timedelta(days=1),
            is_active=False,
        )

        status = MemoryService.get_memory_lifecycle_status(
            memory,
        )

        self.assertEqual(status, "expired")


class MemoryConflictSecurityTests(TestCase):

    def setUp(self):
        self.owner = User.objects.create_user(
            username="memory_owner",
            email="memory_owner@example.com",
            password="OwnerPassword_123",
        )

        self.attacker = User.objects.create_user(
            username="memory_attacker",
            email="memory_attacker@example.com",
            password="AttackerPassword_123",
        )

        self.memory = Memory.objects.create(
            user=self.owner,
            title="Private Memory",
            content="This is private information.",
            embedding=[1.0] + [0.0] * 767,
        )

        self.version = MemoryVersion.objects.create(
            memory=self.memory,
            title="Previous Private Memory",
            content="Previous private information.",
            memory_type=Memory.MemoryType.FACT,
            category="security",
            source=Memory.Source.USER,
            confidence=1.0,
            importance=3,
            is_active=True,
            action=MemoryVersion.Action.UPDATE,
        )

    def test_user_cannot_view_another_users_memory_history(self):
        result = MemoryConflictService.get_history(
            user=self.attacker,
            memory_id=self.memory.id,
        )

        self.assertEqual(result["status"], "not_found")
        self.assertEqual(result["history"], [])

    def test_user_cannot_restore_another_users_memory_version(self):
        original_content = self.memory.content
        original_title = self.memory.title

        result = MemoryConflictService.restore_version(
            user=self.attacker,
            memory_id=self.memory.id,
            version_id=self.version.id,
            confirm=True,
        )

        self.assertEqual(result["status"], "not_found")

        self.memory.refresh_from_db()

        self.assertEqual(self.memory.content, original_content)
        self.assertEqual(self.memory.title, original_title)


class MemoryAPISecurityTests(APITestCase):

    LIST_URL = "/api/memory/"

    def setUp(self):
        self.owner = User.objects.create_user(
            username="api_memory_owner",
            email="api_memory_owner@example.com",
            password="OwnerPassword_123",
        )

        self.other_user = User.objects.create_user(
            username="api_memory_other",
            email="api_memory_other@example.com",
            password="OtherPassword_123",
        )

        self.owner_memory = Memory.objects.create(
            user=self.owner,
            title="Owner Memory",
            content="Private information belonging to owner.",
            importance=4,
        )

        self.other_memory = Memory.objects.create(
            user=self.other_user,
            title="Other User Memory",
            content="Private information belonging to another user.",
            importance=3,
        )

    def detail_url(self, memory):
        return f"{self.LIST_URL}{memory.id}/"

    def test_unauthenticated_user_cannot_access_memory_api(self):
        response = self.client.get(self.LIST_URL)

        self.assertIn(
            response.status_code,
            [status.HTTP_401_UNAUTHORIZED,
             status.HTTP_403_FORBIDDEN],
        )

    def test_user_only_sees_own_memories(self):
        self.client.force_authenticate(user=self.owner)

        response = self.client.get(self.LIST_URL)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        returned_ids = {
            str(item["id"])
            for item in response.data
        }

        self.assertIn(str(self.owner_memory.id), returned_ids)
        self.assertNotIn(str(self.other_memory.id), returned_ids)

    def test_user_cannot_retrieve_another_users_memory(self):
        self.client.force_authenticate(user=self.owner)

        response = self.client.get(
            self.detail_url(self.other_memory)
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_user_cannot_update_another_users_memory(self):
        self.client.force_authenticate(user=self.owner)

        original_content = self.other_memory.content

        response = self.client.patch(
            self.detail_url(self.other_memory),
            {"content": "Hacked content"},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

        self.other_memory.refresh_from_db()

        self.assertEqual(
            self.other_memory.content,
            original_content,
        )

    def test_user_cannot_delete_another_users_memory(self):
        self.client.force_authenticate(user=self.owner)

        response = self.client.delete(
            self.detail_url(self.other_memory)
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

        self.assertTrue(
            Memory.objects.filter(
                id=self.other_memory.id
            ).exists()
        )

    def test_create_memory_uses_authenticated_user_as_owner(self):
        self.client.force_authenticate(user=self.owner)

        response = self.client.post(
            self.LIST_URL,
            {
                "title": "New API Memory",
                "content": "Created through the API.",
                "importance": 5,
                "confidence": 0.9,
                "source": Memory.Source.AGENT,
                "user": self.other_user.id,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

        created_memory = Memory.objects.get(
            title="New API Memory"
        )

        self.assertEqual(created_memory.user, self.owner)
        self.assertEqual(created_memory.source, Memory.Source.USER)

    def test_owner_can_retrieve_own_memory(self):
        self.client.force_authenticate(user=self.owner)

        response = self.client.get(
            self.detail_url(self.owner_memory)
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertEqual(
            str(response.data["id"]),
            str(self.owner_memory.id),
        )

    def test_owner_can_update_own_memory(self):
        self.client.force_authenticate(user=self.owner)

        response = self.client.patch(
            self.detail_url(self.owner_memory),
            {"content": "Updated private information."},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.owner_memory.refresh_from_db()

        self.assertEqual(
            self.owner_memory.content,
            "Updated private information.",
        )

    def test_owner_can_delete_own_memory(self):
        self.client.force_authenticate(user=self.owner)

        response = self.client.delete(
            self.detail_url(self.owner_memory)
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_204_NO_CONTENT,
        )

        self.assertFalse(
            Memory.objects.filter(
                id=self.owner_memory.id
            ).exists()
        )

    def test_invalid_confidence_is_rejected(self):
        self.client.force_authenticate(user=self.owner)

        response = self.client.post(
            self.LIST_URL,
            {
                "title": "Invalid Confidence",
                "content": "This should not be saved.",
                "confidence": 1.5,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertFalse(
            Memory.objects.filter(
                title="Invalid Confidence"
            ).exists()
        )
