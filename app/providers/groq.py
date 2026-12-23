
import os

from groq import Groq

from app import settings
from app.providers.base import LLMProvider


class GroqProvider(LLMProvider):
    """Provider for Groq cloud models."""

    def __init__(self, model: str | None = None):
        api_key = os.getenv("GROQ_API_KEY")

        if not api_key:
            raise ValueError(
                "GROQ_API_KEY is missing. Set it before using Groq."
            )

        # An explicit argument wins; otherwise use GROQ_MODEL.
        self.model = model or settings.groq_model()
        self.client = Groq(api_key=api_key)

    def generate(self, messages, tools=None):
        kwargs = {
            "model": self.model,
            "messages": messages,
        }

        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        response = self.client.chat.completions.create(**kwargs)

        choice = response.choices[0]
        message = choice.message

        return {
            "content": message.content or "",
            "tool_calls": [
                call.model_dump()
                for call in (message.tool_calls or [])
            ],
            "raw": response.model_dump(),
        }