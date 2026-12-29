from datetime import timedelta

from django.core.exceptions import ValidationError
from django.utils import timezone

from gmail_integration.models import GmailConnection, GmailDraft
from gmail_integration.services.draft_service import GmailDraftService
from gmail_integration.services.storage_service import GmailMessageStorageService
from gmail_integration.tests import GmailBaseTestCase


class GmailDraftServiceTests(GmailBaseTestCase):

    def setUp(self):
        super().setUp()

        self.connection = GmailConnection.objects.create(
            user=self.user,
            email_address="draft-test@example.com",
            google_account_id="draft-test-account",
            granted_scopes=[
                "https://www.googleapis.com/auth/gmail.readonly",
            ],
        )

        GmailMessageStorageService.save_message(
            self.connection,
            {
                "id": "draft-source-001",
                "thread_id": "draft-thread-001",
                "label_ids": ["INBOX"],
                "snippet": "Source email",
                "from": "sender@example.com",
                "to": "draft-test@example.com",
                "cc": "",
                "subject": "Original subject",
                "message_id_header": "<draft-source@example.com>",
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

    def create_draft(self):
        return GmailDraftService.create_draft(
            user=self.user,
            connection_id=self.connection.id,
            source_message_id="draft-source-001",
            payload=self.payload,
        )

    def test_create_draft_encrypts_payload(self):
        result = self.create_draft()
        draft = GmailDraft.objects.get(id=result["id"])

        self.assertEqual(draft.status, GmailDraft.Status.DRAFT)
        self.assertEqual(draft.thread_id, "draft-thread-001")
        self.assertNotIn(
            self.payload["body"],
            draft.encrypted_payload,
        )
        self.assertNotIn(
            self.payload["subject"],
            draft.encrypted_payload,
        )
        self.assertEqual(result["payload"], self.payload)

    def test_get_draft_decrypts_for_owner(self):
        created = self.create_draft()

        result = GmailDraftService.get_draft(
            user=self.user,
            draft_id=created["id"],
        )

        self.assertEqual(result["payload"], self.payload)

    def test_update_draft_replaces_encrypted_payload(self):
        created = self.create_draft()
        updated_payload = {
            **self.payload,
            "body": "Updated reply content.",
        }

        result = GmailDraftService.update_draft(
            user=self.user,
            draft_id=created["id"],
            payload=updated_payload,
        )

        draft = GmailDraft.objects.get(id=created["id"])

        self.assertEqual(result["payload"], updated_payload)
        self.assertNotIn(
            updated_payload["body"],
            draft.encrypted_payload,
        )

    def test_another_user_cannot_read_or_update_draft(self):
        created = self.create_draft()

        another_user = type(self.user).objects.create_user(
            username="draft-other-user",
            email="draft-other@example.com",
            password="TestPassword123!",
        )

        with self.assertRaises(ValidationError):
            GmailDraftService.get_draft(
                user=another_user,
                draft_id=created["id"],
            )

        with self.assertRaises(ValidationError):
            GmailDraftService.update_draft(
                user=another_user,
                draft_id=created["id"],
                payload=self.payload,
            )

    def test_expired_draft_cannot_be_read_or_updated(self):
        created = self.create_draft()

        GmailDraft.objects.filter(id=created["id"]).update(
            expires_at=timezone.now() - timedelta(minutes=1)
        )

        with self.assertRaises(ValidationError):
            GmailDraftService.get_draft(
                user=self.user,
                draft_id=created["id"],
            )

        draft = GmailDraft.objects.get(id=created["id"])
        self.assertEqual(draft.status, GmailDraft.Status.EXPIRED)

        with self.assertRaises(ValidationError):
            GmailDraftService.update_draft(
                user=self.user,
                draft_id=created["id"],
                payload=self.payload,
            )

    def test_cancel_draft(self):
        created = self.create_draft()

        result = GmailDraftService.cancel_draft(
            user=self.user,
            draft_id=created["id"],
        )

        self.assertEqual(result["status"], GmailDraft.Status.CANCELLED)

    def test_expire_stale_drafts_in_batches(self):
        created = self.create_draft()

        GmailDraft.objects.filter(id=created["id"]).update(
            expires_at=timezone.now() - timedelta(hours=1)
        )

        count = GmailDraftService.expire_stale_drafts(batch_size=10)

        self.assertEqual(count, 1)

        draft = GmailDraft.objects.get(id=created["id"])
        self.assertEqual(draft.status, GmailDraft.Status.EXPIRED)

    def test_invalid_recipient_is_rejected(self):
        invalid_payload = {
            **self.payload,
            "to": ["not-an-email"],
        }

        with self.assertRaises(ValidationError):
            GmailDraftService.create_draft(
                user=self.user,
                connection_id=self.connection.id,
                source_message_id="draft-source-001",
                payload=invalid_payload,
            )

    def test_revoked_connection_cannot_create_draft(self):
        self.connection.status = GmailConnection.Status.REVOKED
        self.connection.save(update_fields=["status"])

        with self.assertRaises(ValidationError):
            self.create_draft()
