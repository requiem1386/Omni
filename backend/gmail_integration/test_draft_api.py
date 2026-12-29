from unittest.mock import patch

from django.utils import timezone
from rest_framework.test import APIClient

from gmail_integration.models import GmailConnection, GmailDraft
from gmail_integration.services.encryption import GmailEncryptionService
from gmail_integration.services.storage_service import GmailMessageStorageService
from gmail_integration.tests import GmailBaseTestCase


class GmailDraftAPITests(GmailBaseTestCase):

    def setUp(self):
        super().setUp()

        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

        self.connection = GmailConnection.objects.create(
            user=self.user,
            email_address="draft-api@example.com",
            google_account_id="draft-api-account",
            granted_scopes=[
                "https://www.googleapis.com/auth/gmail.readonly",
            ],
        )

        GmailMessageStorageService.save_message(
            self.connection,
            {
                "id": "draft-api-source-001",
                "thread_id": "draft-api-thread-001",
                "label_ids": ["INBOX"],
                "snippet": "Source email",
                "from": "sender@example.com",
                "to": "draft-api@example.com",
                "cc": "",
                "subject": "Original subject",
                "message_id_header": "<draft-api-source@example.com>",
                "text_body": "Original message body.",
                "html_body": "",
                "plain_text": "Original message body.",
                "is_unread": True,
                "date": timezone.now(),
            },
        )

        self.payload = {
            "to": ["sender@example.com"],
            "cc": [],
            "bcc": [],
            "subject": "Re: Original subject",
            "body": "Thank you for your email.",
        }

        self.list_url = "/api/gmail/drafts/"

    def create_draft(self):
        return self.client.post(
            self.list_url,
            {
                "connection_id": str(self.connection.id),
                "source_message_id": "draft-api-source-001",
                "payload": self.payload,
            },
            format="json",
        )

    def test_create_draft_api(self):
        response = self.create_draft()

        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.data["success"])
        self.assertEqual(
            response.data["draft"]["payload"],
            self.payload,
        )

        draft = GmailDraft.objects.get(
            id=response.data["draft"]["id"],
            user=self.user,
        )
        self.assertEqual(draft.status, GmailDraft.Status.DRAFT)
        self.assertNotIn(
            self.payload["body"],
            draft.encrypted_payload,
        )

    def test_list_drafts_never_decrypts_payload(self):
        created = self.create_draft()
        self.assertEqual(created.status_code, 201)

        with patch.object(
            GmailEncryptionService,
            "decrypt_json",
            side_effect=AssertionError("List must not decrypt payload."),
        ):
            response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

        listed_draft = response.data["drafts"][0]
        self.assertIsNone(listed_draft["payload"])
        self.assertNotIn("encrypted_payload", listed_draft)

    def test_get_draft_detail_returns_payload_to_owner(self):
        created = self.create_draft()
        draft_id = created.data["draft"]["id"]

        response = self.client.get(
            f"{self.list_url}{draft_id}/"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["draft"]["payload"],
            self.payload,
        )

    def test_update_draft_api(self):
        created = self.create_draft()
        draft_id = created.data["draft"]["id"]

        updated_payload = {
            **self.payload,
            "body": "Updated response body.",
        }

        response = self.client.patch(
            f"{self.list_url}{draft_id}/",
            {"payload": updated_payload},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["draft"]["payload"],
            updated_payload,
        )

    def test_delete_draft_cancels_it(self):
        created = self.create_draft()
        draft_id = created.data["draft"]["id"]

        response = self.client.delete(
            f"{self.list_url}{draft_id}/"
        )

        self.assertEqual(response.status_code, 200)

        draft = GmailDraft.objects.get(id=draft_id)
        self.assertEqual(draft.status, GmailDraft.Status.CANCELLED)

    def test_another_user_cannot_access_draft(self):
        created = self.create_draft()
        draft_id = created.data["draft"]["id"]

        another_user = type(self.user).objects.create_user(
            username="draft-api-other",
            email="draft-api-other@example.com",
            password="TestPassword123!",
        )

        other_client = APIClient()
        other_client.force_authenticate(user=another_user)

        response = other_client.get(
            f"{self.list_url}{draft_id}/"
        )

        self.assertEqual(response.status_code, 400)

    def test_unauthenticated_user_cannot_access_drafts(self):
        client = APIClient()

        response = client.get(self.list_url)

        self.assertEqual(response.status_code, 401)
