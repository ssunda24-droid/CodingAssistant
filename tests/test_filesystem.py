import pytest

from app.tools.filesystem import (
    edit_file,
    list_files,
    read_file,
    search_in_files,
    write_file,
)


def test_write_then_read_creates_parent_folders(project_root):
    write_file("pkg/module.py", "x = 1\n")

    assert (project_root / "pkg" / "module.py").exists()
    assert read_file("pkg/module.py") == "x = 1\n"


def test_read_missing_file_raises(project_root):
    with pytest.raises(FileNotFoundError):
        read_file("nope.py")


@pytest.mark.parametrize("path", ["../outside.txt", "/etc/hosts", "a/../../x"])
def test_paths_outside_project_are_rejected(project_root, path):
    with pytest.raises(ValueError, match="outside the project"):
        read_file(path)


@pytest.mark.parametrize(
    "path",
    [".env", ".git/config", ".venv/bin/python", "sub/__pycache__/m.pyc", "id.pem", "server.KEY"],
)
def test_sensitive_paths_are_blocked(project_root, path):
    with pytest.raises(PermissionError):
        read_file(path)
    with pytest.raises(PermissionError):
        write_file(path, "secret")


def test_list_files_hides_ignored_and_sensitive_entries(project_root):
    (project_root / "main.py").write_text("")
    (project_root / "src").mkdir()
    (project_root / ".env").write_text("TOKEN=1")
    (project_root / "cert.pem").write_text("")
    (project_root / "__pycache__").mkdir()

    assert list_files(".") == ["file: main.py", "directory: src"]


def test_search_reports_matches_and_skips_blocked_files(project_root):
    (project_root / "a.py").write_text("def Greet():\n    pass\n")
    (project_root / ".env").write_text("greet=secret")

    assert search_in_files(".", "greet") == ["a.py:1: def Greet():"]


def test_search_rejects_empty_query(project_root):
    with pytest.raises(ValueError):
        search_in_files(".", "")


def test_edit_replaces_one_unique_occurrence(project_root):
    write_file("g.py", "def greet(user):\n    return user\n")

    edit_file("g.py", "def greet(user):", "def greet(name):")

    assert read_file("g.py") == "def greet(name):\n    return user\n"


def test_edit_fails_when_text_missing(project_root):
    write_file("g.py", "a\n")
    with pytest.raises(ValueError, match="not found"):
        edit_file("g.py", "b", "c")


def test_edit_fails_when_text_is_ambiguous(project_root):
    write_file("g.py", "x\nx\n")
    with pytest.raises(ValueError, match="multiple times"):
        edit_file("g.py", "x", "y")
    assert read_file("g.py") == "x\nx\n"  # file left unchanged
