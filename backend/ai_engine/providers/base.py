
from abc import ABC, abstractmethod


class BaseLLMProvider(ABC):
    """
    Base interface for all OMNI AI language model providers.
    """

    @abstractmethod
    def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        **kwargs,
    ) -> str:
        """
        Generate a response from the language model.
        """
        raise NotImplementedError

    @abstractmethod
    def health_check(self) -> bool:
        """
        Check whether the provider is available.
        """
        raise NotImplementedError
