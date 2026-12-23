
import requests

from app import settings
from app.providers.base import LLMProvider


class OllamaProvider(LLMProvider):
    """Provider for locally running Ollama models."""

    def __init__(
        self,
        model: str | None = None,
        base_url: str | None = None,
        num_ctx: int | None = None,
    ):
        # Explicit arguments win; otherwise use OLLAMA_MODEL and
        # OLLAMA_BASE_URL, falling back to the defaults in app.settings.
        self.model = model or settings.ollama_model()
        self.base_url = (base_url or settings.ollama_base_url()).rstrip("/")
        self.num_ctx = num_ctx or settings.ollama_num_ctx()

    @property
    def description(self) -> str:
        return (
            f"Ollama {self.model} at {self.base_url} "
            f"({self.num_ctx:,}-token context)"
        )

    def generate(self, messages, tools=None):
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {"num_ctx": self.num_ctx},
        }

        if tools:
            payload["tools"] = tools

        try:
            response = requests.post(
                f"{self.base_url}/api/chat",
                json=payload,
                timeout=120,
            )
        except requests.ConnectionError as error:
            raise RuntimeError(
                f"Can't reach Ollama at {self.base_url}. Start it with "
                "'ollama serve', or set OLLAMA_BASE_URL to the right address."
            ) from error

        if response.status_code == 404:
            raise RuntimeError(
                f"Ollama has no model named '{self.model}'. Download it with "
                f"'ollama pull {self.model}', or set OLLAMA_MODEL to a model "
                "you have ('ollama list' shows them)."
            )

        response.raise_for_status()
        data = response.json()
        message = data.get("message", {})

        return {
            "content": message.get("content", ""),
            "tool_calls": message.get("tool_calls", []),
            "raw": data,
        }
