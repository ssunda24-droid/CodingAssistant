"""Settings read from environment variables.

Each value is read when it's needed, not at import time, so a change to
the environment (or monkeypatch.setenv in tests) takes effect.
"""

import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TextIO

DEFAULT_OLLAMA_MODEL = "qwen2.5-coder:7b"
DEFAULT_OLLAMA_BASE_URL = "http://localhost:11434"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-20b"


def _env(name: str, default: str) -> str:
    """Return an environment variable, treating an empty value as unset."""
    return os.getenv(name, "").strip() or default


def ollama_model() -> str:
    return _env("OLLAMA_MODEL", DEFAULT_OLLAMA_MODEL)


def ollama_base_url() -> str:
    return _env("OLLAMA_BASE_URL", DEFAULT_OLLAMA_BASE_URL)


def groq_model() -> str:
    return _env("GROQ_MODEL", DEFAULT_GROQ_MODEL)


def debug_enabled() -> bool:
    """True when CODING_ASSISTANT_DEBUG is set to 1, true, yes or on."""
    value = os.getenv("CODING_ASSISTANT_DEBUG", "").strip().lower()
    return value in {"1", "true", "yes", "on"}


def debug_log(message: str) -> None:
    """Print a diagnostic message, only in debug mode."""
    if debug_enabled():
        print(message, file=sys.stderr)


@contextmanager
def mcp_server_log() -> Iterator[TextIO]:
    """Where MCP server subprocesses send their logs.

    Servers log every call and print full tracebacks for failed tools,
    which would clutter the chat. Show them only in debug mode.
    """
    if debug_enabled():
        yield sys.stderr
        return

    with open(os.devnull, "w") as devnull:
        yield devnull
