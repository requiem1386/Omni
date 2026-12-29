
from django.conf import settings

from ai_engine.providers.ollama import OllamaProvider
from ai_engine.providers.cloudflare import (
    CloudflareProvider,
    CloudflareError,
    CloudflareTruncationError,
)

from ai_engine.providers.zai import (
    ZaiProvider,
    ZaiError,
    ZaiTruncationError,
)


class LLMRouterError(Exception):
    """Raised when an LLM provider cannot be selected."""


class LLMRouter:

    def __init__(self, ollama_model=None):
        self.providers = {}

        self.register_provider(
            name="ollama",
            provider=OllamaProvider(
                base_url=getattr(
                    settings,
                    "OLLAMA_BASE_URL",
                    "http://127.0.0.1:11434",
                ),
                model=ollama_model or getattr(
                    settings,
                    "OLLAMA_MODEL",
                    "qwen2.5:1.5b",
                ),
                timeout=getattr(
                    settings,
                    "OLLAMA_TIMEOUT",
                    180,
                ),
            ),
        )

        self.register_provider(
            name="cloudflare",
            provider=CloudflareProvider(
                account_id=settings.CLOUDFLARE_ACCOUNT_ID,
                api_token=settings.CLOUDFLARE_API_TOKEN,
                model=settings.CLOUDFLARE_MODEL,
                timeout=settings.CLOUDFLARE_TIMEOUT,
            ),
        )

        self.register_provider(
            name="zai",
            provider=ZaiProvider(
                api_key=getattr(settings, "ZAI_API_KEY", ""),
                model=getattr(settings, "ZAI_MODEL", "glm-4.7-flash"),
                base_url=getattr(
                    settings,
                    "ZAI_BASE_URL",
                    "https://api.z.ai/api/paas/v4",
                ),
                timeout=getattr(settings, "ZAI_TIMEOUT", 120),
            ),
        )

    def register_provider(self, name, provider):
        if not isinstance(name, str) or not name.strip():
            raise LLMRouterError(
                "Provider name must be a non-empty string."
            )

        if not callable(getattr(provider, "generate", None)):
            raise LLMRouterError(
                "Provider must implement generate()."
            )

        if not callable(getattr(provider, "health_check", None)):
            raise LLMRouterError(
                "Provider must implement health_check()."
            )

        self.providers[name] = provider

    def get_provider(self, name=None):
        provider_name = name or getattr(
            settings,
            "DEFAULT_LLM_PROVIDER",
            "ollama",
        )

        provider = self.providers.get(provider_name)

        if provider is None:
            raise LLMRouterError(
                f"Unknown LLM provider: {provider_name}"
            )

        return provider

    def generate(
        self,
        prompt,
        system_prompt=None,
        provider_name=None,
        **kwargs,
    ):
        if not isinstance(prompt, str) or not prompt.strip():
            raise LLMRouterError(
                "Prompt must be a non-empty string."
            )

        if system_prompt is not None and not isinstance(
            system_prompt,
            str,
        ):
            raise LLMRouterError(
                "System prompt must be a string or None."
            )

        selected_provider = provider_name or getattr(
            settings,
            "DEFAULT_LLM_PROVIDER",
            "ollama",
        )

        provider = self.get_provider(selected_provider)

        if selected_provider == "zai":
            try:
                return provider.generate(
                    prompt=prompt,
                    system_prompt=system_prompt,
                    **kwargs,
                )
            except ZaiTruncationError:
                raise
            except ZaiError:
                cloudflare = self.get_provider("cloudflare")

            try:
                return cloudflare.generate(
                    prompt=prompt,
                    system_prompt=system_prompt,
                    **kwargs,
                )
            except CloudflareTruncationError:
                raise
            except CloudflareError:
                return self.get_provider("ollama").generate(
                    prompt=prompt,
                    system_prompt=system_prompt,
                    **kwargs,
                )

        try:
            return provider.generate(
                prompt=prompt,
                system_prompt=system_prompt,
                **kwargs,
            )
        except CloudflareTruncationError:
            raise
        except CloudflareError:
            if selected_provider != "cloudflare":
                raise

            return self.get_provider("ollama").generate(
                prompt=prompt,
                system_prompt=system_prompt,
                **kwargs,
            )

    def generate_cloud(
        self,
        prompt,
        system_prompt=None,
        provider_name=None,
        **kwargs,
    ):
        """
        Generate content using cloud providers only.

        Unlike generate(), this method never falls back to local Ollama.
        """
        if not isinstance(prompt, str) or not prompt.strip():
            raise LLMRouterError(
                "Prompt must be a non-empty string."
            )

        if system_prompt is not None and not isinstance(
            system_prompt, str
        ):
            raise LLMRouterError(
                "System prompt must be a string or None."
            )

        if provider_name is None:
            configured = getattr(
                settings,
                "CREATIVE_STUDIO_DEFAULT_PROVIDER",
                "",
            )
            if configured in {"zai", "cloudflare"}:
                provider_name = configured
            elif getattr(settings, "ZAI_API_KEY", ""):
                provider_name = "zai"
            else:
                provider_name = "cloudflare"

        if provider_name not in {"zai", "cloudflare"}:
            raise LLMRouterError(
                "Creative Studio supports cloud providers only."
            )

        fallback_order = (
            ["zai", "cloudflare"]
            if provider_name == "zai"
            else ["cloudflare", "zai"]
        )

        failures = []

        for name in fallback_order:
            provider = self.providers.get(name)
            if provider is None:
                failures.append(name)
                continue

            try:
                result = provider.generate(
                    prompt=prompt,
                    system_prompt=system_prompt,
                    **kwargs,
                )
                if isinstance(result, str) and result.strip():
                    return result
                failures.append(name)
            except Exception:
                failures.append(name)

        raise LLMRouterError(
            "All configured Creative Studio cloud providers failed: "
            + ", ".join(failures)
        )

    def health_check(self, provider_name=None):
        provider = self.get_provider(provider_name)
        return provider.health_check()
