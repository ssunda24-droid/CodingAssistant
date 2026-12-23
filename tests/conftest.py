from pathlib import Path

import pytest

from app.tools import filesystem, terminal


@pytest.fixture
def project_root(tmp_path, monkeypatch) -> Path:
    """Point the filesystem and terminal tools at an empty temporary project."""
    root = tmp_path.resolve()
    monkeypatch.setattr(filesystem, "PROJECT_ROOT", root)
    monkeypatch.setattr(terminal, "PROJECT_ROOT", root)
    return root
