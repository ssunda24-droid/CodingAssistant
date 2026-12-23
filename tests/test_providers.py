from types import SimpleNamespace

import pytest

from app import settings
from app.cli import make_provider
from app.providers.groq import GroqProvider
from app.providers.ollama import OllamaProvider


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for name in ("CODING_ASSISTANT_PROVIDER", "GROQ_API_KEY", "GROQ_MODEL"):
        monkeypatch.delenv(name, raising=False)


def test_ollama_is_the_default_provider():
    assert isinstance(make_provider(), OllamaProvider)


def test_groq_can_be_chosen(monkeypatch):
    monkeypatch.setenv("CODING_ASSISTANT_PROVIDER", " Groq ")
    monkeypatch.setenv("GROQ_API_KEY", "test-key")  # never sent anywhere

    provider = make_provider()

    assert isinstance(provider, GroqProvider)
    assert provider.description == "Groq openai/gpt-oss-20b"


def test_groq_without_api_key_is_a_clear_error(monkeypatch):
    monkeypatch.setenv("CODING_ASSISTANT_PROVIDER", "groq")

    with pytest.raises(ValueError, match="GROQ_API_KEY is missing"):
        make_provider()


def test_unknown_provider_is_rejected(monkeypatch):
    monkeypatch.setenv("CODING_ASSISTANT_PROVIDER", "gpt")

    with pytest.raises(ValueError, match="must be one of ollama, groq"):
        settings.provider_name()


def test_ollama_description_shows_model_address_and_context():
    provider = OllamaProvider(model="m", base_url="http://h:1", num_ctx=4096)

    assert provider.description == "Ollama m at http://h:1 (4,096-token context)"


class FakeGroqClient:
    """Stands in for the Groq SDK client and records the request."""

    def __init__(self, message):
        self.sent = None
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=self._create)
        )
        self._message = message

    def _create(self, **kwargs):
        self.sent = kwargs
        return SimpleNamespace(
            choices=[SimpleNamespace(message=self._message)],
            model_dump=lambda: {"fake": True},
        )


def make_groq(monkeypatch, message):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    provider = GroqProvider()
    provider.client = FakeGroqClient(message)
    return provider


def test_groq_tool_calls_keep_only_fields_the_api_accepts(monkeypatch):
    sdk_call = SimpleNamespace(
        id="call_1",
        type="function",
        function=SimpleNamespace(name="read_file", arguments='{"path": "a.py"}'),
        # Extra SDK fields that must not be echoed back to the API.
        index=None,
        extra=None,
    )
    provider = make_groq(
        monkeypatch,
        SimpleNamespace(content=None, tool_calls=[sdk_call]),
    )

    response = provider.generate([{"role": "user", "content": "hi"}], tools=[{}])

    assert response["content"] == ""
    assert response["tool_calls"] == [
        {
            "id": "call_1",
            "type": "function",
            "function": {"name": "read_file", "arguments": '{"path": "a.py"}'},
        }
    ]
    assert provider.client.sent["tool_choice"] == "auto"


def test_groq_plain_answer(monkeypatch):
    provider = make_groq(
        monkeypatch,
        SimpleNamespace(content="Hello!", tool_calls=None),
    )

    response = provider.generate([{"role": "user", "content": "hi"}])

    assert response["content"] == "Hello!"
    assert response["tool_calls"] == []
    assert "tools" not in provider.client.sent
