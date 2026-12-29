
from unittest.mock import Mock, patch

from django.test import SimpleTestCase, override_settings

from ai_engine.providers.cloudflare import CloudflareError, CloudflareTruncationError
from ai_engine.providers.zai import ZaiError, ZaiTruncationError
from ai_engine.services.llm_router import (
    LLMRouter,
    LLMRouterError,
)


@override_settings(
    OLLAMA_BASE_URL="http://127.0.0.1:11434",
    OLLAMA_MODEL="qwen2.5:1.5b",
    OLLAMA_TIMEOUT=180,
    CLOUDFLARE_ACCOUNT_ID="test-account",
    CLOUDFLARE_API_TOKEN="test-token",
    CLOUDFLARE_MODEL="@cf/test/model",
    CLOUDFLARE_TIMEOUT=120,
    ZAI_API_KEY="test-zai-key",
    ZAI_MODEL="glm-4.7-flash",
    ZAI_BASE_URL="https://api.z.ai/api/paas/v4",
    ZAI_TIMEOUT=120,
    DEFAULT_LLM_PROVIDER="ollama",
)
class LLMRouterTests(SimpleTestCase):

    def setUp(self):
        self.ollama = Mock()
        self.cloudflare = Mock()
        self.zai = Mock()

        self.ollama.generate.return_value = "Ollama response"
        self.cloudflare.generate.return_value = "Cloudflare response"
        self.zai.generate.return_value = "Z.ai response"

        self.patcher_ollama = patch(
            "ai_engine.services.llm_router.OllamaProvider",
            return_value=self.ollama,
        )

        self.patcher_cloudflare = patch(
            "ai_engine.services.llm_router.CloudflareProvider",
            return_value=self.cloudflare,
        )
        self.patcher_zai = patch(
            "ai_engine.services.llm_router.ZaiProvider",
            return_value=self.zai,
        )

        self.patcher_ollama.start()
        self.patcher_cloudflare.start()
        self.patcher_zai.start()

        self.addCleanup(self.patcher_ollama.stop)
        self.addCleanup(self.patcher_cloudflare.stop)
        self.addCleanup(self.patcher_zai.stop)

        self.router = LLMRouter()

    def test_prompt_is_forwarded_to_ollama(self):
        result = self.router.generate(
            prompt="Explain Python",
            system_prompt="You are a coding assistant.",
            provider_name="ollama",
            temperature=0.2,
        )

        self.assertEqual(result, "Ollama response")

        self.ollama.generate.assert_called_once_with(
            prompt="Explain Python",
            system_prompt="You are a coding assistant.",
            temperature=0.2,
        )

    def test_prompt_is_forwarded_to_cloudflare(self):
        result = self.router.generate(
            prompt="Explain machine learning",
            system_prompt="You are an AI assistant.",
            provider_name="cloudflare",
            max_tokens=1000,
        )

        self.assertEqual(result, "Cloudflare response")

        self.cloudflare.generate.assert_called_once_with(
            prompt="Explain machine learning",
            system_prompt="You are an AI assistant.",
            max_tokens=1000,
        )

    def test_default_provider_is_used(self):
        result = self.router.generate(
            prompt="Hello OMNI",
        )

        self.assertEqual(result, "Ollama response")
        self.ollama.generate.assert_called_once()

    def test_unknown_provider_raises_error(self):
        with self.assertRaises(LLMRouterError):
            self.router.generate(
                prompt="Test",
                provider_name="unknown",
            )

    def test_empty_prompt_is_rejected(self):
        with self.assertRaises(LLMRouterError):
            self.router.generate(prompt="")

        self.ollama.generate.assert_not_called()

    def test_whitespace_prompt_is_rejected(self):
        with self.assertRaises(LLMRouterError):
            self.router.generate(prompt="   ")

        self.ollama.generate.assert_not_called()

    def test_invalid_system_prompt_is_rejected(self):
        with self.assertRaises(LLMRouterError):
            self.router.generate(
                prompt="Test",
                system_prompt=123,
            )

        self.ollama.generate.assert_not_called()

    def test_cloudflare_error_falls_back_to_ollama(self):
        self.cloudflare.generate.side_effect = CloudflareError(
            "Cloudflare HTTP error: 429"
        )

        result = self.router.generate(
            prompt="Build a Python calculator",
            system_prompt="You are a coding assistant.",
            provider_name="cloudflare",
            max_tokens=1000,
        )

        self.assertEqual(result, "Ollama response")
        self.cloudflare.generate.assert_called_once()
        self.ollama.generate.assert_called_once_with(
            prompt="Build a Python calculator",
            system_prompt="You are a coding assistant.",
            max_tokens=1000,
        )

    def test_ollama_error_does_not_get_hidden(self):
        self.cloudflare.generate.side_effect = CloudflareError(
            "Cloudflare HTTP error: 429"
        )
        self.ollama.generate.side_effect = RuntimeError(
            "Ollama unavailable"
        )

        with self.assertRaises(RuntimeError):
            self.router.generate(
                prompt="Test",
                provider_name="cloudflare",
            )

    def test_explicit_ollama_does_not_call_cloudflare(self):
        result = self.router.generate(
            prompt="Test",
            provider_name="ollama",
        )

        self.assertEqual(result, "Ollama response")
        self.cloudflare.generate.assert_not_called()

    def test_health_check_uses_selected_provider(self):
        self.cloudflare.health_check.return_value = True

        result = self.router.health_check("cloudflare")

        self.assertTrue(result)
        self.cloudflare.health_check.assert_called_once_with()

    def test_zai_is_used_when_explicitly_selected(self):
        result = self.router.generate(
            prompt="Build a project",
            provider_name="zai",
            max_tokens=1000,
        )
        self.assertEqual(result, "Z.ai response")
        self.zai.generate.assert_called_once_with(
            prompt="Build a project",
            system_prompt=None,
            max_tokens=1000,
        )
        self.cloudflare.generate.assert_not_called()
        self.ollama.generate.assert_not_called()

    def test_zai_failure_falls_back_to_cloudflare(self):
        self.zai.generate.side_effect = ZaiError("Z.ai unavailable")
        result = self.router.generate(
            prompt="Build a project",
            provider_name="zai",
        )
        self.assertEqual(result, "Cloudflare response")
        self.cloudflare.generate.assert_called_once()
        self.ollama.generate.assert_not_called()

    def test_zai_and_cloudflare_failure_fall_back_to_ollama(self):
        self.zai.generate.side_effect = ZaiError("Z.ai unavailable")
        self.cloudflare.generate.side_effect = CloudflareError(
            "Cloudflare HTTP error: 429"
        )
        result = self.router.generate(
            prompt="Build a project",
            provider_name="zai",
        )
        self.assertEqual(result, "Ollama response")
        self.zai.generate.assert_called_once()
        self.cloudflare.generate.assert_called_once()
        self.ollama.generate.assert_called_once()

    def test_zai_fallback_preserves_prompt_and_options(self):
        self.zai.generate.side_effect = ZaiError("Z.ai unavailable")
        self.router.generate(
            prompt="Generate files",
            system_prompt="Coding system",
            provider_name="zai",
            temperature=0.2,
            max_tokens=8192,
        )
        self.cloudflare.generate.assert_called_once_with(
            prompt="Generate files",
            system_prompt="Coding system",
            temperature=0.2,
            max_tokens=8192,
        )

    def test_zai_truncation_error_is_not_hidden_by_fallback(self):
        self.zai.generate.side_effect = ZaiTruncationError(
            "Z.ai completion was truncated."
        )

        with self.assertRaises(ZaiTruncationError):
            self.router.generate(
                prompt="Generate a multi-file project",
                provider_name="zai",
            )

        self.cloudflare.generate.assert_not_called()
        self.ollama.generate.assert_not_called()

    def test_cloudflare_truncation_error_is_not_hidden_by_ollama(self):
        self.cloudflare.generate.side_effect = CloudflareTruncationError(
            "Cloudflare completion was truncated."
        )

        with self.assertRaises(CloudflareTruncationError):
            self.router.generate(
                prompt="Generate a multi-file project",
                provider_name="cloudflare",
            )

        self.ollama.generate.assert_not_called()

