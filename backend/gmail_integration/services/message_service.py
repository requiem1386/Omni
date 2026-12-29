import base64
import binascii
import re

from datetime import timezone as datetime_timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser

import requests

from django.core.exceptions import ValidationError

from gmail_integration.models import GmailConnection
from gmail_integration.services.token_service import (
    GmailTokenService,
)


GMAIL_API_BASE_URL = "https://gmail.googleapis.com/gmail/v1/users/me"


class _HTMLTextExtractor(HTMLParser):
    """Extract readable text while ignoring scripts and styles."""

    BLOCK_TAGS = {
        "p", "div", "br", "li", "tr",
        "h1", "h2", "h3", "h4",
        "blockquote", "section",
    }

    IGNORED_TAGS = {"script", "style"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.ignore_depth = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()

        if tag in self.IGNORED_TAGS:
            self.ignore_depth += 1
            return

        if not self.ignore_depth and tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        tag = tag.lower()

        if tag in self.IGNORED_TAGS:
            if self.ignore_depth:
                self.ignore_depth -= 1
            return

        if not self.ignore_depth and tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if data and not self.ignore_depth:
            self.parts.append(data)

    def get_text(self):
        return "".join(self.parts).strip()


class GmailMessageService:
    """Read and normalize Gmail messages using the Gmail REST API."""

    HTTP_TIMEOUT = 20
    MAX_RESULTS = 100
    MAX_BODY_SIZE = 1_000_000
    MAX_MESSAGE_ID_LENGTH = 255

    READ_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"

    @classmethod
    def _validate_connection(cls, connection):
        if not isinstance(connection, GmailConnection):
            raise ValidationError(
                "A valid Gmail connection is required."
            )

        current = GmailConnection.objects.filter(
            pk=connection.pk,
            user_id=connection.user_id,
            status=GmailConnection.Status.CONNECTED,
        ).first()

        if current is None:
            raise ValidationError(
                "This Gmail connection is not active."
            )

        scopes = current.granted_scopes or []

        if (
            not isinstance(scopes, list)
            or cls.READ_SCOPE not in scopes
        ):
            raise ValidationError(
                "Gmail read permission is not available. "
                "Reconnect Gmail with the required permission."
            )

        return current
    @classmethod
    def _request(cls, connection, endpoint, params=None):
        cls._validate_connection(connection)

        access_token = GmailTokenService.refresh_access_token(
            connection
        )

        url = f"{GMAIL_API_BASE_URL}/{endpoint}"

        try:
            response = requests.get(
                url,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Accept": "application/json",
                },
                params=params or {},
                timeout=cls.HTTP_TIMEOUT,
                allow_redirects=False,
            )
        except requests.RequestException as exc:
            raise ValidationError(
                "Could not communicate with Gmail."
            ) from exc

        if response.status_code == 401:
            raise ValidationError(
                "Gmail rejected the access token. "
                "Reconnect the Gmail account if the problem continues."
            )

        if response.status_code == 403:
            raise ValidationError(
                "Gmail access was denied. Check the granted permissions."
            )

        if response.status_code == 404:
            raise ValidationError(
                "The requested Gmail resource was not found."
            )

        if response.status_code != 200:
            raise ValidationError(
                "Gmail returned an unsuccessful API response."
            )

        try:
            data = response.json()
        except (ValueError, TypeError) as exc:
            raise ValidationError(
                "Gmail returned an invalid JSON response."
            ) from exc

        if not isinstance(data, dict):
            raise ValidationError(
                "Gmail returned an invalid response structure."
            )

        return data

    @classmethod
    def list_messages(
        cls,
        connection,
        query="",
        max_results=25,
        page_token=None,
    ):
        """List message IDs from the Gmail mailbox."""

        if (
            isinstance(max_results, bool)
            or not isinstance(max_results, int)
            or not 1 <= max_results <= cls.MAX_RESULTS
        ):
            raise ValidationError(
                "max_results must be between 1 and 100."
            )

        if (
            not isinstance(query, str)
            or len(query) > 500
        ):
            raise ValidationError(
                "The Gmail search query is invalid."
            )

        if page_token is not None:
            if (
                not isinstance(page_token, str)
                or not page_token.strip()
                or len(page_token) > 4096
            ):
                raise ValidationError(
                    "The Gmail page token is invalid."
                )

        params = {
            "maxResults": max_results,
        }

        if query.strip():
            params["q"] = query.strip()

        if page_token is not None:
            params["pageToken"] = page_token

        data = cls._request(
            connection,
            "messages",
            params=params,
        )

        messages = data.get("messages", [])

        if not isinstance(messages, list):
            raise ValidationError(
                "Gmail returned an invalid message list."
            )

        results = []

        for message in messages:
            if not isinstance(message, dict):
                raise ValidationError(
                    "Gmail returned an invalid message entry."
                )

            message_id = message.get("id")
            thread_id = message.get("threadId")

            if (
                not isinstance(message_id, str)
                or not re.fullmatch(r"[A-Za-z0-9_-]+", message_id)
                or len(message_id) > cls.MAX_MESSAGE_ID_LENGTH
                or not isinstance(thread_id, str)
                or not re.fullmatch(r"[A-Za-z0-9_-]+", thread_id)
            ):
                raise ValidationError(
                    "Gmail returned an invalid message identifier."
                )

            results.append({
                "id": message_id,
                "thread_id": thread_id,
            })

        next_page_token = data.get("nextPageToken")

        if next_page_token is not None and (
            not isinstance(next_page_token, str)
            or not next_page_token.strip()
            or len(next_page_token) > 4096
        ):
            raise ValidationError(
                "Gmail returned an invalid pagination token."
            )

        result_size_estimate = data.get("resultSizeEstimate", 0)

        if (
            isinstance(result_size_estimate, bool)
            or not isinstance(result_size_estimate, int)
            or result_size_estimate < 0
        ):
            raise ValidationError(
                "Gmail returned an invalid result size."
            )

        return {
            "messages": results,
            "next_page_token": next_page_token,
            "result_size_estimate": result_size_estimate,
        }

    @classmethod
    def _decode_body(cls, encoded_data):
        if not isinstance(encoded_data, str) or not encoded_data:
            return ""

        max_encoded_size = ((cls.MAX_BODY_SIZE + 2) // 3) * 4 + 4

        if len(encoded_data) > max_encoded_size:
            raise ValidationError(
                "The email body exceeds the allowed size."
            )

        try:
            encoded_bytes = encoded_data.encode("ascii")

            decoded = base64.b64decode(
                encoded_bytes
                + b"=" * (-len(encoded_bytes) % 4),
                altchars=b"-_",
                validate=True,
            )

            if len(decoded) > cls.MAX_BODY_SIZE:
                raise ValidationError(
                    "The email body exceeds the allowed size."
                )

            return decoded.decode(
                "utf-8",
                errors="replace",
            )

        except (ValueError, UnicodeEncodeError, binascii.Error) as exc:
            raise ValidationError(
                "Gmail returned an invalid encoded message body."
            ) from exc

    @classmethod
    def _collect_bodies(cls, payload):
        text_parts = []
        html_parts = []
        total_size = 0

        def walk(part):
            nonlocal total_size

            if not isinstance(part, dict):
                return

            mime_type = part.get("mimeType", "")

            if not isinstance(mime_type, str):
                mime_type = ""

            mime_type = mime_type.lower()

            headers = part.get("headers", [])

            if not isinstance(headers, list):
                headers = []

            disposition = ""

            for header in headers:
                if (
                    isinstance(header, dict)
                    and isinstance(header.get("name"), str)
                    and header["name"].lower() == "content-disposition"
                    and isinstance(header.get("value"), str)
                ):
                    disposition = header["value"].lower()
                    break

            filename = part.get("filename", "")

            # Do not include attachments as message body content.
            if (
                "attachment" not in disposition
                and not filename
            ):
                body = part.get("body", {})

                if isinstance(body, dict):
                    encoded_data = body.get("data")

                    if encoded_data:
                        decoded = cls._decode_body(encoded_data)
                        total_size += len(decoded.encode("utf-8"))

                        if total_size > cls.MAX_BODY_SIZE:
                            raise ValidationError(
                                "The combined email body exceeds "
                                "the allowed size."
                            )

                        if mime_type == "text/plain":
                            text_parts.append(decoded)

                        elif mime_type == "text/html":
                            html_parts.append(decoded)

            children = part.get("parts", [])

            if isinstance(children, list):
                for child in children:
                    walk(child)

        walk(payload)

        return {
            "text_parts": text_parts,
            "html_parts": html_parts,
        }

    @classmethod
    def _extract_html_text(cls, html_content):
        if not isinstance(html_content, str):
            return ""

        if len(html_content.encode("utf-8")) > cls.MAX_BODY_SIZE:
            raise ValidationError(
                "The HTML email body exceeds the allowed size."
            )

        parser = _HTMLTextExtractor()

        try:
            parser.feed(html_content)
            parser.close()
        except Exception:
            return ""

        return parser.get_text()

    @staticmethod
    def _extract_headers(payload):
        headers = payload.get("headers", [])

        if not isinstance(headers, list):
            return {}

        extracted = {}

        for header in headers:
            if not isinstance(header, dict):
                continue

            name = header.get("name")
            value = header.get("value")

            if (
                isinstance(name, str)
                and isinstance(value, str)
            ):
                key = name.lower()

                if key not in extracted:
                    extracted[key] = value

        return extracted

    @staticmethod
    def _parse_date(value):
        if not value:
            return None

        try:
            parsed = parsedate_to_datetime(value)

            if parsed.tzinfo is None:
                parsed = parsed.replace(
                    tzinfo=datetime_timezone.utc
                )

            return parsed

        except (TypeError, ValueError, OverflowError):
            return None

    @classmethod
    def get_message(cls, connection, message_id):
        """Retrieve and normalize one complete Gmail message."""

        if (
            not isinstance(message_id, str)
            or not message_id
            or len(message_id) > cls.MAX_MESSAGE_ID_LENGTH
            or not re.fullmatch(r"[A-Za-z0-9_-]+", message_id)
        ):
            raise ValidationError(
                "The Gmail message ID is invalid."
            )

        data = cls._request(
            connection,
            f"messages/{message_id}",
            params={"format": "full"},
        )

        response_id = data.get("id")
        thread_id = data.get("threadId")
        label_ids = data.get("labelIds", [])
        snippet = data.get("snippet", "")

        if (
            not isinstance(response_id, str)
            or response_id != message_id
            or not isinstance(thread_id, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]+", thread_id)
        ):
            raise ValidationError(
                "Gmail returned invalid message identifiers."
            )

        if (
            not isinstance(label_ids, list)
            or any(not isinstance(label, str) for label in label_ids)
        ):
            raise ValidationError(
                "Gmail returned invalid message labels."
            )

        history_id = data.get("historyId", "")

        if (
            not isinstance(history_id, str)
            or (history_id and not history_id.isdigit())
        ):
            raise ValidationError(
                "Gmail returned an invalid message history ID."
            )

        if not isinstance(snippet, str):
            raise ValidationError(
                "Gmail returned an invalid message snippet."
            )

        payload = data.get("payload")

        if not isinstance(payload, dict):
            raise ValidationError(
                "Gmail returned an invalid message payload."
            )

        headers = cls._extract_headers(payload)
        bodies = cls._collect_bodies(payload)

        text_body = "\n\n".join(
            part for part in bodies["text_parts"] if part
        )

        html_body = "\n\n".join(
            part for part in bodies["html_parts"] if part
        )

        if not text_body and html_body:
            text_body = cls._extract_html_text(html_body)

        return {
            "id": response_id,
            "thread_id": thread_id,
            "history_id": history_id,
            "label_ids": label_ids,
            "snippet": snippet,
            "from": headers.get("from", ""),
            "to": headers.get("to", ""),
            "cc": headers.get("cc", ""),
            "subject": headers.get("subject", ""),
            "date": cls._parse_date(headers.get("date")),
            "message_id_header": headers.get("message-id", ""),
            "references": headers.get("references", ""),
            "text_body": text_body,
            "html_body": html_body,
            "plain_text": text_body,
            "is_unread": "UNREAD" in label_ids,
        }

