import json
from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from ai_engine.providers.zai import (
    ZaiProvider,
    ZaiTruncationError,
)
from ai_engine.providers.cloudflare import (
    CloudflareProvider,
    CloudflareTruncationError,
)


class ProviderTruncationTests(SimpleTestCase):

    @staticmethod
    def mocked_response(finish_reason="length", content="partial output"):
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = json.dumps({
            "choices": [{
                "finish_reason": finish_reason,
                "message": {"content": content},
            }]
        }).encode("utf-8")
        return response

    @patch("ai_engine.providers.zai.urlopen")
    def test_zai_length_finish_reason_raises_truncation_error(self, mock_urlopen):
        mock_urlopen.return_value = self.mocked_response()

        provider = ZaiProvider(
            api_key="test-key",
            model="glm-test",
            base_url="https://example.test/v1",
        )

        with self.assertRaises(ZaiTruncationError):
            provider.generate("Generate a complete project")

    @patch("ai_engine.providers.cloudflare.urlopen")
    def test_cloudflare_length_finish_reason_raises_truncation_error(
        self,
        mock_urlopen,
    ):
        mock_urlopen.return_value = self.mocked_response()

        provider = CloudflareProvider(
            account_id="test-account",
            api_token="test-token",
            model="@cf/test/model",
        )

        with self.assertRaises(CloudflareTruncationError):
            provider.generate("Generate a complete project")

    @patch("ai_engine.providers.zai.urlopen")
    def test_zai_normal_finish_reason_returns_content(self, mock_urlopen):
        mock_urlopen.return_value = self.mocked_response(
            finish_reason="stop",
            content="Complete response",
        )

        provider = ZaiProvider(
            api_key="test-key",
            model="glm-test",
            base_url="https://example.test/v1",
        )

        self.assertEqual(
            provider.generate("Test prompt"),
            "Complete response",
        )

    @patch("ai_engine.providers.cloudflare.urlopen")
    def test_cloudflare_normal_finish_reason_returns_content(
        self,
        mock_urlopen,
    ):
        mock_urlopen.return_value = self.mocked_response(
            finish_reason="stop",
            content="Complete response",
        )

        provider = CloudflareProvider(
            account_id="test-account",
            api_token="test-token",
            model="@cf/test/model",
        )

        self.assertEqual(
            provider.generate("Test prompt"),
            "Complete response",
        )
