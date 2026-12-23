from abc import ABC, abstractmethod
from typing import Any


class LLMProvider(ABC):
    """Common interface for all LLM providers."""

    @property
    def description(self) -> str:
        """A short description shown when the app starts."""
        return type(self).__name__

    @abstractmethod
    def generate(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Generate a response from the LLM."""
        pass
