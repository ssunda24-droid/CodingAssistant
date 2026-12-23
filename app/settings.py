"""Settings read from environment variables.

Each value is read when it's needed, not at import time, so a change to
the environment (or monkeypatch.setenv in tests) takes effect.
"""

import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TextIO

# The folder that contains the app/ package: this repository.
REPOSITORY_ROOT = Path(__file__).resolve().parents[1]

DEFAULT_OLLAMA_MODEL = "qwen2.5-coder:7b"
DEFAULT_OLLAMA_BASE_URL = "http://localhost:11434"
# Tokens Ollama reads per request. Ollama's own default is only 2048,
# which the system prompt and tool descriptions nearly fill on their own,
# and it silently drops whatever doesn't fit.
DEFAULT_OLLAMA_NUM_CTX = 16384
DEFAULT_GROQ_MODEL = "openai/gpt-oss-20b"
PROVIDERS = ("ollama", "groq")


def _env(name: str, default: str) -> str:
    """Return an environment variable, treating an empty value as unset."""
    return os.getenv(name, "").strip() or default


def project_root() -> Path:
    """The folder the assistant may read, edit and run commands in.

    Defaults to this repository, wherever the app is started from. Set
    CODING_ASSISTANT_ROOT to work on another project. A home folder, a
    folder above it, or the top of the disk is refused, because that
    would give the AI access to far more than one project.
    """
    value = os.getenv("CODING_ASSISTANT_ROOT", "").strip()
    if not value:
        return REPOSITORY_ROOT

    root = Path(value).expanduser().resolve()

    if not root.is_dir():
        raise ValueError(f"CODING_ASSISTANT_ROOT is not a folder: {value}")

    home = Path.home().resolve()
    if root == Path(root.anchor) or root == home or root in home.parents:
        raise ValueError(
            f"CODING_ASSISTANT_ROOT is too broad: {root}. "
            "Point it at a single project folder."
        )

    return root


def provider_name() -> str:
    """Which LLM provider to use: ollama (default) or groq."""
    name = _env("CODING_ASSISTANT_PROVIDER", "ollama").lower()
    if name not in PROVIDERS:
        raise ValueError(
            f"CODING_ASSISTANT_PROVIDER must be one of {', '.join(PROVIDERS)}, "
            f"not {name!r}."
        )
    return name


def ollama_model() -> str:
    return _env("OLLAMA_MODEL", DEFAULT_OLLAMA_MODEL)


def ollama_base_url() -> str:
    return _env("OLLAMA_BASE_URL", DEFAULT_OLLAMA_BASE_URL)


def ollama_num_ctx() -> int:
    value = _env("OLLAMA_NUM_CTX", str(DEFAULT_OLLAMA_NUM_CTX))
    try:
        num_ctx = int(value)
    except ValueError:
        raise ValueError(
            f"OLLAMA_NUM_CTX must be a whole number of tokens, not {value!r}."
        ) from None
    if num_ctx < 1:
        raise ValueError("OLLAMA_NUM_CTX must be greater than 0.")
    return num_ctx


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
