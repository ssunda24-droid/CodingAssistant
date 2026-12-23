import os
import sys
from pathlib import Path

import pytest
import requests

from app import settings
from app.providers.ollama import OllamaProvider

SETTING_NAMES = [
    "OLLAMA_MODEL",
    "OLLAMA_BASE_URL",
    "OLLAMA_NUM_CTX",
    "CODING_ASSISTANT_ROOT",
    "GROQ_MODEL",
    "CODING_ASSISTANT_DEBUG",
]


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    """Start every test as if none of the settings were set."""
    for name in SETTING_NAMES:
        monkeypatch.delenv(name, raising=False)


def test_ollama_uses_defaults_when_nothing_is_set():
    provider = OllamaProvider()

    assert provider.model == "qwen2.5-coder:7b"
    assert provider.base_url == "http://localhost:11434"
    assert provider.num_ctx == 16384


def test_ollama_reads_environment(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.1:8b")
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://gpu-box:11434/")

    provider = OllamaProvider()

    assert provider.model == "llama3.1:8b"
    assert provider.base_url == "http://gpu-box:11434"  # trailing / removed


def test_explicit_arguments_beat_environment(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "from-env")

    assert OllamaProvider(model="from-code").model == "from-code"


def test_empty_value_counts_as_unset(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "   ")

    assert settings.ollama_model() == settings.DEFAULT_OLLAMA_MODEL


def test_groq_model_reads_environment(monkeypatch):
    assert settings.groq_model() == settings.DEFAULT_GROQ_MODEL

    monkeypatch.setenv("GROQ_MODEL", "llama-3.3-70b-versatile")

    assert settings.groq_model() == "llama-3.3-70b-versatile"


@pytest.mark.parametrize("value", ["1", "true", "YES", " on "])
def test_debug_on_values(monkeypatch, value):
    monkeypatch.setenv("CODING_ASSISTANT_DEBUG", value)

    assert settings.debug_enabled() is True


@pytest.mark.parametrize("value", ["", "0", "false", "no", "off"])
def test_debug_off_values(monkeypatch, value):
    monkeypatch.setenv("CODING_ASSISTANT_DEBUG", value)

    assert settings.debug_enabled() is False


def test_debug_log_is_silent_by_default(capsys):
    settings.debug_log("[MCP] Calling read_file")

    assert capsys.readouterr() == ("", "")


def test_debug_log_prints_to_stderr_in_debug_mode(monkeypatch, capsys):
    monkeypatch.setenv("CODING_ASSISTANT_DEBUG", "1")

    settings.debug_log("[MCP] Calling read_file")

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "[MCP] Calling read_file\n"


def test_server_logs_are_discarded_by_default():
    with settings.mcp_server_log() as log:
        assert log.name == os.devnull

    assert log.closed  # no file handle left open


def test_server_logs_go_to_stderr_in_debug_mode(monkeypatch):
    monkeypatch.setenv("CODING_ASSISTANT_DEBUG", "1")

    with settings.mcp_server_log() as log:
        assert log is sys.stderr

    assert not sys.stderr.closed  # stderr must never be closed


class FakeResponse:
    def __init__(self, status_code):
        self.status_code = status_code


def test_missing_model_error_explains_the_fix(monkeypatch):
    monkeypatch.setattr(
        "app.providers.ollama.requests.post",
        lambda *args, **kwargs: FakeResponse(404),
    )

    with pytest.raises(RuntimeError, match="ollama pull llama3.1:8b"):
        OllamaProvider(model="llama3.1:8b").generate([])


def test_unreachable_server_error_explains_the_fix(monkeypatch):
    def refuse(*args, **kwargs):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr("app.providers.ollama.requests.post", refuse)

    with pytest.raises(RuntimeError, match="OLLAMA_BASE_URL"):
        OllamaProvider(base_url="http://nowhere:1").generate([])


def test_context_size_is_sent_to_ollama(monkeypatch):
    sent = {}

    class OkResponse:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {"message": {"content": "hi"}}

    def fake_post(url, json, timeout):
        sent.update(json)
        return OkResponse()

    monkeypatch.setattr("app.providers.ollama.requests.post", fake_post)
    monkeypatch.setenv("OLLAMA_NUM_CTX", "8192")

    OllamaProvider().generate([])

    assert sent["options"] == {"num_ctx": 8192}


@pytest.mark.parametrize("value", ["big", "4.5", "0", "-1"])
def test_invalid_context_size_is_rejected(monkeypatch, value):
    monkeypatch.setenv("OLLAMA_NUM_CTX", value)

    with pytest.raises(ValueError, match="OLLAMA_NUM_CTX"):
        settings.ollama_num_ctx()


# Project folder (the sandbox)


def test_project_root_defaults_to_repository_not_current_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # start the app from somewhere else

    root = settings.project_root()

    assert root == settings.REPOSITORY_ROOT
    assert (root / "app" / "settings.py").is_file()


def test_project_root_can_point_at_another_project(tmp_path, monkeypatch):
    monkeypatch.setenv("CODING_ASSISTANT_ROOT", str(tmp_path))

    assert settings.project_root() == tmp_path.resolve()


def test_project_root_must_exist(tmp_path, monkeypatch):
    monkeypatch.setenv("CODING_ASSISTANT_ROOT", str(tmp_path / "missing"))

    with pytest.raises(ValueError, match="not a folder"):
        settings.project_root()


@pytest.mark.parametrize("path", [str(Path.home()), str(Path.home().parent), "/"])
def test_project_root_refuses_folders_that_are_too_broad(monkeypatch, path):
    monkeypatch.setenv("CODING_ASSISTANT_ROOT", path)

    with pytest.raises(ValueError, match="too broad"):
        settings.project_root()
